import "server-only";

export const SESSION_COOKIE = "argos_mobile_session";
export const PASSWORD_CHANGE_COOKIE = "argos_mobile_password_change";

export function isJwt(value: unknown): value is string {
  return typeof value === "string" && value.length <= 4096 &&
    /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value);
}
