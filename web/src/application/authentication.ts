export type AuthAction = 'identify' | 'login' | 'activate' | 'initial-administrator' | 'password';
export interface AuthenticationPort {
  submit(action: AuthAction, data: Record<string, string | undefined>): Promise<{ ok: boolean; body: unknown }>;
  logout(): Promise<void>;
}
