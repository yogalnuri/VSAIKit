'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { message, nextDraftRevision } from '@/application/configuration';
import type { KnowledgeResult, KnowledgeScope, KnowledgeSource } from '@/domain/configuration';
import type { Role } from '@/application/configuration';
import type { Project } from '@/domain/projects';
import { PublicationControls } from '@/components/publication-controls';
import { RagDefinitionsPanel } from '@/components/rag-definitions-panel';

function sourceScope(source: Pick<KnowledgeSource, 'project_id' | 'agent_id'>): KnowledgeScope {
  return { project_id: source.project_id ?? undefined, agent_id: source.agent_id ?? undefined };
}

function Sources({ scope, disabled, projects, onRemove, onChanged }: {
  scope: KnowledgeScope; disabled: boolean; projects: Project[]; onRemove: (source: KnowledgeSource) => Promise<void>;
  onChanged: () => void;
}) {
  const { knowledge } = useServices();
  const sources = useResource({ kind: 'knowledge-sources', scope });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [targetProject, setTargetProject] = useState('');
  async function assign(source: KnowledgeSource) {
    setBusy(true); setError(''); setSuccess('');
    try {
      await knowledge.assign(source.source_name, { project_id: targetProject });
      setSuccess('Traslado preparado en borrador. Publica los ámbitos afectados para aplicarlo.');
      await sources.reload();
      onChanged();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  async function reindex(source: KnowledgeSource) {
    setBusy(true); setError(''); setSuccess('');
    try {
      const result = await knowledge.reindex(source.source_name, sourceScope(source));
      setSuccess(`${result.chunks_created} fragmentos reindexados con embeddings multilingües.`);
      await sources.reload();
      onChanged();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }
  return <section className="space-y-3">
    <h2 className="text-lg font-semibold">Documentos del ámbito seleccionado</h2>
    <Notice error={error || sources.error}>{success}</Notice>
    {!sources.data && !sources.error && <p role="status">Cargando documentos...</p>}
    {sources.data?.length === 0 && <p>No hay documentos.</p>}
    {!scope.project_id && <Field label="Proyecto de destino para documentos globales">
      <select className={selectClass} value={targetProject} disabled={busy || disabled}
        onChange={(event) => setTargetProject(event.target.value)}>
        <option value="">Selecciona un proyecto</option>
        {projects.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
      </select>
    </Field>}
    {sources.data?.map((source) => <Card key={`${source.agent_id}:${source.source_name}`}><CardContent className="space-y-2">
      <p className="font-medium">{source.source_name}</p>
      <p className="text-sm">{source.chunks} fragmentos · {source.agent_id ? `Agente: ${source.agent_id}` : 'Compartido en este ámbito'}</p>
      {source.pending > 0 && <p className="text-sm text-amber-700">{source.pending} fragmentos pendientes de reindexación; no se usan en las búsquedas.</p>}
      <div className="flex gap-2">
        {source.pending > 0 && <Button type="button" disabled={busy || disabled} onClick={() => void reindex(source)}>Reindexar en multilingüe</Button>}
        {!source.project_id && <Button type="button" disabled={busy || disabled || !targetProject}
          onClick={() => void assign(source)}>Mover al proyecto</Button>}
        <Button type="button" variant="destructive" disabled={busy || disabled} onClick={() => void onRemove(source)}>Eliminar documento</Button>
      </div>
    </CardContent></Card>)}
  </section>;
}

export function KnowledgePanel({ role = 'developer' }: { role?: Role }) {
  const { knowledge, configuration } = useServices();
  const projects = useResource({ kind: 'list', resource: 'projects' });
  const agents = useResource({ kind: 'list', resource: 'agents' });
  const [projectId, setProjectId] = useState('');
  const [agentId, setAgentId] = useState('');
  const [revision, setRevision] = useState(0);
  const scope: KnowledgeScope = { project_id: projectId || undefined, agent_id: agentId || undefined };
  const hasScope = Boolean(projectId) || role === 'administrator';
  const selectedProject = projects.data?.find((project) => project.id === projectId);
  const projectAgents = agents.data?.filter((agent) => !agent.is_draft &&
    selectedProject?.agents.some((item) => item.agent_id === agent.id)) ?? [];
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<KnowledgeResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function upload(publish: boolean) {
    if (!file) return;
    if (publish && !window.confirm('Se publicarán todos los cambios pendientes del corpus seleccionado, no solo este documento. ¿Continuar?')) return;
    setBusy(true); setError(''); setSuccess('');
    let saved = false;
    let published = false;
    try {
      const before = publish ? await configuration.knowledgePublication(scope) : undefined;
      const result = await knowledge.ingest(file, scope);
      saved = true;
      setFile(null); setFileKey((key) => key + 1);
      setRevision((value) => value + 1);
      if (before) {
        const after = await configuration.knowledgePublication(scope);
        await configuration.publishKnowledge(scope, nextDraftRevision(before, after));
        published = true;
        setResults(null);
        setSuccess(`Documento ${result.source_name} publicado en el corpus: ${result.chunks_created} fragmentos.`);
      } else {
        setSuccess(`Documento ${result.source_name} añadido al borrador: ${result.chunks_created} fragmentos. Publica el corpus para utilizarlo.`);
      }
      setRevision((value) => value + 1);
    } catch (error) {
      setError(saved && !published ? `Documento guardado en borrador, pero no se pudo publicar el corpus: ${message(error)}` : message(error));
    }
    finally { setBusy(false); }
  }

  function submitUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void upload(false);
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      setResults(await knowledge.search(query, scope));
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(source: KnowledgeSource) {
    if (!window.confirm(`¿Eliminar todos los fragmentos de "${source.source_name}" en este ámbito?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await knowledge.remove(source.source_name, sourceScope(source));
      setSuccess('Eliminación preparada en el borrador. El documento publicado sigue disponible hasta publicar el corpus.');
      setRevision((value) => value + 1);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <Notice error={error || projects.error || agents.error}>{success}</Notice>
      <RagDefinitionsPanel role={role} projects={projects.data ?? []} onAssigned={() => void projects.reload()} />
      <fieldset disabled={busy} className="grid gap-4 sm:grid-cols-2">
        <Field label="Proyecto del conocimiento"><select className={selectClass} value={projectId} onChange={(event) => {
          setProjectId(event.target.value); setAgentId(''); setResults(null); setError(''); setSuccess('');
        }}>
          <option value="">{role === 'administrator' ? 'Corpus global (solo administradores)' : 'Selecciona un proyecto'}</option>
          {projects.data?.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}
        </select></Field>
        <Field label="Agente del conocimiento"><select className={selectClass} value={agentId} disabled={!projectId}
          onChange={(event) => { setAgentId(event.target.value); setResults(null); setError(''); setSuccess(''); }}>
          <option value="">Todo el proyecto / documento compartido</option>
          {projectAgents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
        </select></Field>
      </fieldset>
      <p className="text-sm text-slate-500">La búsqueda de un agente usa sus documentos y los compartidos de su proyecto, nunca los de otro proyecto ni el corpus global. El modelo multilingüe se descarga al primer uso.</p>
      {hasScope && <PublicationControls key={`${projectId}:${agentId}`} kind="knowledge" scope={scope} refresh={revision}
        disabled={busy} onPublished={() => { setRevision((value) => value + 1); setResults(null); }} />}
      <p className="text-sm text-slate-500">La publicación abarca todos los documentos del ámbito seleccionado.
        Puedes añadir o retirar varios documentos en el mismo borrador; las búsquedas usan únicamente la versión publicada.</p>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardContent><form onSubmit={submitUpload} className="space-y-4">
          <h2 className="text-lg font-semibold">Subir documentación</h2>
          <p className="text-sm text-slate-500">Markdown o TXT UTF-8, hasta 2 MiB. Subir de nuevo añade fragmentos; no reemplaza los existentes.</p>
          <Field label="Archivo"><Input key={fileKey} type="file" accept=".md,.txt" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy || !file || !hasScope || Boolean(projects.error || agents.error)}>{busy ? 'Procesando...' : 'Ingerir documento'}</Button>
            <Button type="button" disabled={busy || !file || !hasScope || Boolean(projects.error || agents.error)}
              onClick={(event) => { if (event.currentTarget.form?.reportValidity()) void upload(true); }}>
              Ingerir y publicar corpus
            </Button>
          </div>
        </form></CardContent></Card>
        <Card><CardContent><form onSubmit={search} className="space-y-4">
          <h2 className="text-lg font-semibold">Búsqueda semántica</h2>
          <Field label="Consulta"><Input required maxLength={10000} value={query} onChange={(e) => setQuery(e.target.value)} /></Field>
          <Button type="submit" disabled={busy || !query.trim() || !hasScope || Boolean(projects.error || agents.error)}>{busy ? 'Buscando...' : 'Buscar'}</Button>
        </form></CardContent></Card>
      </div>
      {results && <section className="space-y-3">
        <h2 className="text-lg font-semibold">Resultados</h2>
        {results.length === 0 && <p>No se encontraron fragmentos.</p>}
        {results.map((result) => <Card key={result.id}><CardContent className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="break-all font-medium">{result.source_name}</h3><span className="text-sm text-slate-500">Similitud: {result.score.toFixed(3)}</span></div>
          <p className="whitespace-pre-wrap break-words text-sm">{result.content}</p>
          <Button type="button" size="sm" variant="destructive" disabled={busy} onClick={() => void remove({
            source_name: result.source_name, project_id: result.project_id ?? null,
            agent_id: result.agent_id ?? null, chunks: 0, pending: 0,
          })}>Eliminar documento</Button>
        </CardContent></Card>)}
      </section>}
      {hasScope && <Sources key={`${projectId}:${agentId}:${revision}`} scope={scope}
        disabled={busy} projects={projects.data ?? []} onRemove={remove} onChanged={() => setRevision((value) => value + 1)} />}
    </div>
  );
}
