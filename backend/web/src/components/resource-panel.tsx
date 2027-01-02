'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';
import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { filterResourcesByName, message, type Trash, type TrashEmptyResult } from '@/application/configuration';
import { deleteMultiple } from '@/application/bulk-delete';
import { DraftSavedError } from '@/application/publication-save';
import { BulkSelection } from '@/components/bulk-selection';
import { AgentTemplateFields } from '@/components/agent-template-fields';
import { agentTemplateSections, emptyAgentSections, type AgentSections } from '@/domain/agent-template';
import { ResourceVersionHistory } from '@/components/resource-version-history';
import { PromptTemplateFields } from '@/components/prompt-template-fields';
import { emptyPromptSections, sectionsForPromptType, type PromptSections, type PromptType } from '@/domain/prompt-template';
import { SkillTemplateFields } from '@/components/skill-template-fields';
import { emptySkillSections, type SkillFormat, type SkillSections } from '@/domain/skill-template';
import { parseSkillFiles } from '@/application/skills';
import { MCPToolPicker } from '@/components/mcp-tool-picker';
import { PublicationControls } from '@/components/publication-controls';
import { PublicationBadge } from '@/components/publication-badge';

type Kind = 'agents' | 'prompts' | 'skills';
type Role = 'administrator' | 'manager' | 'developer';
import type { Resource } from '@/domain/resources';
type Form = {
  name: string; description: string; role: string; prompt: string; mcp: string[];
  approval: boolean; schema: string; temperature: number; maxTokens: number;
  format: SkillFormat; entrypoint: string; files: string; active: boolean; installCommand: string;
  tools: string; sections: AgentSections; routing: string;
  responseTemplate: string; responseTemplateName: string;
  slug: string; variables: string; promptSections: PromptSections;
  promptType: PromptType;
  title: string; license: string; compatibility: string; skillSections: SkillSections;
  mcpTools: Record<string, string[]>;
};

const labels: Record<Kind, string> = { agents: 'agente', prompts: 'prompt', skills: 'skill' };
function formFor(kind: Kind, item?: Resource): Form {
  return {
    name: item?.name ?? item?.slug ?? '', description: item?.description ?? '',
    role: item?.role ?? 'router', prompt: item?.prompt_id ?? '',
    mcp: item?.allowed_mcp_ids ?? [], approval: item?.requires_approval ?? false,
    temperature: item?.temperature ?? 0.2, maxTokens: item?.max_tokens ?? 4096,
    mcpTools: item?.mcp_tools_json ?? {},
    schema: item?.output_schema_json ? JSON.stringify(item.output_schema_json, null, 2) : '',
    format: item?.format ?? 'agent_skill',
    entrypoint: item?.entrypoint ?? 'SKILL.md',
    installCommand: item?.install_command ?? '',
    files: JSON.stringify(Object.fromEntries(
      Object.entries(item?.files ?? {}).filter(([path]) => path !== (item?.entrypoint ?? 'SKILL.md')),
    ), null, 2),
    tools: item?.tools?.join(', ') ?? '',
    sections: { ...emptyAgentSections, ...item?.agent_sections },
    routing: item?.routing_instructions ?? '',
    responseTemplate: item?.response_template ?? '', responseTemplateName: item?.response_template_name ?? '',
    slug: item?.slug ?? '', variables: item?.variables?.join(', ') ?? 'ticket_title, ticket_description, architecture_context',
    promptType: item?.prompt_type ?? 'user',
    promptSections: { ...emptyPromptSections, ...item?.prompt_sections },
    active: item?.is_active ?? true,
    title: item?.title ?? '', license: item?.license ?? 'MIT', compatibility: item?.compatibility ?? '',
    skillSections: (Object.keys(emptySkillSections) as (keyof SkillSections)[]).reduce(
      (sections, key) => ({ ...sections, [key]: item?.skill_sections?.[key] ?? sections[key] }),
      { ...emptySkillSections },
    ),
  };
}

