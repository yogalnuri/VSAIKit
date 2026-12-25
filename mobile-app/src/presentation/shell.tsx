'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { Activity, BookOpen, PlusCircle, Settings } from 'lucide-react';
import { useControlPlane } from './providers';

const links = [
  ['/new', 'Nuevo', PlusCircle], ['/executions', 'Actividad', Activity],
  ['/knowledge', 'Knowledge', BookOpen], ['/settings', 'Ajustes', Settings],
] as const;

function QuickModel() {
  const controlPlane = useControlPlane();
  const client = useQueryClient();
  const [selected, setSelected] = useState('');
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => controlPlane.listAgents() });
  const models = useQuery({ queryKey: ['models'], queryFn: () => controlPlane.listModels() });
  const assign = useMutation({
    mutationFn: ({ agent, model }: { agent: string; model: string }) => controlPlane.assignModel(agent, model),
    onSuccess: () => client.invalidateQueries({ queryKey: ['agents'] }),
  });
  const agent = agents.data?.find((item) => item.id === selected) ?? agents.data?.[0];
  return <details className="mt-2 text-sm">
    <summary className="min-h-11 cursor-pointer py-3 text-cyan-300">Configuración rápida de modelo</summary>
    <div className="grid gap-3 pb-3">
      <p className="text-xs text-slate-400">El cambio se guarda para todos los usuarios.</p>
      {(agents.error || models.error || assign.error) && <p role="alert" className="text-red-300">{(agents.error || models.error || assign.error)?.message}</p>}
      <label className="field"><span>Agente</span>
        <select value={agent?.id ?? ''} disabled={!agent} onChange={(event) => setSelected(event.target.value)}>
          {!agent && <option value="">Cargando…</option>}
          {agents.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      <label className="field"><span>Modelo</span>
        <select value={agent?.llm_model_id ?? ''} disabled={!agent || !models.data || assign.isPending}
          onChange={(event) => { if (agent) assign.mutate({ agent: agent.id, model: event.target.value }); }}>
          {!agent && <option value="">Cargando…</option>}
          {agent && !models.data?.some((item) => item.id === agent.llm_model_id) && <option value={agent.llm_model_id}>Modelo no disponible</option>}
          {models.data?.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
    </div>
  </details>;
}

export function Shell({ title, children }: Readonly<{ title: string; children: React.ReactNode }>) {
  const router = useRouter();
  const path = usePathname();
  const controlPlane = useControlPlane();
  const session = useQuery({ queryKey: ['session'], queryFn: () => controlPlane.session(), retry: false });
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => controlPlane.health(),
    refetchInterval: 30000,
    retry: false,
  });
  const executions = useQuery({
    queryKey: ['executions'], queryFn: () => controlPlane.listExecutions(),
    enabled: session.data === true,
  });
  useEffect(() => { if (session.data === false) router.replace('/login'); }, [session.data, router]);

  if (session.isPending || session.data === false) return <main className="p-6">Comprobando sesión…</main>;
  if (session.error) return <main className="p-6" role="alert">{session.error.message} <button className="button" onClick={() => void session.refetch()}>Reintentar</button></main>;
  const pending = executions.data?.filter((item) => item.status === 'waiting_approval').length ?? 0;
  const healthStatus = health.data ? '🟢 Conectado' : '🔴 Sin conexión';
  return (
    <div className="mx-auto min-h-dvh max-w-2xl pb-28">
      <header className="sticky top-0 z-10 border-b border-slate-700 bg-slate-950/95 px-4 py-3">
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-xl font-bold">{title}</h1>
          <output className="text-xs">{health.isPending ? 'Conectando…' : healthStatus}</output>
        </div>
        <QuickModel />
      </header>
      <main className="space-y-4 p-4">{children}</main>
      <nav aria-label="Navegación principal" className="fixed inset-x-0 bottom-0 z-20 border-t border-slate-700 bg-slate-950 pb-[env(safe-area-inset-bottom)]">
        <div className="mx-auto grid max-w-2xl grid-cols-4">
          {links.map(([href, label, Icon]) => <Link key={href} href={href} aria-current={path === href || path.startsWith(`${href}/`) ? 'page' : undefined}
            className="flex min-h-14 flex-col items-center justify-center gap-1 px-1 text-center text-xs aria-[current=page]:font-bold aria-[current=page]:text-cyan-300">
            <Icon aria-hidden="true" size={18} />
            <span>{label}{href === '/executions' && pending > 0 ? ` (${pending})` : ''}</span>
          </Link>)}
        </div>
      </nav>
    </div>
  );
}
