'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { message, type Agent, type MCPServer, type Model, type Prompt } from '@/lib/configuration-api';
import { agentConfiguration } from '@/infrastructure/agent-repository';

const roles = ['router', 'knowledge', 'architect', 'developer'];

export function AgentsPanel() {
  const agents = useResource<Agent[]>('/agents');
  const models = useResource<Model[]>('/models');
  const prompts = useResource<Prompt[]>('/prompts');
  const servers = useResource<MCPServer[]>('/mcp-servers');
  const [creating, setCreating] = useState(false);
  const availableRoles = roles.filter((role) => !agents.data?.some((agent) => agent.role === role));
  const error = agents.error || models.error || prompts.error || servers.error;
  if (error) return <Notice error={error} />;
  if (!agents.data || !models.data || !prompts.data || !servers.data) return <p>Cargando agentes...</p>;

  const saved = async () => { setCreating(false); await agents.reload(); };
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-slate-500">Los cambios se aplican cuando el flujo vuelve a cargar la configuración de cada agente.</p>
        <Button onClick={() => setCreating(true)} disabled={creating || availableRoles.length === 0 || !models.data.length || !prompts.data.some((p) => p.is_active)}>Añadir agente</Button>
      </div>
      {creating && <AgentEditor key="new" roleOptions={availableRoles} models={models.data} prompts={prompts.data} servers={servers.data} onSaved={saved} onCancel={() => setCreating(false)} />}
      <div className="grid gap-4 xl:grid-cols-2">
        {agents.data.map((agent) => <AgentEditor key={agent.id} agent={agent} roleOptions={roles.includes(agent.role) ? roles : [...roles, agent.role]} models={models.data!} prompts={prompts.data!} servers={servers.data!} onSaved={saved} />)}
      </div>
      {!agents.data.length && !creating && <p>No hay agentes configurados.</p>}
    </div>
  );
}

function AgentEditor({ agent, roleOptions, models, prompts, servers, onSaved, onCancel }: {
  agent?: Agent; roleOptions: string[]; models: Model[]; prompts: Prompt[]; servers: MCPServer[];
  onSaved: () => Promise<void>; onCancel?: () => void;
}) {
  const activePrompts = prompts.filter((prompt) => prompt.is_active || prompt.id === agent?.prompt_id);
  const [name, setName] = useState(agent?.name ?? '');
  const [role, setRole] = useState(agent?.role ?? roleOptions[0] ?? '');
  const [description, setDescription] = useState(agent?.description ?? '');
  const [model, setModel] = useState(agent?.llm_model_id ?? models[0]?.id ?? '');
  const [prompt, setPrompt] = useState(agent?.prompt_id ?? activePrompts[0]?.id ?? '');
  const [mcpIds, setMcpIds] = useState(agent?.allowed_mcp_ids ?? []);
  const [approval, setApproval] = useState(agent?.requires_approval ?? false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const body = {
        name, role, description: description || null, llm_model_id: model, prompt_id: prompt,
        allowed_mcp_ids: mcpIds, requires_approval: approval,
      };
      await agentConfiguration.save(agent?.id, body, models, prompts);
      setSuccess('Agente guardado.');
      await onSaved();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!agent || !window.confirm(`¿Eliminar "${agent.name}"? Los flujos que requieran su rol no podrán ejecutarse.`)) return;
    setBusy(true); setError('');
    try {
      await agentConfiguration.remove(agent.id);
      await onSaved();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <Card><CardContent><form onSubmit={save} className="space-y-4">
      <h2 className="text-lg font-semibold">{agent?.name ?? 'Nuevo agente'}</h2>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Nombre"><Input required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Rol"><select className={selectClass} value={role} disabled={Boolean(agent)} onChange={(e) => setRole(e.target.value)}>{roleOptions.map((item) => <option key={item} value={item}>{item}</option>)}</select></Field>
      </div>
      <Field label="Descripción"><Textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
      <Field label="Modelo IA"><select className={selectClass} required value={model} onChange={(e) => setModel(e.target.value)}>
        {!models.some((item) => item.id === model) && <option value={model}>Modelo no disponible</option>}
        {models.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></Field>
      <Field label="Prompt activo"><select className={selectClass} required value={prompt} onChange={(e) => setPrompt(e.target.value)}>
        {!activePrompts.some((item) => item.id === prompt) && <option value={prompt}>Selecciona un prompt activo</option>}
        {activePrompts.map((item) => <option key={item.id} value={item.id}>{item.slug} · v{item.version}{item.is_active ? '' : ' · inactivo'}</option>)}
      </select></Field>
      <fieldset className="space-y-2"><legend className="text-sm font-medium">Servidores MCP permitidos</legend>
        {servers.length === 0 && <p className="text-sm text-slate-500">No hay servidores configurados.</p>}
        {servers.map((server) => <label key={server.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={mcpIds.includes(server.id)} onChange={(e) => setMcpIds(e.target.checked ? [...mcpIds, server.id] : mcpIds.filter((id) => id !== server.id))} /> {server.name}{server.is_active ? '' : ' (inactivo)'}</label>)}
        {mcpIds.some((id) => !servers.some((server) => server.id === id)) && (
          <div className="text-sm text-amber-700">Hay servidores asignados que ya no existen. <Button type="button" variant="outline" size="sm" onClick={() => setMcpIds(mcpIds.filter((id) => servers.some((server) => server.id === id)))}>Quitar referencias inexistentes</Button></div>
        )}
      </fieldset>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={approval} onChange={(e) => setApproval(e.target.checked)} /> Requiere aprobación humana</label>
      <Notice error={error}>{success}</Notice>
      <div className="flex gap-2"><Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar agente'}</Button>{agent ? <Button type="button" variant="destructive" disabled={busy} onClick={() => void remove()}>Eliminar</Button> : <Button type="button" variant="outline" onClick={onCancel}>Cancelar</Button>}</div>
    </form></CardContent></Card>
  );
}
