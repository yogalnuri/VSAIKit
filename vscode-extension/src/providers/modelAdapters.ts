import { openAICompatible } from '@genkit-ai/compat-oai';
import { genkit } from 'genkit';
import type { AgentRuntime, BundleModel, BundleProvider, ChatMessage } from '../domain/projects';

export interface ModelRequest {
  system: string;
  messages: ChatMessage[];
  model: BundleModel;
  provider: BundleProvider;
  apiKey?: string;
  runtime?: AgentRuntime;
}

export interface ModelAdapter {
  readonly kinds: readonly string[];
  chat(request: ModelRequest): Promise<string>;
  /** Comprueba la conexión sin consumir tokens. Lanza un error con la causa si no es posible conectar. */
  verify?(provider: BundleProvider, apiKey: string | undefined): Promise<void>;
  /** Lista los modelos que el propio proveedor ofrece para la cuenta o servidor configurado. */
  listModels?(provider: BundleProvider, apiKey: string | undefined): Promise<string[]>;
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

  async verify(provider: BundleProvider, apiKey: string | undefined): Promise<void> {
    const adapter = this.adapters.find((item) => item.kinds.includes(provider.kind));
    if (!adapter)
      throw new Error(
        `El proveedor ${provider.display_name} todavía no tiene un adaptador disponible.`
      );
    if (!adapter.verify) return;
    await adapter.verify(provider, apiKey ?? (await this.keys.get(provider.kind)));
  }

  async listModels(provider: BundleProvider): Promise<string[]> {
    const adapter = this.adapters.find((item) => item.kinds.includes(provider.kind));
    if (!adapter)
      throw new Error(
        `El proveedor ${provider.display_name} todavía no tiene un adaptador disponible.`
      );
    if (!adapter.listModels)
      throw new Error(`El proveedor ${provider.display_name} no permite listar sus modelos.`);
    return adapter.listModels(provider, await this.keys.get(provider.kind));
  }

  async chat(
    system: string,
    messages: ChatMessage[],
    model: BundleModel,
    provider: BundleProvider,
    runtime?: AgentRuntime
  ): Promise<string> {
    const adapter = this.adapters.find((item) => item.kinds.includes(provider.kind));
    if (!adapter)
      throw new Error(
        `El proveedor ${provider.display_name} todavía no tiene un adaptador disponible.`
      );
    const apiKey = await this.keys.get(provider.kind);
    return adapter.chat({ system, messages, model, provider, apiKey, runtime });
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

async function getJson(
  url: string,
  headers: Record<string, string>,
  label: string
): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(url, { headers, signal: AbortSignal.timeout(10_000) });
  } catch {
    throw new Error(`No se puede conectar con ${label} en ${url}. Comprueba que esté en marcha.`);
  }
  if (response.status === 401 || response.status === 403)
    throw new Error(`${label} rechazó la API key. Revísala con «Argos: Configurar API key del proveedor de IA».`);
  if (!response.ok) throw new Error(`${label} respondió con HTTP ${response.status}.`);
  return response.json();
}

/** Reads the model names from `value[listKey][].[field]`, without duplicates and sorted. */
function modelIds(value: unknown, listKey: string, field: string): string[] {
  const items =
    typeof value === 'object' && value !== null
      ? (value as Record<string, unknown>)[listKey]
      : undefined;
  if (!Array.isArray(items)) throw new Error('La respuesta del proveedor no tiene la lista de modelos.');
  const ids = items
    .map((item) =>
      typeof item === 'object' && item !== null ? (item as Record<string, unknown>)[field] : undefined
    )
    .filter((id): id is string => typeof id === 'string' && id.length > 0);
  return [...new Set(ids)].sort((a, b) => a.localeCompare(b));
}

async function listOpenAiModels(
  base: string,
  label: string,
  apiKey: string | undefined
): Promise<string[]> {
  const headers: Record<string, string> = apiKey ? { authorization: `Bearer ${apiKey}` } : {};
  return modelIds(await getJson(`${base}/models`, headers, label), 'data', 'id');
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

  listModels(provider: BundleProvider, apiKey: string | undefined): Promise<string[]> {
    return listOpenAiModels(requireBaseUrl(provider), provider.display_name, apiKey);
  }
}

/**
 * Cloud providers that need an API key, reached through Genkit's OpenAI-compatible plugin.
 * Base URLs are fixed here so the key is only ever sent to the provider's own endpoint.
 */
export const GENKIT_CLOUD_PROVIDERS: Readonly<Record<string, { label: string; baseUrl: string }>> =
  {
    openai: { label: 'OpenAI', baseUrl: 'https://api.openai.com/v1' },
    anthropic: { label: 'Anthropic', baseUrl: 'https://api.anthropic.com/v1' },
    google_ai_studio: {
      label: 'Google AI Studio',
      baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai',
    },
    openrouter: { label: 'OpenRouter', baseUrl: 'https://openrouter.ai/api/v1' },
    together: { label: 'Together', baseUrl: 'https://api.together.xyz/v1' },
  };

function missingKeyMessage(provider: BundleProvider): string {
  return `Guarda la API key de ${provider.display_name} con «Argos: Configurar API key del proveedor de IA».`;
}

export class GenkitCloudAdapter implements ModelAdapter {
  readonly kinds = Object.keys(GENKIT_CLOUD_PROVIDERS);

  constructor(
    private readonly baseUrls: Readonly<Record<string, string>> = Object.fromEntries(
      Object.entries(GENKIT_CLOUD_PROVIDERS).map(([kind, item]) => [kind, item.baseUrl])
    )
  ) {}

  async verify(provider: BundleProvider, apiKey: string | undefined): Promise<void> {
    if (!apiKey) throw new Error(missingKeyMessage(provider));
  }

  async listModels(provider: BundleProvider, apiKey: string | undefined): Promise<string[]> {
    if (!apiKey) throw new Error(missingKeyMessage(provider));
    return listOpenAiModels(this.baseUrls[provider.kind], provider.display_name, apiKey);
  }

  async chat({ system, messages, model, provider, apiKey }: ModelRequest): Promise<string> {
    if (!apiKey) throw new Error(missingKeyMessage(provider));
    const name = `argos-${provider.kind}`;
    const ai = genkit({
      plugins: [openAICompatible({ name, apiKey, baseURL: this.baseUrls[provider.kind] })],
    });
    const response = await ai.generate({
      model: `${name}/${model.model_identifier}`,
      config: { temperature: model.temperature, maxOutputTokens: model.max_tokens },
      system,
      messages: messages.map((message) => ({
        role: (message.role === 'assistant' ? 'model' : 'user') as 'model' | 'user',
        content: [{ text: message.content }],
      })),
    });
    if (!response.text) throw new Error('La respuesta del proveedor no tiene texto.');
    return response.text;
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
    ) => Promise<string>,
    private readonly ollamaUrl: () => string = () => 'http://localhost:11434'
  ) {}

  async verify(provider: BundleProvider): Promise<void> {
    await getJson(`${this.ollamaUrl().replace(/\/+$/, '')}/api/tags`, {}, provider.display_name);
  }

  async listModels(provider: BundleProvider): Promise<string[]> {
    const body = await getJson(
      `${this.ollamaUrl().replace(/\/+$/, '')}/api/tags`,
      {},
      provider.display_name
    );
    return modelIds(body, 'models', 'name');
  }

  chat({ system, messages, model }: ModelRequest): Promise<string> {
    return this.run(system, messages, model);
  }
}
