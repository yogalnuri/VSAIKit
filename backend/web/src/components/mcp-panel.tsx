'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { message } from '@/application/configuration';
import type { MCPServer } from '@/domain/configuration';
import type { MCPRegistryServer, MCPTransport } from '@/domain/configuration';
import { MCPCatalogPanel, type MCPCatalogGroup } from '@/components/mcp-catalog-panel';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { PublicationControls } from '@/components/publication-controls';

type EnvRow = { key: string; value: string };
type Tool = { name: string; description: string | null };
type ServerForm = {
  name: string; description: string; deployment_type: 'local' | 'remote'; registry_id: string | null;
  transport_type: MCPServer['transport_type']; command_or_url: string; install_command: string;
  args: string; tools: string; env: EnvRow[]; headers: EnvRow[]; is_active: boolean;
};
const empty: ServerForm = {
  name: '', description: '', deployment_type: 'local', registry_id: null,
  transport_type: 'stdio', command_or_url: '', install_command: '', args: '[]', tools: '[]', env: [], headers: [], is_active: false,
};

function stringArray(raw: string, label: string): string[] {
  let value: unknown;
  try { value = JSON.parse(raw); }
  catch { throw new Error(`${label} debe ser un array JSON de textos.`); }
  if (!Array.isArray(value) || !value.every((item) => typeof item === 'string')) {
    throw new Error(`${label} debe ser un array JSON de textos.`);
  }
  return value;
}

function transportType(type: string): MCPServer['transport_type'] {
  if (type === 'stdio' || type === 'sse' || type === 'streamable-http') return type;
  throw new Error(`Transporte MCP no compatible: ${type}. Configúralo manualmente.`);
}

function secretRows(rows: EnvRow[], previous?: Record<string, string>): Record<string, string> {
  const values: Record<string, string> = Object.create(null);
  for (const row of rows) {
    const key = row.key.trim();
    if (!key || Object.hasOwn(values, key)) throw new Error('Los nombres de variables o cabeceras deben ser únicos y no vacíos.');
    if (row.value === '********' && !previous?.[key]) throw new Error('Introduce el valor de la variable o cabecera nueva.');
    values[key] = row.value;
  }
  return values;
}

