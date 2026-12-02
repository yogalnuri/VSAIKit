'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { api, message, type Model } from '@/lib/configuration-api';

type ModelForm = Omit<Model, 'id'>;
const empty: ModelForm = {
  name: '', provider: 'groq', model_identifier: '', temperature: 0.2, max_tokens: 4096, is_default: false,
};

export function ModelsPanel() {
  const { data: models, error: loadError, reload } = useResource<Model[]>('/models');
  const [form, setForm] = useState<ModelForm>(empty);
  const [editing, setEditing] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  function edit(model?: Model) {
    setEditing(model?.id ?? null);
    setForm(model ? {
      name: model.name, provider: model.provider, model_identifier: model.model_identifier,
      temperature: model.temperature, max_tokens: model.max_tokens, is_default: model.is_default,
    } : empty);
    setError('');
    setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<Model>(editing ? `/models/${editing}` : '/models', { method: editing ? 'PATCH' : 'POST', body: form });
      setOpen(false);
      setSuccess('Modelo guardado.');
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(model: Model) {
    if (!window.confirm(`¿Eliminar el modelo "${model.name}"?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/models/${model.id}`, { method: 'DELETE' });
      setSuccess('Modelo eliminado.');
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function testModel(model: Model) {
    if (!window.confirm('Se enviará una petición real al proveedor y puede consumir cuota. ¿Continuar?')) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api(`/models/${model.id}/test`, { method: 'POST' });
      setSuccess(`Conexión comprobada: ${model.name}.`);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-slate-500">Gestiona las configuraciones que utilizan los agentes.</p>
        <Button onClick={() => edit()} disabled={busy}>Añadir modelo</Button>
      </div>
      <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
      <Card><CardContent>
        {!models && !loadError ? <p>Cargando modelos...</p> : models?.length === 0 ? <p>No hay modelos configurados.</p> : (
          <Table>
            <TableHeader><TableRow><TableHead>Nombre</TableHead><TableHead>Proveedor</TableHead><TableHead>Identificador</TableHead><TableHead>Temperatura</TableHead><TableHead>Tokens</TableHead><TableHead>Acciones</TableHead></TableRow></TableHeader>
            <TableBody>{models?.map((model) => (
              <TableRow key={model.id}>
                <TableCell>{model.name} {model.is_default && <Badge variant="secondary">Predeterminado</Badge>}</TableCell>
                <TableCell>{model.provider}</TableCell><TableCell>{model.model_identifier}</TableCell>
                <TableCell>{model.temperature}</TableCell><TableCell>{model.max_tokens}</TableCell>
                <TableCell><div className="flex gap-2">
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(model)}>Editar</Button>
                  <Button size="sm" variant="outline" disabled={busy} onClick={() => void testModel(model)}>Probar conexión</Button>
                  <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(model)}>Eliminar</Button>
                </div></TableCell>
              </TableRow>
            ))}</TableBody>
          </Table>
        )}
      </CardContent></Card>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader><DialogTitle>{editing ? 'Editar modelo' : 'Añadir modelo'}</DialogTitle><DialogDescription>El identificador debe corresponder al proveedor configurado.</DialogDescription></DialogHeader>
          <form onSubmit={save} className="space-y-4">
            <Field label="Nombre"><Input required maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Proveedor"><select className={selectClass} value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
              {['groq', 'gemini', 'openrouter', 'ollama'].map((provider) => <option key={provider} value={provider}>{provider}</option>)}
              {!['groq', 'gemini', 'openrouter', 'ollama'].includes(form.provider) && <option value={form.provider}>{form.provider}</option>}
            </select></Field>
            <Field label="Identificador del modelo"><Input required maxLength={150} value={form.model_identifier} onChange={(e) => setForm({ ...form, model_identifier: e.target.value })} /></Field>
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
    </div>
  );
}
