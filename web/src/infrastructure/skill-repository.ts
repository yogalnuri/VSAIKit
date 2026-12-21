import type { SkillRepository } from '@/application/skills';
import { saveWithDraftFallback } from './publication-save';

export const skillRepository: SkillRepository = {
  save: async (id, changes) => {
    await saveWithDraftFallback(id ? `/skills/${id}` : '/skills', id ? 'PATCH' : 'POST', changes);
  },
};
