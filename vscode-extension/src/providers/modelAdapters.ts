import { genkit } from 'genkit';
import {
  PROVIDER_CATALOG,
  providerDefinition,
  type ProviderDefinition,
} from '../domain/providerCatalog';
import type { AgentRuntime, BundleModel, BundleProvider, ChatMessage } from '../domain/projects';
import { createGenkitConnection } from './genkitPlugins';
import { getJson } from './httpJson';
import { listVertexModels, vertexHeaders } from './vertexModels';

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
    private readonly keys: ApiKeyStore,
    private readonly listTimeoutMs = 30_000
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
    const request = adapter.listModels(provider, await this.keys.get(provider.kind));
    // Some HTTP requests never settle in the extension host; report it instead of waiting forever.
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(
        () =>
          reject(
            new Error(
              `${provider.display_name} no respondió a la lista de modelos en ${this.listTimeoutMs / 1000} s.`
            )
          ),
        this.listTimeoutMs
      );
    });
    try {
      return await Promise.race([request, timeout]);
    } finally {
      clearTimeout(timer);
    }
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

  async verify(provider: BundleProvider, apiKey: string | undefined): Promise<void> {
    await this.listModels(provider, apiKey);
  }
}

function missingKeyMessage(provider: BundleProvider): string {
  return `Guarda la API key de ${provider.display_name} con «Argos: Configurar API key del proveedor de IA».`;
}

/**
 * Cloud and gateway providers reached through Genkit (native plugins or OpenAI-compatible).
 * Which providers are assigned to a project is decided by the backend; this adapter only needs
 * the catalog entry and the local key or environment variables.
 */
export class GenkitCloudAdapter implements ModelAdapter {
  readonly kinds: readonly string[] = PROVIDER_CATALOG.filter(
    (item) => item.transport.startsWith('genkit-') && item.transport !== 'genkit-ollama'
  ).map((item) => item.kind);

  constructor(
    private readonly options: {
      env?: () => Promise<Readonly<Record<string, string>>>;
      /** Replaces the catalog endpoint for a kind; used by tests against local servers. */
      baseUrls?: Readonly<Record<string, string>>;
    } = {}
  ) {}

  private definition(provider: BundleProvider): ProviderDefinition {
    const definition = providerDefinition(provider.kind);
    if (!definition) throw new Error(`El proveedor ${provider.display_name} no está en el catálogo de Argos.`);
    const baseUrl = this.options.baseUrls?.[provider.kind];
    return baseUrl ? { ...definition, baseUrl } : definition;
  }

  private async environment(): Promise<Readonly<Record<string, string>>> {
    return this.options.env ? this.options.env() : {};
  }

  async verify(provider: BundleProvider, apiKey: string | undefined): Promise<void> {
    const definition = this.definition(provider);
    if (definition.requiresApiKey && !apiKey) throw new Error(missingKeyMessage(provider));
    createGenkitConnection(definition, apiKey, await this.environment());
    // Vertex AI has no key: the connection is only valid if Application Default Credentials work.
    if (definition.transport === 'genkit-vertexai')
      await vertexHeaders((await this.environment()).GOOGLE_CLOUD_PROJECT?.trim());
  }

  async listModels(provider: BundleProvider, apiKey: string | undefined): Promise<string[]> {
    const definition = this.definition(provider);
    if (definition.transport === 'genkit-vertexai') {
      const env = await this.environment();
      return listVertexModels(
        env.GOOGLE_CLOUD_LOCATION?.trim() || 'us-central1',
        env.GOOGLE_CLOUD_PROJECT?.trim()
      );
    }
    if (!apiKey) throw new Error(missingKeyMessage(provider));
    if (!definition.baseUrl) throw new Error(`${definition.label} no tiene endpoint de modelos.`);
    const ids = await listOpenAiModels(definition.baseUrl, provider.display_name, apiKey);
    // Google reports `models/<name>`; the Genkit plugin used for chat expects `<name>`.
    return definition.transport === 'genkit-googleai' ? ids.map((id) => id.replace(/^models\//, '')) : ids;
  }

  async chat({ system, messages, model, provider, apiKey }: ModelRequest): Promise<string> {
    const definition = this.definition(provider);
    if (definition.requiresApiKey && !apiKey) throw new Error(missingKeyMessage(provider));
    const connection = createGenkitConnection(definition, apiKey, await this.environment());
    const ai = genkit({ plugins: [connection.plugin] });
    const modelId = `${connection.namespace}/${model.model_identifier}`;
    const startedAt = Date.now();
    console.log(`[Argos] chat -> ${provider.display_name} modelo=${modelId} (${definition.baseUrl ?? 'endpoint por defecto'})`);
    let response;
    try {
      // Genkit's OpenAI-compatible plugin drops maxOutputTokens and sends config keys as-is.
      // OpenAI reasoning models reject `temperature` and `max_tokens`, so use the OpenAI names.
      const config =
        definition.kind === 'openai'
          ? { max_completion_tokens: model.max_tokens }
          : { temperature: model.temperature, maxOutputTokens: model.max_tokens };
      response = await ai.generate({
        model: modelId,
        config,
        system,
        messages: messages.map((message) => ({
          role: (message.role === 'assistant' ? 'model' : 'user') as 'model' | 'user',
          content: [{ text: message.content }],
        })),
      });
    } catch (error) {
      console.log(`[Argos] chat <- ${provider.display_name} error tras ${Date.now() - startedAt} ms: ${String(error)}`);
      throw error;
    }
    console.log(`[Argos] chat <- ${provider.display_name} respondió en ${Date.now() - startedAt} ms`);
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
