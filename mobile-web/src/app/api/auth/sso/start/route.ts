import { NextRequest, NextResponse } from "next/server";
import { backendRequest } from "@/lib/backend";
import { createPkcePair, isLoopbackOrigin, SSO_PROVIDER_PATTERN, SSO_VERIFIER_COOKIE } from "@/lib/sso";

function failure(origin: string): NextResponse {
  return new NextResponse(null, {
    status: 303,
    headers: { Location: new URL("/login?sso=error", origin).toString(), "Cache-Control": "no-store" },
  });
}

export async function GET(request: NextRequest): Promise<Response> {
  const origin = request.nextUrl.origin;
  const provider = request.nextUrl.searchParams.get("provider") ?? "";
  if (!SSO_PROVIDER_PATTERN.test(provider) || !isLoopbackOrigin(origin)) return failure(origin);

  const { verifier, challenge } = createPkcePair();
  try {
    const response = await backendRequest("/auth/sso/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider,
        mode: "login",
        client: "native",
        code_challenge: challenge,
        return_uri: `${origin}/api/auth/sso/return`,
      }),
    });
    if (!response.ok) throw new Error(`SSO start returned ${response.status}`);
    const data: unknown = await response.json();
    if (typeof data !== "object" || data === null || !("authorization_url" in data) ||
        typeof data.authorization_url !== "string") throw new Error("Invalid SSO start");
    const destination = new URL(data.authorization_url);
    if (destination.protocol !== "https:" || destination.username || destination.password) {
      throw new Error("Invalid SSO destination");
    }
    const result = NextResponse.redirect(destination, 303);
    result.headers.set("Cache-Control", "no-store");
    result.cookies.set(SSO_VERIFIER_COOKIE, verifier, {
      httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax",
      path: "/api/auth/sso", maxAge: 300,
    });
    return result;
  } catch (error) {
    console.error("Mobile SSO start failed", error instanceof Error ? error.name : "Error");
    return failure(origin);
  }
}
