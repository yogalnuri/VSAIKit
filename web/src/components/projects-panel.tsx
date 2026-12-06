'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { MCPToolPicker } from '@/components/mcp-tool-picker';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import type { Project, ProjectAgentAssignment, ProjectAgentEffective, ProjectChanges } from '@/domain/projects';
import { message } from '@/application/configuration';

const empty: ProjectChanges = {
  name: '', description: '', agents: [], prompt_ids: [], skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {},
};

function Choices({ label, items, ids, onChange }: {
  label: string; items: { id: string; name: string }[]; ids: string[]; onChange: (ids: string[]) => void;
}) {
  return <fieldset className="space-y-2 rounded-lg border p-4">
    <legend className="px-1 font-medium">{label}</legend>
    {items.length === 0 && <p className="text-sm text-slate-500">No hay recursos publicados disponibles.</p>}
    <div className="max-h-60 space-y-2 overflow-y-auto">
      {items.map((item) => <label key={item.id} className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={ids.includes(item.id)} onChange={(event) =>
          onChange(event.target.checked ? [...ids, item.id] : ids.filter((id) => id !== item.id))} />
        {item.name}
      </label>)}
      {ids.filter((id) => !items.some((item) => item.id === id)).map((id) => <label key={id} className="flex items-center gap-2 text-sm text-amber-700">
        <input type="checkbox" checked onChange={() => onChange(ids.filter((item) => item !== id))} />
        Recurso no disponible: {id} (desmarca para retirar la asignación)
      </label>)}
    </div>
  </fieldset>;
}

