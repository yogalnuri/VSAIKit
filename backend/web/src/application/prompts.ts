import type { Prompt, PromptVersion, VersionContext, VersionSummary } from '@/domain/configuration';

export type PromptChanges = Omit<Prompt, 'id' | 'version'>;

export interface PromptRepository {
  save(id: string | undefined, changes: PromptChanges, version?: VersionContext): Promise<void>;
  listVersions(id: string): Promise<VersionSummary[]>;
  readVersion(id: string, version: number): Promise<PromptVersion>;
}

export class PromptConfiguration {
  constructor(private readonly repository: PromptRepository) {}

  async save(
    id: string | undefined, changes: PromptChanges, version?: VersionContext,
  ): Promise<void> {
    await this.repository.save(id, changes, version);
  }

  list(id: string): Promise<VersionSummary[]> { return this.repository.listVersions(id); }
  read(id: string, version: number): Promise<PromptVersion> { return this.repository.readVersion(id, version); }
}
