import 'server-only';

import { backendRequest } from '@/lib/backend';
import type { SsoProvider } from '@/domain/sso';

export function ssoFailureDestination(mode: string | undefined) {
  if (mode === 'link') return '/account?sso=error';
  return mode === 'activate' ? '/activate?sso=error' : '/login?sso=error';
}

export async function ssoProviders(token?: string): Promise<SsoProvider[]> {
  const response = await backendRequest(`/api/v1/auth/sso/${token ? 'bindings' : 'providers'}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!response.ok) throw new Error('SSO providers unavailable');
  const data: unknown = await response.json();
  if (!Array.isArray(data) || !data.every((item: unknown) =>
    typeof item === 'object' && item !== null &&
    'id' in item && typeof item.id === 'string' && /^[a-z0-9][a-z0-9_-]{0,31}$/.test(item.id) &&
    'name' in item && typeof item.name === 'string' &&
    (!token || ('linked' in item && typeof item.linked === 'boolean'))
  )) throw new Error('Invalid SSO provider response');
  return data;
}