function objectJson(text: string): Record<string, unknown> {
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Introduce un objeto JSON válido.');
  return value as Record<string, unknown>;
}

export function ResourcePanel({ kind, role }: { kind: Kind; role: Role }) {
  const { configuration, agentConfiguration, promptConfiguration, skillConfiguration } = useServices();
  const resources = useResource({ kind: 'list', resource: kind });
  const prompts = useResource(kind === 'agents' ? { kind: 'list', resource: 'prompts' } : null);
  const servers = useResource(kind !== 'prompts' ? { kind: 'list', resource: 'mcp-servers' } : null);
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState<Resource>();
  const [form, setForm] = useState<Form>(() => formFor(kind));
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [trash, setTrash] = useState<Trash[] | null>(null);
  const [history, setHistory] = useState<Resource>();
  const [draftRevision, setDraftRevision] = useState<number>();
  const [publicationRefresh, setPublicationRefresh] = useState(0);
  const [publishedVersion, setPublishedVersion] = useState<number>();
  const [selected, setSelected] = useState<string[]>([]);
  const [bulkSuccess, setBulkSuccess] = useState('');
  const [trashResult, setTrashResult] = useState<TrashEmptyResult>();
  const canSearch = kind !== 'skills';
  const visibleResources = resources.data && (canSearch
    ? filterResourcesByName<Resource>(resources.data, query) : resources.data);
  const visibleTrash = trash?.filter((item) => item.kind === kind);
  const canEdit = role === 'administrator' ||
    (role === 'manager' && Boolean(editing) && editing?.can_modify !== false);
  const requiredMessage = kind === 'prompts' ? 'Completa el nombre y el identificador del prompt.' :
    kind === 'skills' ? 'Completa un nombre válido y el archivo principal de la skill.' :
      'Completa el nombre del agente.';
  async function edit(item?: Resource, useDraft = true) {
    setBusy(true); setError(''); setDraftRevision(undefined); setPublishedVersion(undefined);
    try {
      const publication = item ? await configuration.publication(kind, item.id) : undefined;
      setEditing(item);
      setDraftRevision(item ? publication?.draft_revision ?? 0 : undefined);
      setPublishedVersion(item ? publication?.published_version ?? 0 : undefined);
      setForm(formFor(kind, useDraft && publication?.snapshot ? { ...item, ...publication.snapshot } : item));
      setOpen(true);
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  function field(key: keyof Form, value: string | number | boolean | string[]) {
    setForm((previous) => ({ ...previous, [key]: value }));
  }
  async function save(draft: boolean) {
    if (!form.name.trim() || (kind === 'prompts' && !form.slug.trim())) {
      setError(requiredMessage);
      return;
    }
    setBusy(true); setError('');
    try {
      if (kind === 'agents') {
        await agentConfiguration.save(editing?.id, { is_draft: draft, name: form.name.trim(), description: form.description || null,
          expected_draft_revision: draftRevision,
          expected_published_version: publishedVersion,
          role: form.role, prompt_id: form.prompt || null,
          allowed_mcp_ids: [], mcp_tools_json: {}, requires_approval: form.approval, routing_instructions: form.routing,
          temperature: form.temperature, max_tokens: form.maxTokens,
          response_template: form.responseTemplate, response_template_name: form.responseTemplateName,
          tools: [...new Set(form.tools.split(',').map((tool) => tool.trim()).filter(Boolean))],
          agent_sections: form.sections }, prompts.data ?? [],
          editing?.version ? {
            expected_version: editing.current_version ?? editing.version, source_version: editing.version,
          } : undefined);
        setOpen(false); await resources.reload(); setPublicationRefresh((value) => value + 1);
        return;
      } else if (kind === 'prompts') {
        await promptConfiguration.save(editing?.id, {
          expected_draft_revision: draftRevision,
          expected_published_version: publishedVersion,
          is_draft: draft, name: form.name.trim(), slug: form.slug.trim(), description: form.description || null,
          prompt_type: form.promptType,
          tools: [...new Set(form.tools.split(',').map((tool) => tool.trim()).filter(Boolean))],
          variables: [...new Set(form.variables.split(',').map((key) => key.trim().replace(/^\{\{(.+)\}\}$/, '$1')).filter(Boolean))],
          prompt_sections: sectionsForPromptType(form.promptSections, form.promptType),
          system_prompt: '', user_prompt_template: '',
          output_schema_json: form.schema.trim() ? objectJson(form.schema) : null, is_active: form.active,
        }, editing?.version ? {
          expected_version: editing.current_version ?? editing.version, source_version: editing.version,
        } : undefined);
        setOpen(false); await resources.reload(); setPublicationRefresh((value) => value + 1);
        return;
      } else {
        await skillConfiguration.save(editing?.id, {
          expected_draft_revision: draftRevision,
          expected_published_version: publishedVersion,
          is_draft: draft, name: form.name.trim(), description: form.description || null,
          title: form.title, license: form.license, compatibility: form.compatibility,
          tools: [...new Set(form.tools.split(',').map((tool) => tool.trim()).filter(Boolean))],
          skill_sections: form.skillSections, format: form.format, entrypoint: form.entrypoint,
          files: parseSkillFiles(form.files), is_active: form.active, install_command: form.installCommand,
          allowed_mcp_ids: form.mcp, mcp_tools_json: form.mcpTools,
        });
      }
      setOpen(false); await resources.reload(); setPublicationRefresh((value) => value + 1);
    } catch (reason) {
      setError(message(reason));
      if (reason instanceof DraftSavedError) {
        setOpen(false);
        await resources.reload();
        setPublicationRefresh((value) => value + 1);
      }
    }
    finally { setBusy(false); }
  }
  async function remove(item: Resource) {
    if (!window.confirm(`¿Mover "${item.name ?? item.slug}" a la papelera? Podrás restaurarlo durante 15 días.`)) return;
    setBusy(true); setError('');
    try {
      if (kind === 'agents') await agentConfiguration.remove(item.id);
      else await configuration.removeResource(kind, item.id);
      setSelected((previous) => previous.filter((id) => id !== item.id));
      await resources.reload();
    }
    catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  async function showTrash() {
    setError(''); setTrashResult(undefined);
    try { setTrash(await configuration.trash()); } catch (reason) { setError(message(reason)); }
  }
  async function removeSelected() {
    const items = (resources.data ?? []).filter((item) => selected.includes(item.id));
    if (!items.length || !window.confirm(`¿Mover ${items.length} elementos a la papelera? Podrás restaurarlos durante 15 días.`)) return;
    setBusy(true); setError(''); setBulkSuccess('');
    try {
      const result = await deleteMultiple(items, (item) => kind === 'agents'
        ? agentConfiguration.remove(item.id) : configuration.removeResource(kind, item.id),
      (item) => item.name ?? item.slug ?? item.id);
      setSelected(result.failures.map((item) => item.id));
      if (result.deleted.length) setBulkSuccess(`${result.deleted.length} elementos movidos a la papelera.`);
      if (result.failures.length) setError(
        `${result.deleted.length} elementos movidos a la papelera. No se pudieron eliminar: ${result.failures.map((item) => item.message).join('; ')}`,
      );
      await resources.reload();
    } finally { setBusy(false); }
  }
  async function emptyTrash() {
    if (!window.confirm(`¿Eliminar definitivamente los elementos de la papelera de ${labels[kind]}? Sus historiales también se borrarán. Los elementos vinculados se conservarán.`)) return;
    setBusy(true); setError(''); setTrashResult(undefined);
    try {
      const result = await configuration.emptyTrash(kind);
      setTrashResult(result);
      setTrash(await configuration.trash());
    } catch (reason) {
      const failure = message(reason);
      try { setTrash(await configuration.trash()); setError(failure); }
      catch (refreshError) { setError(`${failure} No se pudo actualizar la papelera: ${message(refreshError)}`); }
    }
    finally { setBusy(false); }
  }
  async function recover(item: Trash) {
    setBusy(true); setError('');
    try {
      await configuration.restore(item.kind, item.id);
      await resources.reload(); await showTrash();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); void save(false); }
  async function loadResponseTemplate(file: File) {
    setError(''); setBusy(true);
    try {
      if (!file.name.toLowerCase().endsWith('.md') || file.name.length > 255) {
        throw new Error('Selecciona un archivo con extensión .md y nombre de hasta 255 caracteres.');
      }
      if (file.size > 100000) throw new Error('La plantilla no puede superar 100000 bytes.');
      const content = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer());
      if (!content.trim() || content.includes('\0')) throw new Error('La plantilla Markdown no puede estar vacía.');
      setForm((previous) => ({ ...previous, responseTemplate: content, responseTemplateName: file.name }));
    } catch (reason) {
      setError(reason instanceof TypeError ? 'No se pudo leer la plantilla como UTF-8 válido.' : message(reason));
    } finally { setBusy(false); }
  }
  return <div className="space-y-5">
    <div className="flex justify-end gap-2">
      {role === 'administrator' && <>
        <Button variant="outline" disabled={busy} onClick={() => void showTrash()}>Papelera</Button>
        <Button disabled={busy} onClick={() => void edit()}>Crear nuevo {labels[kind]}</Button>
      </>}
    </div>
    {canSearch && <Field label={`Buscar ${kind === 'agents' ? 'agentes' : 'prompts'} por nombre`}>
      <Input type="search" maxLength={200} value={query}
        onChange={(event) => setQuery(event.target.value)} />
    </Field>}
    <Notice error={resources.error || (!open && trash === null ? error : '')}>{bulkSuccess}</Notice>
    {role === 'administrator' && <BulkSelection visibleIds={(visibleResources ?? []).map((item) => item.id)}
      selected={selected} onChange={setSelected} onDelete={() => void removeSelected()} disabled={busy} />}
    {!visibleResources ? <p>Cargando...</p> : <div className="grid gap-4 xl:grid-cols-2">
      {visibleResources.map((item) => <Card key={item.id}
        className={`border-l-4 ${item.is_draft ? 'border-l-amber-700' : 'border-l-emerald-700'}`}><CardContent className="space-y-3">
        {role === 'administrator' && <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={selected.includes(item.id)} disabled={busy}
            onChange={(event) => {
              const checked = event.currentTarget.checked;
              setSelected((previous) => checked
                ? [...previous, item.id] : previous.filter((id) => id !== item.id));
            }} />
          Seleccionar {item.name ?? item.slug}
        </label>}
        <h2 className="text-lg font-semibold">{(kind === 'skills' ? item.title || item.name : item.name) ?? item.slug}{item.version ? ` · v${item.version}` : ''}</h2>
        <div className="flex flex-wrap gap-2">
          <PublicationBadge state={item.is_draft ? 'draft' : 'published'} />
          {!item.is_draft && item.is_active === false && <PublicationBadge state="inactive" />}
        </div>
        {kind === 'prompts' && <p className="text-xs font-medium">{item.prompt_type === 'system' ? 'Proyecto' : 'Agente'}</p>}
        {kind === 'skills' && item.title && <p className="text-xs text-slate-500">{item.name}</p>}
        <p className="text-sm text-slate-500">{item.description || item.role || item.format}</p>
        <div className="flex gap-2">
          <Button variant="outline" disabled={busy} onClick={() => void edit(item)}>
            {role === 'developer' || item.can_modify === false ? 'Ver' : 'Modificar'}
          </Button>
          {role === 'administrator' && <Button variant="destructive" disabled={busy} onClick={() => void remove(item)}>Eliminar</Button>}
          {kind !== 'skills' && <Button variant="outline" disabled={busy} onClick={() => { setError(''); setHistory(item); }}>Versiones</Button>}
        </div>
        <PublicationControls kind={kind} id={item.id} refresh={publicationRefresh} disabled={busy}
          canPublish={role === 'administrator' || (role === 'manager' && item.can_modify !== false)}
          onPublished={async () => { await resources.reload(); setPublicationRefresh((value) => value + 1); }} />
      </CardContent></Card>)}
      {visibleResources.length === 0 && <p role="status">{canSearch && query.trim()
        ? `No hay ${kind === 'agents' ? 'agentes' : 'prompts'} que coincidan con la búsqueda.`
        : 'No hay recursos.'}</p>}
    </div>}
    <Dialog open={open} onOpenChange={(value) => { if (!busy) setOpen(value); }}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader><DialogTitle>{editing ? 'Modificar' : 'Nuevo'} {labels[kind]}</DialogTitle>
          <DialogDescription>{kind === 'agents' ? 'Perfil, herramientas y comportamiento de la sesión.' :
            kind === 'prompts' ? 'Orden de trabajo con variables de entrada y formato de salida.' :
              'Procedimiento reutilizable bajo demanda. Los scripts se almacenan, no se ejecutan.'}</DialogDescription></DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          {editing && <p role="status" className="rounded-lg bg-indigo-50 p-3 text-sm text-indigo-900">
            Guarda los cambios como borrador o publícalos directamente. La publicación activa se mantiene hasta publicar.
          </p>}
          <p className="text-sm text-slate-500">{kind === 'prompts'
            ? 'Para guardar un borrador, indica el nombre, el identificador y el tipo.'
            : kind === 'skills'
              ? 'Para guardar un borrador, indica un nombre válido y un archivo principal compatible con el formato.'
              : 'Para guardar un borrador, indica el nombre y el tipo de agente.'}</p>
          <fieldset disabled={!canEdit || busy} className="space-y-4">
            {kind === 'prompts' && <div className="space-y-2 rounded-lg border p-4">
              <Field label="Tipo de prompt"><select className={selectClass} value={form.promptType}
                disabled={Boolean(editing)} onChange={(e) => field('promptType', e.target.value)}>
                <option value="user">USER · tareas del agente</option>
                <option value="system">SYSTEM · contexto del proyecto</option>
              </select></Field>
              <p className="text-xs text-slate-500">{editing
                ? 'El tipo no se puede cambiar después de crear el prompt.'
                : 'Selecciona el tipo para mostrar los campos correspondientes.'}</p>
            </div>}
            {kind === 'skills' ? <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">Datos generales</summary>
                            <Field label="Nombre" required hint="Identificador de la skill: solo minúsculas, números y guiones (máx. 64). Debe coincidir con el name del SKILL.md."><Input required maxLength={64} pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                placeholder="fastapi-crud-generator" value={form.name}
                onInvalid={(e) => { e.currentTarget.closest('details')!.open = true; }}
                onChange={(e) => field('name', e.target.value)} /></Field>
              <Field label="Descripción y cuándo utilizarlo"><Textarea maxLength={1024}
                value={form.description} onChange={(e) => field('description', e.target.value)} /></Field>
              <Field label="Título legible"><Input maxLength={200} value={form.title} onChange={(e) => field('title', e.target.value)} /></Field>
              <Field label="Licencia"><Input maxLength={100} value={form.license} onChange={(e) => field('license', e.target.value)} /></Field>
              <Field label="Compatibilidad y requisitos"><Textarea maxLength={2000} value={form.compatibility}
                onChange={(e) => field('compatibility', e.target.value)} /></Field>
              <Field label="Allowed-tools: nombres separados por comas"><Input value={form.tools}
                placeholder="codebase, terminal" onChange={(e) => field('tools', e.target.value)} /></Field>
              <p className="text-xs text-slate-500">Las tools son metadatos. No conceden permisos ni ejecutan scripts automáticamente; el modelo lo configura el agente.</p>
            </details> : kind === 'prompts' ? <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">1. Datos generales</summary>
              <Field label="Nombre" required hint="Nombre visible del prompt. Sirve para identificarlo en listas y selectores."><Input required maxLength={100} value={form.name}
                onInvalid={(e) => { e.currentTarget.closest('details')!.open = true; }}
                onChange={(e) => field('name', e.target.value)} /></Field>
              <Field label="Descripción y cuándo utilizarlo"><Textarea maxLength={4000}
                value={form.description} onChange={(e) => field('description', e.target.value)} /></Field>
              <Field label="Slug / identificador" required hint="Identificador único del prompt en minúsculas con guiones. Es la referencia estable que usan los agentes."><Input required maxLength={100} value={form.slug}
                onInvalid={(e) => { e.currentTarget.closest('details')!.open = true; }}
                onChange={(e) => field('slug', e.target.value)} /></Field>
            </details> : <>
              <Field label="Nombre" required><Input required maxLength={100}
                value={form.name} onChange={(e) => field('name', e.target.value)} /></Field>
              <Field label="Descripción y cuándo utilizarlo"><Textarea
                value={form.description} onChange={(e) => field('description', e.target.value)} /></Field>
            </>}
            {kind === 'agents' && <details className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer font-medium">1. Configuración de ejecución</summary>
              <Field label="Tipo de agente" required hint="Router: coordina y delega en subagentes. Subagente: ejecuta una tarea concreta y puede tener plantilla de respuesta.">
                <select required className={selectClass} value={form.role} onChange={(e) => field('role', e.target.value)}
                  onInvalid={(e) => { e.currentTarget.closest('details')!.open = true; }}>
                  <option value="router">Router (agente coordinador)</option>
                  <option value="subagente_tipo_1">Subagente tipo 1</option>
                  <option value="subagente_tipo_2">Subagente tipo 2</option>
                </select>
              </Field>
              <Field label="Prompt asociado"><select className={selectClass} value={form.prompt} onChange={(e) => field('prompt', e.target.value)}>
                <option value="">Sin seleccionar (borrador)</option>
                {prompts.data && form.prompt && !prompts.data.some((p) => p.id === form.prompt && p.is_active && !p.is_draft) &&
                  <option value={form.prompt} disabled>Prompt de esta versión no disponible para publicación</option>}
                {prompts.data?.filter((p) => p.is_active && !p.is_draft && p.prompt_type === 'user').map((p) => <option key={p.id} value={p.id}>{p.slug} · v{p.version}</option>)}
              </select></Field>
              <label className="flex gap-2"><input type="checkbox" checked={form.approval} onChange={(e) => field('approval', e.target.checked)} />Requiere aprobación humana</label>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Temperatura (0 - 2)" hint="Creatividad de las respuestas. Valores bajos (0-0.3) son más deterministas; altos, más variados."><input className={selectClass} type="number" min={0} max={2} step={0.1} value={form.temperature} onChange={(e) => field('temperature', Number(e.target.value))} /></Field>
                <Field label="Máximo de tokens (1 - 32000)" hint="Longitud máxima de la respuesta del modelo, en tokens aproximados."><input className={selectClass} type="number" min={1} max={32000} step={1} value={form.maxTokens} onChange={(e) => field('maxTokens', Number(e.target.value))} /></Field>
              </div>
              <p className="text-xs text-slate-500">Para publicar y ejecutar el agente, el prompt asociado es opcional.</p>
            </details>}
            {kind === 'agents' && <>
              <details className="space-y-3 rounded-lg border p-4">
                <summary className="cursor-pointer font-medium">2. Herramientas</summary>
                <p className="text-xs text-slate-500">El modelo IA no se asigna al agente: se elige por proyecto en la configuración de cada proyecto.</p>
                <Field label="Tools: nombres separados por comas"><Input value={form.tools}
                  placeholder="codebase, terminal, github" onChange={(e) => field('tools', e.target.value)} /></Field>
                <p className="text-xs text-slate-500">Estos nombres describen herramientas en la plantilla; no conceden permisos de ejecución.</p>
              </details>
              <AgentTemplateFields startIndex={3} value={form.sections} onChange={(key, text) =>
                setForm((previous) => ({ ...previous, sections: { ...previous.sections, [key]: text } }))}
                responseFormat={(form.role === 'subagente_tipo_1' || form.responseTemplate) && <div className="space-y-2">
                  <Field label="Plantilla de respuesta Markdown (opcional, recomendable)">
                    <Input type="file" accept=".md,text/markdown" disabled={form.role !== 'subagente_tipo_1'}
                      onChange={(event) => {
                        const file = event.currentTarget.files?.[0];
                        event.currentTarget.value = '';
                        if (file) void loadResponseTemplate(file);
                      }} />
                  </Field>
                  <p className="text-xs text-slate-500">{form.responseTemplateName
                    ? `Plantilla cargada: ${form.responseTemplateName}`
                    : 'Sube un archivo .md UTF-8 para definir el formato de respuesta.'}</p>
                  {form.responseTemplate && <Button type="button" variant="outline"
                    onClick={() => setForm((previous) => ({ ...previous, responseTemplate: '', responseTemplateName: '' }))}>
                    Quitar plantilla
                  </Button>}
                  {form.role !== 'subagente_tipo_1' && <p className="text-sm text-amber-700">
                    Quita la plantilla antes de cambiar el tipo de agente.
                  </p>}
                </div>} />
              <details className="space-y-3 rounded-lg border p-4">
                <summary className="cursor-pointer font-medium">{3 + agentTemplateSections.length}. Agent Routing</summary>
                <Field label="Cómo decide a qué agentes llama">
                  <Textarea rows={4} maxLength={20000} value={form.routing}
                    onChange={(e) => field('routing', e.target.value)} />
                </Field>
                <p className="text-xs text-slate-500">Se aplica solo si el agente tiene agentes hijos del siguiente nivel.</p>
              </details>
            </>}

            {kind === 'prompts' && <>
              <details className="space-y-3 rounded-lg border p-4">
                <summary className="cursor-pointer font-medium">2. Herramientas y variables</summary>
                <Field label="Tools: nombres separados por comas"><Input value={form.tools}
                  placeholder="codebase, terminal, github" onChange={(e) => field('tools', e.target.value)} /></Field>
                <Field label="Variables: nombres o {{variable}}, separados por comas"><Input value={form.variables}
                  onChange={(e) => field('variables', e.target.value)} /></Field>
                <p className="text-xs text-slate-500">El workflow aporta ticket_title, ticket_description, architecture_context, ticket, documentation, workspace_context y human_feedback. Las tools no conceden permisos; el modelo lo configura el agente.</p>
              </details>
              <PromptTemplateFields startIndex={3} type={form.promptType} value={form.promptSections} onChange={(key, text) =>
                setForm((previous) => ({ ...previous, promptSections: { ...previous.promptSections, [key]: text } }))}>
                {(nextIndex) => <details className="space-y-3 rounded-lg border p-4">
                  <summary className="cursor-pointer font-medium">{nextIndex}. Salida y publicación</summary>
                  <Field label="Esquema JSON de salida (opcional)"><Textarea value={form.schema} onChange={(e) => field('schema', e.target.value)} /></Field>
                  <label className="flex gap-2"><input type="checkbox" checked={form.active} onChange={(e) => field('active', e.target.checked)} />Activo al publicar</label>
                </details>}
              </PromptTemplateFields>
            </>}
            {kind === 'skills' && <>
              <SkillTemplateFields value={form.skillSections} onChange={(key, text) =>
                setForm((previous) => ({ ...previous, skillSections: { ...previous.skillSections, [key]: text } }))} />
              <details className="space-y-3 rounded-lg border p-4">
                <summary className="cursor-pointer font-medium">Archivos y publicación</summary>
                <Field label="Formato" hint="Tipo de paquete. 'Agent Skill' genera un SKILL.md; los otros formatos son instrucciones para Copilot o genéricas."><select className={selectClass} value={form.format} onChange={(e) => field('format', e.target.value)}>
                  <option value="agent_skill">Agent Skill</option><option value="copilot_instructions">Copilot instructions</option><option value="generic_instructions">Instrucciones genéricas</option>
                </select></Field>
                <Field label="Archivo principal" required hint="Fichero de entrada de la skill. Para Agent Skill debe ser SKILL.md."><Input required value={form.entrypoint}
                  onInvalid={(e) => { e.currentTarget.closest('details')!.open = true; }}
                  onChange={(e) => field('entrypoint', e.target.value)} /></Field>
                <Field label="Archivos auxiliares: ruta y contenido (JSON)"><Textarea rows={10} value={form.files} onChange={(e) => field('files', e.target.value)} /></Field>
                <p className="text-xs text-slate-500">El backend genera el archivo principal desde los campos de la plantilla. Aquí solo se editan archivos auxiliares.</p>
                <label className="flex gap-2"><input type="checkbox" checked={form.active} onChange={(e) => field('active', e.target.checked)} />Activo al publicar</label>
                <Field label="Comando de instalación (opcional, una sola línea)"><Input maxLength={2048} value={form.installCommand} onChange={(e) => field('installCommand', e.target.value)} /></Field>
              </details>
              <details className="space-y-3 rounded-lg border p-4">
                <summary className="cursor-pointer font-medium">Requisitos MCP</summary>
                <MCPToolPicker servers={servers.data} ids={form.mcp} tools={form.mcpTools}
                  onChange={(mcp, mcpTools) => setForm((previous) => ({ ...previous, mcp, mcpTools }))} />
                <p className="text-xs text-slate-500">Estos MCP son requisitos de la skill. Se habilitan para el agente en la configuración del proyecto.</p>
              </details>
            </>}
          </fieldset>
          <Notice error={error || (kind === 'agents' ? prompts.error || servers.error : kind === 'skills' ? servers.error : '')} />
          {canEdit && <div className="flex flex-wrap gap-2"><Button type="submit" disabled={busy}>Publicar</Button>
            <Button type="button" variant="outline" disabled={busy}
              onClick={(event) => {
                if (!event.currentTarget.form?.reportValidity()) {
                  setError(requiredMessage);
                  return;
                }
                void save(true);
              }}>Guardar como borrador</Button></div>}
        </form>
      </DialogContent>
    </Dialog>
    {history && kind !== 'skills' && <ResourceVersionHistory agent={history} kind={kind} onClose={() => setHistory(undefined)} onSelect={(version) => {
      setHistory(undefined); void edit(version, false);
    }} />}
    <Dialog open={trash !== null} onOpenChange={(value) => { if (!value) setTrash(null); }}>
      <DialogContent><DialogHeader><DialogTitle>Papelera</DialogTitle>
        <DialogDescription>Los elementos se conservan 15 días. La limpieza automática se ejecuta cada hora.</DialogDescription></DialogHeader>
        <Notice error={error} />
        {trashResult && <Notice>{trashResult.deleted} elementos eliminados definitivamente.</Notice>}
        {trashResult?.blocked.map((item) => <p key={item.id} className="text-sm">{item.name}: {item.reason}</p>)}
        {visibleTrash?.map((item) => <div key={item.id} className="flex items-center justify-between gap-3">
          <div>{item.name}<p className="text-xs">Caduca: {new Date(item.expires_at).toLocaleString()}</p></div>
          <Button disabled={busy || !item.restorable} onClick={() => void recover(item)}>Restaurar</Button>
        </div>)}
        {visibleTrash?.length === 0 && <p>La papelera está vacía.</p>}
        <Button variant="destructive" disabled={busy || !visibleTrash?.length} onClick={() => void emptyTrash()}>
          Vaciar papelera
        </Button>
      </DialogContent>
    </Dialog>
  </div>;
}
