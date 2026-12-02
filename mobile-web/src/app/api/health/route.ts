import { NextResponse } from "next/server";
import { BackendConfigError, backendRequest } from "@/lib/backend";

function result(data: object, status: number): NextResponse {
  return NextResponse.json(data, { status, headers: { "Cache-Control": "no-store" } });
}

export async function GET(): Promise<Response> {
  try {
    const response = await backendRequest("/health", { method: "GET" });
    if (!response.ok) return result({ error: "Backend no disponible." }, 503);
    const health: unknown = await response.json().catch(() => null);
    if (
      typeof health !== "object" || health === null ||
      !("status" in health) || health.status !== "ok" ||
      !("database" in health) || health.database !== "ok"
    ) return result({ error: "Respuesta de salud inválida." }, 502);
    return result({ status: "ok", database: "ok" }, 200);
  } catch (cause) {
    if (cause instanceof BackendConfigError) return result({ error: cause.message }, 500);
    return result({ error: "No se puede conectar con el backend." }, 503);
  }
}
