'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { api, message, type Prompt } from '@/lib/configuration-api';

export function PromptsPanel() {
  const { data: prompts, error: loadError, reload } = useResource<Prompt[]>('/prompts');
  const [slug, setSlug] = useState('');
  const [selectedId, setSelectedId] = useState('');
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const slugs = [...new Set(prompts?.map((prompt) => prompt.slug) ?? [])];
  const selectedSlug = slugs.includes(slug) ? slug : slugs[0] ?? '';
  const versions = prompts?.filter((prompt) => prompt.slug === selectedSlug) ?? [];
  const selected = versions.find((prompt) => prompt.id === selectedId) ?? versions.at(-1);

  async function clone() {
    if (!selected) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      const copy = await api<Prompt>(`/prompts/${selected.id}/clone`, { method: 'POST' });
      setSelectedId(copy.id);
      setSuccess(`Creada la versión ${copy.version} a partir de la versión guardada.`);
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!selected || !window.confirm(`¿Eliminar ${selected.slug}, versión ${selected.version}?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/prompts/${selected.id}`, { method: 'DELETE' });
      setSelectedId('');
      setSuccess('Versión eliminada.');
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-4">
        <div className="min-w-52 flex-1"><Field label="Plantilla"><select className={selectClass} value={selectedSlug} disabled={!slugs.length || creating} onChange={(e) => { setSlug(e.target.value); setSelectedId(''); }}>
          {slugs.map((item) => <option key={item} value={item}>{item}</option>)}
        </select></Field></div>
        <div className="min-w-32"><Field label="Versión"><select className={selectClass} value={selected?.id ?? ''} disabled={!versions.length || creating} onChange={(e) => setSelectedId(e.target.value)}>
          {versions.map((prompt) => <option key={prompt.id} value={prompt.id}>v{prompt.version}{prompt.is_active ? ' · activa' : ' · inactiva'}</option>)}
        </select></Field></div>
        <Button variant="outline" onClick={() => { setCreating(true); setError(''); setSuccess(''); }}>Nueva plantilla</Button>
        <Button variant="outline" disabled={!selected || creating || busy} onClick={() => void clone()}>Clonar nueva versión</Button>
        <Button variant="destructive" disabled={!selected || creating || busy} onClick={() => void remove()}>Eliminar versión</Button>
      </div>
      <Notice error={loadError || error}>{success}</Notice>
      {!prompts && !loadError ? <p>Cargando prompts...</p> : (creating || selected) ? (
        <PromptEditor key={creating ? 'new' : selected?.id} prompt={creating ? undefined : selected} onCancel={() => setCreating(false)} onSaved={async (saved) => {
          setSlug(saved.slug); setSelectedId(saved.id); setCreating(false); setSuccess('Plantilla guardada.'); await reload();
        }} />
      ) : <p className="text-sm text-slate-500">No hay plantillas configuradas.</p>}
    </div>
  );
}

function PromptEditor({ prompt, onCancel, onSaved }: { prompt?: Prompt; onCancel: () => void; onSaved: (prompt: Prompt) => Promise<void> }) {
  const [slug, setSlug] = useState(prompt?.slug ?? '');
  const [system, setSystem] = useState(prompt?.system_prompt ?? '');
  const [user, setUser] = useState(prompt?.user_prompt_template ?? '');
  const [schema, setSchema] = useState(prompt?.output_schema_json ? JSON.stringify(prompt.output_schema_json, null, 2) : '');
  const [active, setActive] = useState(prompt?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      let outputSchema: Record<string, unknown> | null = null;
      if (schema.trim()) {
        const parsed: unknown = JSON.parse(schema);
        if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
          throw new Error('El esquema debe ser un objeto JSON.');
        }
        outputSchema = parsed as Record<string, unknown>;
      }
      const body = { system_prompt: system, user_prompt_template: user, output_schema_json: outputSchema, is_active: active };
      const saved = await api<Prompt>(prompt ? `/prompts/${prompt.id}` : '/prompts', {
        method: prompt ? 'PATCH' : 'POST',
        body: prompt ? body : { ...body, slug, version: 1 },
      });
      await onSaved(saved);
    } catch (error) { setError(error instanceof SyntaxError ? 'El esquema JSON no es válido.' : message(error)); }
    finally { setBusy(false); }
  }

  return (
    <Card><CardContent><form onSubmit={save} className="space-y-4">
      {!prompt && <Field label="Slug"><Input required maxLength={100} value={slug} onChange={(e) => setSlug(e.target.value)} /></Field>}
      <Field label="Prompt de sistema"><Textarea required rows={7} value={system} onChange={(e) => setSystem(e.target.value)} /></Field>
      <Field label="Plantilla de usuario"><Textarea required rows={7} value={user} onChange={(e) => setUser(e.target.value)} /></Field>
      <Field label="Esquema de salida JSON (opcional)"><Textarea rows={5} value={schema} onChange={(e) => setSchema(e.target.value)} placeholder='{"type": "object"}' /></Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Versión activa</label>
      <Notice error={error} />
      <div className="flex gap-2"><Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar plantilla'}</Button>{!prompt && <Button type="button" variant="outline" onClick={onCancel}>Cancelar</Button>}</div>
    </form></CardContent></Card>
  );
}
