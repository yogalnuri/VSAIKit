import type { ConfigurationPort } from './configuration';
import type { KnowledgeScope } from '@/domain/configuration';

export class Knowledge {
  constructor(private readonly repository: Pick<ConfigurationPort, 'ingest' | 'searchKnowledge' | 'removeKnowledge' | 'reindexKnowledge' | 'assignKnowledge'>) {}

  ingest(file: File, scope: KnowledgeScope = {}) {
    if (!/\.(md|txt)$/i.test(file.name)) throw new Error('Solo se admiten archivos Markdown o TXT.');
    if (file.size > 2 * 1024 * 1024) throw new Error('El archivo no puede superar 2 MiB.');
    return this.repository.ingest(file, scope);
  }

  search(query: string, scope: KnowledgeScope = {}) { return this.repository.searchKnowledge(query, scope); }
  remove(source: string, scope: KnowledgeScope = {}) { return this.repository.removeKnowledge(source, scope); }
  reindex(source: string, scope: KnowledgeScope) { return this.repository.reindexKnowledge(source, scope); }
  assign(source: string, scope: KnowledgeScope) {
    if (!scope.project_id) throw new Error('Selecciona un proyecto de destino.');
    return this.repository.assignKnowledge(source, scope);
  }
}
