import type { SkillChanges } from '@/domain/skill-template';

export interface SkillRepository {
  save(id: string | undefined, changes: SkillChanges): Promise<void>;
}

export function parseSkillFiles(text: string): Record<string, string> {
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error('Los archivos auxiliares deben ser un objeto JSON de rutas y contenido de texto.');
  }
  const files: Record<string, string> = {};
  for (const [path, content] of Object.entries(value)) {
    if (typeof content !== 'string') throw new Error('El contenido de cada archivo debe ser texto.');
    files[path] = content;
  }
  return files;
}

export class SkillConfiguration {
  constructor(private readonly repository: SkillRepository) {}

  async save(id: string | undefined, changes: SkillChanges): Promise<void> {
    await this.repository.save(id, changes);
  }
}
