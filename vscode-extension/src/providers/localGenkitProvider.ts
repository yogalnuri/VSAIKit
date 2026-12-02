import { genkit } from 'genkit';
import { ollama } from 'genkitx-ollama';
import { ExecutionProvider, parsePatches, record, WorkflowEvent, WorkspaceContext } from '../domain/types';

export class LocalGenkitProvider implements ExecutionProvider {
  constructor(private readonly model: string, private readonly serverAddress: string) {}

  async start(ticket: string, context: WorkspaceContext, onEvent: (event: WorkflowEvent) => Promise<void>): Promise<void> {
    if (!this.model.trim()) throw new Error('Configura un modelo local de Ollama.');
    let url: URL;
    try { url = new URL(this.serverAddress); } catch { throw new Error('La URL de Ollama no es válida.'); }
    if (url.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) ||
        url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
      throw new Error('Ollama debe usar un origen HTTP local sin ruta ni credenciales.');
    }
    const ai = genkit({ plugins: [ollama({ models: [{ name: this.model }], serverAddress: url.origin })] });
    await onEvent({ event: 'node_started', node: 'developer' });
    const response = await ai.generate({
      model: `ollama/${this.model}`,
      prompt: [
        'Analiza la solicitud y devuelve solo JSON válido, sin markdown.',
        'El JSON debe tener explanation (texto), file_patches (array de objetos con file_path relativo,',
        'search_block, replace_block, is_new_file booleano) y unit_tests_code (texto).',
        'No inventes archivos; usa un array vacío si no hay información para proponer parches.',
        `Solicitud: ${ticket}`,
        `Contexto: ${JSON.stringify(context)}`,
      ].join('\n'),
    });
    let output: unknown;
    const text = response.text.trim();
    const fenced = /^```(?:json)?\s*\n([\s\S]*?)\n```\s*$/i.exec(text);
    try { output = JSON.parse(fenced ? fenced[1] : text); } catch {
      throw new Error('Ollama no devolvió JSON válido; no se ha aplicado ningún cambio.');
    }
    const proposal = record(output);
    if (!proposal || typeof proposal.explanation !== 'string' || typeof proposal.unit_tests_code !== 'string') {
      throw new Error('La respuesta de Ollama no tiene el formato esperado.');
    }
    parsePatches(proposal);
    await onEvent({ event: 'node_completed', node: 'developer', output: proposal });
    await onEvent({ event: 'workflow_completed', output: { developer_proposal: proposal } });
  }
}
