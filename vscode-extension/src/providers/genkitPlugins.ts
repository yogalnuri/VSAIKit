import { openAICompatible } from '@genkit-ai/compat-oai';
import { googleAI } from '@genkit-ai/google-genai';
import { vertexAI } from '@genkit-ai/vertexai';
import type { ProviderDefinition } from '../domain/providerCatalog';

export interface GenkitConnection {
  readonly plugin:
    | ReturnType<typeof googleAI>
    | ReturnType<typeof vertexAI>
    | ReturnType<typeof openAICompatible>;
  /** Namespace used in model references, for example `googleai/gemini-2.5-flash`. */
  readonly namespace: string;
}

/**
 * Builds the Genkit plugin for a catalog entry. Cloud providers without a native plugin use the
 * OpenAI-compatible plugin with their fixed endpoint.
 */
export function createGenkitConnection(
  definition: ProviderDefinition,
  apiKey: string | undefined,
  env: Readonly<Record<string, string>>
): GenkitConnection {
  switch (definition.transport) {
    case 'genkit-googleai':
      if (!apiKey) throw new Error(`Falta la API key de ${definition.label}.`);
      return { plugin: googleAI({ apiKey }), namespace: 'googleai' };
    case 'genkit-vertexai': {
      const projectId = env.GOOGLE_CLOUD_PROJECT?.trim();
      if (!projectId)
        throw new Error(
          'Configura GOOGLE_CLOUD_PROJECT (y opcionalmente GOOGLE_CLOUD_LOCATION) en el .env de la extensión.'
        );
      const location = env.GOOGLE_CLOUD_LOCATION?.trim() || 'us-central1';
      return { plugin: vertexAI({ projectId, location }), namespace: 'vertexai' };
    }
    case 'genkit-openai-compatible': {
      if (!apiKey) throw new Error(`Falta la API key de ${definition.label}.`);
      if (!definition.baseUrl) throw new Error(`${definition.label} no tiene endpoint configurado.`);
      const name = `argos-${definition.kind}`;
      return {
        plugin: openAICompatible({ name, apiKey, baseURL: definition.baseUrl }),
        namespace: name,
      };
    }
    default:
      throw new Error(`${definition.label} no usa un plugin de Genkit.`);
  }
}
