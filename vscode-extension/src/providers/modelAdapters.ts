import type { BundleModel, BundleProvider, ChatMessage } from '../domain/projects';

export interface ModelRequest {
  system: string;
  messages: ChatMessage[];
  model: BundleModel;
  provider: BundleProvider;
  apiKey?: string;
}

export interface ModelAdapter {
  readonly kinds: readonly string[];
  chat(request: ModelRequest): Promise<string>;
}

export interface ApiKeyStore {
  get(kind: string): Promise<string | undefined>;
}

export function apiKeySecretName(kind: string): string {
  return `argosAgents.provider.${kind}.apiKey`;
}

export class ModelRouter {
  constructor(
    private readonly adapters: readonly ModelAdapter[],
    private readonly keys: ApiKeyStore
  ) {}

  async chat(
    system: string,
    messages: ChatMessage[],
    model: BundleModel,
    provider: BundleProvider
  ): Promise<string> {
    const adapter = this.adapters.find((item) => item.kinds.includes(provider.kind));
    if (!adapter)
      throw new Error(
        `El proveedor ${provider.display_name} todavía no tiene un adaptador disponible.`
      );
    const apiKey = await this.keys.get(provider.kind);
    return adapter.chat({ system, messages, model, provider, apiKey });
  }
}

export function requireBaseUrl(provider: BundleProvider, fallback?: string): string {
  const raw = provider.base_url || fallback;
  if (!raw) throw new Error(`Configura la URL base del proveedor ${provider.display_name}.`);
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error(`La URL del proveedor ${provider.display_name} no es válida.`);
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:')
    throw new Error(`La URL del proveedor ${provider.display_name} debe usar HTTP o HTTPS.`);
  return raw.replace(/\/+$/, '');
}

async function postJson(
  url: string,
  headers: Record<string, string>,
  body: unknown
): Promise<unknown> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...headers },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(`El proveedor respondió con HTTP ${response.status}.`);
  return response.json();
}

function textAt(value: unknown, path: string[]): string {
  let current: unknown = value;
  for (const key of path) {
    if (typeof current !== 'object' || current === null) break;
    current = (current as Record<string, unknown>)[key];
  }
  if (typeof current !== 'string')
    throw new Error('La respuesta del proveedor no tiene el formato esperado.');
  return current;
}

/** OpenAI-compatible Chat Completions: LM Studio, OpenAI-compatible servers and custom endpoints. */
export class OpenAiCompatibleAdapter implements ModelAdapter {
  readonly kinds = ['openai-compatible', 'lm_studio', 'lmstudio', 'custom'] as const;

  async chat({ system, messages, model, provider, apiKey }: ModelRequest): Promise<string> {
    const base = requireBaseUrl(provider);
    const headers: Record<string, string> = apiKey ? { authorization: `Bearer ${apiKey}` } : {};
    const data = await postJson(`${base}/chat/completions`, headers, {
      model: model.model_identifier,
      temperature: model.temperature,
      max_tokens: model.max_tokens,
      messages: [{ role: 'system', content: system }, ...messages],
    });
    return textAt(data, ['choices', '0', 'message', 'content']);
  }
}

/** Anthropic Messages API. The API key comes from VS Code SecretStorage, never from the bundle. */
export class AnthropicAdapter implements ModelAdapter {
  readonly kinds = ['anthropic'] as const;

  async chat({ system, messages, model, provider, apiKey }: ModelRequest): Promise<string> {
    if (!apiKey) throw new Error('Guarda la API key de Anthropic en el almacén seguro de VS Code.');
    const base = requireBaseUrl(provider, 'https://api.anthropic.com');
    const response = await fetch(`${base}/v1/messages`, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        'x-api-key': apiKey,
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify({
        model: model.model_identifier,
        temperature: model.temperature,
        max_tokens: model.max_tokens,
        system,
        messages,
      }),
    });
    if (!response.ok) throw new Error(`Anthropic respondió con HTTP ${response.status}.`);
    const data = (await response.json()) as { content?: { type?: string; text?: string }[] };
    const text = (data.content ?? [])
      .filter((block) => block.type === 'text' && typeof block.text === 'string')
      .map((block) => block.text)
      .join('');
    if (!text) throw new Error('La respuesta de Anthropic no tiene texto.');
    return text;
  }
}

/** Ollama through the existing local Genkit provider, which only accepts a local HTTP origin. */
export class OllamaAdapter implements ModelAdapter {
  readonly kinds = ['ollama'] as const;

  constructor(
    private readonly run: (
      system: string,
      messages: ChatMessage[],
      model: BundleModel
    ) => Promise<string>
  ) {}

  chat({ system, messages, model }: ModelRequest): Promise<string> {
    return this.run(system, messages, model);
  }
}
