import type { ProjectRepository } from '@/application/projects';
import type { ProjectAgentEffective, ProjectWorkflow } from '@/domain/projects';
import { api } from './configuration-http';

export const projectRepository: ProjectRepository = {
  save: async (id, changes) => {
    await api(id ? `/projects/${id}` : '/projects', { method: id ? 'PUT' : 'POST', body: changes });
  },
  remove: async (id) => { await api(`/projects/${id}`, { method: 'DELETE' }); },
  effectiveAgent: (projectId, agentId) =>
    api<ProjectAgentEffective>(`/projects/${projectId}/agents/${agentId}/effective`),
  workflows: (projectId) => api<ProjectWorkflow[]>(`/projects/${projectId}/workflows`),
  saveWorkflow: (projectId, definition, existing) =>
    api<ProjectWorkflow>(`/projects/${projectId}/workflows${existing ? `/${existing.id}` : ''}`, {
      method: existing ? 'PUT' : 'POST',
      body: existing ? { ...definition, expected_version: existing.version } : definition,
    }),
  removeWorkflow: async (projectId, workflowId) => {
    await api(`/projects/${projectId}/workflows/${workflowId}`, { method: 'DELETE' });
  },
};
