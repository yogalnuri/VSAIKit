import type { PromptRepository } from '@/application/prompts';
import { api } from './configuration-http';

export const promptRepository: PromptRepository = {
  save: async (id, changes, version) => {
    await api(id ? `/prompts/${id}` : '/prompts', {
      method: id ? 'PATCH' : 'POST', body: { ...changes, ...(id ? version : undefined) },
    });
  },
  listVersions: (id) => api(`/prompts/${id}/versions`),
  readVersion: (id, version) => api(`/prompts/${id}/versions/${version}`),
};
