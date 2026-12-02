import 'server-only';

function apiBase(): string {
  const environment = process.env;
  const raw = environment.NEXT_PUBLIC_API_URL ?? 'http://127.0.0.1:8000';
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error('NEXT_PUBLIC_API_URL must be a valid URL');
  }
  const localHttp =
    url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (
    (url.protocol !== 'https:' && !localHttp) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw new Error('NEXT_PUBLIC_API_URL must use HTTPS or local HTTP without credentials or query');
  }
  return url.toString().replace(/\/+$/, '');
}

export function backendRequest(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${apiBase()}${path}`, {
    ...init,
    cache: 'no-store',
    redirect: 'error',
    signal: init?.signal ?? AbortSignal.timeout(10000),
  });
}
