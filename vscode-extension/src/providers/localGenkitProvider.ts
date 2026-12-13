import { genkit } from 'genkit';
import { ollama } from 'genkitx-ollama';
import type { BundleModel, ChatMessage } from '../domain/projects';

export class LocalGenkitProvider {
  constructor(
    private readonly model: string,
    private readonly serverAddress: string
  ) {}

  async chat(system: string, messages: ChatMessage[], assigned?: BundleModel): Promise<string> {
    if (assigned && assigned.provider !== 'ollama') throw new Error('El proveedor no es Ollama.');
    const model = assigned
      ? assigned.model_identifier.replace(/^(ollama_chat|ollama)\//, '')
      : this.model;
    const response = await this.client(model).generate({
      model: `ollama/${model}`,
      ...(assigned
        ? { config: { temperature: assigned.temperature, maxOutputTokens: assigned.max_tokens } }
        : {}),
      system,
      messages: messages.map((message) => ({
        role: (message.role === 'assistant' ? 'model' : 'user') as 'model' | 'user',
        content: [{ text: message.content }],
      })),
    });
    return response.text;
  }

  private client(model: string) {
    if (!model.trim()) throw new Error('Configura un modelo local de Ollama.');
    let url: URL;
    try {
      url = new URL(this.serverAddress);
    } catch {
      throw new Error('La URL de Ollama no es válida.');
    }
    if (
      url.protocol !== 'http:' ||
      !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) ||
      url.username ||
      url.password ||
      url.pathname !== '/' ||
      url.search ||
      url.hash
    ) {
      throw new Error('Ollama debe usar un origen HTTP local sin ruta ni credenciales.');
    }
    return genkit({
      plugins: [ollama({ models: [{ name: model }], serverAddress: url.origin })],
    });
  }
}
