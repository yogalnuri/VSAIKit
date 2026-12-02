import { NextRequest, NextResponse } from "next/server";
import { BackendConfigError, backendRequest } from "@/lib/backend";
import { isAllowedBackendRoute } from "@/lib/proxy-policy";
import { readBodyWithinLimit } from "@/lib/request-body";
import { isSameOrigin } from "@/lib/same-origin";
import { isJwt, SESSION_COOKIE } from "@/lib/session";

function error(detail: string, status: number): NextResponse {
  return NextResponse.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

async function proxy(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await params;
  if (!isAllowedBackendRoute(request.method, path)) return error("Ruta no disponible.", 404);
  if (request.method !== "GET" && !isSameOrigin(request)) return error("Origen no autorizado.", 403);

  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!isJwt(token)) return error("Sesión no autenticada.", 401);
  const contentType = request.headers.get("content-type");
  if (request.method !== "GET" && contentType?.split(";")[0].trim().toLowerCase() !== "application/json") {
    return error("Formato de solicitud no válido.", 415);
  }

  try {
    const body = request.method === "GET" ? null : await readBodyWithinLimit(request, 3 * 1024 * 1024);
    const headers = new Headers({ Authorization: `Bearer ${token}` });
    if (contentType) headers.set("Content-Type", contentType);
    const response = await backendRequest(
      `/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`,
      { method: request.method, headers, body, signal: request.signal },
    );
    const responseHeaders = new Headers({
      "Cache-Control": "no-store, no-transform",
      "X-Accel-Buffering": "no",
      "X-Content-Type-Options": "nosniff",
    });
    const responseType = response.headers.get("content-type");
    if (responseType) responseHeaders.set("Content-Type", responseType);
    return new Response(response.body, { status: response.status, headers: responseHeaders });
  } catch (cause) {
    if (cause instanceof RangeError) return error("Solicitud demasiado grande.", 413);
    if (cause instanceof BackendConfigError) return error(cause.message, 500);
    return error("No se puede conectar con el backend.", 503);
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
