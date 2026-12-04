import { NextRequest, NextResponse } from "next/server";
import { BackendConfigError, backendRequest } from "@/lib/backend";
import { readBodyWithinLimit } from "@/lib/request-body";
import { isSameOrigin } from "@/lib/same-origin";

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
    const bytes = await readBodyWithinLimit(request, 8192);
    body = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes ?? new ArrayBuffer(0)));
  } catch (cause) {
    return cause instanceof RangeError
      ? error("Solicitud demasiado grande.", 413)
      : error("Datos de activación no válidos.", 400);
  }
  if (
    typeof body !== "object" || body === null ||
    !("token" in body) || typeof body.token !== "string" ||
    !/^[A-Za-z0-9_-]{1,128}$/.test(body.token) ||
    !("password" in body) || typeof body.password !== "string" ||
    !body.password || body.password.length > 1024 ||
    ("email" in body && (typeof body.email !== "string" || !body.email.trim() || body.email.length > 255))
  ) return error("Introduce un código y una contraseña válidos.", 400);

  try {
    const response = await backendRequest("/auth/activate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        token: body.token, password: body.password,
        ...("email" in body && typeof body.email === "string" ? { email: body.email.trim() } : {}),
      }),
    });
    if (response.status === 400) return error("La invitación no es válida o ha caducado.", 400);
    if (response.status === 422) return error("La contraseña no cumple la política.", 422);
    if (response.status !== 204) return error("No se pudo activar la cuenta.", 502);
    return NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store" } });
  } catch (cause) {
    if (cause instanceof BackendConfigError) return error(cause.message, 500);
    return error("No se puede conectar con el backend.", 503);
  }
}
