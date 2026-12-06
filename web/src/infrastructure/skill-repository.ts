import type { SkillRepository } from '@/application/skills';
import { api } from './configuration-http';

export const skillRepository: SkillRepository = {
  save: async (id, changes) => {
    await api(id ? `/skills/${id}` : '/skills', { method: id ? 'PATCH' : 'POST', body: changes });
  },
};
