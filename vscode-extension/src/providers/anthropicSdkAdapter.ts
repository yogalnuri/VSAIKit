import Anthropic from '@anthropic-ai/sdk';
import type { ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

/** Anthropic Claude through the official TypeScript SDK. */
export class AnthropicSdkAdapter implements ModelAdapter {
  readonly kinds = ['anthropic'] as const;

  async listModels(_provider: unknown, apiKey: string | undefined): Promise<string[]> {
    const ids: string[] = [];
    for await (const model of new Anthropic({ apiKey: requireKey(apiKey) }).models.list({ limit: 100 })) {
      ids.push(model.id);
    }
    return [...new Set(ids)].sort((a, b) => a.localeCompare(b));
  }

  async chat({ system, messages, model, apiKey }: ModelRequest): Promise<string> {
    const response = await new Anthropic({ apiKey: requireKey(apiKey) }).messages.create({
      model: model.model_identifier,
      max_tokens: model.max_tokens,
      // `temperature` no está tipado en @anthropic-ai/sdk 1.25.0; el valor del agente no se envía a Anthropic.
      system,
      messages: messages.map(toAnthropicMessage),
    });
    const text = response.content.map((block) => (block.type === 'text' ? block.text : '')).join('');
    if (!text) throw new Error('La respuesta de Anthropic no tiene texto.');
    return text;
  }
}

function requireKey(apiKey: string | undefined): string {
  if (!apiKey) throw new Error('Falta la API key de Anthropic. Configúrala desde Argos.');
  return apiKey;
}

function toAnthropicMessage(message: ChatMessage): { role: 'user' | 'assistant'; content: string } {
  return { role: message.role === 'assistant' ? 'assistant' : 'user', content: message.content };
}
