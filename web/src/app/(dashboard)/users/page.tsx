import { notFound } from 'next/navigation';

import { UsersPanel } from '@/components/users-panel';
import { currentUser } from '@/lib/session';

export default async function UsersPage() {
  const user = await currentUser();
  if (user?.role !== 'administrator') notFound();
  return <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8">
    <h1 className="mb-3 text-3xl font-semibold">Usuarios</h1>
    <p className="mb-8 text-slate-600">Crea cuentas sin contraseña y administra sus permisos.</p>
    <UsersPanel />
  </div>;
}
