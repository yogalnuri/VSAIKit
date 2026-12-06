import type { ProjectAgentEffective, ProjectChanges } from '@/domain/projects';

export interface ProjectRepository {
  save(id: string | null, changes: ProjectChanges): Promise<void>;
  remove(id: string): Promise<void>;
  effectiveAgent(projectId: string, agentId: string): Promise<ProjectAgentEffective>;
}

export class ProjectConfiguration {
  constructor(private readonly repository: ProjectRepository) {}

  async save(id: string | null, changes: ProjectChanges): Promise<void> {
    await this.repository.save(id, changes);
  }

  async remove(id: string): Promise<void> {
    await this.repository.remove(id);
  }

  async effectiveAgent(projectId: string, agentId: string): Promise<ProjectAgentEffective> {
    return this.repository.effectiveAgent(projectId, agentId);
  }
}