export function MCPPanel({ role = 'developer' }: { role?: 'administrator' | 'manager' | 'developer' }) {
  const { configuration } = useServices();
  const { data: servers, error: loadError, reload } = useResource({ kind: 'list', resource: 'mcp-servers' });
  const [form, setForm] = useState<ServerForm>(empty);
  const [editing, setEditing] = useState<MCPServer | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [discovered, setDiscovered] = useState<Record<string, Tool[]>>({});
  const [group, setGroup] = useState<MCPCatalogGroup>('local');
  const [query, setQuery] = useState('');
  const filteredServers = servers?.filter((server) => server.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  const [registry, setRegistry] = useState<MCPRegistryServer>();
  const [connectionIndex, setConnectionIndex] = useState(0);
  const [draftRevision, setDraftRevision] = useState<number>();
  const [publicationRefresh, setPublicationRefresh] = useState(0);
  const [publishedVersion, setPublishedVersion] = useState<number>();

  async function edit(server?: MCPServer) {
    setBusy(true); setError(''); setDraftRevision(undefined); setPublishedVersion(undefined);
    try {
      const publication = server ? await configuration.publication('mcp-servers', server.id) : undefined;
      server = publication?.snapshot ?? server;
      setDraftRevision(server ? publication?.draft_revision ?? 0 : undefined);
      setPublishedVersion(server ? publication?.published_version ?? 0 : undefined);
      setEditing(server ?? null);
      setRegistry(undefined);
      setForm(server ? {
        name: server.name, transport_type: server.transport_type, command_or_url: server.command_or_url,
        install_command: server.install_command ?? '',
        description: server.description ?? '', registry_id: server.registry_id ?? null,
        deployment_type: server.deployment_type ?? (server.transport_type === 'stdio' ? 'local' : 'remote'),
        args: JSON.stringify(server.args_json, null, 2), tools: JSON.stringify(server.enabled_tools_json, null, 2),
        env: Object.entries(server.env_vars_json).map(([key, value]) => ({ key, value })), is_active: server.is_active,
        headers: Object.entries(server.headers_json ?? {}).map(([key, value]) => ({ key, value })),
      } : empty);
      setOpen(true);
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  function registryConnection(entry: MCPRegistryServer, kind: 'local' | 'remote', index: number) {
    const pkg = kind === 'local' ? entry.packages[index] : undefined;
    const connection: MCPTransport | undefined = kind === 'local' ? pkg?.transport : entry.remotes[index];
    if (!connection) throw new Error('No hay una conexión publicada para esta selección.');
    return {
      transport_type: transportType(connection.type), command_or_url: connection.url ?? '',
      env: (pkg?.environmentVariables ?? []).map(({ name }) => ({ key: name, value: '' })),
      headers: (connection.headers ?? []).map(({ name }) => ({ key: name, value: '' })),
    };
  }

  function configure(entry: MCPRegistryServer, kind: 'local' | 'remote') {
    try {
      const connection = registryConnection(entry, kind, 0);
      setRegistry(entry); setConnectionIndex(0); setEditing(null);
      setDraftRevision(undefined); setPublishedVersion(undefined);
      setForm({ ...empty, ...connection, deployment_type: kind, registry_id: entry.id,
        name: `${entry.title} (${kind})`, description: entry.description });
      setError(''); setOpen(true);
    } catch (reason) { setError(message(reason)); }
  }

  async function save(draft: boolean) {
    if (!form.name.trim() || !form.command_or_url.trim()) {
      setError('Completa el nombre y el comando o la URL del servidor MCP.');
      return;
    }
    setBusy(true); setError(''); setSuccess('');
    try {
      const env = secretRows(form.env, editing?.env_vars_json);
      const headers = secretRows(form.headers, editing?.headers_json);
      const body = {
        name: form.name, transport_type: form.transport_type, command_or_url: form.command_or_url,
        install_command: form.install_command,
        description: form.description, deployment_type: form.deployment_type, registry_id: form.registry_id,
        args_json: stringArray(form.args, 'Argumentos'), enabled_tools_json: stringArray(form.tools, 'Herramientas'),
        env_vars_json: env, headers_json: headers, is_active: form.is_active,
        is_draft: draft, expected_draft_revision: draftRevision, expected_published_version: publishedVersion,
      };
      await configuration.saveMCP(editing?.id, body);
      if (editing) setDiscovered((previous) => {
        const next = { ...previous };
        delete next[editing.id];
        return next;
      });
      setOpen(false); setGroup('configured'); setSuccess(draft ? 'Borrador MCP guardado.' : 'Servidor MCP publicado.');
      await reload(); setPublicationRefresh((value) => value + 1);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void save(false);
  }

  async function discover(server: MCPServer) {
    if (!window.confirm('Se conectará al MCP y, para stdio, se ejecutará su comando en el backend. Revisa el comando: un instalador como npx puede descargar paquetes. El descubrimiento actualizará las tools habilitadas, pero no las selecciones ya guardadas en agentes o skills. ¿Continuar?')) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      const tools = await configuration.discoverMCP(server.id);
      setDiscovered((previous) => ({ ...previous, [server.id]: tools }));
      setSuccess(`Descubiertas ${tools.length} herramientas en ${server.name}. Revisa la lista habilitada.`);
      await reload();
      setPublicationRefresh((value) => value + 1);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(server: MCPServer) {
    if (!window.confirm(`¿Eliminar el servidor "${server.name}"?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.removeMCP(server.id);
      setSuccess('Servidor MCP eliminado.'); await reload();
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <p className="text-sm text-slate-500">Los comandos stdio se ejecutan en el backend. Configura solo servidores de confianza.</p>
        {role === 'administrator' && <Button onClick={() => void edit()} disabled={busy}>Configuración manual</Button>}
      </div>
      <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
      <MCPCatalogPanel role={role} disabled={busy || open} selected={group} onSelect={setGroup} onConfigure={configure}
        query={query} onQueryChange={setQuery}>
      {!servers && !loadError ? <p>Cargando servidores...</p> : filteredServers?.length === 0 ? <p>{query.trim() ?
        'No hay servidores configurados que coincidan con la búsqueda.' : 'No hay servidores configurados.'}</p> : (
        <Card><CardContent><Table>
          <TableHeader><TableRow><TableHead>Nombre</TableHead><TableHead>Tipo / transporte</TableHead>
            <TableHead>Descripción</TableHead><TableHead>Herramientas</TableHead><TableHead>Acciones</TableHead></TableRow></TableHeader>
          <TableBody>{filteredServers?.map((server) => (
          <TableRow key={server.id}>
            <TableCell style={{ whiteSpace: 'normal' }}>{server.name}</TableCell>
            <TableCell>{server.deployment_type} · {server.transport_type}<p>{server.is_active ? 'Activo' : 'Inactivo'}</p></TableCell>
            <TableCell className="min-w-64 max-w-md" style={{ whiteSpace: 'pre-wrap' }}>{server.description || 'Sin descripción registrada'}</TableCell>
            <TableCell>
            <div className="flex flex-wrap gap-2">
              {(discovered[server.id] ?? (server.discovered_tools_json?.length ? server.discovered_tools_json :
                server.enabled_tools_json.map((name) => ({ name, description: null })))).map((tool) => (
                <Badge key={tool.name} variant="secondary" title={tool.description ?? undefined}>{tool.name}</Badge>
              ))}
              {server.enabled_tools_json.length === 0 && !discovered[server.id]?.length && <span className="text-sm text-slate-500">Sin herramientas habilitadas.</span>}
            </div>
            </TableCell><TableCell>
            <div className="flex flex-wrap gap-2">
              {role !== 'developer' && <>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => void edit(server)}>Editar</Button>
                <Button size="sm" variant="outline" disabled={busy || !server.is_active} onClick={() => void discover(server)}>Descubrir herramientas</Button>
              </>}
              {role === 'administrator' && <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(server)}>Eliminar</Button>}
            </div>
            <PublicationControls kind="mcp-servers" id={server.id} refresh={publicationRefresh} disabled={busy}
              canPublish={role !== 'developer'} onPublished={async () => {
                await reload(); setPublicationRefresh((value) => value + 1);
              }} />
            </TableCell></TableRow>
        ))}</TableBody></Table></CardContent></Card>
      )}
      </MCPCatalogPanel>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader><DialogTitle>{editing ? 'Editar servidor MCP' : 'Añadir servidor MCP'}</DialogTitle><DialogDescription>Los valores existentes se muestran enmascarados. Al eliminar una variable se borra al guardar.</DialogDescription></DialogHeader>
          {editing && <p className="text-sm">Guarda los cambios como borrador o publícalos directamente. El servidor publicado se mantiene hasta publicar.</p>}
          <p className="text-sm text-slate-500">Para guardar un borrador, indica el nombre, el transporte y el comando o una URL válida.</p>
          <form onSubmit={submit} className="space-y-4">
            <Field label="Nombre" required hint="Nombre visible del servidor MCP en la configuración de Argos."><Input required maxLength={1024} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Descripción"><Textarea maxLength={4000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            {registry && <Field label="Aplicación / endpoint publicado"><select className={selectClass} value={connectionIndex} onChange={(event) => {
              const index = Number(event.target.value);
              try {
                const connection = registryConnection(registry, form.deployment_type, index);
                setConnectionIndex(index); setForm({ ...form, ...connection }); setError('');
              } catch (reason) { setError(message(reason)); }
            }}>
              {form.deployment_type === 'local' ? registry.packages.map((pkg, index) => <option key={index} value={index}>{pkg.registryType}: {pkg.identifier} @ {pkg.version ?? 'versión no indicada'}</option>) :
                registry.remotes.map((remote, index) => <option key={index} value={index}>{remote.type}: {remote.url}</option>)}
            </select></Field>}
            {registry && form.deployment_type === 'local' && <p className="text-sm text-amber-700">Paquete publicado: {registry.packages[connectionIndex]?.identifier}. Instálalo y verifica su versión en el entorno de ejecución. No se genera ni ejecuta un comando de instalación.</p>}
            {!registry && <Field label="Tipo de despliegue"><select className={selectClass} value={form.deployment_type} onChange={(event) => {
              const kind = event.target.value === 'remote' ? 'remote' : 'local';
              setForm({ ...form, deployment_type: kind, transport_type: kind === 'remote' && form.transport_type === 'stdio' ? 'streamable-http' : form.transport_type });
            }}><option value="local">Local: aplicación instalada</option><option value="remote">Remoto: URL alojada por el proveedor</option></select></Field>}
            <Field label="Transporte" hint="Cómo se comunica Argos con el servidor. stdio: proceso local instalado en el backend. SSE o Streamable HTTP: servidor accesible por URL."><select className={selectClass} value={form.transport_type} onChange={(e) => {
              try { setForm({ ...form, transport_type: transportType(e.target.value) }); } catch (reason) { setError(message(reason)); }
            }}><option value="stdio" disabled={form.deployment_type === 'remote'}>stdio</option><option value="sse">SSE</option><option value="streamable-http">Streamable HTTP</option></select></Field>
            <Field label={form.transport_type === 'stdio' ? 'Comando de la aplicación ya instalada en el backend' : 'URL del servidor MCP'} required hint={form.transport_type === 'stdio' ? 'Comando que ejecuta el servidor MCP (por ejemplo, npx o uvx). Debe estar instalado en el backend.' : 'Dirección HTTP(S) completa del servidor MCP.'}><Input required maxLength={2048} value={form.command_or_url} onChange={(e) => setForm({ ...form, command_or_url: e.target.value })} /></Field>
            <Field label="Comando de instalación (opcional, una sola línea)"><Input maxLength={2048} value={form.install_command} onChange={(e) => setForm({ ...form, install_command: e.target.value })} /></Field>
            <Field label="Argumentos (array JSON)" hint='Argumentos del comando en formato JSON, por ejemplo ["-y", "paquete"]. Vacío si no se necesitan.'><Textarea rows={3} value={form.args} onChange={(e) => setForm({ ...form, args: e.target.value })} /></Field>
            <Field label="Herramientas habilitadas (array JSON)" hint='Nombres de las herramientas del servidor que Argos puede usar, en JSON, por ejemplo ["search"].'><Textarea rows={3} value={form.tools} onChange={(e) => setForm({ ...form, tools: e.target.value })} /></Field>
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
            {form.transport_type !== 'stdio' && <fieldset className="space-y-2"><legend className="text-sm font-medium">Cabeceras HTTP / autenticación (enmascaradas al leer)</legend>
              {form.headers.map((row, index) => <div key={index} className="flex gap-2">
                <Input aria-label={`Nombre de cabecera ${index + 1}`} value={row.key} onChange={(event) => setForm({ ...form, headers: form.headers.map((item, i) => i === index ? { ...item, key: event.target.value } : item) })} />
                <Input aria-label={`Valor de cabecera ${index + 1}`} type="password" autoComplete="new-password" value={row.value} onChange={(event) => setForm({ ...form, headers: form.headers.map((item, i) => i === index ? { ...item, value: event.target.value } : item) })} />
                <Button type="button" variant="outline" onClick={() => setForm({ ...form, headers: form.headers.filter((_, i) => i !== index) })}>Quitar</Button>
              </div>)}
              <Button type="button" variant="outline" onClick={() => setForm({ ...form, headers: [...form.headers, { key: '', value: '' }] })}>Añadir cabecera</Button>
              <p className="text-xs text-slate-500">Ejemplo: Authorization con Bearer y un token del proveedor. No se configura OAuth automáticamente.</p>
            </fieldset>}
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /> Servidor activo</label>
            <Notice error={error} />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Publicar'}</Button>
              <Button type="button" variant="outline" disabled={busy} onClick={(event) => {
                if (!event.currentTarget.form?.reportValidity()) {
                  setError('Completa el nombre y el comando o la URL del servidor MCP.');
                  return;
                }
                void save(true);
              }}>Guardar como borrador</Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
