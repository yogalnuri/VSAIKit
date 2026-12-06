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


export interface PlaygroundPort {
  getExecution(id: string, signal?: AbortSignal): Promise<Execution>;
  getAllExecutions(signal?: AbortSignal): Promise<Execution[]>;
  start(body: unknown, signal: AbortSignal, onEvent: (event: WorkflowEvent) => void): Promise<void>;
  approve(id: string, body: unknown, signal: AbortSignal, onEvent: (event: WorkflowEvent) => void): Promise<void>;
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
