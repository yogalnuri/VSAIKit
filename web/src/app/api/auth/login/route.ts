import { NextRequest, NextResponse } from 'next/server';

import { backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';
import { isJwt, PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from '@/lib/session';

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: 'Origen no autorizado.' }, { status: 403 });
  }
  if (request.headers.get('content-type')?.split(';')[0] !== 'application/json') {
    return NextResponse.json({ error: 'Formato de solicitud no válido.' }, { status: 415 });
  }

  let body: unknown;
  try {
    const bytes = await readBodyWithinLimit(request, 8192);
    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes ?? new ArrayBuffer(0)));
  } catch (error) {
    return error instanceof RangeError
      ? NextResponse.json({ error: 'Solicitud demasiado grande.' }, { status: 413 })
      : NextResponse.json({ error: 'Datos de inicio de sesión no válidos.' }, { status: 400 });
  }
  if (
    typeof body !== 'object' || body === null ||
    !('email' in body) || typeof body.email !== 'string' ||
    !('password' in body) || typeof body.password !== 'string' ||
    !body.email.trim() || body.email.length > 255 ||
    !body.password || body.password.length > 1024
  ) {
    return NextResponse.json({ error: 'Introduce un correo y una contraseña válidos.' }, { status: 400 });
  }

  try {
    const response = await backendRequest('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: body.email.trim(), password: body.password, scope: 'configuration' }),
    });
    if (response.status === 401) {
      return NextResponse.json({ error: 'Correo o contraseña incorrectos.' }, { status: 401 });
    }
    if (!response.ok) {
      console.error(`Backend login failed with status ${response.status}`);
      return NextResponse.json({ error: 'No se pudo iniciar sesión. Inténtalo de nuevo.' }, { status: 502 });
    }
    const token: unknown = await response.json();
    if (
      typeof token !== 'object' || token === null ||
      !('token_type' in token) || token.token_type !== 'bearer' ||
      !('scope' in token) || token.scope !== 'configuration'
    ) {
      throw new Error('Backend returned an invalid token');
    }
    const expired = 'password_change_required' in token && token.password_change_required === true;
    const accessToken = expired
      ? ('change_token' in token ? token.change_token : null)
      : ('access_token' in token ? token.access_token : null);
    if (!isJwt(accessToken)) throw new Error('Backend returned an invalid token');
    const result = NextResponse.json(
      expired ? { password_change_required: true } : { ok: true },
      { headers: { 'Cache-Control': 'no-store' } },
    );
    result.cookies.set(expired ? PASSWORD_CHANGE_COOKIE : SESSION_COOKIE, accessToken, {
      httpOnly: true,
      sameSite: 'strict',
      secure: process.env.NODE_ENV === 'production',
      path: '/',
      ...(expired ? { maxAge: 600 } : {}),
    });
    result.cookies.set(expired ? SESSION_COOKIE : PASSWORD_CHANGE_COOKIE, '', {
      httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: 0,
    });
    return result;
  } catch (error) {
    console.error('Backend login unavailable', error instanceof Error ? error.name : 'Error');
    return NextResponse.json({ error: 'No se puede conectar con el backend.' }, { status: 503 });
  }
}
