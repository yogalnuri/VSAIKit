import { notFound } from 'next/navigation';

import { GroupsPanel } from '@/components/groups-panel';
import { currentUser } from '@/lib/session';

export default async function GroupsPage() {
  const user = await currentUser();
  if (user?.role !== 'administrator' && user?.role !== 'manager') notFound();
  return <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8">
    <h1 className="mb-3 text-3xl font-semibold">Grupos</h1>
    <p className="mb-8 text-slate-600">Administra miembros y recursos autorizados.</p>
    <GroupsPanel administrator={user.role === 'administrator'} />
  </div>;
}
