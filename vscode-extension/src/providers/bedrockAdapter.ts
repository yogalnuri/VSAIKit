import {
  BedrockClient,
  ListFoundationModelsCommand,
} from '@aws-sdk/client-bedrock';
import {
  BedrockRuntimeClient,
  ConverseCommand,
} from '@aws-sdk/client-bedrock-runtime';
import type { ChatMessage } from '../domain/projects';
import type { ModelAdapter, ModelRequest } from './modelAdapters';

export interface BedrockAdapterOptions {
  /** Variables del `.env` de la extensión. */
  env?: () => Promise<Record<string, string>>;
}

/**
 * Amazon Bedrock through the AWS SDK for JavaScript v3.
 * Region and optional static credentials come from the extension `.env`;
 * without them the default AWS credential chain is used.
 */
export class BedrockAdapter implements ModelAdapter {
  readonly kinds = ['amazon_bedrock'] as const;

  constructor(private readonly options: BedrockAdapterOptions = {}) {}

  async listModels(): Promise<string[]> {
    const { region, credentials } = await this.settings();
    const response = await new BedrockClient({ region, credentials }).send(
      new ListFoundationModelsCommand({ byOutputModality: 'TEXT', byInferenceType: 'ON_DEMAND' })
    );
    const ids = (response.modelSummaries ?? []).map((model) => model.modelId ?? '').filter(Boolean);
    return [...new Set(ids)].sort((a, b) => a.localeCompare(b));
  }

  async chat({ system, messages, model }: ModelRequest): Promise<string> {
    const { region, credentials } = await this.settings();
    const response = await new BedrockRuntimeClient({ region, credentials }).send(
      new ConverseCommand({
        modelId: model.model_identifier,
        system: [{ text: system }],
        messages: messages.map(toConverseMessage),
        inferenceConfig: { temperature: model.temperature, maxTokens: model.max_tokens },
      })
    );
    const text = (response.output?.message?.content ?? [])
      .map((block) => block.text ?? '')
      .join('');
    if (!text) throw new Error('La respuesta de Bedrock no tiene texto.');
    return text;
  }

  private async settings(): Promise<{
    region: string;
    credentials?: { accessKeyId: string; secretAccessKey: string; sessionToken?: string };
  }> {
    const env = (await this.options.env?.()) ?? {};
    const region = env.AWS_REGION ?? env.AWS_DEFAULT_REGION;
    if (!region) throw new Error('Falta AWS_REGION en el .env de la extensión.');
    const accessKeyId = env.AWS_ACCESS_KEY_ID;
    const secretAccessKey = env.AWS_SECRET_ACCESS_KEY;
    if (!accessKeyId || !secretAccessKey) return { region };
    return {
      region,
      credentials: { accessKeyId, secretAccessKey, sessionToken: env.AWS_SESSION_TOKEN || undefined },
    };
  }
}

function toConverseMessage(message: ChatMessage) {
  return {
    role: message.role === 'assistant' ? ('assistant' as const) : ('user' as const),
    content: [{ text: message.content }],
  };
}
