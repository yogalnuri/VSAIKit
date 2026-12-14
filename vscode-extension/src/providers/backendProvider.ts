import { createHash } from 'node:crypto';
import { record, type LoginResult, type SsoProvider } from '../domain/types';
import {
  parseProjectBundle,
  parseProjectList,
  type ProjectBundle,
  type ProjectSummary,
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

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    let response: Response;
    try {
      response = await fetch(`${this.origin}/api/v1${path}`, {
        ...init,
        headers: { Authorization: `Bearer ${this.token}`, ...init.headers },
        redirect: 'error',
        signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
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
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/identify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
      redirect: 'error',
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
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
      redirect: 'error',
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
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/${path}`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
      redirect: 'error',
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
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1${path}`, {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
      redirect: 'error',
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
