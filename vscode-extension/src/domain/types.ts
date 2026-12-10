export interface SsoProvider {
  id: string;
  name: string;
}

export type LoginStep = 'password' | 'activation' | 'initial_administrator';
export type LoginResult =
  { kind: 'access'; token: string } | { kind: 'password_change'; token: string };

export function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}
