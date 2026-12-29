import { GoogleAuth } from 'google-auth-library';
import { getJson } from './httpJson';

const CLOUD_PLATFORM_SCOPE = 'https://www.googleapis.com/auth/cloud-platform';
const MAX_PAGES = 20;
const CREDENTIALS_TIMEOUT_MS = 15_000;

export interface VertexAuth {
  getClient(): Promise<{ getRequestHeaders(): Promise<Record<string, string>> }>;
}

/**
 * Request headers from Application Default Credentials. The auth library finds the credentials,
 * refreshes the token and adds the quota project of user credentials.
 */
export async function vertexHeaders(
  projectId: string | undefined,
  auth: VertexAuth = new GoogleAuth({ scopes: [CLOUD_PLATFORM_SCOPE] })
): Promise<Record<string, string>> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new Error('tiempo de espera agotado')), CREDENTIALS_TIMEOUT_MS);
  });
  try {
    const headers = await Promise.race([
      auth.getClient().then((client) => client.getRequestHeaders()),
      timeout,
    ]);
    return projectId ? { 'x-goog-user-project': projectId, ...headers } : headers;
  } catch (error) {
    throw new Error(
      `No se pudo iniciar sesión en Google Cloud (${error instanceof Error ? error.message : 'error desconocido'}). Ejecuta gcloud auth application-default login.`
    );
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Lists the Google publisher models available in a Vertex AI location. Uses the same
 * Application Default Credentials as the Genkit Vertex AI plugin.
 */
export async function listVertexModels(location: string, projectId: string | undefined): Promise<string[]> {
  const headers = await vertexHeaders(projectId);
  const base = `https://${location}-aiplatform.googleapis.com/v1beta1/publishers/google/models`;
  const ids: string[] = [];
  let pageToken = '';
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const query = pageToken ? `?pageSize=100&pageToken=${encodeURIComponent(pageToken)}` : '?pageSize=100';
    const body = (await getJson(
      `${base}${query}`,
      headers,
      'Vertex AI',
      'Vertex AI rechazó las credenciales. Comprueba los permisos de tu cuenta, que la API de Vertex AI esté habilitada en el proyecto y que hayas ejecutado gcloud auth application-default login.'
    )) as {
      publisherModels?: { name?: string }[];
      nextPageToken?: string;
    };
    for (const item of body.publisherModels ?? []) {
      const id = item.name?.split('/').pop();
      if (id) ids.push(id);
    }
    if (!body.nextPageToken) break;
    pageToken = body.nextPageToken;
  }
  return [...new Set(ids)];
}
