import "server-only";

export const SESSION_COOKIE = "tfm_mobile_session";

export function isJwt(value: unknown): value is string {
  return typeof value === "string" && value.length <= 4096 &&
    /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value);
}
