'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useControlPlane, useStream } from '@/presentation/providers';
import { Shell } from '@/presentation/shell';
import { PasswordForm } from '@/presentation/password-form';

export default function Settings() {
  const client = useQueryClient();
  const router = useRouter();
  const controlPlane = useControlPlane();
  const stream = useStream();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => controlPlane.listAgents() });
  const models = useQuery({ queryKey: ['models'], queryFn: () => controlPlane.listModels() });
  const canChangePassword = useQuery({ queryKey: ['password-capability'], queryFn: () => controlPlane.canChangePassword(), retry: false });
  const assign = useMutation({
    mutationFn: ({ agent, model }: { agent: string; model: string }) => controlPlane.assignModel(agent, model),
    onSuccess: () => client.invalidateQueries({ queryKey: ['agents'] }),
  });
  const logout = useMutation({
    mutationFn: () => controlPlane.logout(),
    onSuccess: () => { client.clear(); router.replace('/login'); },
  });
  return <Shell title="Ajustes">
    <h2 className="text-lg font-semibold">Modelos por agente</h2>
    <p className="text-sm text-slate-300">El cambio modifica la configuración compartida para futuras llamadas.</p>
    {(agents.isPending || models.isPending) && <output>Cargando configuración…</output>}
    {(agents.error || models.error || assign.error || logout.error || canChangePassword.error) && <p role="alert" className="text-red-300">
      {(agents.error || models.error || assign.error || logout.error || canChangePassword.error)?.message}
    </p>}
    {agents.data?.map((agent) => <div key={agent.id} className="card">
      <label className="field">{agent.name} · {agent.role}
        <select value={agent.llm_model_id} disabled={assign.isPending} onChange={(event) => assign.mutate({ agent: agent.id, model: event.target.value })}>
          {!models.data?.some((model) => model.id === agent.llm_model_id) && <option value={agent.llm_model_id}>Modelo no disponible</option>}
          {models.data?.map((model) => <option key={model.id} value={model.id}>{model.name} ({model.provider})</option>)}
        </select>
      </label>
    </div>)}
    {canChangePassword.data && <PasswordForm disabled={stream.busy}
      onChanged={() => { client.clear(); router.replace('/login'); }} />}
    {stream.busy && <p className="text-sm">Espera a que termine el paso actual antes de cerrar sesión.</p>}
    <button className="button-secondary w-full" disabled={logout.isPending || stream.busy} onClick={() => logout.mutate()}>Cerrar sesión</button>
    <p className="text-xs text-slate-400">Cerrar sesión elimina la cookie local; el token sigue válido hasta su vencimiento.</p>
  </Shell>;
}
