import type { ProjectAgentEffective, ProjectChanges, ProjectWorkflow, WorkflowDefinition } from '@/domain/projects';

export interface ProjectRepository {
  save(id: string | null, changes: ProjectChanges): Promise<string>;
  remove(id: string): Promise<void>;
  effectiveAgent(projectId: string, agentId: string): Promise<ProjectAgentEffective>;
  workflows(projectId: string): Promise<ProjectWorkflow[]>;
  saveWorkflow(projectId: string, definition: WorkflowDefinition, existing?: ProjectWorkflow): Promise<ProjectWorkflow>;
  removeWorkflow(projectId: string, workflowId: string): Promise<void>;
}

export class ProjectConfiguration {
  constructor(private readonly repository: ProjectRepository) {}

  async save(id: string | null, changes: ProjectChanges): Promise<string> {
    return this.repository.save(id, changes);
  }

  async remove(id: string): Promise<void> {
    await this.repository.remove(id);
  }

  async effectiveAgent(projectId: string, agentId: string): Promise<ProjectAgentEffective> {
    return this.repository.effectiveAgent(projectId, agentId);
  }

  workflows(projectId: string): Promise<ProjectWorkflow[]> {
    return this.repository.workflows(projectId);
  }

  saveWorkflow(projectId: string, definition: WorkflowDefinition, existing?: ProjectWorkflow): Promise<ProjectWorkflow> {
    return this.repository.saveWorkflow(projectId, definition, existing);
  }

  removeWorkflow(projectId: string, workflowId: string): Promise<void> {
    return this.repository.removeWorkflow(projectId, workflowId);
  }
}
