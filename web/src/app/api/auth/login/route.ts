import { NextRequest, NextResponse } from 'next/server';

import { backendRequest } from '@/lib/backend';
import { isSameOrigin } from '@/lib/same-origin';
import { SESSION_COOKIE } from '@/lib/session';

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: 'Origen no autorizado.' }, { status: 403 });
  }
  if (request.headers.get('content-type')?.split(';')[0] !== 'application/json') {
    return NextResponse.json({ error: 'Formato de solicitud no válido.' }, { status: 415 });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: 'Datos de inicio de sesión no válidos.' }, { status: 400 });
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
      body: JSON.stringify({ email: body.email.trim(), password: body.password }),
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
      !('access_token' in token) || typeof token.access_token !== 'string' ||
      !/^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(token.access_token) ||
      !('token_type' in token) || token.token_type !== 'bearer'
    ) {
      throw new Error('Backend returned an invalid token');
    }
    const result = NextResponse.json({ ok: true });
    result.cookies.set(SESSION_COOKIE, token.access_token, {
      httpOnly: true,
      sameSite: 'strict',
      secure: process.env.NODE_ENV === 'production',
      path: '/',
    });
    return result;
  } catch (error) {
    console.error('Backend login unavailable', error instanceof Error ? error.name : 'Error');
    return NextResponse.json({ error: 'No se puede conectar con el backend.' }, { status: 503 });
  }
}
