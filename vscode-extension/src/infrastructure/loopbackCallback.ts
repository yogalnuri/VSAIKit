import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { LoopbackCallback, SsoEnvironment } from '../application/sso';

const TIMEOUT_MS = 180_000;

export function createLoopbackCallbackListener(): SsoEnvironment['listen'] {
  return () =>
    new Promise<LoopbackCallback>((resolve, reject) => {
      let settle: (params: URLSearchParams) => void = () => undefined;
      let fail: (error: Error) => void = () => undefined;
      const received = new Promise<URLSearchParams>((res, rej) => {
        settle = res;
        fail = rej;
      });
      received.catch(() => undefined);

      const server: Server = createServer((request, response) => {
        const url = new URL(request.url ?? '/', 'http://127.0.0.1');
        if (url.pathname !== '/callback') {
          response.writeHead(404).end();
          return;
        }
        response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        response.end(
          '<!doctype html><meta charset="utf-8"><p>Inicio de sesión completado. Puedes cerrar esta ventana.</p>'
        );
        settle(url.searchParams);
      });

      server.on('error', reject);
      server.listen(0, '127.0.0.1', () => {
        const { port } = server.address() as AddressInfo;
        const timer = setTimeout(
          () => fail(new Error('El inicio de sesión SSO caducó.')),
          TIMEOUT_MS
        );
        resolve({
          redirectUri: `http://127.0.0.1:${port}/callback`,
          wait: () => received,
          close: () => {
            clearTimeout(timer);
            server.close();
          },
        });
      });
    });
}
