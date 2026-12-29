import http, { type IncomingMessage } from 'node:http';
import https from 'node:https';
import type { Socket } from 'node:net';

export interface HttpResponse {
  status: number;
  ok: boolean;
  json(): Promise<unknown>;
}

export interface HttpRequest {
  method?: string;
  headers?: Record<string, string>;
  body?: string | Buffer;
}

/** `http.request` or `https.request`, patched by VS Code or the original one. */
type Send = typeof http.request;

/** How long the patched request may take to get a socket before trying a direct connection. */
const PROXY_WAIT_MS = 5_000;

let useDirectConnection = false;

/** True once a direct connection has worked where VS Code's proxy resolution never returned. */
export function prefersDirectConnection(): boolean {
  return useDirectConnection;
}

class NoSocketError extends Error {}

/**
 * Uses node:http instead of the global fetch: in the extension host the fetch call
 * was observed to never settle, so the request timeout never surfaced an error.
 *
 * VS Code also patches node:http for extensions to resolve the system proxy first. If that never
 * returns, the request is retried once with the original function VS Code keeps in `__vscodeOriginal`.
 * Nothing has been sent at that point, so retrying a POST is safe.
 */
export async function sendRequest(
  url: string,
  init: HttpRequest = {},
  timeoutMs = 15_000
): Promise<HttpResponse> {
  const target = new URL(url);
  const client = (target.protocol === 'https:' ? https : http) as {
    request: Send;
    __vscodeOriginal?: { request?: Send };
  };
  const direct = client.__vscodeOriginal?.request;
  if (!direct) return attempt(client.request, target, init, timeoutMs, timeoutMs);
  if (useDirectConnection) return attempt(direct, target, init, timeoutMs, timeoutMs);
  try {
    const proxyWait = Math.min(timeoutMs, PROXY_WAIT_MS);
    return await attempt(client.request, target, init, timeoutMs, proxyWait);
  } catch (error) {
    if (!(error instanceof NoSocketError)) throw error;
    const response = await attempt(direct, target, init, timeoutMs, timeoutMs);
    useDirectConnection = true;
    return response;
  }
}

function attempt(
  send: Send,
  target: URL,
  init: HttpRequest,
  timeoutMs: number,
  socketWaitMs: number
): Promise<HttpResponse> {
  return new Promise((resolve, reject) => {
    let stage = 'esperando socket (resolución de proxy)';

    function fail(error: Error & { code?: string }): void {
      clearTimeout(socketTimer);
      reject(new Error(`${error.message || error.code || 'error de red'} (fase: ${stage})`));
    }

    function handleLookup(error: Error | null, address: string): void {
      stage = error ? `DNS fallido: ${error.message}` : `DNS resuelto ${address}, conectando`;
    }

    function handleConnect(): void {
      stage = 'TCP conectado';
    }

    function handleSecureConnect(): void {
      stage = 'TLS establecido, esperando respuesta';
    }

    function handleSocket(socket: Socket): void {
      clearTimeout(socketTimer);
      stage = `socket asignado (conectando=${socket.connecting})`;
      if (!socket.connecting) return;
      socket.once('lookup', handleLookup);
      socket.once('connect', handleConnect);
      socket.once('secureConnect', handleSecureConnect);
    }

    function handleResponse(res: IncomingMessage): void {
      const status = res.statusCode ?? 0;
      const chunks: Buffer[] = [];
      stage = `cabeceras recibidas: HTTP ${status}`;

      function handleData(chunk: Buffer): void {
        chunks.push(chunk);
        stage = 'recibiendo cuerpo';
      }

      function handleEnd(): void {
        const text = Buffer.concat(chunks).toString('utf8');
        if (!res.complete) return fail(new Error('Respuesta HTTP incompleta'));
        resolve({
          status,
          ok: status >= 200 && status < 300,
          json: async () => JSON.parse(text),
        });
      }

      res.on('data', handleData);
      res.on('error', fail);
      res.on('end', handleEnd);
    }

    function handleTimeout(): void {
      req.destroy(new Error('tiempo de espera agotado'));
    }

    // req.setTimeout only starts once there is a socket; a stuck proxy lookup would never end.
    function handleNoSocket(): void {
      reject(new NoSocketError(`tiempo de espera agotado (fase: ${stage})`));
      req.destroy();
    }

    const req = send(target, { method: init.method ?? 'GET', headers: init.headers }, handleResponse);
    const socketTimer = setTimeout(handleNoSocket, socketWaitMs);
    req.on('socket', handleSocket);
    req.on('error', fail);
    req.setTimeout(timeoutMs, handleTimeout);
    req.end(init.body);
  });
}
