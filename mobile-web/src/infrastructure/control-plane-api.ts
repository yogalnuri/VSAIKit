import { MobileControlPlane, type ControlPlane } from '@/application/control-plane';
import { record, type Agent, type Execution, type KnowledgeResult, type MCPServer, type Model, type WorkflowEvent } from '@/domain/types';
import { SSEParser } from './sse-parser';

class HttpError extends Error {
  constructor(readonly status: number) {
    super(`La solicitud al backend falló (HTTP ${status}).`);
  }
}
class InvalidStreamError extends Error {}

function observationPath(id: string | null, cursor: number): string {
  if (!id) throw new InvalidStreamError('Falta el identificador de ejecución.');
  return `/executions/${encodeURIComponent(id)}/events?after=${cursor}`;
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(`/api/backend${path}`, {
    ...init, credentials: 'same-origin', cache: 'no-store',
  });
  if (!response.ok) throw new HttpError(response.status);
  return response;
}

function isAgent(value: unknown): value is Agent {
  const item = record(value);
  return !!item && typeof item.id === 'string' && typeof item.name === 'string' &&
    typeof item.role === 'string' && typeof item.llm_model_id === 'string' &&
    Array.isArray(item.allowed_mcp_ids) && item.allowed_mcp_ids.every((id: unknown) => typeof id === 'string');
}
function isMCPServer(value: unknown): value is MCPServer {
  const item = record(value);
  return !!item && typeof item.id === 'string' && typeof item.name === 'string' && typeof item.is_active === 'boolean';
}
function isModel(value: unknown): value is Model {
  const item = record(value);
  return !!item && typeof item.id === 'string' && typeof item.name === 'string' && typeof item.provider === 'string';
}
function isExecution(value: unknown): value is Execution {
  const item = record(value);
  return !!item && typeof item.id === 'string' && typeof item.input_ticket === 'string' &&
    typeof item.status === 'string' && Array.isArray(item.trace_json) &&
    (item.final_output_json === null || record(item.final_output_json) !== null) &&
    typeof item.total_tokens === 'number' && Number.isFinite(item.total_tokens) &&
    typeof item.estimated_cost_usd === 'number' && Number.isFinite(item.estimated_cost_usd) &&
    typeof item.created_at === 'string' && !Number.isNaN(Date.parse(item.created_at));
}
function isKnowledge(value: unknown): value is KnowledgeResult {
  const item = record(value);
  return !!item && typeof item.id === 'string' && typeof item.source_name === 'string' &&
    typeof item.content === 'string' && typeof item.score === 'number' && Number.isFinite(item.score);
}
async function readList<T>(response: Response, guard: (value: unknown) => value is T): Promise<T[]> {
  const data: unknown = await response.json();
  if (!Array.isArray(data) || !data.every(guard)) throw new Error('El backend devolvió una lista inválida.');
  return data;
}

