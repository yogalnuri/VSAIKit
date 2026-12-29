import { providerAccess, providerDefinition } from '../domain/providerCatalog';
import type { BundleProvider } from '../domain/projects';
import { UnauthorizedError } from './httpJson';
import { apiKeySecretName } from './modelAdapters';

/** Non-secret settings a connection may need, stored per VS Code installation and merged over the `.env` values. */
export const PROVIDER_SETTING_PROMPTS: Readonly<Record<string, { name: string; title: string; placeHolder: string }>> = {
  amazon_bedrock: { name: 'AWS_REGION', title: 'Región de AWS para Amazon Bedrock', placeHolder: 'us-east-1' },
  microsoft_foundry: {
    name: 'AZURE_AI_PROJECT_ENDPOINT',
    title: 'Endpoint del proyecto de Microsoft Foundry',
    placeHolder: 'https://<recurso>.services.ai.azure.com/api/projects/<proyecto>',
  },
  google_vertex_ai: { name: 'GOOGLE_CLOUD_PROJECT', title: 'ID del proyecto de Google Cloud', placeHolder: 'mi-proyecto' },
};

export interface ProviderConnectionPort {
  getSecret(name: string): Promise<string | undefined>;
  storeSecret(name: string, value: string): Promise<void>;
  getSetting(name: string): string | undefined;
  storeSetting(name: string, value: string): Promise<void>;
  askText(title: string, placeHolder: string, password: boolean): Promise<string | undefined>;
  signInGitHub(): Promise<void>;
}

/**
 * Makes a provider usable before its models are listed or chats are sent.
 * Each access type asks only for what it needs and then verifies the connection.
 */
export async function connectProvider(
  provider: BundleProvider,
  port: ProviderConnectionPort,
  verify: (provider: BundleProvider) => Promise<void>
): Promise<void> {
  const definition = providerDefinition(provider.kind);
  const access = definition ? providerAccess(definition) : 'api_key';
  switch (access) {
    case 'api_key': {
      const secretName = apiKeySecretName(provider.kind);
      if (!(await port.getSecret(secretName))) {
        const apiKey = await port.askText(`API key de ${provider.display_name}`, 'Pega la clave', true);
        if (!apiKey) throw new Error(`Falta la API key de ${provider.display_name}.`);
        await port.storeSecret(secretName, apiKey);
      }
      break;
    }
    case 'github_session':
      await port.signInGitHub();
      break;
    case 'aws_credentials':
    case 'azure_identity':
    case 'google_adc':
      await ensureSetting(provider, port);
      break;
    case 'local_server':
      if (definition?.transport === 'openai-compatible-local') await ensureServerToken(provider, port, verify);
      break;
  }
  await verify(provider);
}

/** Local servers need no key unless the user enabled authentication in them; ask only when rejected. */
async function ensureServerToken(
  provider: BundleProvider,
  port: ProviderConnectionPort,
  verify: (provider: BundleProvider) => Promise<void>
): Promise<void> {
  try {
    await verify(provider);
  } catch (error) {
    if (!(error instanceof UnauthorizedError)) throw error;
    const token = await port.askText(`Token de API de ${provider.display_name}`, 'Pega el token', true);
    if (!token?.trim()) throw new Error(`Falta el token de API de ${provider.display_name}.`);
    await port.storeSecret(apiKeySecretName(provider.kind), token.trim());
  }
}

async function ensureSetting(provider: BundleProvider, port: ProviderConnectionPort): Promise<void> {
  const prompt = PROVIDER_SETTING_PROMPTS[provider.kind];
  if (!prompt || port.getSetting(prompt.name)) return;
  const value = await port.askText(prompt.title, prompt.placeHolder, false);
  if (!value?.trim()) throw new Error(`Falta ${prompt.name} para conectar ${provider.display_name}.`);
  await port.storeSetting(prompt.name, value.trim());
}
