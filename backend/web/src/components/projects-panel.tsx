'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';
import Link from 'next/link';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { MCPToolPicker } from '@/components/mcp-tool-picker';
import { ProjectWorkflows } from '@/components/project-workflows';
import { RagPublishPrompt } from '@/components/rag-publish-prompt';
import { PublicationControls } from '@/components/publication-controls';
import { PublicationBadge } from '@/components/publication-badge';
import { BulkSelection } from '@/components/bulk-selection';
import { deleteMultiple } from '@/application/bulk-delete';
import { DraftSavedError } from '@/application/publication-save';
import { ResourceCombo as Choices } from '@/components/resource-combo';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import type { Project, ProjectAgentAssignment, ProjectAgentEffective, ProjectChanges } from '@/domain/projects';
import { message, type ProjectAssignments } from '@/application/configuration';

const empty: ProjectChanges = {
  name: '', description: '', response_output_dir: '', system_prompt_id: null, agents: [], prompt_ids: [], skill_ids: [], provider_kinds: [], allowed_mcp_ids: [], mcp_tools_json: {},
};

const DEFAULT_TEMPERATURE = 0.2;
const DEFAULT_MAX_TOKENS = 4096;

export function ProjectsPanel() {
  const { configuration, projectConfiguration } = useServices();
  const projects = useResource({ kind: 'list', resource: 'projects' });
  const users = useResource({ kind: 'list', resource: 'users' });
  const groups = useResource({ kind: 'list', resource: 'groups' });
  const agents = useResource({ kind: 'list', resource: 'agents' });
  const prompts = useResource({ kind: 'list', resource: 'prompts' });
  const skills = useResource({ kind: 'list', resource: 'skills' });
  const providers = useResource({ kind: 'list', resource: 'llm-providers' });
  const servers = useResource({ kind: 'list', resource: 'mcp-servers' });
  const rags = useResource({ kind: 'list', resource: 'rags' });
  const [query, setQuery] = useState('');
  const [ragId, setRagId] = useState('');
  const [initialRagId, setInitialRagId] = useState('');
  const [form, setForm] = useState<ProjectChanges>(empty);
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [effective, setEffective] = useState<ProjectAgentEffective>();
  const [assigning, setAssigning] = useState<Project>();
  const [workflowProject, setWorkflowProject] = useState<Project>();
  const [assignments, setAssignments] = useState<ProjectAssignments>();
  const [assignError, setAssignError] = useState('');
  const [draftRevision, setDraftRevision] = useState<number>();
  const [publicationRefresh, setPublicationRefresh] = useState(0);
  const [ragPromptProject, setRagPromptProject] = useState<Project>();
  const [publishedVersion, setPublishedVersion] = useState<number>();
  const [selected, setSelected] = useState<string[]>([]);
  const resourceError = agents.error || prompts.error || skills.error || providers.error || servers.error;
  const resourcesLoading = !agents.data || !prompts.data || !skills.data || !providers.data || !servers.data;
  const publishedAgents = agents.data?.filter((agent) => !agent.is_draft) ?? [];
  const publishedPrompts = prompts.data?.filter((prompt) => prompt.is_active && !prompt.is_draft) ?? [];
  const publishedSkills = skills.data?.filter((skill) => skill.is_active && !skill.is_draft) ?? [];
  const enabledProviders = providers.data?.filter((provider) => provider.enabled) ?? [];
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
  const ragOf = (projectId: string) => rags.data?.find((rag) => rag.project_ids.includes(projectId));

  async function edit(project?: Project) {
    setBusy(true); setError(''); setDraftRevision(undefined); setPublishedVersion(undefined);
    try {
      const publication = project ? await configuration.publication('projects', project.id) : undefined;
      const working = publication?.snapshot ?? project;
      setEditing(project?.id ?? null);
      const currentRag = project ? ragOf(project.id) : undefined;
      setRagId(currentRag?.id ?? ''); setInitialRagId(currentRag?.id ?? '');
      setDraftRevision(project ? publication?.draft_revision ?? 0 : undefined);
      setPublishedVersion(project ? publication?.published_version ?? 0 : undefined);
      setForm(working ? structuredClone({
        name: working.name, description: working.description, agents: working.agents,
        response_output_dir: working.response_output_dir ?? '',
        system_prompt_id: working.system_prompt_id ?? null,
        prompt_ids: working.prompt_ids, skill_ids: working.skill_ids, provider_kinds: working.provider_kinds,
        allowed_mcp_ids: working.allowed_mcp_ids, mcp_tools_json: working.mcp_tools_json,
      }) : structuredClone(empty));
      setOpen(true);
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  function changeAgent(id: string, changes: Partial<ProjectAgentAssignment>) {
    setForm((previous) => ({ ...previous,
      agents: previous.agents.map((agent) => agent.agent_id === id ? { ...agent, ...changes } : agent),
    }));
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

  async function save(draft: boolean) {
    if (!form.name.trim()) {
      setError('Completa el nombre del proyecto.');
      return;
    }
    setBusy(true); setError(''); setSuccess('');
    try {
      const projectId = await projectConfiguration.save(editing, { ...form, is_draft: draft,
        expected_draft_revision: draftRevision, expected_published_version: publishedVersion });
      if (ragId !== initialRagId) await configuration.assignProjectRag(projectId, ragId || null);
      setOpen(false); setSuccess(draft ? 'Borrador guardado.' : 'Proyecto publicado.');
      await Promise.all([projects.reload(), rags.reload()]); setPublicationRefresh((value) => value + 1);
    } catch (reason) {
      setError(message(reason));
      if (reason instanceof DraftSavedError) {
        setOpen(false);
        await projects.reload();
        setPublicationRefresh((value) => value + 1);
      }
    }
    finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save(false);
  }

  async function remove(project: Project) {
    if (!window.confirm(`¿Eliminar el proyecto "${project.name}" y sus asignaciones? Los agentes, prompts, skills y MCP estándar no se eliminarán.`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await projectConfiguration.remove(project.id);
      setSelected((previous) => previous.filter((id) => id !== project.id));
      setSuccess('Proyecto eliminado; los recursos estándar se conservan.'); await projects.reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function removeSelected() {
    const items = (projects.data ?? []).filter((project) => selected.includes(project.id));
    if (!items.length || !window.confirm(
      `¿Eliminar definitivamente ${items.length} proyectos y sus asignaciones? Los recursos estándar se conservarán.`,
    )) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      const result = await deleteMultiple(items, (project) => projectConfiguration.remove(project.id), (project) => project.name);
      setSelected(result.failures.map((item) => item.id));
      if (result.deleted.length) setSuccess(`${result.deleted.length} proyectos eliminados; los recursos estándar se conservan.`);
      if (result.failures.length) setError(
        `${result.deleted.length} proyectos eliminados. No se pudieron eliminar: ${result.failures.map((item) => item.message).join('; ')}`,
      );
      await projects.reload();
    } finally { setBusy(false); }
  }

  async function openAssign(project: Project) {
    setAssigning(project); setAssignments(undefined); setAssignError('');
    try { setAssignments(await configuration.projectAssignments(project.id)); }
    catch (reason) { setAssignError(message(reason)); }
  }

  async function changeAssignment(projectId: string, change: () => Promise<void>) {
    setBusy(true); setAssignError('');
    try {
      await change();
      setAssignments(await configuration.projectAssignments(projectId));
    } catch (reason) { setAssignError(message(reason)); }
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
      <Button disabled={busy} onClick={() => void edit()}>Nuevo proyecto</Button>
    </div>
    <label className="grid gap-2 text-sm font-medium">Buscar por nombre
      <Input type="search" maxLength={200} value={query} onChange={(event) => setQuery(event.target.value)} />
    </label>
    <Notice error={projects.error || resourceError || (!open ? error : '')}>{success}</Notice>
    <BulkSelection visibleIds={(visibleProjects ?? []).map((project) => project.id)} selected={selected}
      onChange={setSelected} onDelete={() => void removeSelected()} disabled={busy} />
    {!projects.data && !projects.error ? <p role="status">Cargando proyectos...</p> :
      visibleProjects?.length === 0 ? <p>{query.trim() ? 'No hay proyectos que coincidan con la búsqueda.' : 'No hay proyectos creados.'}</p> :
      visibleProjects?.map((project) => <Card key={project.id}
        className={`border-l-4 ${project.is_draft ? 'border-l-amber-700' : 'border-l-emerald-700'}`}><CardContent className="space-y-4">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={selected.includes(project.id)} disabled={busy}
            onChange={(event) => {
              const checked = event.currentTarget.checked;
              setSelected((previous) => checked
                ? [...previous, project.id] : previous.filter((id) => id !== project.id));
            }} />
          Seleccionar {project.name}
        </label>
        <h2 className="text-xl font-semibold">{project.name}</h2>
        <PublicationBadge state={project.is_draft ? 'draft' : 'published'} />
        <p className="whitespace-pre-wrap text-sm text-slate-600">{project.description}</p>
        <p className="text-sm text-slate-600">RAG: {ragOf(project.id)?.name ?? 'Sin RAG asignado'}</p>
        <div className="flex flex-wrap gap-2">
          <Badge variant="secondary">{project.agents.length} agentes</Badge>
          <Badge variant="secondary">{project.prompt_ids.length} prompts</Badge>
          <Badge variant="secondary">{project.skill_ids.length} skills</Badge>
          <Badge variant="secondary">{project.provider_kinds.length} proveedores IA</Badge>
          <Badge variant="secondary">{project.allowed_mcp_ids.length} MCP</Badge>
        </div>
        {project.agents.map((agent) => <div key={agent.agent_id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-3">
          <span className="text-sm">{agentName(agent.agent_id)} · {agent.skill_ids.length} skills y {agent.allowed_mcp_ids.length} MCP adicionales</span>
          <Button size="sm" variant="outline" disabled={busy || resourcesLoading || Boolean(resourceError)}
            onClick={() => void inspect(project.id, agent.agent_id)}>Ver configuración efectiva</Button>
        </div>)}
        <div className="flex gap-2">
          <Button variant="outline" disabled={busy} onClick={() => void edit(project)}>Modificar</Button>
          <Button variant="outline" disabled={busy} onClick={() => setWorkflowProject(project)}>Flujos</Button>
          <Button variant="outline" disabled={busy} onClick={() => void openAssign(project)}>Usuarios y grupos</Button>
          <Button variant="destructive" disabled={busy} onClick={() => void remove(project)}>Eliminar</Button>
        </div>
        <PublicationControls kind="projects" id={project.id} refresh={publicationRefresh} disabled={busy}
          onPublished={async () => { await projects.reload(); setPublicationRefresh((value) => value + 1); setRagPromptProject(project); }} />
      </CardContent></Card>)}
    {ragPromptProject && <RagPublishPrompt project={ragPromptProject} onClose={() => setRagPromptProject(undefined)}
      onAssigned={() => void projects.reload()} />}
    {workflowProject && <ProjectWorkflows project={workflowProject} agentName={agentName} onClose={() => {
      setWorkflowProject(undefined); setPublicationRefresh((value) => value + 1);
    }} onPublished={() => { setWorkflowProject(undefined); setRagPromptProject(workflowProject); }} />}
    <Dialog open={open} onOpenChange={(value) => { if (!busy) setOpen(value); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-4xl">
        <DialogHeader><DialogTitle>{editing ? 'Modificar proyecto' : 'Nuevo proyecto'}</DialogTitle>
          <DialogDescription>Las asignaciones son propias de este proyecto. Añadir MCP o skills a un agente aquí no modifica su plantilla estándar ni sus versiones.</DialogDescription></DialogHeader>
        {editing && <p className="text-sm text-slate-600">Guarda los cambios como borrador o publícalos directamente.
          La versión publicada sigue activa hasta publicar.</p>}
        <p className="text-sm text-slate-500">Para guardar un borrador, indica el nombre del proyecto.</p>
        <form onSubmit={submit} onInvalid={(event) => {
          let parent = event.target instanceof HTMLElement ? event.target.parentElement : null;
          while (parent && parent !== event.currentTarget) {
            if (parent instanceof HTMLDetailsElement) parent.open = true;
            parent = parent.parentElement;
          }
        }} className="space-y-5">
          <fieldset disabled={busy || resourcesLoading || Boolean(resourceError)} className="space-y-5">
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Datos generales</summary>
              <Field label="Nombre" required hint="Nombre del proyecto en Argos. Obligatorio."><Input required maxLength={200} value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></Field>
              <Field label="Descripción"><Textarea maxLength={10000} value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></Field>
              <Field label="RAG" hint="Base de conocimiento (RAG) que el proyecto consulta. Se crea en la pestaña RAGs.">
                <select className={selectClass} value={ragId}
                  onChange={(event) => setRagId(event.target.value)}>
                  <option value="">Sin RAG</option>
                  {rags.data?.map((rag) => <option key={rag.id} value={rag.id}>{rag.name}</option>)}
                </select>
              </Field>
              <p className="text-xs text-slate-500">Los RAG se crean y gestionan en la pestaña RAGs.</p>
              <Field label="Carpeta para respuestas Markdown" hint="Carpeta relativa al proyecto donde la extensión guarda las respuestas. No puede empezar por .argos."><Input maxLength={260} value={form.response_output_dir}
                placeholder="documentacion/respuestas" onChange={(event) => setForm({ ...form, response_output_dir: event.target.value })} /></Field>
              <p className="text-xs text-slate-500">Ruta relativa al proyecto; también puedes cambiarla localmente en VS Code.</p>
            </details>
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Agentes del proyecto</summary>
              <Choices label="Agentes del proyecto" items={publishedAgents} ids={form.agents.map((agent) => agent.agent_id)}
                onChange={(ids) => setForm((previous) => {
                  const selected = new Set(ids);
                  return { ...previous, agents: ids.map((id) => previous.agents.find((agent) => agent.agent_id === id) ?? {
                    agent_id: id, prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {}, parent_agent_ids: [],
                    temperature: DEFAULT_TEMPERATURE, max_tokens: DEFAULT_MAX_TOKENS,
                  }).map((agent) => ({ ...agent, parent_agent_ids: agent.parent_agent_ids.filter((parentId) => selected.has(parentId)) })) };
                })} />
              {agents.data && publishedAgents.length === 0 && <p role="status" className="text-sm text-slate-600">
                No hay agentes publicados disponibles. En <Link href="/agents" className="underline">Agentes</Link>,
                guarda el agente como publicado para poder asignarlo a un proyecto.
              </p>}
            </details>
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Prompts del proyecto</summary>
              <Choices label="Prompts del proyecto" items={publishedPrompts.map((prompt) => ({ id: prompt.id, name: prompt.name || prompt.slug }))}
                ids={form.prompt_ids} onChange={(ids) => setForm({ ...form, prompt_ids: ids,
                  system_prompt_id: form.system_prompt_id && ids.includes(form.system_prompt_id) ? form.system_prompt_id : null,
                  agents: form.agents.map((agent) => ({ ...agent, prompt_id: agent.prompt_id && ids.includes(agent.prompt_id) ? agent.prompt_id : null })),
                })} />
              <Field label="Prompt SYSTEM general del proyecto" hint="Instrucciones de contexto comunes que reciben todos los agentes del proyecto. Debe ser un prompt de tipo SYSTEM."><select className={selectClass} value={form.system_prompt_id ?? ''}
                onChange={(event) => {
                  const id = event.target.value || null;
                  setForm({ ...form, system_prompt_id: id, prompt_ids: id && !form.prompt_ids.includes(id) ? [...form.prompt_ids, id] : form.prompt_ids });
                }}>
                <option value="">Sin seleccionar</option>
                {publishedPrompts.filter((prompt) => prompt.prompt_type === 'system')
                  .map((prompt) => <option key={prompt.id} value={prompt.id}>{prompt.name || prompt.slug}</option>)}
              </select></Field>
              {!form.system_prompt_id && <p className="text-xs text-amber-700">Selecciona un prompt SYSTEM para ejecutar los agentes del proyecto.</p>}
            </details>
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Skills del proyecto</summary>
              <Choices label="Skills del proyecto" items={publishedSkills.map((skill) => ({ id: skill.id, name: skill.title || skill.name }))}
                ids={form.skill_ids} onChange={(ids) => setForm({ ...form, skill_ids: ids,
                  agents: form.agents.map((agent) => ({ ...agent, skill_ids: agent.skill_ids.filter((id) => ids.includes(id)) })),
                })} />
            </details>
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Proveedores IA del proyecto</summary>
              <Choices label="Proveedores IA del proyecto" items={enabledProviders.map((provider) => ({ id: provider.kind, name: provider.display_name }))}
                ids={form.provider_kinds} onChange={(ids) => setForm({ ...form, provider_kinds: ids })} />
              <p className="text-xs text-slate-500">Los modelos se eligen en la extensión de VS Code a partir de estos proveedores.</p>
              {enabledProviders.length === 0 && <p className="text-xs text-amber-700">No hay proveedores IA activos. Actívalos en la sección Proveedores IA.</p>}
            </details>
            <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">MCP disponibles para este proyecto</summary>
              <p className="text-xs text-slate-500">Los MCP son opcionales. Si una skill de un agente requiere alguno, añádelo al proyecto junto con las herramientas necesarias.</p>
              <MCPToolPicker selection="combo" label="MCP del proyecto" servers={servers.data}
                ids={form.allowed_mcp_ids} tools={form.mcp_tools_json} onChange={changeMCP} />
              <p className="text-xs text-slate-500">No se conceden automáticamente a los agentes. Al retirar un recurso del proyecto se retiran también sus asignaciones específicas a los agentes.</p>
            </details>
            {form.agents.map((assignment) => {
              const standard = agents.data?.find((agent) => agent.id === assignment.agent_id);
              const parentRole = standard?.role === 'subagente_tipo_1' ? 'router' :
                standard?.role === 'subagente_tipo_2' ? 'subagente_tipo_1' : undefined;
              const hasRouter = form.agents.some((candidate) =>
                agents.data?.find((agent) => agent.id === candidate.agent_id)?.role === 'router');
              const parentRequired = standard?.role === 'subagente_tipo_2' ||
                (standard?.role === 'subagente_tipo_1' && hasRouter);
              const possibleParents = parentRole ? form.agents.filter((candidate) =>
                candidate.agent_id !== assignment.agent_id &&
                agents.data?.find((agent) => agent.id === candidate.agent_id)?.role === parentRole) : [];
              return <details key={assignment.agent_id} className="space-y-4 rounded-lg border bg-slate-50 p-4">
                <summary className="cursor-pointer font-medium">{agentName(assignment.agent_id)} · configuración en este proyecto</summary>
                <p className="text-xs text-slate-500">Aquí puedes añadir skills y MCP/tools exclusivamente para este proyecto.</p>
                {standard?.role === 'subagente_tipo_1' && !hasRouter &&
                  <p className="text-sm text-slate-600">Puede estar en el proyecto sin router. Si añades uno, selecciona aquí cuál lo invocará.</p>}
                {parentRole && parentRequired && <fieldset className="space-y-2 rounded-lg border p-3">
                  <legend className="px-1 text-sm font-medium">Agentes padre asignados al proyecto</legend>
                  {possibleParents.length === 0
                    ? <p className="text-sm text-amber-700">{parentRole === 'router'
                      ? 'Añade un agente router al proyecto para poder seleccionarlo como padre.'
                      : 'Añade un subagente de tipo 1 al proyecto para poder seleccionarlo como padre.'}</p>
                    : possibleParents.map((parent) => {
                      const parentName = agentName(parent.agent_id);
                      const parentIds = assignment.parent_agent_ids ?? [];
                      return <label key={parent.agent_id} className="flex items-center gap-2 text-sm">
                        <input type="checkbox" aria-label={`Usar ${parentName} como agente padre`}
                          checked={parentIds.includes(parent.agent_id)}
                          onChange={(event) => changeAgent(assignment.agent_id, { parent_agent_ids: event.currentTarget.checked
                            ? [...parentIds, parent.agent_id]
                            : parentIds.filter((id) => id !== parent.agent_id) })} />
                        {parentName}
                      </label>;
                    })}
                </fieldset>}
                <Field label="Prompt para este proyecto" hint="Prompt USER que usará este agente en este proyecto. Si lo dejas vacío, hereda el prompt estándar del agente."><select className={selectClass} value={assignment.prompt_id ?? ''}
                  onChange={(event) => changeAgent(assignment.agent_id, { prompt_id: event.target.value || null })}>
                  <option value="">Heredar prompt estándar{standard?.prompt_id ? `: ${promptName(standard.prompt_id)}` : ''}</option>
                  {publishedPrompts.filter((prompt) => prompt.prompt_type === 'user' && form.prompt_ids.includes(prompt.id)).map((prompt) =>
                    <option key={prompt.id} value={prompt.id}>{prompt.name || prompt.slug}</option>)}
                  {assignment.prompt_id && !publishedPrompts.some((prompt) => prompt.id === assignment.prompt_id) &&
                    <option value={assignment.prompt_id}>Prompt no disponible: {assignment.prompt_id}</option>}
                </select></Field>
                <Choices label="Skills adicionales para este agente" items={publishedSkills.filter((skill) => form.skill_ids.includes(skill.id))
                  .map((skill) => ({ id: skill.id, name: skill.title || skill.name }))} ids={assignment.skill_ids}
                  onChange={(ids) => changeAgent(assignment.agent_id, { skill_ids: ids })} />
                <MCPToolPicker selection="combo" label={`MCP adicionales para ${agentName(assignment.agent_id)}`}
                  servers={projectServers} ids={assignment.allowed_mcp_ids} tools={assignment.mcp_tools_json}
                  onChange={(ids, tools) => changeAgent(assignment.agent_id, { allowed_mcp_ids: ids, mcp_tools_json: tools })} />
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Temperatura (0 - 2)" hint="Creatividad de las respuestas de este agente en el proyecto. Valores bajos son más deterministas."><input className={selectClass} type="number" min={0} max={2} step={0.1}
                    value={assignment.temperature ?? DEFAULT_TEMPERATURE}
                    onChange={(event) => changeAgent(assignment.agent_id, { temperature: Number(event.target.value) })} /></Field>
                  <Field label="Máximo de tokens (1 - 32000)" hint="Longitud máxima de la respuesta del modelo para este agente, en tokens aproximados."><input className={selectClass} type="number" min={1} max={32000} step={1}
                    value={assignment.max_tokens ?? DEFAULT_MAX_TOKENS}
                    onChange={(event) => changeAgent(assignment.agent_id, { max_tokens: Number(event.target.value) })} /></Field>
                </div>
                <p className="text-xs text-slate-500">Solo puedes añadir tools habilitadas para el proyecto. Las skills no amplían permisos: selecciona los MCP/tools que necesitan.</p>
              </details>;
            })}
          </fieldset>
          {resourcesLoading && !resourceError && <p role="status">Cargando recursos autorizados...</p>}
          <Notice error={resourceError || error} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy || resourcesLoading || Boolean(resourceError)}>{busy ? 'Guardando...' : 'Publicar'}</Button>
            <Button type="button" variant="outline" disabled={busy || resourcesLoading || Boolean(resourceError)}
              onClick={(event) => {
                if (!event.currentTarget.form?.reportValidity()) {
                  setError('Completa el nombre del proyecto.');
                  return;
                }
                void save(true);
              }}>Guardar como borrador</Button>
            <Button type="button" variant="outline" disabled={busy} onClick={() => setOpen(false)}>Cancelar</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
    <Dialog open={Boolean(assigning)} onOpenChange={(value) => { if (!value && !busy) setAssigning(undefined); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>Usuarios y grupos de {assigning?.name}</DialogTitle>
          <DialogDescription>Los usuarios y los miembros de los grupos asignados podrán acceder a este proyecto. Los gestores solo pueden asignar grupos que gestionan.</DialogDescription></DialogHeader>
        <Notice error={users.error || groups.error || assignError} />
        {!assignments && !assignError && <p role="status">Cargando asignaciones...</p>}
        {assignments && assigning && <div className="grid gap-4 sm:grid-cols-2">
          <section className="space-y-2">
            <h3 className="font-semibold">Usuarios</h3>
            {users.data?.filter((item) => item.is_active).map((item) => <label key={item.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={assignments.user_ids.includes(item.id)} disabled={busy}
                onChange={(event) => void changeAssignment(assigning.id, () =>
                  configuration.setUserProject(item.id, assigning.id, event.target.checked))} />
              {item.email}
            </label>)}
          </section>
          <section className="space-y-2">
            <h3 className="font-semibold">Grupos</h3>
            {groups.data?.map((group) => <label key={group.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={assignments.group_ids.includes(group.id)} disabled={busy || !group.can_manage}
                onChange={(event) => void changeAssignment(assigning.id, () =>
                  configuration.setGrant(group.id, 'project', assigning.id, event.target.checked))} />
              {group.name}{!group.can_manage && ' (sin permiso de gestión)'}
            </label>)}
          </section>
        </div>}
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
