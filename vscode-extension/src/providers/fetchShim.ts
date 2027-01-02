import { prefersDirectConnection } from './httpRequest';

/**
 * esbuild injects this as `fetch` inside this extension's bundle only (Genkit and provider SDKs).
 * VS Code's patched `fetch` resolves the system proxy first; once that is known to hang,
 * use the original one. Other extensions keep their own `fetch`.
 */
function extensionFetch(input: string | URL | Request, init?: RequestInit): Promise<Response> {
  const original = (globalThis as { __vscodeOriginalFetch?: typeof fetch }).__vscodeOriginalFetch;
  const request =
    prefersDirectConnection() && original ? original(input, init) : globalThis.fetch(input, init);
  return request.then((response) => logOkResponse(input, response));
}

/** Prints the body of 200 responses to the console. Streams are left untouched so they are not buffered. */
async function logOkResponse(input: string | URL | Request, response: Response): Promise<Response> {
  const isStream = response.headers.get('content-type')?.includes('event-stream');
  if (response.status !== 200 || isStream) return response;
  const body = await response.clone().text().catch(() => '<no se pudo leer el cuerpo>');
  const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
  console.log(`[Argos] ${url} → 200`, body);
  return response;
}

export { extensionFetch as fetch };
