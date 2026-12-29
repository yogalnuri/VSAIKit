/**
 * Static description of every AI provider the extension knows how to reach.
 * The backend decides which providers are enabled and assigned to a project; this catalog only
 * says how the extension talks to each one, so switching a provider never needs code changes here.
 */
export type ProviderTransport =
  /** Genkit plugin for providers exposing the OpenAI Chat Completions API. */
  | 'genkit-openai-compatible'
  /** Genkit Google AI plugin (Gemini API with an API key). */
  | 'genkit-googleai'
  /** Genkit Vertex AI plugin (Google Cloud project and Application Default Credentials). */
  | 'genkit-vertexai'
  /** Genkit Ollama plugin through the local Ollama server. */
  | 'genkit-ollama'
  /** GitHub Copilot through the Copilot SDK and the VS Code GitHub session. */
  | 'copilot-sdk'
  /** OpenAI-compatible local server (LM Studio, custom endpoints) without Genkit. */
  | 'openai-compatible-local'
  /** Official Anthropic TypeScript SDK (`@anthropic-ai/sdk`). */
  | 'anthropic-sdk'
  /** Amazon Bedrock through the AWS SDK (`@aws-sdk/client-bedrock` and `client-bedrock-runtime`). */
  | 'aws-bedrock-sdk'
  /** Microsoft Foundry through the Foundry SDK (`@azure/ai-projects`) and Entra ID. */
  | 'azure-foundry-sdk';

export interface ProviderDefinition {
  readonly kind: string;
  readonly label: string;
  readonly transport: ProviderTransport;
  /** Endpoint the key is sent to. Fixed here so the key never leaves the provider's own host. */
  readonly baseUrl?: string;
  readonly requiresApiKey: boolean;
  /** False when the provider's current API rejects or ignores the `temperature` parameter. */
  readonly temperatureSupported?: boolean;
}

const cloud = (
  kind: string,
  label: string,
  baseUrl: string
): ProviderDefinition => ({
  kind,
  label,
  transport: 'genkit-openai-compatible',
  baseUrl,
  requiresApiKey: true,
});

export const PROVIDER_CATALOG: readonly ProviderDefinition[] = [
  cloud('openai', 'OpenAI', 'https://api.openai.com/v1'),
  {
    kind: 'anthropic',
    label: 'Anthropic',
    transport: 'anthropic-sdk',
    requiresApiKey: true,
    temperatureSupported: false,
  },
  {
    kind: 'google_ai_studio',
    label: 'Google AI Studio',
    transport: 'genkit-googleai',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta/openai',
    requiresApiKey: true,
  },
  {
    kind: 'google_vertex_ai',
    label: 'Google Vertex AI',
    transport: 'genkit-vertexai',
    requiresApiKey: false,
  },
  cloud('openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1'),
  cloud('together', 'Together AI', 'https://api.together.xyz/v1'),
  cloud('groq', 'Groq Cloud', 'https://api.groq.com/openai/v1'),
  cloud('fireworks', 'Fireworks AI', 'https://api.fireworks.ai/inference/v1'),
  cloud('deepseek', 'DeepSeek', 'https://api.deepseek.com/v1'),
  cloud('mistral', 'Mistral AI', 'https://api.mistral.ai/v1'),
  cloud('xai', 'xAI (Grok)', 'https://api.x.ai/v1'),
  cloud('cohere', 'Cohere', 'https://api.cohere.ai/compatibility/v1'),
  cloud('nvidia_nim', 'NVIDIA API Catalog / NIM', 'https://integrate.api.nvidia.com/v1'),
  cloud('huggingface', 'Hugging Face Inference Providers', 'https://router.huggingface.co/v1'),
  cloud('vercel_ai_gateway', 'Vercel AI Gateway', 'https://ai-gateway.vercel.sh/v1'),
  {
    kind: 'amazon_bedrock',
    label: 'Amazon Bedrock',
    transport: 'aws-bedrock-sdk',
    requiresApiKey: false,
  },
  {
    kind: 'microsoft_foundry',
    label: 'Microsoft Foundry',
    transport: 'azure-foundry-sdk',
    requiresApiKey: false,
  },
  {
    kind: 'ollama',
    label: 'Ollama',
    transport: 'genkit-ollama',
    requiresApiKey: false,
  },
  {
    kind: 'github_copilot',
    label: 'GitHub Copilot',
    transport: 'copilot-sdk',
    requiresApiKey: false,
  },
  {
    kind: 'microsoft_copilot',
    label: 'Microsoft Copilot',
    transport: 'copilot-sdk',
    requiresApiKey: false,
  },
  {
    kind: 'lm_studio',
    label: 'LM Studio',
    transport: 'openai-compatible-local',
    requiresApiKey: false,
  },
];

export function providerDefinition(kind: string): ProviderDefinition | undefined {
  return PROVIDER_CATALOG.find((item) => item.kind === kind);
}

/** Whether `temperature` can be sent to models of this provider kind. Unknown kinds default to true. */
export function providerSupportsTemperature(kind: string): boolean {
  return providerDefinition(kind)?.temperatureSupported !== false;
}

/** Providers whose API key is stored in the VS Code secret store, including local servers with optional authentication. */
export function apiKeyProviders(): readonly ProviderDefinition[] {
  return PROVIDER_CATALOG.filter((item) => item.requiresApiKey || item.transport === 'openai-compatible-local');
}

/** How the user gives Argos access to a provider; drives the connection step in the projects panel. */
export type ProviderAccess =
  | 'api_key'
  | 'github_session'
  | 'aws_credentials'
  | 'azure_identity'
  | 'google_adc'
  | 'local_server';

export function providerAccess(definition: ProviderDefinition): ProviderAccess {
  switch (definition.transport) {
    case 'copilot-sdk':
      return 'github_session';
    case 'aws-bedrock-sdk':
      return 'aws_credentials';
    case 'azure-foundry-sdk':
      return 'azure_identity';
    case 'genkit-vertexai':
      return 'google_adc';
    case 'genkit-ollama':
    case 'openai-compatible-local':
      return 'local_server';
    default:
      return 'api_key';
  }
}
