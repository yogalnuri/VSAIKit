'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { api, message, type MCPServer } from '@/lib/configuration-api';

type EnvRow = { key: string; value: string };
type Tool = { name: string; description: string | null };
type ServerForm = {
  name: string; transport_type: 'stdio' | 'sse'; command_or_url: string;
  args: string; tools: string; env: EnvRow[]; is_active: boolean;
};
const empty: ServerForm = { name: '', transport_type: 'stdio', command_or_url: '', args: '[]', tools: '[]', env: [], is_active: true };

function stringArray(raw: string, label: string): string[] {
  let value: unknown;
  try { value = JSON.parse(raw); }
  catch { throw new Error(`${label} debe ser un array JSON de textos.`); }
  if (!Array.isArray(value) || !value.every((item) => typeof item === 'string')) {
    throw new Error(`${label} debe ser un array JSON de textos.`);
  }
  return value;
}

export function MCPPanel() {
  const { data: servers, error: loadError, reload } = useResource<MCPServer[]>('/mcp-servers');
  const [form, setForm] = useState<ServerForm>(empty);
  const [editing, setEditing] = useState<MCPServer | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [discovered, setDiscovered] = useState<Record<string, Tool[]>>({});

  function edit(server?: MCPServer) {
    setEditing(server ?? null);
    setForm(server ? {
      name: server.name, transport_type: server.transport_type, command_or_url: server.command_or_url,
      args: JSON.stringify(server.args_json, null, 2), tools: JSON.stringify(server.enabled_tools_json, null, 2),
      env: Object.entries(server.env_vars_json).map(([key, value]) => ({ key, value })), is_active: server.is_active,
    } : empty);
    setError(''); setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const env: Record<string, string> = Object.create(null);
      for (const row of form.env) {
        const key = row.key.trim();
        if (!key || Object.hasOwn(env, key)) throw new Error('Las variables deben tener nombres únicos y no vacíos.');
        if (row.value === '********' && !editing?.env_vars_json[key]) {
          throw new Error('Introduce un valor para la variable nueva o renombrada.');
        }
        env[key] = row.value;
      }
      const body = {
        name: form.name, transport_type: form.transport_type, command_or_url: form.command_or_url,
        args_json: stringArray(form.args, 'Argumentos'), enabled_tools_json: stringArray(form.tools, 'Herramientas'),
        env_vars_json: env, is_active: form.is_active,
      };
      await api<MCPServer>(editing ? `/mcp-servers/${editing.id}` : '/mcp-servers', { method: editing ? 'PATCH' : 'POST', body });
      if (editing) setDiscovered((previous) => {
        const next = { ...previous };
        delete next[editing.id];
        return next;
      });
      setOpen(false); setSuccess('Servidor MCP guardado.'); await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function discover(server: MCPServer) {
    if (!window.confirm('Se conectará al servidor y, para stdio, se ejecutará su comando. El descubrimiento reemplaza las herramientas habilitadas. ¿Continuar?')) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      const tools = await api<Tool[]>(`/mcp-servers/${server.id}/discover`, { method: 'POST' });
      setDiscovered((previous) => ({ ...previous, [server.id]: tools }));
      setSuccess(`Descubiertas ${tools.length} herramientas en ${server.name}. Revisa la lista habilitada.`);
      await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(server: MCPServer) {
    if (!window.confirm(`¿Eliminar el servidor "${server.name}"?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/mcp-servers/${server.id}`, { method: 'DELETE' });
      setSuccess('Servidor MCP eliminado.'); await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-slate-500">Los comandos stdio se ejecutan en el backend. Configura solo servidores de confianza.</p>
        <Button onClick={() => edit()} disabled={busy}>Añadir servidor</Button>
      </div>
      <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
      {!servers && !loadError ? <p>Cargando servidores...</p> : servers?.length === 0 ? <p>No hay servidores configurados.</p> : (
        <div className="grid gap-4 lg:grid-cols-2">{servers?.map((server) => (
          <Card key={server.id}><CardContent className="space-y-4">
            <div className="flex justify-between gap-4"><div><h2 className="font-semibold">{server.name}</h2><p className="text-sm text-slate-500">{server.transport_type} · {server.is_active ? 'Activo' : 'Inactivo'}</p></div></div>
            <div className="flex flex-wrap gap-2">
              {(discovered[server.id] ?? server.enabled_tools_json.map((name) => ({ name, description: null }))).map((tool) => (
                <Badge key={tool.name} variant="secondary" title={tool.description ?? undefined}>{tool.name}</Badge>
              ))}
              {server.enabled_tools_json.length === 0 && !discovered[server.id]?.length && <span className="text-sm text-slate-500">Sin herramientas habilitadas.</span>}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(server)}>Editar</Button>
              <Button size="sm" variant="outline" disabled={busy || !server.is_active} onClick={() => void discover(server)}>Descubrir herramientas</Button>
              <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(server)}>Eliminar</Button>
            </div>
          </CardContent></Card>
        ))}</div>
      )}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader><DialogTitle>{editing ? 'Editar servidor MCP' : 'Añadir servidor MCP'}</DialogTitle><DialogDescription>Los valores existentes se muestran enmascarados. Al eliminar una variable se borra al guardar.</DialogDescription></DialogHeader>
          <form onSubmit={save} className="space-y-4">
            <Field label="Nombre"><Input required maxLength={100} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Transporte"><select className={selectClass} value={form.transport_type} onChange={(e) => setForm({ ...form, transport_type: e.target.value as 'stdio' | 'sse' })}><option value="stdio">stdio</option><option value="sse">sse</option></select></Field>
            <Field label="Comando o URL"><Input required maxLength={500} value={form.command_or_url} onChange={(e) => setForm({ ...form, command_or_url: e.target.value })} /></Field>
            <Field label="Argumentos (array JSON)"><Textarea rows={3} value={form.args} onChange={(e) => setForm({ ...form, args: e.target.value })} /></Field>
            <Field label="Herramientas habilitadas (array JSON)"><Textarea rows={3} value={form.tools} onChange={(e) => setForm({ ...form, tools: e.target.value })} /></Field>
            <fieldset className="space-y-2"><legend className="text-sm font-medium">Variables de entorno</legend>
              {form.env.map((row, index) => (
                <div key={index} className="flex flex-wrap gap-2">
                  <Input aria-label={`Nombre de variable ${index + 1}`} className="min-w-32 flex-1" value={row.key} onChange={(e) => setForm({ ...form, env: form.env.map((item, i) => i === index ? { ...item, key: e.target.value } : item) })} />
                  <Input aria-label={`Valor de variable ${index + 1}`} className="min-w-32 flex-1" type="password" autoComplete="new-password" value={row.value} onChange={(e) => setForm({ ...form, env: form.env.map((item, i) => i === index ? { ...item, value: e.target.value } : item) })} />
                  <Button type="button" variant="outline" onClick={() => setForm({ ...form, env: form.env.filter((_, i) => i !== index) })}>Quitar</Button>
                </div>
              ))}
              <Button type="button" variant="outline" onClick={() => setForm({ ...form, env: [...form.env, { key: '', value: '' }] })}>Añadir variable</Button>
            </fieldset>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Servidor activo</label>
            <Notice error={error} />
            <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar servidor'}</Button>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
