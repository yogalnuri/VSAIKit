'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { message } from '@/application/configuration';
import type { LLMProvider } from '@/domain/configuration';
import type { LLMProviderChanges } from '@/application/configuration';

type ProviderForm = { kind: string; display_name: string; base_url: string; enabled: boolean; notes: string };
const empty: ProviderForm = { kind: '', display_name: '', base_url: '', enabled: true, notes: '' };

export function LLMProvidersPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  const { configuration } = useServices();
  const { data, error: loadError, reload } = useResource({ kind: 'list', resource: 'llm-providers' });
  const providers = data ?? [];
  const canManage = role === 'administrator' || role === 'manager';
  const [form, setForm] = useState<ProviderForm>(empty);
  const [editing, setEditing] = useState<LLMProvider | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  function edit(provider?: LLMProvider) {
    setEditing(provider ?? null);
    setForm(provider ? {
      kind: provider.kind, display_name: provider.display_name, base_url: provider.base_url ?? '',
      enabled: provider.enabled, notes: provider.notes ?? '',
    } : empty);
    setError('');
    setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    const changes: LLMProviderChanges = {
      kind: form.kind.trim(), display_name: form.display_name.trim(),
      base_url: form.base_url.trim() || null, enabled: form.enabled, notes: form.notes.trim(),
    };
    try {
      await configuration.saveLLMProvider(editing?.id ?? null, changes);
      setOpen(false);
      setSuccess('Proveedor guardado.');
      await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return (
    <section className="mt-10 space-y-5" aria-labelledby="llm-providers-title">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 id="llm-providers-title" className="text-xl font-semibold text-slate-950">Proveedores de IA</h2>
          <p className="text-sm text-slate-500">Los proyectos solo pueden usar modelos de los proveedores activos. Copilot, Anthropic, Ollama, LM Studio, OpenAI compatible, Antigravity o custom.</p>
        </div>
        {canManage && <Button onClick={() => edit()} disabled={busy}>Añadir proveedor</Button>}
      </div>
      <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
      <Card><CardContent>
        {data === null && !loadError ? <p role="status">Cargando proveedores...</p> : providers.length === 0 ? <p>No hay proveedores configurados.</p> : (
          <Table>
            <TableHeader><TableRow>
              <TableHead>Nombre</TableHead><TableHead>Tipo</TableHead><TableHead>URL base</TableHead>
              <TableHead>Estado</TableHead>{canManage && <TableHead>Acciones</TableHead>}
            </TableRow></TableHeader>
            <TableBody>{providers.map((provider) => (
              <TableRow key={provider.id}>
                <TableCell>{provider.display_name}</TableCell>
                <TableCell><code>{provider.kind}</code></TableCell>
                <TableCell className="break-all">{provider.base_url || 'No indicada'}</TableCell>
                <TableCell>{provider.enabled ? <Badge variant="secondary">Activo</Badge> : <Badge variant="outline">Desactivado</Badge>}</TableCell>
                {canManage && <TableCell><Button size="sm" variant="outline" disabled={busy} onClick={() => edit(provider)}>Editar</Button></TableCell>}
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </CardContent></Card>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{editing ? 'Editar proveedor' : 'Añadir proveedor'}</DialogTitle>
            <DialogDescription>El tipo identifica al proveedor en los modelos (por ejemplo copilot, anthropic u ollama) y no puede cambiarse después.</DialogDescription>
          </DialogHeader>
          <form onSubmit={save} className="space-y-4">
            <Field label="Tipo (identificador)"><Input required disabled={Boolean(editing)} pattern="[a-z][a-z0-9_]{1,49}" maxLength={50} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} /></Field>
            <Field label="Nombre visible"><Input required maxLength={200} value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></Field>
            <Field label="URL base (opcional)"><Input type="url" maxLength={500} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></Field>
            <Field label="Notas"><Input maxLength={2000} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} /> Proveedor activo</label>
            <Notice error={error} />
            <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar proveedor'}</Button>
          </form>
        </DialogContent>
      </Dialog>
    </section>
  );
}
