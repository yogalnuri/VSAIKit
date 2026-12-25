import { NextRequest, NextResponse } from 'next/server';
import { BackendConfigError, backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';

function failure(message: string, status: number) {
  return NextResponse.json({ error: message }, { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function POST(request: NextRequest, { params }: { params: Promise<{ action: string }> }) {
  const { action } = await params;
  if (!['identify', 'initial-administrator'].includes(action)) return failure('Ruta no disponible.', 404);
  if (!isSameOrigin(request)) return failure('Origen no autorizado.', 403);
  if (request.headers.get('content-type')?.split(';')[0].trim().toLowerCase() !== 'application/json') {
    return failure('Formato de solicitud no válido.', 415);
  }
  let body: unknown;
  try {
    const bytes = await readBodyWithinLimit(request, 8192);
    body = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes ?? new ArrayBuffer(0)));
  } catch (error) {
    return error instanceof RangeError
      ? failure('Solicitud demasiado grande.', 413) : failure('Datos no válidos.', 400);
  }
  if (typeof body !== 'object' || body === null || !('email' in body) ||
      typeof body.email !== 'string' || !body.email.trim() || body.email.length > 255 ||
      (action === 'initial-administrator' &&
        (!('password' in body) || typeof body.password !== 'string' || !body.password || body.password.length > 1024))) {
    return failure('Introduce un usuario y contraseña válidos.', 400);
  }
  const payload = action === 'identify'
    ? { email: body.email.trim() }
    : { email: body.email.trim(), password: 'password' in body ? body.password : undefined };
  try {
    const response = await backendRequest(`/auth/${action}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    if (action === 'identify' && response.ok) {
      const data: unknown = await response.json();
      if (typeof data !== 'object' || data === null || !('next' in data) ||
          !['password', 'activation', 'initial_administrator'].includes(String(data.next))) {
        throw new Error('Backend returned invalid identification');
      }
      return NextResponse.json(data, { headers: { 'Cache-Control': 'no-store' } });
    }
    if (action === 'initial-administrator' && response.status === 204) {
      return NextResponse.json({ ok: true }, { headers: { 'Cache-Control': 'no-store' } });
    }
    if (response.status === 422) return failure('Los datos o la contraseña no son válidos.', 422);
    if (response.status === 409) return failure('Ya existe una cuenta. Vuelve a iniciar sesión.', 409);
    if (response.status === 403 || response.status === 503) {
      return failure('La creación inicial del administrador no está habilitada.', response.status);
    }
    console.error(`Backend ${action} failed with status ${response.status}`);
    return failure('No se pudo completar la solicitud.', 502);
  } catch (error) {
    if (error instanceof BackendConfigError) return failure(error.message, 500);
    console.error('Backend identification unavailable', error instanceof Error ? error.name : 'Error');
    return failure('No se puede conectar con el backend.', 503);
  }
}
