import { NextRequest, NextResponse } from "next/server";
import { backendRequest } from "@/lib/backend";
import { isJwt, PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from "@/lib/session";
import { isVerifier, SSO_VERIFIER_COOKIE } from "@/lib/sso";

function redirectTo(origin: string, path: string): NextResponse {
  const result = new NextResponse(null, {
    status: 303,
    headers: { Location: new URL(path, origin).toString(), "Cache-Control": "no-store" },
  });
  result.cookies.set(SSO_VERIFIER_COOKIE, "", {
    httpOnly: true, secure: process.env.NODE_ENV === "production", sameSite: "lax",
    path: "/api/auth/sso", maxAge: 0,
  });
  return result;
}

export async function GET(request: NextRequest): Promise<Response> {
  const origin = request.nextUrl.origin;
  const code = request.nextUrl.searchParams.get("code") ?? "";
  const verifier = request.cookies.get(SSO_VERIFIER_COOKIE)?.value;
  if (!isJwt(code) || !isVerifier(verifier)) return redirectTo(origin, "/login?sso=error");

  try {
    const response = await backendRequest("/auth/sso/native/exchange", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code, code_verifier: verifier }),
    });
    if (!response.ok) return redirectTo(origin, "/login?sso=error");
    const token: unknown = await response.json().catch(() => null);
    if (
      typeof token !== "object" || token === null ||
      !("token_type" in token) || token.token_type !== "bearer" ||
      !("access_token" in token) || !isJwt(token.access_token)
    ) return redirectTo(origin, "/login?sso=error");

    const result = redirectTo(origin, "/new");
    result.cookies.set(SESSION_COOKIE, token.access_token, {
      httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/",
    });
    result.cookies.set(PASSWORD_CHANGE_COOKIE, "", {
      httpOnly: true, sameSite: "strict", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 0,
    });
    return result;
  } catch (error) {
    console.error("Mobile SSO exchange failed", error instanceof Error ? error.name : "Error");
    return redirectTo(origin, "/login?sso=error");
  }
}
