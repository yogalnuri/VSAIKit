import { AgentConfiguration, type AgentChanges, type AgentRepository } from '@/application/agents';
import { api } from '@/lib/configuration-api';

const repository: AgentRepository = {
  async save(id: string | undefined, changes: AgentChanges): Promise<void> {
    await api(id ? `/agents/${id}` : '/agents', { method: id ? 'PATCH' : 'POST', body: changes });
  },
  async remove(id: string): Promise<void> {
    await api(`/agents/${id}`, { method: 'DELETE' });
  },
};

export const agentConfiguration = new AgentConfiguration(repository);
