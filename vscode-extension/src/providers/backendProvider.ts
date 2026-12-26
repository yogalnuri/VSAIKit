import { createHash, randomBytes } from 'node:crypto';
import { request as httpRequest } from 'node:http';
import { request as httpsRequest } from 'node:https';
import { record, type LoginResult, type SsoProvider } from '../domain/types';
import {
  parseProjectBundle,
  parseProjectList,
  type ProjectBundle,
  type ProjectSummary,
  type RagIngestResult,
} from '../domain/projects';
import { parseProjectWorkflows, type ProjectWorkflow } from '../domain/workflows';
export type { LoginResult } from '../domain/types';

export class BackendUnavailableError extends Error {}
export class SessionExpiredError extends Error {
  constructor() {
    super('La sesión ha caducado. Vuelve a iniciar sesión.');
  }
}

const REQUEST_TIMEOUT_MS = 15_000;

interface BackendResponse {
  status: number;
  ok: boolean;
  json(): Promise<unknown>;
}

export interface BackendRequest {
  method?: string;
  headers?: Record<string, string>;
  body?: string | Buffer;
}

/** Builds a multipart/form-data body holding one text file under the given field name. */
export function multipartFile(
  fieldName: string,
  fileName: string,
  content: string
): { body: Buffer; contentType: string } {
  const boundary = `argos${randomBytes(12).toString('hex')}`;
  const safeName = fileName.replace(/["\r\n]/g, '_');
  const head = `--${boundary}\r\nContent-Disposition: form-data; name="${fieldName}"; filename="${safeName}"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n`;
  return {
    body: Buffer.concat([
      Buffer.from(head, 'utf8'),
      Buffer.from(content, 'utf8'),
      Buffer.from(`\r\n--${boundary}--\r\n`, 'utf8'),
    ]),
    contentType: `multipart/form-data; boundary=${boundary}`,
  };
}

/**
 * Uses node:http instead of the global fetch: in the extension host the fetch call
 * was observed to never settle, so the request timeout never surfaced an error.
 */
function sendRequest(url: string, init: BackendRequest = {}): Promise<BackendResponse> {
  return new Promise((resolve, reject) => {
    const target = new URL(url);
    const send = target.protocol === 'https:' ? httpsRequest : httpRequest;
    const req = send(
      target,
      { method: init.method ?? 'GET', headers: init.headers },
      (res) => {
        const chunks: Buffer[] = [];
        res.on('data', (chunk: Buffer) => chunks.push(chunk));
        res.on('error', reject);
        res.on('end', () => {
          const status = res.statusCode ?? 0;
          const text = Buffer.concat(chunks).toString('utf8');
          resolve({
            status,
            ok: status >= 200 && status < 300,
            json: async () => JSON.parse(text),
          });
        });
      }
    );
    req.setTimeout(REQUEST_TIMEOUT_MS, () => req.destroy(new Error('tiempo de espera agotado')));
    req.on('error', reject);
    req.end(init.body);
  });
}

export function backendOrigin(value: string): string {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error('La URL del backend no es válida.');
  }
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (
    (url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) ||
    url.username ||
    url.password ||
    url.pathname !== '/' ||
    url.search ||
    url.hash
  ) {
    throw new Error('Usa un origen HTTPS sin credenciales ni ruta (HTTP solo en localhost).');
  }
  return url.origin;
}

export function tokenKey(origin: string): string {
  return `argosAgents.jwt.${createHash('sha256').update(origin).digest('hex')}`;
}

export class BackendProvider {
  constructor(
    private readonly origin: string,
    private readonly token: string
  ) {}

  private async request(path: string, init: BackendRequest = {}): Promise<BackendResponse> {
    let response: BackendResponse;
    try {
      response = await sendRequest(`${this.origin}/api/v1${path}`, {
        ...init,
        headers: { Authorization: `Bearer ${this.token}`, ...init.headers },
      });
    } catch (error) {
      throw new BackendUnavailableError(
        `No se puede conectar con el backend: ${error instanceof Error ? error.message : 'error de red'}`
      );
    }
    if (response.status === 401) throw new SessionExpiredError();
    if (!response.ok) throw new Error(`El backend rechazó la solicitud (HTTP ${response.status}).`);
    return response;
  }

  async listAccessible(): Promise<ProjectSummary[]> {
    return parseProjectList(await this.json('/projects/accessible'));
  }

  async projectBundle(projectId: string): Promise<ProjectBundle> {
    return parseProjectBundle(await this.json(`/projects/${encodeURIComponent(projectId)}/bundle`));
  }

  async projectWorkflows(projectId: string): Promise<ProjectWorkflow[]> {
    return parseProjectWorkflows(
      await this.json(`/projects/${encodeURIComponent(projectId)}/workflows`)
    );
  }

  async ingestRagDocument(
    projectId: string,
    fileName: string,
    content: string
  ): Promise<RagIngestResult> {
    const { body, contentType } = multipartFile('file', fileName, content);
    const response = await this.request(
      `/knowledge/ingest?project_id=${encodeURIComponent(projectId)}`,
      { method: 'POST', headers: { 'Content-Type': contentType }, body }
    );
    const data = record(await response.json());
    if (typeof data?.source_name !== 'string' || typeof data.chunks_created !== 'number')
      throw new Error('El backend devolvió una respuesta no válida.');
    return { sourceName: data.source_name, chunksCreated: data.chunks_created };
  }

  private async json(path: string): Promise<unknown> {
    const response = await this.request(path);
    try {
      return await response.json();
    } catch {
      throw new Error('El backend devolvió una respuesta no válida.');
    }
  }
}

export async function identify(
  origin: string,
  email: string
): Promise<'password' | 'activation' | 'initial_administrator'> {
  let response: BackendResponse;
  try {
    response = await sendRequest(`${origin}/api/v1/auth/identify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    });
  } catch {
    throw new BackendUnavailableError('No se puede conectar con el backend.');
  }
  if (!response.ok) throw new Error(`No se pudo identificar al usuario (HTTP ${response.status}).`);
  const data = record(await response.json());
  if (
    data?.next !== 'password' &&
    data?.next !== 'activation' &&
    data?.next !== 'initial_administrator'
  ) {
    throw new Error('Respuesta de identificación inválida.');
  }
  return data.next;
}

export async function login(origin: string, email: string, password: string): Promise<LoginResult> {
  let response: BackendResponse;
  try {
    response = await sendRequest(`${origin}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
  } catch {
    throw new BackendUnavailableError('No se puede conectar con el backend.');
  }
  if (!response.ok) throw new Error(`No se pudo iniciar sesión (HTTP ${response.status}).`);
  const data = record(await response.json());
  if (data?.token_type !== 'bearer') throw new Error('El backend devolvió un token inválido.');
  if (data?.password_change_required === true) {
    if (typeof data.change_token !== 'string' || !data.change_token)
      throw new Error('El backend devolvió un token inválido.');
    return { kind: 'password_change', token: data.change_token };
  }
  if (typeof data?.access_token !== 'string' || !data.access_token)
    throw new Error('El backend devolvió un token inválido.');
  return { kind: 'access', token: data.access_token };
}

async function submitIdentityChange(
  origin: string,
  path: string,
  body: object,
  token?: string
): Promise<void> {
  let response: BackendResponse;
  try {
    response = await sendRequest(`${origin}/api/v1/auth/${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
    });
  } catch {
    throw new BackendUnavailableError('No se puede conectar con el backend.');
  }
  if (response.status !== 204)
    throw new Error(`No se pudo completar la operación (HTTP ${response.status}).`);
}

export function activateAccount(
  origin: string,
  token: string,
  password: string,
  email: string
): Promise<void> {
  return submitIdentityChange(origin, 'activate', { token, password, email });
}

export function initialAdministrator(
  origin: string,
  email: string,
  password: string
): Promise<void> {
  return submitIdentityChange(origin, 'initial-administrator', { email, password });
}

export function changePassword(
  origin: string,
  token: string,
  currentPassword: string,
  newPassword: string
): Promise<void> {
  return submitIdentityChange(
    origin,
    'password',
    { current_password: currentPassword, new_password: newPassword },
    token
  );
}

async function publicRequest(origin: string, path: string, body?: object): Promise<unknown> {
  let response: BackendResponse;
  try {
    response = await sendRequest(`${origin}/api/v1${path}`, {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new BackendUnavailableError('No se puede conectar con el backend.');
  }
  if (!response.ok) throw new Error(`El backend rechazó la solicitud (HTTP ${response.status}).`);
  return response.json();
}

export async function ssoProviders(origin: string): Promise<SsoProvider[]> {
  const data = await publicRequest(origin, '/auth/sso/providers');
  if (!Array.isArray(data)) throw new Error('La configuración SSO recibida no es válida.');
  return data.map((item) => {
    const provider = record(item);
    if (typeof provider?.id !== 'string' || typeof provider?.name !== 'string') {
      throw new Error('La configuración SSO recibida no es válida.');
    }
    return { id: provider.id, name: provider.name };
  });
}

export async function ssoStart(
  origin: string,
  request: { provider: string; codeChallenge: string; returnUri: string }
): Promise<string> {
  const data = record(
    await publicRequest(origin, '/auth/sso/start', {
      provider: request.provider,
      mode: 'login',
      client: 'native',
      code_challenge: request.codeChallenge,
      return_uri: request.returnUri,
    })
  );
  if (typeof data?.authorization_url !== 'string' || !data.authorization_url) {
    throw new Error('El backend no devolvió una URL de inicio de sesión SSO válida.');
  }
  return data.authorization_url;
}

export async function ssoExchange(
  origin: string,
  code: string,
  codeVerifier: string
): Promise<string> {
  const data = record(
    await publicRequest(origin, '/auth/sso/native/exchange', { code, code_verifier: codeVerifier })
  );
  if (
    data?.token_type !== 'bearer' ||
    typeof data.access_token !== 'string' ||
    !data.access_token
  ) {
    throw new Error('El backend devolvió un token inválido.');
  }
  return data.access_token;
}
