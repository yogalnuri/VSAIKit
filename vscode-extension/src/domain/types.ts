export interface FilePatch {
  file_path: string;
  search_block: string;
  replace_block: string;
  is_new_file: boolean;
}

export interface WorkspaceContext {
  workspace: string;
  active_file: string | null;
  file_content: string | null;
  selection: string;
  diagnostics: Array<{ file: string; line: number; severity: string; message: string }>;
  git_diff: string;
  warnings: string[];
}

export interface WorkflowEvent {
  event: string;
  execution_id?: string;
  node?: string;
  role?: string;
  message?: string;
  output?: unknown;
  architect_proposal?: unknown;
}

export interface SsoProvider {
  id: string;
  name: string;
}

export interface ExecutionProvider {
  start(ticket: string, context: WorkspaceContext, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void>;
}

export interface AgentProfile { id: string; name: string; role: string; llm_model_id: string }
export interface ModelProfile { id: string; name: string; is_available?: boolean }
export type LoginStep = 'password' | 'activation' | 'initial_administrator';
export type LoginResult = { kind: 'access'; token: string } | { kind: 'password_change'; token: string };

export interface BackendClient extends ExecutionProvider {
  profiles(): Promise<{ agents: AgentProfile[]; models: ModelProfile[] }>;
  assignModel(agentId: string, modelId: string): Promise<void>;
  approve(id: string, approved: boolean, feedback: string, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void>;
}

export function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

export function parsePatches(value: unknown): FilePatch[] {
  const proposal = record(value);
  if (!proposal || !Array.isArray(proposal.file_patches)) {
    throw new Error('La propuesta no contiene una lista de parches válida.');
  }
  return proposal.file_patches.map((item: unknown) => {
    const patch = record(item);
    if (!patch || typeof patch.file_path !== 'string' || typeof patch.search_block !== 'string' ||
        typeof patch.replace_block !== 'string' || typeof patch.is_new_file !== 'boolean') {
      throw new Error('La propuesta contiene un parche inválido.');
    }
    return {
      file_path: patch.file_path,
      search_block: patch.search_block,
      replace_block: patch.replace_block,
      is_new_file: patch.is_new_file,
    };
  });
}
