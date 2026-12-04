import { NextRequest, NextResponse } from "next/server";
import { BackendConfigError, backendRequest } from "@/lib/backend";
import { isJwt, SESSION_COOKIE } from "@/lib/session";

function result(data: object, status: number): NextResponse {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

export async function GET(request: NextRequest): Promise<Response> {
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!isJwt(token)) return result({ error: "Sesión no autenticada." }, 401);

  try {
    const response = await backendRequest("/auth/me", {
      method: "GET", headers: { Authorization: `Bearer ${token}` },
    });
    if (response.status === 401) return result({ error: "Sesión no autenticada." }, 401);
    if (!response.ok) return result({ error: "No se pudo verificar la sesión." }, 502);
    const user: unknown = await response.json().catch(() => null);
    if (
      typeof user !== "object" || user === null ||
      !("id" in user) || typeof user.id !== "string" ||
      !("email" in user) || typeof user.email !== "string" ||
      !("full_name" in user) || (typeof user.full_name !== "string" && user.full_name !== null) ||
      !("is_active" in user) || user.is_active !== true ||
      ("role" in user && user.role !== "administrator" && user.role !== "manager" && user.role !== "developer")
    ) return result({ error: "Respuesta de sesión inválida." }, 502);
    const role = "role" in user ? user.role : undefined;
    return result({
      id: user.id, email: user.email, full_name: user.full_name, is_active: user.is_active,
      ...(role === "administrator" || role === "manager" || role === "developer" ? { role } : {}),
    }, 200);
  } catch (cause) {
    if (cause instanceof BackendConfigError) return result({ error: cause.message }, 500);
    return result({ error: "No se puede conectar con el backend." }, 503);
  }
}
