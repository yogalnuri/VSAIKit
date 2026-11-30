import { notFound, redirect } from 'next/navigation';
import { ArrowUpRight, Construction } from 'lucide-react';

import { Badge } from '@/components/ui/badge';
import { Card, CardContent } from '@/components/ui/card';
import { BackendUnavailable } from '@/components/backend-unavailable';
import { sections } from '@/lib/navigation';
import { currentUser, type User } from '@/lib/session';

export default async function SectionPage({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  const current = sections.find((item) => item.path === `/${section}`);
  if (!current) notFound();
  let user: User | null;
  try {
    user = await currentUser();
  } catch (error) {
    console.error('Unable to verify backend session', error instanceof Error ? error.name : 'Error');
    return <BackendUnavailable />;
  }
  if (!user) redirect('/login');
  const Icon = current.icon;
  return (
    <div className="mx-auto max-w-6xl px-5 py-8 sm:px-8 lg:px-12 lg:py-12">
      <div className="mb-10 flex items-center justify-between border-b border-slate-200 pb-6">
        <p className="text-sm font-medium text-slate-500">Espacio de trabajo <span className="px-2">/</span> {current.label}</p>
        <Badge variant="outline" className="border-indigo-200 bg-indigo-50 text-indigo-700">Fase 3</Badge>
      </div>
      <div className="flex items-start gap-4">
        <div className="rounded-xl bg-indigo-100 p-3 text-indigo-700"><Icon className="size-6" /></div>
        <div>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-950">{current.label}</h1>
          <p className="mt-2 text-slate-600">{current.description}</p>
        </div>
      </div>
      <Card className="mt-10 border-dashed border-slate-300 bg-white">
        <CardContent className="flex flex-col items-center px-6 py-14 text-center">
          <div className="rounded-full bg-slate-100 p-3 text-slate-500"><Construction className="size-6" /></div>
          <h2 className="mt-4 text-lg font-semibold">Disponible en una próxima tarea</h2>
          <p className="mt-2 max-w-md text-sm leading-6 text-slate-500">
            Esta sección forma parte del panel. Su funcionalidad se implementará en las siguientes tareas del plan.
          </p>
          <span className="mt-5 flex items-center gap-1 text-xs font-medium text-indigo-700">
            AI Delivery Control Plane <ArrowUpRight className="size-3" />
          </span>
        </CardContent>
      </Card>
    </div>
  );
}
