import { NextRequest, NextResponse } from 'next/server';
import { BackendConfigError, backendRequest } from '@/lib/backend';
import { isJwt, SESSION_COOKIE } from '@/lib/session';

function result(data: object, status: number) {
  return NextResponse.json(data, { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function GET(request: NextRequest) {
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!isJwt(token)) return result({ error: 'Sesión no autenticada.' }, 401);
  try {
    const response = await backendRequest('/mcp-servers', {
      method: 'GET', headers: { Authorization: `Bearer ${token}` },
    });
    if (response.status === 401) return result({ error: 'Sesión no autenticada.' }, 401);
    if (!response.ok) return result({ error: 'No se pudo cargar MCP.' }, 502);
    const data: unknown = await response.json();
    if (!Array.isArray(data)) return result({ error: 'Respuesta MCP inválida.' }, 502);
    const options: { id: string; name: string; is_active: boolean }[] = [];
    for (const item of data) {
      if (typeof item !== 'object' || item === null ||
          typeof item.id !== 'string' || typeof item.name !== 'string' || typeof item.is_active !== 'boolean') {
        return result({ error: 'Respuesta MCP inválida.' }, 502);
      }
      options.push({ id: item.id, name: item.name, is_active: item.is_active });
    }
    return result(options, 200);
  } catch (error) {
    if (error instanceof BackendConfigError) return result({ error: error.message }, 500);
    return result({ error: 'No se puede conectar con el backend.' }, 503);
  }
}
