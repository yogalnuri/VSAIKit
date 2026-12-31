import { NextRequest, NextResponse } from 'next/server';
import { backendRequest } from '@/lib/backend';
import { isJwt, PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from '@/lib/session';
import { ssoFailureDestination } from '@/lib/sso';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost']);

// Native clients (mobile, VS Code) receive the one-time code on a loopback listener they own.
// The RAG console is a web origin whose callback URI the backend has already allowlisted.
function returnUri(value: string, client: string): URL | null {
  try {
    const url = new URL(value);
    if (url.username || url.password || url.hash) return null;
    if (client === 'rag') return url.protocol === 'http:' || url.protocol === 'https:' ? url : null;
    if (url.protocol !== 'http:' || !LOOPBACK_HOSTS.has(url.hostname) || !url.port) return null;
    return url;
  } catch {
    return null;
  }
}

export async function GET(request: NextRequest) {
  const cookieMode = request.cookies.get('argos_sso_mode')?.value;
  const cookieTransaction = request.cookies.get('argos_sso_transaction')?.value;
  const codes = request.nextUrl.searchParams.getAll('code');
  const states = request.nextUrl.searchParams.getAll('state');
  // Native flows carry the signed transaction in `state` and have no browser cookie.
  const native = !cookieTransaction && states.length === 1 && states[0].startsWith('eyJ');
  const mode = native ? 'native' : cookieMode;
  const transaction = native ? states[0] : cookieTransaction;
  let destination = ssoFailureDestination(cookieMode);
  let accessToken: string | null = null;
  try {
    if (!transaction || transaction.length > 8192 || codes.length !== 1 || states.length !== 1 ||
        !codes[0] || codes[0].length > 4096 || !states[0] || states[0].length > (native ? 8192 : 256)) {
      throw new Error('Invalid SSO callback');
    }
    const response = await backendRequest('/api/v1/auth/sso/callback', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transaction, code: codes[0], state: states[0] }),
    });
    if (!response.ok) throw new Error(`SSO callback returned ${response.status}`);
    const data: unknown = await response.json();
    if (typeof data !== 'object' || data === null || !('mode' in data) || data.mode !== mode) {
      throw new Error('Invalid SSO callback result');
    }
    if (data.mode === 'native') {
      if (!('code' in data) || typeof data.code !== 'string' || !('return_uri' in data) ||
          typeof data.return_uri !== 'string' || !('client' in data) || typeof data.client !== 'string') {
        throw new Error('Invalid native SSO result');
      }
      const target = returnUri(data.return_uri, data.client);
      if (!target) throw new Error('Invalid native return URI');
      target.searchParams.set('code', data.code);
      destination = target.toString();
    } else if (data.mode === 'link') destination = '/account?sso=linked';
    else if (data.mode === 'activate') destination = '/login?sso=activated';
    else if (data.mode === 'login' && 'scope' in data && data.scope === 'configuration' &&
      'token_type' in data && data.token_type === 'bearer' &&
      'access_token' in data && isJwt(data.access_token)) {
      accessToken = data.access_token;
      destination = '/projects';
    } else throw new Error('Invalid SSO token');
  } catch (error) {
    console.error('SSO callback failed', error instanceof Error ? error.name : 'Error');
  }
  const result = new NextResponse(null, { status: 303, headers: { Location: destination } });
  result.headers.set('Cache-Control', 'no-store');
  result.headers.set('Referrer-Policy', 'no-referrer');
  for (const name of ['argos_sso_transaction', 'argos_sso_mode']) {
    result.cookies.set(name, '', { httpOnly: true, sameSite: 'lax', secure: process.env.NODE_ENV === 'production',
      path: '/api/auth/sso', maxAge: 0 });
  }
  if (accessToken) {
    // Lax: the callback is reached by a cross-site redirect from the provider, and browsers
    // do not send Strict cookies on the follow-up navigation to /agents.
    result.cookies.set(SESSION_COOKIE, accessToken, {
      httpOnly: true, sameSite: 'lax', secure: process.env.NODE_ENV === 'production', path: '/',
    });
    result.cookies.set(PASSWORD_CHANGE_COOKIE, '', {
      httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: 0,
    });
  }
  return result;
}
