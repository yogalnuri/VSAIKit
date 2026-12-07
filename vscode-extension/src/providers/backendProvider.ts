import { createHash } from 'node:crypto';
import { SSEParser } from './sse';
import { record, type AgentProfile, type BackendClient, type LoginResult, type ModelProfile, type SsoProvider, type WorkflowEvent, type WorkspaceContext } from '../domain/types';
export type { AgentProfile, LoginResult, ModelProfile } from '../domain/types';

export class BackendUnavailableError extends Error {}

export function backendOrigin(value: string): string {
  let url: URL;
  try { url = new URL(value); } catch { throw new Error('La URL del backend no es válida.'); }
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if ((url.protocol !== 'https:' && !(url.protocol === 'http:' && local)) ||
      url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('Usa un origen HTTPS sin credenciales ni ruta (HTTP solo en localhost).');
  }
  return url.origin;
}

export function tokenKey(origin: string): string {
  return `tfmAgents.jwt.${createHash('sha256').update(origin).digest('hex')}`;
}

export async function backendHealth(
  origin: string,
  reportUnavailable: (message: string) => void,
): Promise<number | undefined> {
  try {
    return (await fetch(`${origin}/api/v1/health`, {
      signal: AbortSignal.timeout(3000), redirect: 'error',
    })).status;
  } catch (error) {
    if (error instanceof TypeError ||
        (error instanceof Error && ['AbortError', 'TimeoutError'].includes(error.name))) {
      reportUnavailable('AI Delivery: backend health unavailable');
      return undefined;
    }
    throw error;
  }
}

export class BackendProvider implements BackendClient {
  constructor(private readonly origin: string, private readonly token: string) {}

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    let response: Response;
    try {
      response = await fetch(`${this.origin}/api/v1${path}`, {
        ...init,
        headers: { Authorization: `Bearer ${this.token}`, ...init.headers },
        redirect: 'error',
      });
    } catch (error) {
      throw new BackendUnavailableError(`No se puede conectar con el backend: ${error instanceof Error ? error.message : 'error de red'}`);
    }
    if (!response.ok) throw new Error(`El backend rechazó la solicitud (HTTP ${response.status}).`);
    return response;
  }

  async profiles(): Promise<{ agents: AgentProfile[]; models: ModelProfile[] }> {
    const [agents, models] = await Promise.all([this.request('/agents'), this.request('/models')]);
    const a: unknown = await agents.json();
    const m: unknown = await models.json();
    if (!Array.isArray(a) || !Array.isArray(m) ||
        !a.every((x) => typeof x?.id === 'string' && typeof x?.name === 'string' &&
          typeof x?.role === 'string' && typeof x?.llm_model_id === 'string') ||
        !m.every((x) => typeof x?.id === 'string' && typeof x?.name === 'string' &&
          (x.is_available === undefined || typeof x.is_available === 'boolean'))) {
      throw new Error('La configuración recibida del backend no es válida.');
    }
    return { agents: a, models: m.filter((model) => model.is_available !== false) };
  }

  async assignModel(agentId: string, modelId: string): Promise<void> {
    await this.request(`/agents/${encodeURIComponent(agentId)}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ llm_model_id: modelId }),
    });
  }

  async start(ticket: string, context: WorkspaceContext, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void> {
    await this.stream('/executions/stream', { ticket_text: ticket, workflow_type: 'auto', workspace_context: context }, onEvent);
  }

  async approve(id: string, approved: boolean, feedback: string, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void> {
    await this.stream(`/executions/${encodeURIComponent(id)}/approve`, { approved, feedback }, onEvent);
  }

  private async stream(path: string, body: unknown, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void> {
    const response = await this.request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
    });
    if (!response.body || !response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) {
      throw new Error('El backend no devolvió un flujo SSE válido.');
    }
    let terminal = false;
    const pending: WorkflowEvent[] = [];
    const parser = new SSEParser((name, data) => {
      let parsed: unknown;
      try { parsed = JSON.parse(data); } catch { throw new Error('Evento SSE inválido.'); }
      const event = record(parsed);
      if (!event || typeof event.event !== 'string' || (name !== 'message' && name !== event.event)) {
        throw new Error('Evento SSE inválido.');
      }
      if (['approval_required', 'workflow_completed', 'error'].includes(event.event)) terminal = true;
      pending.push({
        event: event.event,
        execution_id: typeof event.execution_id === 'string' ? event.execution_id : undefined,
        node: typeof event.node === 'string' ? event.node : undefined,
        role: typeof event.role === 'string' ? event.role : undefined,
        message: typeof event.message === 'string' ? event.message : undefined,
        output: event.output,
        architect_proposal: event.architect_proposal,
      });
    });
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let done = false;
    try {
      while (!done) {
        const chunk = await reader.read();
        done = chunk.done;
        parser.push(decoder.decode(chunk.value, { stream: !done }), done);
        for (const event of pending.splice(0)) await onEvent(event);
      }
      if (!terminal) throw new Error('La conexión SSE terminó sin estado final; consulta el backend antes de reintentar.');
    } finally {
      if (!done) await reader.cancel();
      reader.releaseLock();
    }
  }
}

export async function identify(origin: string, email: string): Promise<'password' | 'activation' | 'initial_administrator'> {
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/identify`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }), redirect: 'error',
    });
  } catch { throw new BackendUnavailableError('No se puede conectar con el backend.'); }
  if (!response.ok) throw new Error(`No se pudo identificar al usuario (HTTP ${response.status}).`);
  const data = record(await response.json());
  if (data?.next !== 'password' && data?.next !== 'activation' && data?.next !== 'initial_administrator') {
    throw new Error('Respuesta de identificación inválida.');
  }
  return data.next;
}

