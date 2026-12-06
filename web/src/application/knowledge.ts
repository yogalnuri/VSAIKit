import type { ConfigurationPort } from './configuration';

export class Knowledge {
  constructor(private readonly repository: Pick<ConfigurationPort, 'ingest' | 'searchKnowledge' | 'removeKnowledge'>) {}

  ingest(file: File) {
    if (!/\.(md|txt)$/i.test(file.name)) throw new Error('Solo se admiten archivos Markdown o TXT.');
    if (file.size > 2 * 1024 * 1024) throw new Error('El archivo no puede superar 2 MiB.');
    return this.repository.ingest(file);
  }

  search(query: string) { return this.repository.searchKnowledge(query); }
  remove(source: string) { return this.repository.removeKnowledge(source); }
}
