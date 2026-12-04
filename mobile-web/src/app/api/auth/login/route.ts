import { NextRequest, NextResponse } from "next/server";
import { BackendConfigError, backendRequest } from "@/lib/backend";
import { readBodyWithinLimit } from "@/lib/request-body";
import { isSameOrigin } from "@/lib/same-origin";
import { isJwt, PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from "@/lib/session";

function error(message: string, status: number): NextResponse {
  return NextResponse.json({ error: message }, { status, headers: { "Cache-Control": "no-store" } });
}

export async function POST(request: NextRequest): Promise<Response> {
  if (!isSameOrigin(request)) return error("Origen no autorizado.", 403);
  if (request.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json") {
    return error("Formato de solicitud no válido.", 415);
  }

  let body: unknown;
  try {
    const bytes = await readBodyWithinLimit(request, 4096);
    body = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes ?? new ArrayBuffer(0)));
  } catch (cause) {
    return cause instanceof RangeError
      ? error("Solicitud demasiado grande.", 413)
      : error("Datos de inicio de sesión no válidos.", 400);
  }
  if (
    typeof body !== "object" || body === null ||
    !("email" in body) || typeof body.email !== "string" ||
    !("password" in body) || typeof body.password !== "string" ||
    !body.email.trim() || body.email.length > 255 || !body.password || body.password.length > 1024
  ) return error("Introduce un correo y una contraseña válidos.", 400);

  try {
    const response = await backendRequest("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: body.email.trim(), password: body.password }),
    });
    if (response.status === 401) return error("Correo o contraseña incorrectos.", 401);
    if (!response.ok) return error("No se pudo iniciar sesión.", 502);
    const token: unknown = await response.json().catch(() => null);
    if (
      typeof token !== "object" || token === null ||
      !("token_type" in token) || token.token_type !== "bearer"
    ) return error("El backend devolvió una respuesta de autenticación inválida.", 502);
    const expired = "password_change_required" in token && token.password_change_required === true;
    const accessToken = expired
      ? ("change_token" in token ? token.change_token : null)
      : ("access_token" in token ? token.access_token : null);
    if (!isJwt(accessToken)) return error("El backend devolvió una respuesta de autenticación inválida.", 502);

    const result = NextResponse.json(
      expired ? { password_change_required: true } : { ok: true },
      { headers: { "Cache-Control": "no-store" } },
    );
    result.cookies.set(expired ? PASSWORD_CHANGE_COOKIE : SESSION_COOKIE, accessToken, {
      httpOnly: true, sameSite: "strict", secure: process.env.NODE_ENV === "production", path: "/",
      ...(expired ? { maxAge: 600 } : {}),
    });
    result.cookies.set(expired ? SESSION_COOKIE : PASSWORD_CHANGE_COOKIE, "", {
      httpOnly: true, sameSite: "strict", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 0,
    });
    return result;
  } catch (cause) {
    if (cause instanceof BackendConfigError) return error(cause.message, 500);
    return error("No se puede conectar con el backend.", 503);
  }
}
