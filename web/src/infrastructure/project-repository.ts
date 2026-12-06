import type { ProjectRepository } from '@/application/projects';
import type { ProjectAgentEffective } from '@/domain/projects';
import { api } from './configuration-http';

export const projectRepository: ProjectRepository = {
  save: async (id, changes) => {
    await api(id ? `/projects/${id}` : '/projects', { method: id ? 'PUT' : 'POST', body: changes });
  },
  remove: async (id) => { await api(`/projects/${id}`, { method: 'DELETE' }); },
  effectiveAgent: (projectId, agentId) =>
    api<ProjectAgentEffective>(`/projects/${projectId}/agents/${agentId}/effective`),
};
