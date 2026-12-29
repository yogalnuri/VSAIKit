import { AIProjectClient } from '@azure/ai-projects';
import { DefaultAzureCredential } from '@azure/identity';
import type { ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

export interface FoundryAdapterOptions {
  /** Variables del `.env` de la extensión. */
  env?: () => Promise<Record<string, string>>;
}

/**
 * Microsoft Foundry through the Foundry SDK for JavaScript (`@azure/ai-projects`).
 * The project endpoint comes from `AZURE_AI_PROJECT_ENDPOINT` in the extension `.env`;
 * authentication uses Entra ID via `DefaultAzureCredential`.
 * The model value is the deployment name, which is what Foundry expects.
 */
export class FoundryAdapter implements ModelAdapter {
  readonly kinds = ['microsoft_foundry'] as const;

  constructor(private readonly options: FoundryAdapterOptions = {}) {}

  async listModels(): Promise<string[]> {
    const project = await this.project();
    const names: string[] = [];
    for await (const deployment of project.deployments.list()) {
      if ('name' in deployment && typeof deployment.name === 'string') names.push(deployment.name);
    }
    return [...new Set(names)].sort((a, b) => a.localeCompare(b));
  }

  async chat({ system, messages, model }: ModelRequest): Promise<string> {
    const project = await this.project();
    const openAi = await project.getOpenAIClient();
    const response = await openAi.responses.create({
      model: model.model_identifier,
      instructions: system,
      input: messages.map(toResponseInput),
      temperature: model.temperature,
      max_output_tokens: model.max_tokens,
    });
    const text = response.output_text ?? '';
    if (!text) throw new Error('La respuesta de Microsoft Foundry no tiene texto.');
    return text;
  }

  private async project(): Promise<AIProjectClient> {
    const env = (await this.options.env?.()) ?? {};
    const endpoint = env.AZURE_AI_PROJECT_ENDPOINT;
    if (!endpoint) throw new Error('Falta AZURE_AI_PROJECT_ENDPOINT en el .env de la extensión.');
    return new AIProjectClient(endpoint, new DefaultAzureCredential());
  }
}

function toResponseInput(message: ChatMessage) {
  return { role: message.role === 'assistant' ? ('assistant' as const) : ('user' as const), content: message.content };
}
