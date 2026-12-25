import type { PromptRepository } from '@/application/prompts';
import { api } from './configuration-http';
import { saveWithDraftFallback } from './publication-save';

export const promptRepository: PromptRepository = {
  save: async (id, changes, version) => {
    await saveWithDraftFallback(id ? `/prompts/${id}` : '/prompts', id ? 'PATCH' : 'POST',
      { ...changes, ...(id ? version : undefined) });
  },
  listVersions: (id) => api(`/prompts/${id}/versions`),
  readVersion: (id, version) => api(`/prompts/${id}/versions/${version}`),
};
