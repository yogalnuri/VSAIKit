export interface SsoProvider {
  id: string;
  name: string;
}

export interface Model {
  id: string;
  name: string;
  provider: string;
  is_available?: boolean;
}

export interface Agent {
  id: string;
  name: string;
  role: string;
  llm_model_id: string;
  allowed_mcp_ids: string[];
}

export interface MCPServer {
  id: string;
  name: string;
  is_active: boolean;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  prompt_ids: string[];
  skill_ids: string[];
  model_ids: string[];
  allowed_mcp_ids: string[];
}

export interface ExecutionOptions {
  workflowType: 'auto' | 'incidencia' | 'requerimiento' | 'consulta';
  modelId?: string;
  mcpServerIds?: string[];
  projectId?: string;
}

export interface KnowledgeResult {
  id: string;
  source_name: string;
  content: string;
  score: number;
}

export interface Execution {
  id: string;
  input_ticket: string;
  status: string;
  trace_json: unknown[];
  final_output_json: Record<string, unknown> | null;
  total_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface WorkflowEvent {
  event: string;
  cursor?: number;
  execution_id?: string;
  node?: string;
  role?: string;
  tool?: string;
  message?: string;
  output?: unknown;
  architect_proposal?: unknown;
  total_tokens?: number;
  total_cost?: number;
}

export function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}
