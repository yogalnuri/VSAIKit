import { notFound } from 'next/navigation';

import { PasswordForm } from '@/components/password-form';
import { SsoProviders } from '@/components/sso-providers';
import { cookies } from 'next/headers';
import { currentUser, SESSION_COOKIE } from '@/lib/session';
import { ssoProviders } from '@/lib/sso';
import type { SsoProvider } from '@/domain/sso';

export default async function AccountPage({ searchParams }: { searchParams: Promise<{ sso?: string }> }) {
  const user = await currentUser();
  if (!user?.role) notFound();
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  let providers: SsoProvider[] = [];
  let unavailable = false;
  if (token) {
    try { providers = await ssoProviders(token); }
    catch { unavailable = true; }
  }
  const { sso } = await searchParams;
  return <div className="mx-auto max-w-xl p-8">
    <h1 className="mb-6 text-3xl font-semibold">Cambiar contraseña</h1>
    <PasswordForm />
    {sso === 'linked' && <p role="status" className="mt-4">Cuenta vinculada correctamente.</p>}
    {(sso === 'error' || unavailable) && <p role="alert" className="mt-4 text-red-700">
      No se pudo gestionar el inicio de sesión único.
    </p>}
    <SsoProviders providers={providers} mode="link" />
  </div>;
}
