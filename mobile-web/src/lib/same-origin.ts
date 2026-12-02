import type { NextRequest } from "next/server";

// The deployment's reverse proxy must overwrite Host and X-Forwarded-Proto.
export function isSameOrigin(request: NextRequest): boolean {
  const host = request.headers.get("host");
  const protocol = request.headers.get("x-forwarded-proto")?.split(",")[0].trim()
    ?? request.nextUrl.protocol.slice(0, -1);
  const fetchSite = request.headers.get("sec-fetch-site");
  return Boolean(
    host && (protocol === "http" || protocol === "https") &&
    (!fetchSite || fetchSite === "same-origin") &&
    request.headers.get("origin") === `${protocol}://${host}`,
  );
}
