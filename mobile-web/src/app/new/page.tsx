'use client';

import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import type { ExecutionOptions } from '@/domain/types';
import { Shell } from '@/presentation/shell';
import { useControlPlane, useStream } from '@/presentation/providers';

export default function NewExecution() {
  const [ticket, setTicket] = useState('');
  const [workflowType, setWorkflowType] = useState<ExecutionOptions['workflowType']>('auto');
  const [modelId, setModelId] = useState('');
  const [mcpIds, setMcpIds] = useState<string[] | null>(null);
  const [projectId, setProjectId] = useState('');
  const router = useRouter();
  const stream = useStream();
  const controlPlane = useControlPlane();
  const projects = useQuery({ queryKey: ['projects'], queryFn: () => controlPlane.listAccessibleProjects() });
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => controlPlane.listAgents() });
  const models = useQuery({ queryKey: ['models'], queryFn: () => controlPlane.listModels() });
  const servers = useQuery({ queryKey: ['mcp'], queryFn: () => controlPlane.listMCPServers() });
  const knowledge = agents.data?.find((agent) => agent.role === 'knowledge');
  const available = servers.data?.filter((server) => server.is_active && knowledge?.allowed_mcp_ids.includes(server.id)) ?? [];
  return <Shell title="Nueva incidencia">
    <form className="card space-y-4" onSubmit={(event) => {
      event.preventDefault();
      void stream.start(ticket, {
        workflowType, modelId: modelId || undefined, mcpServerIds: mcpIds ?? undefined, projectId: projectId || undefined,
      }, (id) => router.push(`/executions/${encodeURIComponent(id)}`));
    }}>
      <label className="field"><span>Proyecto</span>
        <select value={projectId} onChange={(event) => setProjectId(event.target.value)} disabled={projects.isPending || !!projects.error}>
          <option value="">Sin proyecto</option>
          {projects.data?.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
        </select>
        {projects.error && <p role="alert" className="text-red-300">No se pudieron cargar tus proyectos.</p>}
      </label>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Tipo de flujo</legend>
        <div className="grid grid-cols-2 gap-2">
          {([
            ['auto', 'Auto'], ['incidencia', 'Incidencia'],
            ['requerimiento', 'Requerimiento'], ['consulta', 'Consulta'],
          ] as const).map(([value, label]) => <label key={value} className="flex min-h-12 items-center gap-2 rounded-xl border border-slate-600 px-3">
            <input type="radio" name="workflow" value={value} checked={workflowType === value} onChange={() => setWorkflowType(value)} />{label}
          </label>)}
        </div>
      </fieldset>
      <label className="field"><span>Describe tu solicitud</span>
        <textarea rows={7} maxLength={50000} required value={ticket} className="max-h-96" onChange={(event) => {
          setTicket(event.target.value);
          event.target.style.height = 'auto';
          event.target.style.height = `${event.target.scrollHeight}px`;
        }} />
      </label>
      <details>
        <summary className="min-h-12 cursor-pointer py-3 font-semibold">Configuración avanzada</summary>
        <div className="space-y-3">
          <p className="text-sm text-slate-300">Estas opciones se aplican solo a esta ejecución; no cambian la configuración compartida.</p>
          {(agents.error || models.error || servers.error) && <p role="alert" className="text-red-300">No se pudo cargar la configuración avanzada. Reintenta más tarde.</p>}
          <label className="field"><span>Modelo para esta ejecución</span>
            <select value={modelId} onChange={(event) => setModelId(event.target.value)} disabled={models.isPending || !!models.error}>
              <option value="">Usar modelo configurado por agente</option>
              {models.data?.map((model) => <option key={model.id} value={model.id}>{model.name} ({model.provider})</option>)}
            </select>
          </label>
          <fieldset>
            <legend className="text-sm font-medium">Servidores MCP autorizados para Knowledge</legend>
            <p className="my-2 text-xs text-slate-400">Solo puedes desactivar o volver a activar servidores ya autorizados; no se amplían los permisos del agente.</p>
            {(servers.isPending || agents.isPending) && <p>Cargando servidores…</p>}
            {!servers.isPending && !agents.isPending && available.length === 0 && <p>No hay servidores activos autorizados.</p>}
            {!servers.isPending && !agents.isPending && available.map((server) => {
              const checked = mcpIds === null || mcpIds.includes(server.id);
              return <label key={server.id} className="flex min-h-12 items-center gap-3">
                <input type="checkbox" checked={checked} onChange={(event) => {
                  const current = mcpIds ?? available.map((item) => item.id);
                  setMcpIds(event.target.checked ? [...current, server.id] : current.filter((id) => id !== server.id));
                }} />
                {server.name}
              </label>;
            })}
            {mcpIds !== null && <button type="button" className="button-secondary" onClick={() => setMcpIds(null)}>Usar configuración del agente</button>}
          </fieldset>
        </div>
      </details>
      {stream.error && <p role="alert" className="text-red-300">{stream.error}</p>}
      <button type="submit" className="button w-full" disabled={stream.busy || !ticket.trim()}>Ejecutar agentes</button>
    </form>
  </Shell>;
}
