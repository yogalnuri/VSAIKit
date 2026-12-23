import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

import { backendRequest } from '@/lib/backend';
import { readBodyWithinLimit } from '@/lib/request-body';
import { isSameOrigin } from '@/lib/same-origin';
import { SESSION_COOKIE } from '@/lib/session';

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const limit = 3 * 1024 * 1024;

function allowed(method: string, parts: string[]): boolean {
  const [resource, id, action] = parts;
  if (resource === 'publications') {
    if (!['agents', 'prompts', 'skills', 'mcp-servers', 'projects'].includes(id) || !uuid.test(action)) return false;
    if (parts.length === 3) return method === 'GET';
    return parts.length === 4 && ((parts[3] === 'versions' && method === 'GET') ||
      (parts[3] === 'installation' && id === 'projects' && method === 'GET') ||
      (parts[3] === 'publish' && method === 'POST'));
  }
  if (resource === 'auth') {
    if (id !== 'sso' || action !== 'admin' || parts[3] !== 'providers') return false;
    if (parts.length === 4) return ['GET', 'POST'].includes(method);
    return parts.length === 5 && /^[a-z0-9][a-z0-9_-]{0,31}$/.test(parts[4]) && method === 'PUT';
  }
  if (resource === 'projects') {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (!uuid.test(id)) return false;
    if (parts.length === 2) return ['GET', 'PUT', 'DELETE'].includes(method);
    if (action === 'workflows') {
      if (parts.length === 3) return ['GET', 'POST'].includes(method);
      return parts.length === 4 && uuid.test(parts[3]) && ['PUT', 'DELETE'].includes(method);
    }
    return parts.length === 5 && action === 'agents' && uuid.test(parts[3]) &&
      parts[4] === 'effective' && method === 'GET';
  }
  if (resource === 'llm-providers') {
    if (parts.length === 1) return method === 'GET';
    if (parts.length === 2 && uuid.test(id)) return ['GET', 'PATCH'].includes(method);
    return parts.length === 3 && uuid.test(id) && action === 'models' && method === 'GET';
  }
  if (resource === 'trash') {
    return (parts.length === 1 && method === 'GET') ||
      (parts.length === 4 && ['agents', 'prompts', 'skills'].includes(id) &&
        uuid.test(action) && parts[3] === 'restore' && method === 'POST');
  }
  if (resource === 'rags') {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (parts.length === 2 && uuid.test(id)) return method === 'PUT';
    return parts.length === 3 && id === 'projects' && uuid.test(action) && method === 'PUT';
  }
  if (resource === 'resources') {
    return parts.length === 4 && id === 'project' && uuid.test(action) &&
      parts[3] === 'assignments' && method === 'GET';
  }
  if (resource === 'users') {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (!uuid.test(id)) return false;
    if (parts.length === 4 && action === 'resources' && parts[3] === 'project') return method === 'GET';
    if (parts.length === 5 && action === 'resources' && parts[3] === 'project' && uuid.test(parts[4])) {
      return ['PUT', 'DELETE'].includes(method);
    }
    return (parts.length === 2 && ['PATCH', 'DELETE'].includes(method)) ||
      (parts.length === 3 && action === 'activation' && ['POST', 'DELETE'].includes(method));
  }
  if (resource === 'groups') {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (!uuid.test(id)) return false;
    if (parts.length === 2) return ['PATCH', 'DELETE'].includes(method);
    if (parts.length === 3 && ['members', 'resources'].includes(action)) return method === 'GET';
    if (parts.length === 4 && action === 'members' && uuid.test(parts[3])) {
      return ['PUT', 'DELETE'].includes(method);
    }
    return parts.length === 5 && action === 'resources' &&
      ['agent', 'prompt', 'mcp', 'skill', 'project'].includes(parts[3]) &&
      uuid.test(parts[4]) && ['PUT', 'DELETE'].includes(method);
  }
  if (resource === 'skills') {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (!uuid.test(id)) return false;
    return parts.length === 2 && ['GET', 'PATCH', 'DELETE'].includes(method);
  }
  if (['prompts', 'mcp-servers', 'agents'].includes(resource)) {
    if (parts.length === 1) return ['GET', 'POST'].includes(method);
    if (resource === 'mcp-servers' && id === 'catalog' && parts.length === 3) {
      return (['page', 'status'].includes(action) && method === 'GET') ||
        (action === 'refresh' && method === 'POST');
    }
    if (!uuid.test(id)) return false;
    if (parts.length === 2) return ['GET', 'PATCH', 'DELETE'].includes(method);
    if (['agents', 'prompts'].includes(resource) && action === 'versions' && method === 'GET') {
      return parts.length === 3 || (parts.length === 4 && /^[1-9]\d*$/.test(parts[3]));
    }
    return parts.length === 3 && method === 'POST' && (
      (resource === 'prompts' && action === 'clone') ||
      (resource === 'mcp-servers' && action === 'discover')
    );
  }
  if (resource === 'knowledge') {
    if (id === 'publication') return (parts.length === 2 && method === 'GET') ||
      (parts.length === 3 && ((action === 'publish' && method === 'POST') ||
        (action === 'versions' && method === 'GET')));
    if (method === 'DELETE' && parts.length >= 2) return true;
    return parts.length === 2 && (
      (['ingest', 'reindex', 'assign'].includes(id) && method === 'POST') ||
      (['search', 'sources'].includes(id) && method === 'GET')
    );
  }
  return false;
}

async function proxy(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  if (
    path.some((part) => !part || part === '.' || part === '..' || part.includes('/') || part.includes('\\')) ||
    !allowed(request.method, path)
  ) {
    return NextResponse.json({ detail: 'Ruta no disponible.' }, { status: 404 });
  }
  if (request.method !== 'GET' && !isSameOrigin(request)) {
    return NextResponse.json({ detail: 'Origen no autorizado.' }, { status: 403 });
  }
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return NextResponse.json({ detail: 'Sesión no autenticada.' }, { status: 401 });

  const contentType = request.headers.get('content-type');
  if (request.method !== 'GET' && contentType &&
      !contentType.startsWith('application/json') && !contentType.startsWith('multipart/form-data;')) {
    return NextResponse.json({ detail: 'Formato de solicitud no válido.' }, { status: 415 });
  }
  try {
    const body = request.method === 'GET' ? null : await readBodyWithinLimit(request, limit);
    const headers = new Headers({ Authorization: `Bearer ${token}` });
    if (contentType) headers.set('Content-Type', contentType);
    const response = await backendRequest(
      `/api/v1/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`,
      { method: request.method, headers, body, signal: request.signal },
    );
    const responseHeaders = new Headers({
      'Cache-Control': 'no-store, no-transform',
      'X-Accel-Buffering': 'no',
      'X-Content-Type-Options': 'nosniff',
    });
    const responseType = response.headers.get('content-type');
    if (responseType) responseHeaders.set('Content-Type', responseType);
    return new Response(response.body, { status: response.status, headers: responseHeaders });
  } catch (error) {
    if (error instanceof RangeError) {
      return NextResponse.json({ detail: 'El documento supera el límite permitido.' }, { status: 413 });
    }
    console.error('Backend proxy request failed', error instanceof Error ? error.name : 'Error');
    return NextResponse.json({ detail: 'No se puede conectar con el backend.' }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
