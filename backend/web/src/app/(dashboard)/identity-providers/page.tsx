import { notFound } from 'next/navigation';

import { IdentityProvidersPanel } from '@/components/identity-providers-panel';
import { currentUser } from '@/lib/session';

export default async function IdentityProvidersPage() {
  const user = await currentUser();
  if (user?.role !== 'administrator') notFound();
  return <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8">
    <h1 className="mb-3 text-3xl font-semibold">Proveedores de identidad</h1>
    <p className="mb-8 text-slate-600">Gestiona proveedores OpenID Connect como Microsoft Entra ID, Keycloak u Okta.</p>
    <IdentityProvidersPanel />
  </div>;
}
