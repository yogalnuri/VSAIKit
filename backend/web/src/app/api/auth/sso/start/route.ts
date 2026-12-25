import { NextRequest, NextResponse } from 'next/server';
import { backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';
import { SESSION_COOKIE } from '@/lib/session';
import { ssoFailureDestination } from '@/lib/sso';

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return new NextResponse('Origen no autorizado.', { status: 403 });
  let mode = '';
  try {
    const body = await readBodyWithinLimit(request, 4096);
    const form = new URLSearchParams(new TextDecoder().decode(body ?? new ArrayBuffer(0)));
    const provider = form.get('provider');
    mode = form.get('mode') ?? '';
    if (!provider || !/^[a-z0-9][a-z0-9_-]{0,31}$/.test(provider) || !['login', 'link', 'activate'].includes(mode)) {
      return new NextResponse('Solicitud no válida.', { status: 400 });
    }
    const sessionToken = request.cookies.get(SESSION_COOKIE)?.value;
    if (mode === 'link' && !sessionToken) return new NextResponse('Sesión no autenticada.', { status: 401 });
    const activationToken = form.get('token') ?? '';
    if (mode === 'activate' && (!activationToken || activationToken.length > 256)) {
      return new NextResponse('Solicitud no válida.', { status: 400 });
    }
    const response = await backendRequest('/api/v1/auth/sso/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(mode === 'link' ? { Authorization: `Bearer ${sessionToken}` } : {}) },
      body: JSON.stringify(mode === 'activate' ? { provider, mode, token: activationToken } : { provider, mode }),
    });
    if (!response.ok) throw new Error(`SSO start returned ${response.status}`);
    const data: unknown = await response.json();
    if (typeof data !== 'object' || data === null || !('authorization_url' in data) ||
        typeof data.authorization_url !== 'string' || !('transaction' in data) ||
        typeof data.transaction !== 'string' || data.transaction.length > 8192) throw new Error('Invalid SSO start');
    const destination = new URL(data.authorization_url);
    if (destination.protocol !== 'https:' || destination.username || destination.password) throw new Error('Invalid SSO destination');
    const result = NextResponse.redirect(destination, 303);
    result.headers.set('Cache-Control', 'no-store');
    result.cookies.set('argos_sso_transaction', data.transaction, {
      httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax',
      path: '/api/auth/sso', maxAge: 300,
    });
    result.cookies.set('argos_sso_mode', mode, {
      httpOnly: true, secure: process.env.NODE_ENV === 'production', sameSite: 'lax',
      path: '/api/auth/sso', maxAge: 300,
    });
    return result;
  } catch (error) {
    console.error('SSO start failed', error instanceof Error ? error.name : 'Error');
    return new NextResponse(null, { status: 303, headers: {
      Location: ssoFailureDestination(mode), 'Cache-Control': 'no-store',
    } });
  }
}
