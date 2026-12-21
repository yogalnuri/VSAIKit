import {
  type AgentChanges, type AgentRepository, type AgentVersionContext, type AgentHistoryRepository,
} from '@/application/agents';
import { api } from './configuration-http';
import { saveWithDraftFallback } from './publication-save';

export const agentRepository: AgentRepository = {
  async save(id: string | undefined, changes: AgentChanges, version?: AgentVersionContext): Promise<void> {
    await saveWithDraftFallback(id ? `/agents/${id}` : '/agents', id ? 'PATCH' : 'POST',
      { ...changes, ...(id ? version : undefined) });
  },
  async remove(id: string): Promise<void> {
    await api(`/agents/${id}`, { method: 'DELETE' });
  },
};

export const agentHistoryRepository: AgentHistoryRepository = {
  list: (id) => api(`/agents/${id}/versions`),
  read: (id, version) => api(`/agents/${id}/versions/${version}`),
};
