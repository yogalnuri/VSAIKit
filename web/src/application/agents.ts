import type { Agent, Model, Prompt } from '../domain/configuration';

export type AgentChanges = Omit<Agent, 'id'>;

export interface AgentRepository {
  save(id: string | undefined, changes: AgentChanges): Promise<void>;
  remove(id: string): Promise<void>;
}

export class AgentConfiguration {
  constructor(private readonly repository: AgentRepository) {}

  async save(id: string | undefined, changes: AgentChanges, models: Model[], prompts: Prompt[]): Promise<void> {
    if (!models.some((item) => item.id === changes.llm_model_id) ||
        !prompts.some((item) => item.id === changes.prompt_id && item.is_active)) {
      throw new Error('Selecciona un modelo existente y un prompt activo.');
    }
    await this.repository.save(id, changes);
  }

  async remove(id: string): Promise<void> {
    await this.repository.remove(id);
  }
}
