import { NextRequest, NextResponse } from 'next/server';
import { backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';
import { SESSION_COOKIE } from '@/lib/session';

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return new NextResponse('Origen no autorizado.', { status: 403 });
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!token) return new NextResponse('Sesión no autenticada.', { status: 401 });
  try {
    const body = await readBodyWithinLimit(request, 4096);
    const provider = new URLSearchParams(new TextDecoder().decode(body ?? new ArrayBuffer(0))).get('provider');
    if (!provider || !/^[a-z0-9][a-z0-9_-]{0,31}$/.test(provider)) {
      return new NextResponse('Solicitud no válida.', { status: 400 });
    }
    const response = await backendRequest(`/api/v1/auth/sso/bindings/${provider}`, {
      method: 'DELETE', headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) throw new Error(`SSO unlink returned ${response.status}`);
    const result = new NextResponse(null, { status: 303, headers: { Location: '/login?sso=unlinked' } });
    result.cookies.set(SESSION_COOKIE, '', {
      httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: 0,
    });
    result.headers.set('Cache-Control', 'no-store');
    return result;
  } catch (error) {
    console.error('SSO unlink failed', error instanceof Error ? error.name : 'Error');
    return new NextResponse(null, { status: 303, headers: {
      Location: '/account?sso=error', 'Cache-Control': 'no-store',
    } });
  }
}
