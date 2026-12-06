import type { Agent, AgentVersion, AgentVersionSummary, Model, Prompt, VersionContext } from '../domain/configuration';

export type AgentChanges = Omit<Agent, 'id' | 'version'>;
export type AgentVersionContext = VersionContext;

export interface AgentRepository {
  save(id: string | undefined, changes: AgentChanges, version?: AgentVersionContext): Promise<void>;
  remove(id: string): Promise<void>;
}

export class AgentConfiguration {
  constructor(private readonly repository: AgentRepository) {}

  async save(
    id: string | undefined, changes: AgentChanges, models: Model[], prompts: Prompt[],
    version?: AgentVersionContext,
  ): Promise<void> {
    if ((!changes.is_draft || changes.llm_model_id !== null) &&
        !models.some((item) => item.id === changes.llm_model_id &&
          (changes.is_draft || item.is_available !== false))) {
      throw new Error('Selecciona un modelo existente y disponible.');
    }
    if ((!changes.is_draft || changes.prompt_id !== null) &&
        !prompts.some((item) => item.id === changes.prompt_id &&
          (changes.is_draft || (item.is_active && !item.is_draft)))) {
      throw new Error('Selecciona un modelo existente y un prompt activo.');
    }
    await this.repository.save(id, changes, version);
  }

  async remove(id: string): Promise<void> {
    await this.repository.remove(id);
  }
}

export interface AgentHistoryRepository {
  list(id: string): Promise<AgentVersionSummary[]>;
  read(id: string, version: number): Promise<AgentVersion>;
}

export class AgentHistory {
  constructor(private readonly repository: AgentHistoryRepository) {}

  list(id: string): Promise<AgentVersionSummary[]> { return this.repository.list(id); }
  read(id: string, version: number): Promise<AgentVersion> { return this.repository.read(id, version); }
}
