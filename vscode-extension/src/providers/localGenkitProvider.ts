import { genkit } from 'genkit';
import { ollama } from 'genkitx-ollama';
import type { ChatMessage } from '../domain/projects';

export class LocalGenkitProvider {
  constructor(
    private readonly model: string,
    private readonly serverAddress: string
  ) {}

  async chat(system: string, messages: ChatMessage[]): Promise<string> {
    const response = await this.client().generate({
      model: `ollama/${this.model}`,
      system,
      messages: messages.map((message) => ({
        role: (message.role === 'assistant' ? 'model' : 'user') as 'model' | 'user',
        content: [{ text: message.content }],
      })),
    });
    return response.text;
  }

  private client() {
    if (!this.model.trim()) throw new Error('Configura un modelo local de Ollama.');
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
      plugins: [ollama({ models: [{ name: this.model }], serverAddress: url.origin })],
    });
  }
}
