import { sendRequest, type HttpResponse } from './httpRequest';

/** The provider answered 401 or 403. */
export class UnauthorizedError extends Error {}

/**
 * GET JSON with a 10 s inactivity timeout and provider-specific error messages. Shared by the
 * provider adapters. It does not use the global fetch, which was observed to hang in the extension host.
 */
export async function getJson(
  url: string,
  headers: Record<string, string>,
  label: string,
  rejected = `${label} rechazó la API key. Revísala con «Argos: Configurar API key del proveedor de IA».`
): Promise<unknown> {
  let response: HttpResponse;
  try {
    response = await sendRequest(url, { headers }, 10_000);
  } catch (error) {
    throw new Error(
      `No se puede conectar con ${label} en ${url} (${error instanceof Error ? error.message : 'error de red'}). Comprueba que esté en marcha.`
    );
  }
  if (response.status === 401 || response.status === 403) throw new UnauthorizedError(rejected);
  if (!response.ok) throw new Error(`${label} respondió con HTTP ${response.status}.`);
  return response.json();
}
