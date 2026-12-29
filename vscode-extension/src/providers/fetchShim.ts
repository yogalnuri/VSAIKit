import { prefersDirectConnection } from './httpRequest';

/**
 * esbuild injects this as `fetch` inside this extension's bundle only (Genkit and provider SDKs).
 * VS Code's patched `fetch` resolves the system proxy first; once that is known to hang,
 * use the original one. Other extensions keep their own `fetch`.
 */
function extensionFetch(input: string | URL | Request, init?: RequestInit): Promise<Response> {
  const original = (globalThis as { __vscodeOriginalFetch?: typeof fetch }).__vscodeOriginalFetch;
  return prefersDirectConnection() && original ? original(input, init) : globalThis.fetch(input, init);
}

export { extensionFetch as fetch };