async function stream(
  initial: { path: string; body: unknown } | null,
  initialId: string | null, initialCursor: number, onEvent: (event: WorkflowEvent) => void,
): Promise<void> {
  let executionId = initialId;
  let cursor = initialCursor;
  let first = initial !== null;
  let terminal = false;
  let delay = 500;
  for (;;) {
    const posting = first;
    try {
      const response = posting && initial
        ? await request(initial.path, {
          method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
          body: JSON.stringify(initial.body),
        })
        : await request(observationPath(executionId, cursor), {
          headers: { Accept: 'text/event-stream' },
        });
      first = false;
      if (!response.body || !response.headers.get('content-type')?.toLowerCase().startsWith('text/event-stream')) {
        throw new InvalidStreamError('El backend no devolvió un flujo SSE válido.');
      }
      const parser = new SSEParser((name, data) => {
        let payload: Record<string, unknown> | null;
        try { payload = record(JSON.parse(data)); } catch { throw new InvalidStreamError('Evento SSE inválido.'); }
        if (!payload || typeof payload.event !== 'string' || (name !== 'message' && name !== payload.event) ||
            typeof payload.execution_id !== 'string' ||
            typeof payload.cursor !== 'number' || !Number.isSafeInteger(payload.cursor) || payload.cursor < 0 ||
            (executionId !== null && payload.execution_id !== executionId)) {
          throw new InvalidStreamError('Evento SSE inválido.');
        }
        executionId = payload.execution_id;
        if (payload.event !== 'execution_started' && payload.event !== 'error') {
          if (payload.cursor <= cursor) return;
          if (payload.cursor !== cursor + 1) throw new InvalidStreamError('Faltan eventos en el flujo.');
        }
        cursor = payload.cursor;
        delay = 500;
        if (['approval_required', 'workflow_completed', 'error'].includes(payload.event)) terminal = true;
        onEvent({
          event: payload.event, cursor, execution_id: executionId,
          node: typeof payload.node === 'string' ? payload.node : undefined,
          role: typeof payload.role === 'string' ? payload.role : undefined,
          tool: typeof payload.tool === 'string' ? payload.tool : undefined,
          message: typeof payload.message === 'string' ? payload.message : undefined,
          output: payload.output, architect_proposal: payload.architect_proposal,
          total_tokens: typeof payload.total_tokens === 'number' ? payload.total_tokens : undefined,
          total_cost: typeof payload.total_cost === 'number' ? payload.total_cost : undefined,
        });
      });
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let done = false;
      try {
        while (!done) {
          const part = await reader.read();
          done = part.done;
          parser.push(decoder.decode(part.value, { stream: !done }), done);
        }
      } finally {
        if (!done) await reader.cancel();
        reader.releaseLock();
      }
      if (terminal) return;
      if (!posting && executionId) {
        const current = await api.execution(executionId);
        if (current.status !== 'running') {
          throw new InvalidStreamError('El seguimiento terminó sin confirmación. Consulta el estado de la ejecución.');
        }
      }
      throw new Error('La conexión SSE se interrumpió.');
    } catch (error) {
      if (error instanceof InvalidStreamError ||
          (error instanceof HttpError && (posting || error.status < 500))) throw error;
      if (!executionId) {
        throw new Error('No se recibió el identificador de ejecución. Consulta Actividad antes de reintentar.');
      }
      first = false;
      onEvent({ event: 'stream_reconnecting', execution_id: executionId, message: 'Conexión interrumpida; reconectando…' });
      await new Promise((resolve) => setTimeout(resolve, delay));
      delay = Math.min(delay * 2, 15000);
    }
  }
}

const api: ControlPlane = {
  async login(email, password) {
    const response = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    if (!response.ok) throw new Error(response.status === 401 ? 'Correo o contraseña incorrectos.' : `No se pudo iniciar sesión (HTTP ${response.status}).`);
  },
  async logout() {
    const response = await fetch('/api/auth/logout', { method: 'POST' });
    if (!response.ok) throw new Error('No se pudo cerrar la sesión.');
  },
  async session() {
    const response = await fetch('/api/auth/me', { cache: 'no-store' });
    if (response.status === 401) return false;
    if (!response.ok) throw new Error('No se pudo verificar la sesión.');
    return true;
  },
  async health() {
    const response = await fetch('/api/health', { cache: 'no-store' });
    if (!response.ok) throw new Error('Backend no disponible');
    return true;
  },
  async listExecutions() {
    const all: Execution[] = [];
    for (let offset = 0;; offset += 100) {
      const page = await readList(await request(`/executions?limit=100&offset=${offset}`), isExecution);
      if (page.length > 100) throw new Error('Historial inválido.');
      all.push(...page);
      if (page.length < 100) return all;
    }
  },
  async execution(id) {
    const data: unknown = await (await request(`/executions/${encodeURIComponent(id)}`)).json();
    if (!isExecution(data)) throw new Error('El backend devolvió una ejecución inválida.');
    return data;
  },
  async listAgents() { return readList(await request('/agents'), isAgent); },
  async listModels() { return readList(await request('/models'), isModel); },
  async listMCPServers() {
    const response = await fetch('/api/mcp-options', { cache: 'no-store' });
    if (!response.ok) throw new Error(`No se pudo cargar MCP (HTTP ${response.status}).`);
    return readList(response, isMCPServer);
  },
  async assignModel(agentId, modelId) {
    await request(`/agents/${encodeURIComponent(agentId)}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ llm_model_id: modelId }),
    });
  },
  async searchKnowledge(query) {
    return readList(await request(`/knowledge/search?${new URLSearchParams({ q: query, top_k: '5' })}`), isKnowledge);
  },
  async start(ticket, options, onEvent) {
    await stream({ path: '/executions/stream', body: {
      ticket_text: ticket, workflow_type: options.workflowType, workspace_context: {},
      model_id: options.modelId, mcp_server_ids: options.mcpServerIds,
    } }, null, 0, onEvent);
  },
  async approve(id, approved, feedback, onEvent) {
    const current = await api.execution(id);
    await stream({ path: `/executions/${encodeURIComponent(id)}/approve`, body: { approved, feedback } },
      id, current.trace_json.length, onEvent);
  },
  async observe(id, after, onEvent) { await stream(null, id, after, onEvent); },
};

export const mobileControlPlane = new MobileControlPlane(api);
