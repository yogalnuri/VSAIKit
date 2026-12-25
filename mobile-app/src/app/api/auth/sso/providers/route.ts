import { NextResponse } from "next/server";
import { backendRequest } from "@/lib/backend";
import { SSO_PROVIDER_PATTERN } from "@/lib/sso";

type Provider = { id: string; name: string };

function isProvider(value: unknown): value is Provider {
  return typeof value === "object" && value !== null &&
    "id" in value && typeof value.id === "string" && SSO_PROVIDER_PATTERN.test(value.id) &&
    "name" in value && typeof value.name === "string" && value.name.length <= 64;
}

export async function GET(): Promise<Response> {
  try {
    const response = await backendRequest("/auth/sso/providers", { method: "GET" });
    if (!response.ok) throw new Error(`SSO providers returned ${response.status}`);
    const data: unknown = await response.json();
    if (!Array.isArray(data)) throw new Error("Invalid SSO providers");
    const providers = data.filter(isProvider).slice(0, 20).map(({ id, name }) => ({ id, name }));
    return NextResponse.json(providers, { headers: { "Cache-Control": "no-store" } });
  } catch (error) {
    console.error("Mobile SSO providers failed", error instanceof Error ? error.name : "Error");
    return NextResponse.json({ error: "No se pudieron cargar los proveedores de inicio de sesión único." },
      { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
