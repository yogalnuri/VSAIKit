import { notFound } from 'next/navigation';

import { PasswordForm } from '@/components/password-form';
import { currentUser } from '@/lib/session';

export default async function AccountPage() {
  const user = await currentUser();
  if (!user?.role) notFound();
  return <div className="mx-auto max-w-xl p-8">
    <h1 className="mb-6 text-3xl font-semibold">Cambiar contraseña</h1>
    <PasswordForm />
  </div>;
}
