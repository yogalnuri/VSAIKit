import 'server-only';

import { cookies } from 'next/headers';
import { cache } from 'react';
import { backendRequest } from '@/lib/backend';

export const SESSION_COOKIE = 'tfm_session';

export type User = {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
};

export const currentUser = cache(async (): Promise<User | null> => {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;

  const response = await backendRequest('/api/v1/auth/me', {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error('Backend could not verify the session');

  const user: unknown = await response.json();
  if (
    typeof user !== 'object' ||
    user === null ||
    !('id' in user) || typeof user.id !== 'string' ||
    !('email' in user) || typeof user.email !== 'string' ||
    !('full_name' in user) || (typeof user.full_name !== 'string' && user.full_name !== null) ||
    !('is_active' in user) || user.is_active !== true
  ) {
    throw new Error('Backend returned an invalid user');
  }
  return {
    id: user.id,
    email: user.email,
    full_name: user.full_name,
    is_active: user.is_active,
  };
});
