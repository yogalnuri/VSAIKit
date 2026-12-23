'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { useServices } from '@/components/services-context';
import { message } from '@/application/configuration';
import type { Role } from '@/application/configuration';
import type { Project } from '@/domain/projects';
import { DEFAULT_RAG_URL, type RagDefinition, type RagDefinitionInput } from '@/domain/rag';

const emptyForm: RagDefinitionInput = { name: '', description: '', base_url: DEFAULT_RAG_URL };

function RagForm({ initial, busy, onSubmit, onCancel }: {
  initial: RagDefinitionInput; busy: boolean; onSubmit: (input: RagDefinitionInput) => Promise<void>; onCancel?: () => void;
}) {
  const [form, setForm] = useState<RagDefinitionInput>(initial);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void onSubmit({ name: form.name.trim(), description: form.description.trim(), base_url: form.base_url.trim() });
  }
  return <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
    <Field label="Nombre"><Input required maxLength={200} value={form.name}
      onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
    <Field label="URL local del RAG"><Input required maxLength={500} value={form.base_url}
      onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></Field>
    <Field label="Descripción"><Input maxLength={2000} value={form.description}
      onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
    <div className="flex items-end gap-2">
      <Button type="submit" disabled={busy}>{onCancel ? 'Guardar' : 'Crear definición'}</Button>
      {onCancel && <Button type="button" variant="outline" disabled={busy} onClick={onCancel}>Cancelar</Button>}
    </div>
  </form>;
}

export function RagDefinitionsPanel({ role, projects, onAssigned }: {
  role: Role; projects: Project[]; onAssigned: () => void;
}) {
  const { configuration } = useServices();
  const rags = useResource({ kind: 'list', resource: 'rags' });
  const [editingId, setEditingId] = useState<string | null>(null);
  const [targetProject, setTargetProject] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const canManage = role !== 'developer';

  async function run(action: () => Promise<string>) {
    setBusy(true); setError(''); setSuccess('');
    try {
      setSuccess(await action());
      await rags.reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <section className="space-y-3">
    <h2 className="text-lg font-semibold">Definiciones de RAG</h2>
    <p className="text-sm text-slate-500">Los RAG creados en los proyectos aparecen aquí para reutilizar la misma definición en otros proyectos.
      La URL es la dirección local donde se ejecuta el contenedor del RAG; no contiene credenciales.</p>
    <Notice error={error || rags.error}>{success}</Notice>
    {!rags.data && !rags.error && <p role="status">Cargando definiciones...</p>}
    {rags.data?.length === 0 && <p>Todavía no hay definiciones de RAG.</p>}
    {rags.data?.map((rag: RagDefinition) => <Card key={rag.id}><CardContent className="space-y-3">
      {editingId === rag.id ? <RagForm busy={busy} initial={{ name: rag.name, description: rag.description, base_url: rag.base_url }}
        onCancel={() => setEditingId(null)} onSubmit={(input) => run(async () => {
          await configuration.updateRagDefinition(rag.id, input);
          setEditingId(null);
          return `Definición "${input.name}" actualizada.`;
        })} /> : <>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-medium">{rag.name}</h3>
          <span className="text-sm text-slate-500">{rag.project_count} {rag.project_count === 1 ? 'proyecto' : 'proyectos'}</span>
        </div>
        <p className="text-sm">{rag.description || 'Sin descripción'}</p>
        <p className="break-all text-sm text-slate-500">{rag.base_url} · {rag.embedding_model}</p>
        <div className="space-y-1 text-sm">
          <p className="font-medium">Proyectos asignados</p>
          {rag.project_ids.length === 0 && <p className="text-slate-500">Ninguno</p>}
          {rag.project_ids.map((projectId) => <div key={projectId} className="flex flex-wrap items-center gap-2">
            <span>{projects.find((project) => project.id === projectId)?.name ?? projectId}</span>
            {canManage && <Button type="button" variant="outline" disabled={busy} onClick={() => run(async () => {
              await configuration.assignProjectRag(projectId, null);
              onAssigned();
              return 'RAG quitado del proyecto.';
            })}>Quitar</Button>}
          </div>)}
        </div>
        {canManage && <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" disabled={busy} onClick={() => setEditingId(rag.id)}>Editar</Button>
          <select className={selectClass + ' max-w-xs'} value={targetProject} disabled={busy}
            onChange={(e) => setTargetProject(e.target.value)} aria-label="Proyecto de destino">
            <option value="">Selecciona un proyecto</option>
            {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
          </select>
          <Button type="button" disabled={busy || !targetProject} onClick={() => run(async () => {
            await configuration.assignProjectRag(targetProject, rag.id);
            onAssigned();
            return 'RAG asignado al proyecto.';
          })}>Asignar a proyecto</Button>
        </div>}
      </>}
    </CardContent></Card>)}
    {canManage && <Card><CardContent className="space-y-3">
      <h3 className="font-medium">Nueva definición</h3>
      <RagForm key={rags.data?.length ?? 0} busy={busy} initial={emptyForm} onSubmit={(input) => run(async () => {
        await configuration.createRagDefinition(input);
        return `Definición "${input.name}" creada.`;
      })} />
    </CardContent></Card>}
  </section>;
}
