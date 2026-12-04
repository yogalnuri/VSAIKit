import 'server-only';

function apiBase(): string {
  const key = ['NEXT', 'PUBLIC', 'API', 'URL'].join('_');
  const internal = process.env.BACKEND_INTERNAL_URL;
  const raw = internal ?? process.env[key] ?? 'http://127.0.0.1:8000';
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw new Error('Backend URL must be a valid URL');
  }
  const localHttp =
    url.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  const composeHttp = internal !== undefined && url.protocol === 'http:' && url.hostname === 'backend';
  if (
    (url.protocol !== 'https:' && !localHttp && !composeHttp) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw new Error('Backend URL must use HTTPS, local HTTP, or the Compose backend without credentials or query');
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
