import { NextRequest, NextResponse } from 'next/server';

import { backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';
import { isJwt, PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from '@/lib/session';

function failure(message: string, status: number) {
  return NextResponse.json({ error: message }, { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) return failure('Origen no autorizado.', 403);
  if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    return failure('Formato de solicitud no válido.', 415);
  }
  const token = request.cookies.get(PASSWORD_CHANGE_COOKIE)?.value ?? request.cookies.get(SESSION_COOKIE)?.value;
  if (!isJwt(token)) return failure('Inicia sesión para cambiar la contraseña.', 401);
  let body: unknown;
  try {
    const bytes = await readBodyWithinLimit(request, 16384);
    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes ?? new ArrayBuffer(0)));
  } catch (error) {
    return error instanceof RangeError
      ? failure('Solicitud demasiado grande.', 413)
      : failure('Datos de contraseña no válidos.', 400);
  }
  if (
    typeof body !== 'object' || body === null ||
    !('current_password' in body) || typeof body.current_password !== 'string' ||
    !('new_password' in body) || typeof body.new_password !== 'string' ||
    !body.current_password || body.current_password.length > 1024 ||
    !body.new_password || body.new_password.length > 1024
  ) return failure('Introduce las contraseñas actuales y nuevas.', 400);

  try {
    const response = await backendRequest('/api/v1/auth/password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ current_password: body.current_password, new_password: body.new_password }),
    });
    if (response.status === 401) return failure('La contraseña actual o la sesión no son válidas.', 401);
    if (response.status === 422) return failure('La contraseña nueva no cumple la política.', 422);
    if (response.status !== 204) return failure('No se pudo cambiar la contraseña.', 502);
    const result = NextResponse.json({ ok: true }, { headers: { 'Cache-Control': 'no-store' } });
    for (const name of [SESSION_COOKIE, PASSWORD_CHANGE_COOKIE]) {
      result.cookies.set(name, '', {
        httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: 0,
      });
    }
    return result;
  } catch (error) {
    console.error('Backend password change unavailable', error instanceof Error ? error.name : 'Error');
    return failure('No se puede conectar con el backend.', 503);
  }
}
