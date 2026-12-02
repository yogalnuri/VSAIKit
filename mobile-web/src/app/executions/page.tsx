'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useControlPlane } from '@/presentation/providers';
import { Shell } from '@/presentation/shell';

export default function Executions() {
  const controlPlane = useControlPlane();
  const executions = useQuery({ queryKey: ['executions'], queryFn: () => controlPlane.listExecutions() });
  return <Shell title="Actividad">
    <button className="button-secondary w-full" onClick={() => void executions.refetch()}>Actualizar</button>
    {executions.isPending && <p role="status">Cargando actividad…</p>}
    {executions.error && <p role="alert" className="text-red-300">{executions.error.message}</p>}
    {executions.data?.length === 0 && <p>No hay ejecuciones todavía.</p>}
    {executions.data?.map((item) => <Link key={item.id} href={`/executions/${item.id}`} className="card block min-h-12">
      <div className="flex items-start justify-between gap-3">
        <p className="line-clamp-3 break-words font-semibold">{item.input_ticket}</p>
        <span className="rounded-full bg-slate-700 px-2 py-1 text-xs">{item.status}</span>
      </div>
      <p className="mt-2 text-xs text-slate-400">{new Date(item.created_at).toLocaleString()} · {item.total_tokens} tokens · ${item.estimated_cost_usd.toFixed(4)}</p>
    </Link>)}
  </Shell>;
}
