'use client';

import { useEffect, useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { api, message } from '@/lib/configuration-api';

type Role = 'administrator' | 'manager' | 'developer';
type Group = { id: string; name: string; description: string | null; can_manage: boolean };
type User = { id: string; email: string; role: Role; is_active: boolean };
type Member = User & { is_manager: boolean };
type Kind = 'agent' | 'prompt' | 'model' | 'mcp' | 'skill';
type Grant = { resource_type: Kind; resource_id: string };
type Resource = { id: string; name?: string; slug?: string; version?: number };
type Resources = Record<Kind, Resource[]>;

const kinds: Record<Kind, { label: string; path: string }> = {
  agent: { label: 'Agente', path: '/agents' },
  prompt: { label: 'Prompt', path: '/prompts' },
  model: { label: 'Modelo', path: '/models' },
  mcp: { label: 'Servidor MCP', path: '/mcp-servers' },
  skill: { label: 'Skill', path: '/skills' },
};

function resourceName(resource: Resource): string {
  return resource.name || (resource.slug ? `${resource.slug}${resource.version ? ` v${resource.version}` : ''}` : resource.id);
}

export function GroupsPanel({ administrator }: { administrator: boolean }) {
  const { data: groups, error: loadError, reload } = useResource<Group[]>('/groups');
  const [selectedId, setSelectedId] = useState('');
  const selected = groups?.find((group) => group.id === selectedId);
  const [members, setMembers] = useState<Member[] | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [resources, setResources] = useState<Resources | null>(null);
  const [memberId, setMemberId] = useState('');
  const [memberManager, setMemberManager] = useState(false);
  const [kind, setKind] = useState<Kind>('agent');
  const [resourceId, setResourceId] = useState('');
  const [revision, setRevision] = useState(0);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Group | null>(null);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  useEffect(() => {
    let active = true;
    if (!selectedId || !selected?.can_manage) return () => { active = false; };
    const id = selectedId;
    Promise.all([
      api<Member[]>(`/groups/${id}/members`), api<User[]>('/users'),
      api<Grant[]>(`/groups/${id}/resources`),
      api<Resource[]>('/agents'), api<Resource[]>('/prompts'), api<Resource[]>('/models'),
      api<Resource[]>('/mcp-servers'), api<Resource[]>('/skills'),
    ]).then(([nextMembers, nextUsers, nextGrants, agents, prompts, models, mcp, skills]) => {
      if (!active) return;
      setMembers(nextMembers); setUsers(nextUsers); setGrants(nextGrants);
      setResources({ agent: agents, prompt: prompts, model: models, mcp, skill: skills });
      setError('');
    }).catch((reason: unknown) => { if (active) setError(message(reason)); });
    return () => { active = false; };
  }, [selectedId, selected?.can_manage, revision]);

  function chooseGroup(id: string) {
    setSelectedId(id); setMembers(null); setUsers([]); setGrants([]); setResources(null);
    setMemberId(''); setMemberManager(false); setResourceId(''); setError(''); setSuccess('');
  }

  function edit(group?: Group) {
    setEditing(group ?? null); setName(group?.name ?? ''); setDescription(group?.description ?? '');
    setError(''); setSuccess(''); setOpen(true);
  }

  async function saveGroup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const payload = { name: name.trim(), description: description.trim() || null };
      await api<Group>(editing ? `/groups/${editing.id}` : '/groups', {
        method: editing ? 'PATCH' : 'POST', body: payload,
      });
      setOpen(false); setSuccess('Grupo guardado.'); await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function removeGroup(group: Group) {
    if (!window.confirm(`¿Eliminar el grupo "${group.name}" y sus asignaciones?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/groups/${group.id}`, { method: 'DELETE' });
      chooseGroup(''); setSuccess('Grupo eliminado.'); await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function change(path: string, method: 'PUT' | 'DELETE', body?: unknown) {
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(path, { method, body });
      setMemberId(''); setMemberManager(false); setResourceId('');
      setSuccess('Asignaciones actualizadas.'); setRevision((value) => value + 1);
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  const availableUsers = users.filter((user) => user.is_active && !members?.some((member) => member.id === user.id));
  const member = availableUsers.find((user) => user.id === memberId);
  const availableResources = resources?.[kind].filter((resource) =>
    !grants.some((grant) => grant.resource_type === kind && grant.resource_id === resource.id)) ?? [];

  return <div className="space-y-5">
    {administrator && <div className="flex justify-end"><Button disabled={busy} onClick={() => edit()}>Crear grupo</Button></div>}
    <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
    <Card><CardContent className="space-y-4">
      {!groups && !loadError ? <p>Cargando grupos...</p> : groups?.length === 0 ? <p>No hay grupos disponibles.</p> :
        <Field label="Grupo"><select className={selectClass} value={selectedId} disabled={busy}
          onChange={(event) => chooseGroup(event.target.value)}>
          <option value="">Selecciona un grupo</option>
          {groups?.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
        </select></Field>}
      {selected && <div className="space-y-3">
        <p className="text-sm text-slate-600">{selected.description || 'Sin descripción.'}</p>
        {administrator && <div className="flex gap-2">
          <Button variant="outline" disabled={busy} onClick={() => edit(selected)}>Editar grupo</Button>
          <Button variant="destructive" disabled={busy} onClick={() => void removeGroup(selected)}>Eliminar grupo</Button>
        </div>}
        {!selected.can_manage && <p>No tienes permisos para gestionar este grupo.</p>}
      </div>}
    </CardContent></Card>
    {selected?.can_manage && <Card><CardContent className="space-y-4">
      <h2 className="text-lg font-semibold">Miembros</h2>
      {members === null ? <p>Cargando asignaciones...</p> : <>
        <ul className="space-y-2">{members.map((item) => <li key={item.id} className="flex flex-wrap items-center gap-2 text-sm">
          <span>{item.email}{item.is_manager ? ' (gestor del grupo)' : ''}</span>
          {administrator && item.role === 'manager' && <Button size="sm" variant="outline" disabled={busy}
            onClick={() => void change(
              `/groups/${selected.id}/members/${item.id}`, 'PUT', { is_manager: !item.is_manager },
            )}>{item.is_manager ? 'Quitar gestión' : 'Hacer gestor'}</Button>}
          {(administrator || item.role === 'developer') && <Button size="sm" variant="outline" disabled={busy}
            onClick={() => void change(`/groups/${selected.id}/members/${item.id}`, 'DELETE')}>Quitar</Button>}
        </li>)}</ul>
        <Field label="Añadir miembro"><select className={selectClass} value={memberId} disabled={busy}
          onChange={(event) => { setMemberId(event.target.value); setMemberManager(false); }}>
          <option value="">Selecciona un usuario</option>
          {availableUsers.map((user) => <option key={user.id} value={user.id}>{user.email}</option>)}
        </select></Field>
        {administrator && member?.role === 'manager' && <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={memberManager} onChange={(event) => setMemberManager(event.target.checked)} />
          Puede gestionar este grupo
        </label>}
        <Button disabled={busy || !memberId} onClick={() => void change(
          `/groups/${selected.id}/members/${memberId}`, 'PUT', { is_manager: memberManager },
        )}>Añadir miembro</Button>
      </>}
    </CardContent></Card>}
    {selected?.can_manage && <Card><CardContent className="space-y-4">
      <h2 className="text-lg font-semibold">Recursos asignados</h2>
      {!resources ? <p>Cargando recursos...</p> : <>
        <ul className="space-y-2">{grants.map((grant) => <li key={`${grant.resource_type}:${grant.resource_id}`}
          className="flex flex-wrap items-center gap-2 text-sm">
          <span>{kinds[grant.resource_type].label}: {resourceName(
            resources[grant.resource_type].find((item) => item.id === grant.resource_id) || { id: grant.resource_id },
          )}</span>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void change(
            `/groups/${selected.id}/resources/${grant.resource_type}/${grant.resource_id}`, 'DELETE',
          )}>Quitar</Button>
        </li>)}</ul>
        <Field label="Tipo de recurso"><select className={selectClass} value={kind} disabled={busy}
          onChange={(event) => { const value = event.target.value; if (Object.hasOwn(kinds, value)) setKind(value as Kind); setResourceId(''); }}>
          {Object.entries(kinds).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
        </select></Field>
        <Field label="Recurso"><select className={selectClass} value={resourceId} disabled={busy}
          onChange={(event) => setResourceId(event.target.value)}>
          <option value="">Selecciona un recurso</option>
          {availableResources.map((resource) => <option key={resource.id} value={resource.id}>{resourceName(resource)}</option>)}
        </select></Field>
        <Button disabled={busy || !resourceId} onClick={() => void change(
          `/groups/${selected.id}/resources/${kind}/${resourceId}`, 'PUT',
        )}>Asignar recurso</Button>
      </>}
    </CardContent></Card>}
    <Dialog open={open} onOpenChange={setOpen}><DialogContent>
      <DialogHeader><DialogTitle>{editing ? 'Editar grupo' : 'Crear grupo'}</DialogTitle>
        <DialogDescription>Los recursos se asignan después de crear el grupo.</DialogDescription></DialogHeader>
      <form className="space-y-4" onSubmit={saveGroup}>
        <Field label="Nombre"><Input required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} /></Field>
        <Field label="Descripción"><Input maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} /></Field>
        <Notice error={error} />
        <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar grupo'}</Button>
      </form>
    </DialogContent></Dialog>
  </div>;
}