export async function login(origin: string, email: string, password: string): Promise<LoginResult> {
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/login`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }), redirect: 'error',
    });
  } catch { throw new BackendUnavailableError('No se puede conectar con el backend.'); }
  if (!response.ok) throw new Error(`No se pudo iniciar sesión (HTTP ${response.status}).`);
  const data = record(await response.json());
  if (data?.token_type !== 'bearer') throw new Error('El backend devolvió un token inválido.');
  if (data?.password_change_required === true) {
    if (typeof data.change_token !== 'string' || !data.change_token) throw new Error('El backend devolvió un token inválido.');
    return { kind: 'password_change', token: data.change_token };
  }
  if (typeof data?.access_token !== 'string' || !data.access_token) throw new Error('El backend devolvió un token inválido.');
  return { kind: 'access', token: data.access_token };
}

async function submitIdentityChange(origin: string, path: string, body: object, token?: string): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${origin}/api/v1/auth/${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body),
      redirect: 'error',
    });
  } catch {
    throw new BackendUnavailableError('No se puede conectar con el backend.');
  }
  if (response.status !== 204) throw new Error(`No se pudo completar la operación (HTTP ${response.status}).`);
}

export function activateAccount(origin: string, token: string, password: string, email: string): Promise<void> {
  return submitIdentityChange(origin, 'activate', { token, password, email });
}

export function initialAdministrator(origin: string, email: string, password: string): Promise<void> {
  return submitIdentityChange(origin, 'initial-administrator', { email, password });
}

export function changePassword(origin: string, token: string, currentPassword: string, newPassword: string): Promise<void> {
  return submitIdentityChange(origin, 'password', { current_password: currentPassword, new_password: newPassword }, token);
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
  request: { provider: string; codeChallenge: string; returnUri: string },
): Promise<string> {
  const data = record(await publicRequest(origin, '/auth/sso/start', {
    provider: request.provider, mode: 'login', client: 'native',
    code_challenge: request.codeChallenge, return_uri: request.returnUri,
  }));
  if (typeof data?.authorization_url !== 'string' || !data.authorization_url) {
    throw new Error('El backend no devolvió una URL de inicio de sesión SSO válida.');
  }
  return data.authorization_url;
}

export async function ssoExchange(origin: string, code: string, codeVerifier: string): Promise<string> {
  const data = record(await publicRequest(origin, '/auth/sso/native/exchange', { code, code_verifier: codeVerifier }));
  if (data?.token_type !== 'bearer' || typeof data.access_token !== 'string' || !data.access_token) {
    throw new Error('El backend devolvió un token inválido.');
  }
  return data.access_token;
}
