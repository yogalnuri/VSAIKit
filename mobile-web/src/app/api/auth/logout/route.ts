import { NextRequest, NextResponse } from "next/server";
import { isSameOrigin } from "@/lib/same-origin";
import { SESSION_COOKIE } from "@/lib/session";

export async function POST(request: NextRequest): Promise<Response> {
  if (!isSameOrigin(request)) {
    return NextResponse.json(
      { error: "Origen no autorizado." }, { status: 403, headers: { "Cache-Control": "no-store" } },
    );
  }
  const response = NextResponse.json({ ok: true }, { headers: { "Cache-Control": "no-store" } });
  response.cookies.set(SESSION_COOKIE, "", {
    httpOnly: true, sameSite: "strict", secure: process.env.NODE_ENV === "production", path: "/", maxAge: 0,
  });
  return response;
}
