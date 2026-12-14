'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { message } from '@/application/configuration';
import type { Model } from '@/domain/configuration';

type ModelForm = Pick<Model, 'name' | 'provider' | 'model_identifier' | 'temperature' | 'max_tokens' | 'is_default'>;
type Source = 'openrouter' | 'ollama' | 'lmstudio';
type ModelSource = Source | 'manual';
const sources: { source: Source; label: string }[] = [
  { source: 'openrouter', label: 'OpenRouter · Todos los modelos' },
  { source: 'ollama', label: 'Ollama' }, { source: 'lmstudio', label: 'LM Studio' },
];
const builtInProviders = ['groq', 'gemini', 'openrouter', 'ollama', 'lmstudio'];
const empty: ModelForm = {
  name: '', provider: 'openrouter', model_identifier: '', temperature: 0.2, max_tokens: 4096, is_default: false,
};

export function ModelsPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  const { configuration } = useServices();
  const [selectedSource, setSelectedSource] = useState<ModelSource>('openrouter');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [query, setQuery] = useState('');
  const { data, error: loadError, reload } = useResource(
    { kind: 'model-page', page, pageSize, source: selectedSource, query },
  );
  const modelPage = data?.source === selectedSource && data.query === query ? data : null;
  const models = modelPage?.items;
  const pages = Math.max(1, Math.ceil((modelPage?.total ?? 0) / pageSize));
  const loading = (!modelPage || modelPage.page !== page || modelPage.page_size !== pageSize) && !loadError;
  const catalogs = useResource(role === 'administrator' ? { kind: 'model-catalogs' } : null);
  const providerCatalog = useResource({ kind: 'list', resource: 'llm-providers' });
  const providerKinds = [...new Set([
    ...builtInProviders,
    ...(providerCatalog.data ?? []).filter((provider) => provider.enabled).map((provider) => provider.kind),
  ])];
  const [form, setForm] = useState<ModelForm>(empty);
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [details, setDetails] = useState<Model>();
  const managed = Boolean(models?.find((model) => model.id === editing)?.catalog_source);

  function selectSource(source: ModelSource) {
    setSelectedSource(source);
    setPage(1);
    setError('');
    setSuccess('');
    setDetails(undefined);
  }

  async function synchronize(source: Source) {
    setBusy(true); setError(''); setSuccess('');
    try {
      const result = await configuration.syncModels(source);
      setSuccess(`Catálogo actualizado: ${result.models} modelos disponibles.`);
      await reload();
    } catch (reason) { setError(message(reason)); }
    finally { await catalogs.reload(); setBusy(false); }
  }

  function edit(model?: Model) {
    setEditing(model?.id ?? null);
    setForm(model ? {
      name: model.name, provider: model.provider, model_identifier: model.model_identifier,
      temperature: model.temperature, max_tokens: model.max_tokens, is_default: model.is_default,
    } : { ...empty, provider: selectedSource === 'manual' ? empty.provider : selectedSource });
    setError('');
    setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.saveModel(editing, form);
      setOpen(false);
      setSuccess('Modelo guardado.');
      if (!editing && selectedSource !== 'manual') {
        setSelectedSource('manual');
        setPage(1);
      } else {
        await reload();
      }
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(model: Model) {
    if (!window.confirm(`¿Eliminar el modelo "${model.name}"?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.removeModel(model.id);
      setSuccess('Modelo eliminado.');
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-slate-500">Gestiona las configuraciones que utilizan los agentes.</p>
        {role === 'administrator' && <Button onClick={() => edit()} disabled={busy}>Configuración manual</Button>}
      </div>
      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-medium">Fuente de modelos</legend>
        <div className="grid gap-3 md:grid-cols-3">
          {sources.map(({ source, label }) => {
            const catalog = catalogs.data?.find((item) => item.source === source);
            const selected = selectedSource === source;
            return <Card key={source} className={selected ? 'border-indigo-500 ring-1 ring-indigo-500' : ''}>
              <CardContent className="space-y-2">
                <label className="flex cursor-pointer items-center gap-2 font-semibold">
                  <input type="radio" name="model-source" value={source} checked={selected}
                    disabled={busy || open} onChange={() => selectSource(source)} />
                  {label}
                </label>
                {role === 'administrator' && <>
                  {selected && <>
                    <p className="text-xs text-slate-500">{catalog?.synced_at ?
                      `Última sincronización: ${new Date(catalog.synced_at).toLocaleString()}` : 'Sin sincronizar'}</p>
                    {catalog?.last_error && <p className="text-sm text-amber-700">{catalog.last_error}</p>}
                  </>}
                  <Button variant="outline" disabled={busy || open || !selected}
                    onClick={() => void synchronize(source)}>Refrescar modelos</Button>
                </>}
              </CardContent>
            </Card>;
          })}
        </div>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <input type="radio" name="model-source" value="manual" checked={selectedSource === 'manual'}
            disabled={busy || open} onChange={() => selectSource('manual')} />
          Configuraciones manuales (sin refresco de catálogo)
        </label>
      </fieldset>
      <p className="text-xs text-slate-500">Solo Refrescar modelos consulta al proveedor. Agentes lee la lista guardada en la base de datos. Los modelos retirados se conservan como no disponibles.</p>
      <Notice error={loadError || catalogs.error || (!open ? error : '')}>{success}</Notice>
      <Card><CardContent>
        <label className="mb-4 grid gap-2 text-sm font-medium">Buscar por nombre
          <Input type="search" maxLength={200} value={query} disabled={busy || open} placeholder="Claude, Llama..."
            onChange={(event) => { setQuery(event.target.value); setPage(1); }} />
        </label>
        {loading ? <p role="status">Cargando modelos...</p> : modelPage?.total === 0 ? <p>{query.trim() ?
          'No hay modelos que coincidan con la búsqueda en esta fuente.' : 'No hay modelos en la fuente seleccionada.'}</p> : (
          <Table>
            <TableHeader><TableRow>
              <TableHead>Nombre</TableHead><TableHead>Proveedor</TableHead><TableHead>Modalidad</TableHead>
              <TableHead>Máximo de tokens</TableHead><TableHead>Contexto máximo</TableHead>
              <TableHead>Descripción</TableHead><TableHead>Acciones</TableHead>
            </TableRow></TableHeader>
            <TableBody>{models?.map((model) => (
              <TableRow key={model.id}>
                <TableCell className="min-w-48" style={{ whiteSpace: 'normal' }}>{model.name} {model.is_default && <Badge variant="secondary">Predeterminado</Badge>}</TableCell>
                <TableCell>{model.publisher || model.provider}</TableCell>
                <TableCell className="min-w-40" style={{ whiteSpace: 'normal' }}>{model.modality?.replaceAll('+', ', ') || 'No indicada'}</TableCell>
                <TableCell>{model.max_completion_tokens?.toLocaleString('es-ES') ?? 'No indicado'}</TableCell>
                <TableCell>{model.context_length?.toLocaleString('es-ES') ?? 'No indicado'}</TableCell>
                <TableCell className="min-w-80 max-w-md break-words" style={{ whiteSpace: 'pre-wrap' }}>{model.description || 'No indicada'}</TableCell>
                <TableCell><div className="flex gap-2">
                  {model.is_available === false && <Badge variant="secondary">No disponible</Badge>}
                  <Button size="sm" variant="outline" onClick={() => setDetails(model)}>Información</Button>
                  {role !== 'developer' && <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(model)}>Editar</Button>}
                  {role === 'administrator' && <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(model)}>Eliminar</Button>}
                </div></TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
        <nav aria-label="Paginación de modelos" className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">Modelos por página
            <select className={selectClass} value={pageSize} disabled={busy || open}
              onChange={(event) => { setPageSize(Number(event.target.value)); setPage(1); }}>
              {[10, 25, 50, 100].map((size) => <option key={size} value={size}>{size}</option>)}
            </select>
          </label>
          <p role="status" className="text-sm">{modelPage?.total ?? 0} modelos · Página {modelPage?.page ?? page} de {pages}</p>
          <div className="flex gap-2">
            <Button variant="outline" disabled={busy || open || loading || page <= 1} onClick={() => setPage(page - 1)}>Anterior</Button>
            <Button variant="outline" disabled={busy || open || loading || page >= pages} onClick={() => setPage(page + 1)}>Siguiente</Button>
          </div>
        </nav>
        {modelPage && modelPage.total > 0 && models?.length === 0 && <Button variant="outline"
          onClick={() => setPage(pages)}>Ir a la última página disponible</Button>}
      </CardContent></Card>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader><DialogTitle>{editing ? 'Editar modelo' : 'Añadir modelo'}</DialogTitle><DialogDescription>El identificador debe corresponder al proveedor configurado.</DialogDescription></DialogHeader>
          <form onSubmit={save} className="space-y-4">
            <Field label="Nombre"><Input required disabled={managed} maxLength={1024} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Proveedor"><select disabled={managed} className={selectClass} value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
              {providerKinds.map((provider) => <option key={provider} value={provider}>{provider}</option>)}
              {!providerKinds.includes(form.provider) && <option value={form.provider}>{form.provider}</option>}
            </select></Field>
            <Field label="Identificador del modelo"><Input required disabled={managed} maxLength={1024} value={form.model_identifier} onChange={(e) => setForm({ ...form, model_identifier: e.target.value })} /></Field>
            {managed && <p className="text-xs text-slate-500">Nombre, proveedor e identificador proceden del catálogo. Las preferencias de generación se conservan al sincronizar.</p>}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Temperatura"><Input type="number" step="0.01" required value={form.temperature} onChange={(e) => setForm({ ...form, temperature: Number(e.target.value) })} /></Field>
              <Field label="Máximo de tokens"><Input type="number" min="1" step="1" required value={form.max_tokens} onChange={(e) => setForm({ ...form, max_tokens: Number(e.target.value) })} /></Field>
            </div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} /> Modelo predeterminado</label>
            <Notice error={error} />
            <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar modelo'}</Button>
          </form>
        </DialogContent>
      </Dialog>
      <Dialog open={Boolean(details)} onOpenChange={(value) => { if (!value) setDetails(undefined); }}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-3xl">
          <DialogHeader><DialogTitle>{details?.name}</DialogTitle>
            <DialogDescription>Información completa del modelo recibida del proveedor, sin descartar campos del JSON.</DialogDescription></DialogHeader>
          <section className="space-y-2">
            <h3 className="font-semibold">Endpoints almacenados</h3>
            {details?.endpoints?.length ? <ul className="space-y-1">
              {details.endpoints.map((endpoint, index) => <li key={`${index}:${endpoint}`}><code>{endpoint}</code></li>)}
            </ul> : <p className="text-sm text-slate-500">El proveedor no declara endpoints para este modelo.</p>}
          </section>
          <pre className="overflow-x-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(details?.metadata_json ?? {}, null, 2)}</pre>
        </DialogContent>
      </Dialog>
    </div>
  );
}
