import "server-only";
import { createHash, randomBytes } from "node:crypto";

export const SSO_VERIFIER_COOKIE = "argos_mobile_sso_verifier";
export const SSO_PROVIDER_PATTERN = /^[a-z0-9][a-z0-9_-]{0,31}$/;

export function createPkcePair(): { verifier: string; challenge: string } {
  const verifier = randomBytes(32).toString("base64url");
  return { verifier, challenge: createHash("sha256").update(verifier).digest("base64url") };
}

export function isVerifier(value: unknown): value is string {
  return typeof value === "string" && /^[A-Za-z0-9_-]{43,128}$/.test(value);
}

// The backend accepts native return URIs only on explicit-port loopback hosts.
export function isLoopbackOrigin(origin: string): boolean {
  const url = new URL(origin);
  return url.protocol === "http:" && ["localhost", "127.0.0.1"].includes(url.hostname) && url.port !== "";
}