export function ProjectsPanel() {
  const { projectConfiguration } = useServices();
  const projects = useResource({ kind: 'list', resource: 'projects' });
  const agents = useResource({ kind: 'list', resource: 'agents' });
  const prompts = useResource({ kind: 'list', resource: 'prompts' });
  const skills = useResource({ kind: 'list', resource: 'skills' });
  const servers = useResource({ kind: 'list', resource: 'mcp-servers' });
  const [query, setQuery] = useState('');
  const [form, setForm] = useState<ProjectChanges>(empty);
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [effective, setEffective] = useState<ProjectAgentEffective>();
  const resourceError = agents.error || prompts.error || skills.error || servers.error;
  const resourcesLoading = !agents.data || !prompts.data || !skills.data || !servers.data;
  const publishedAgents = agents.data?.filter((agent) => !agent.is_draft) ?? [];
  const publishedPrompts = prompts.data?.filter((prompt) => prompt.is_active && !prompt.is_draft) ?? [];
  const publishedSkills = skills.data?.filter((skill) => skill.is_active && !skill.is_draft) ?? [];
  const projectServers = servers.data?.filter((server) => form.allowed_mcp_ids.includes(server.id)).map((server) => ({
    ...server, enabled_tools_json: server.enabled_tools_json.filter((name) => form.mcp_tools_json[server.id]?.includes(name)),
  })) ?? null;
  const visibleProjects = projects.data?.filter((project) => project.name.toLowerCase().includes(query.trim().toLowerCase()));
  const agentName = (id: string) => agents.data?.find((agent) => agent.id === id)?.name ?? `Agente no disponible: ${id}`;
  const promptName = (id: string) => prompts.data?.find((prompt) => prompt.id === id)?.name ||
    prompts.data?.find((prompt) => prompt.id === id)?.slug || `Prompt no disponible: ${id}`;
  const skillName = (id: string) => skills.data?.find((skill) => skill.id === id)?.title ||
    skills.data?.find((skill) => skill.id === id)?.name || `Skill no disponible: ${id}`;
  const serverName = (id: string) => servers.data?.find((server) => server.id === id)?.name ?? `MCP no disponible: ${id}`;

  function edit(project?: Project) {
    setEditing(project?.id ?? null);
    setForm(project ? structuredClone({
      name: project.name, description: project.description, agents: project.agents,
      prompt_ids: project.prompt_ids, skill_ids: project.skill_ids,
      allowed_mcp_ids: project.allowed_mcp_ids, mcp_tools_json: project.mcp_tools_json,
    }) : structuredClone(empty));
    setError(''); setOpen(true);
  }

  function changeAgent(id: string, changes: Partial<ProjectAgentAssignment>) {
    setForm({ ...form, agents: form.agents.map((agent) => agent.agent_id === id ? { ...agent, ...changes } : agent) });
  }

  function changeMCP(ids: string[], tools: Record<string, string[]>) {
    setForm({ ...form, allowed_mcp_ids: ids, mcp_tools_json: tools,
      agents: form.agents.map((agent) => {
        const kept = agent.allowed_mcp_ids.filter((id) => ids.includes(id));
        return { ...agent, allowed_mcp_ids: kept, mcp_tools_json: Object.fromEntries(kept.map((id) =>
          [id, (agent.mcp_tools_json[id] ?? []).filter((name) => tools[id]?.includes(name))])) };
      }),
    });
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setSuccess('');
    try {
      await projectConfiguration.save(editing, form);
      setOpen(false); setSuccess('Proyecto guardado. Los agentes estándar no se han modificado.');
      await projects.reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function remove(project: Project) {
    if (!window.confirm(`¿Eliminar el proyecto "${project.name}" y sus asignaciones? Los agentes, prompts, skills y MCP estándar no se eliminarán.`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await projectConfiguration.remove(project.id);
      setSuccess('Proyecto eliminado; los recursos estándar se conservan.'); await projects.reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function inspect(projectId: string, agentId: string) {
    setBusy(true); setError('');
    try { setEffective(await projectConfiguration.effectiveAgent(projectId, agentId)); }
    catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-slate-500">Administradores: todos los proyectos. Gestores: sus propios proyectos y recursos autorizados.</p>
      <Button disabled={busy} onClick={() => edit()}>Nuevo proyecto</Button>
    </div>
    <label className="grid gap-2 text-sm font-medium">Buscar por nombre
      <Input type="search" maxLength={200} value={query} onChange={(event) => setQuery(event.target.value)} />
    </label>
    <Notice error={projects.error || resourceError || (!open ? error : '')}>{success}</Notice>
    {!projects.data && !projects.error ? <p role="status">Cargando proyectos...</p> :
      visibleProjects?.length === 0 ? <p>{query.trim() ? 'No hay proyectos que coincidan con la búsqueda.' : 'No hay proyectos creados.'}</p> :
      visibleProjects?.map((project) => <Card key={project.id}><CardContent className="space-y-4">
        <h2 className="text-xl font-semibold">{project.name}</h2>
        <p className="whitespace-pre-wrap text-sm text-slate-600">{project.description}</p>
        <div className="flex flex-wrap gap-2">
          <Badge variant="secondary">{project.agents.length} agentes</Badge>
          <Badge variant="secondary">{project.prompt_ids.length} prompts</Badge>
          <Badge variant="secondary">{project.skill_ids.length} skills</Badge>
          <Badge variant="secondary">{project.allowed_mcp_ids.length} MCP</Badge>
        </div>
        {project.agents.map((agent) => <div key={agent.agent_id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-3">
          <span className="text-sm">{agentName(agent.agent_id)} · {agent.skill_ids.length} skills y {agent.allowed_mcp_ids.length} MCP adicionales</span>
          <Button size="sm" variant="outline" disabled={busy || resourcesLoading || Boolean(resourceError)}
            onClick={() => void inspect(project.id, agent.agent_id)}>Ver configuración efectiva</Button>
        </div>)}
        <div className="flex gap-2">
          <Button variant="outline" disabled={busy} onClick={() => edit(project)}>Modificar</Button>
          <Button variant="destructive" disabled={busy} onClick={() => void remove(project)}>Eliminar</Button>
        </div>
      </CardContent></Card>)}
    <Dialog open={open} onOpenChange={(value) => { if (!busy) setOpen(value); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader><DialogTitle>{editing ? 'Modificar proyecto' : 'Nuevo proyecto'}</DialogTitle>
          <DialogDescription>Las asignaciones son propias de este proyecto. Añadir MCP o skills a un agente aquí no modifica su plantilla estándar ni sus versiones.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-5">
          <fieldset disabled={busy || resourcesLoading || Boolean(resourceError)} className="space-y-5">
            <Field label="Nombre"><Input required maxLength={200} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
            <Field label="Descripción"><Textarea maxLength={10000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
            <Choices label="Agentes del proyecto" items={publishedAgents} ids={form.agents.map((agent) => agent.agent_id)}
              onChange={(ids) => setForm({ ...form, agents: ids.map((id) => form.agents.find((agent) => agent.agent_id === id) ?? {
                agent_id: id, prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {},
              }) })} />
            <Choices label="Prompts del proyecto" items={publishedPrompts.map((prompt) => ({ id: prompt.id, name: prompt.name || prompt.slug }))}
              ids={form.prompt_ids} onChange={(ids) => setForm({ ...form, prompt_ids: ids,
                agents: form.agents.map((agent) => ({ ...agent, prompt_id: agent.prompt_id && ids.includes(agent.prompt_id) ? agent.prompt_id : null })),
              })} />
            <Choices label="Skills del proyecto" items={publishedSkills.map((skill) => ({ id: skill.id, name: skill.title || skill.name }))}
              ids={form.skill_ids} onChange={(ids) => setForm({ ...form, skill_ids: ids,
                agents: form.agents.map((agent) => ({ ...agent, skill_ids: agent.skill_ids.filter((id) => ids.includes(id)) })),
              })} />
            <section className="space-y-3"><h3 className="font-semibold">MCP disponibles para este proyecto</h3>
              <MCPToolPicker servers={servers.data} ids={form.allowed_mcp_ids} tools={form.mcp_tools_json} onChange={changeMCP} />
              <p className="text-xs text-slate-500">No se conceden automáticamente a los agentes. Al retirar un recurso del proyecto se retiran también sus asignaciones específicas a los agentes.</p>
            </section>
            {form.agents.map((assignment) => {
              const standard = agents.data?.find((agent) => agent.id === assignment.agent_id);
              return <section key={assignment.agent_id} className="space-y-4 rounded-lg border bg-slate-50 p-4">
                <h3 className="font-semibold">{agentName(assignment.agent_id)} · configuración en este proyecto</h3>
                <p className="text-xs text-slate-500">Hereda el modelo, las skills y las tools estándar. Aquí puedes añadir skills y MCP/tools exclusivamente para este proyecto.</p>
                {standard && <p className="text-xs text-slate-600">MCP estándar (solo lectura): {standard.allowed_mcp_ids.map(serverName).join(', ') || 'Ninguno'}</p>}
                <Field label="Prompt para este proyecto"><select className={selectClass} value={assignment.prompt_id ?? ''}
                  onChange={(event) => changeAgent(assignment.agent_id, { prompt_id: event.target.value || null })}>
                  <option value="">Heredar prompt estándar{standard?.prompt_id ? `: ${promptName(standard.prompt_id)}` : ''}</option>
                  {publishedPrompts.filter((prompt) => form.prompt_ids.includes(prompt.id)).map((prompt) =>
                    <option key={prompt.id} value={prompt.id}>{prompt.name || prompt.slug}</option>)}
                  {assignment.prompt_id && !publishedPrompts.some((prompt) => prompt.id === assignment.prompt_id) &&
                    <option value={assignment.prompt_id}>Prompt no disponible: {assignment.prompt_id}</option>}
                </select></Field>
                <Choices label="Skills adicionales para este agente" items={publishedSkills.filter((skill) => form.skill_ids.includes(skill.id))
                  .map((skill) => ({ id: skill.id, name: skill.title || skill.name }))} ids={assignment.skill_ids}
                  onChange={(ids) => changeAgent(assignment.agent_id, { skill_ids: ids })} />
                <MCPToolPicker servers={projectServers} ids={assignment.allowed_mcp_ids} tools={assignment.mcp_tools_json}
                  onChange={(ids, tools) => changeAgent(assignment.agent_id, { allowed_mcp_ids: ids, mcp_tools_json: tools })} />
                <p className="text-xs text-slate-500">Solo puedes añadir tools habilitadas para el proyecto. Las skills no amplían permisos: selecciona los MCP/tools que necesitan.</p>
              </section>;
            })}
          </fieldset>
          {resourcesLoading && !resourceError && <p role="status">Cargando recursos autorizados...</p>}
          <Notice error={resourceError || error} />
          <div className="flex gap-2">
            <Button type="submit" disabled={busy || resourcesLoading || Boolean(resourceError)}>{busy ? 'Guardando...' : 'Guardar proyecto'}</Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => setOpen(false)}>Cancelar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
    <Dialog open={Boolean(effective)} onOpenChange={(value) => { if (!value) setEffective(undefined); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>{effective && agentName(effective.agent_id)}</DialogTitle>
          <DialogDescription>Configuración estándar más las asignaciones de este proyecto. Esta consulta no ejecuta IA ni conecta con MCP.</DialogDescription></DialogHeader>
        {effective && <div className="space-y-4">
          <p className="text-sm">Prompt: {effective.prompt_id ? promptName(effective.prompt_id) : 'Sin prompt'}</p>
          <section><h3 className="font-semibold">Skills efectivas</h3>
            {effective.skill_ids.length ? <ul className="list-inside list-disc text-sm">{effective.skill_ids.map((id) => <li key={id}>{skillName(id)}</li>)}</ul> : <p className="text-sm">Ninguna</p>}
          </section>
          <section className="space-y-3"><h3 className="font-semibold">MCP y tools efectivas</h3>
            {effective.allowed_mcp_ids.length === 0 && <p className="text-sm">Ninguno</p>}
            {effective.allowed_mcp_ids.map((id) => <div key={id} className="space-y-2 rounded border p-3">
              <p className="text-sm font-medium">{serverName(id)}</p>
              <div className="flex flex-wrap gap-2">{effective.mcp_tools_json[id].map((name) => <Badge key={name} variant="secondary">{name}</Badge>)}</div>
            </div>)}
          </section>
        </div>}
      </DialogContent>
    </Dialog>
  </div>;
}
