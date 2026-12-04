export type { Agent, KnowledgeResult, MCPServer, Model, Prompt } from '@/domain/configuration';

type Options = { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; body?: unknown };

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const isForm = options.body instanceof FormData;
  const body: BodyInit | undefined = options.body === undefined
    ? undefined
    : options.body instanceof FormData ? options.body : JSON.stringify(options.body);
  const response = await fetch(`/api/backend${path}`, {
    method: options.method ?? 'GET',
    headers: options.body !== undefined && !isForm ? { 'Content-Type': 'application/json' } : undefined,
    body,
  });
  if (!response.ok) {
    if (response.status === 401) {
      window.location.replace('/login');
      throw new Error('La sesión ha caducado.');
    }
    let detail = `La operación ha fallado (HTTP ${response.status}).`;
    const body: unknown = await response.json().catch(() => null);
    if (body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string') {
      detail = body.detail;
    }
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : 'La operación ha fallado.';
}
