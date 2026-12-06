export type WorkflowEvent = {
  event: string;
  execution_id?: string;
  node?: string;
  role?: string;
  tool?: string;
  message?: string;
  output?: unknown;
  architect_proposal?: unknown;
  total_tokens?: number;
  total_cost?: number;
};

export type Execution = {
  id: string;
  input_ticket: string;
  workflow_type: string;
  status: string;
  trace_json: unknown[];
  final_output_json: Record<string, unknown> | null;
  total_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
  updated_at: string;
};

export function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

export function text(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

export async function checkedFetch(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(`/api/backend/executions${path}`, {
    ...init, credentials: 'same-origin', cache: 'no-store',
  });
  if (!response.ok) {
    throw new Error(`La solicitud al backend falló (HTTP ${response.status}).`);
  }
  return response;
}

export async function getExecution(id: string, signal?: AbortSignal): Promise<Execution> {
  const response = await checkedFetch(`/${encodeURIComponent(id)}`, { signal });
  return await response.json() as Execution;
}

export async function getAllExecutions(signal?: AbortSignal): Promise<Execution[]> {
  const executions: Execution[] = [];
  const seen = new Set<string>();
  let offset = 0;
  for (;;) {
    const response = await checkedFetch(`?limit=100&offset=${offset}`, { signal });
    const page: unknown = await response.json();
    if (!Array.isArray(page) || page.length > 100) throw new Error('Historial inválido.');
    for (const item of page) {
      const value = record(item);
      if (!value || typeof value.id !== 'string') throw new Error('Historial inválido.');
      if (!seen.has(value.id)) {
        seen.add(value.id);
        executions.push(item as Execution);
      }
    }
    if (page.length < 100) return executions;
    offset += page.length;
  }
}

// SSE is line-oriented: CRLF, CR and LF may themselves be split across chunks.
export class SSEParser {
  private buffer = '';
  private data: string[] = [];
  private eventName = '';
  private readonly onEvent: (name: string, data: string) => void;
  constructor(onEvent: (name: string, data: string) => void) {
    this.onEvent = onEvent;
  }

  push(chunk: string, final = false): void {
    this.buffer += chunk;
    for (;;) {
      const index = this.buffer.search(/[\r\n]/);
      if (index < 0 || (!final && this.buffer[index] === '\r' && index === this.buffer.length - 1)) break;
      const line = this.buffer.slice(0, index);
      const length = this.buffer[index] === '\r' && this.buffer[index + 1] === '\n' ? 2 : 1;
      this.buffer = this.buffer.slice(index + length);
      this.line(line);
    }
    // Per SSE, an incomplete event at EOF is not dispatched.
    if (final) this.buffer = '';
  }

  private line(line: string): void {
    if (!line) {
      if (this.data.length) this.onEvent(this.eventName || 'message', this.data.join('\n'));
      this.data = [];
      this.eventName = '';
      return;
    }
    if (line.startsWith(':')) return;
    const colon = line.indexOf(':');
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    if (field === 'data') this.data.push(value);
    if (field === 'event') this.eventName = value;
  }
}

export async function postStream(
  path: string, body: unknown, signal: AbortSignal, onEvent: (event: WorkflowEvent) => void,
): Promise<void> {
  const response = await checkedFetch(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body), signal,
  });
  if (!response.body || !response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) {
    throw new Error('El backend no devolvió un flujo SSE válido.');
  }
  let terminal = false;
  const parser = new SSEParser((name, data) => {
    let payload: Record<string, unknown> | null;
    try { payload = record(JSON.parse(data)); } catch { throw new Error('Evento SSE inválido.'); }
    if (!payload || typeof payload.event !== 'string' || (name !== 'message' && name !== payload.event)) {
      throw new Error('Evento SSE inválido.');
    }
    const event = payload as WorkflowEvent;
    if (['approval_required', 'workflow_completed', 'error'].includes(event.event)) terminal = true;
    onEvent(event);
  });
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let done = false;
  try {
    while (!done) {
      const result = await reader.read();
      done = result.done;
      parser.push(decoder.decode(result.value, { stream: !done }), done);
    }
    if (!terminal) throw new Error('La conexión se cerró antes de recibir el estado final.');
  } finally {
    if (!done) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export type ModelLatency = { id: string; name: string; count: number; averageMs: number };
export function historyMetrics(executions: Execution[]) {
  const models = new Map<string, { name: string; count: number; total: number }>();
  let tokens = 0;
  let cost = 0;
  for (const execution of executions) {
    if (Number.isFinite(execution.total_tokens)) tokens += execution.total_tokens;
    if (Number.isFinite(execution.estimated_cost_usd)) cost += execution.estimated_cost_usd;
    for (const item of execution.trace_json || []) {
      const event = record(item);
      if (event?.event !== 'llm_completed' || typeof event.model_id !== 'string' || !event.model_id ||
          typeof event.model_name !== 'string' || !event.model_name ||
          typeof event.duration_ms !== 'number' || !Number.isFinite(event.duration_ms) || event.duration_ms < 0) continue;
      const model = models.get(event.model_id) || { name: event.model_name, count: 0, total: 0 };
      model.count++;
      model.total += event.duration_ms;
      models.set(event.model_id, model);
    }
  }
  const latencies: ModelLatency[] = Array.from(models, ([id, value]) => ({
    id, name: value.name, count: value.count, averageMs: value.total / value.count,
  }));
  return { count: executions.length, tokens, cost, latencies };
}
