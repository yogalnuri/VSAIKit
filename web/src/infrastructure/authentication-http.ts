import type { AuthenticationPort } from '@/application/authentication';

export const authenticationHttp: AuthenticationPort = {
  async submit(action, data) {
    const response = await fetch(`/api/auth/${action}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
    });
    return { ok: response.ok, body: await response.json() as unknown };
  },
  async logout() {
    const response = await fetch('/api/auth/logout', { method: 'POST' });
    if (!response.ok) throw new Error('Logout failed');
  },
};
