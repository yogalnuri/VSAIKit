import { notFound } from 'next/navigation';

import { SkillsPanel } from '@/components/skills-panel';
import { currentUser } from '@/lib/session';

export default async function SkillsPage() {
  const user = await currentUser();
  if (!user?.role) notFound();
  return <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8">
    <h1 className="mb-3 text-3xl font-semibold">Skills</h1>
    <p className="mb-8 text-slate-600">Consulta y administra paquetes de instrucciones reutilizables.</p>
    <SkillsPanel role={user.role} />
  </div>;
}
