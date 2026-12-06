'use client';

import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';

import { Field, Notice, selectClass, useResource } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { message } from '@/application/configuration';

type Role = 'administrator' | 'manager' | 'developer';
type Account = { id: string; email: string; full_name: string | null; role: Role; is_active: boolean };
type AccountForm = { email: string; full_name: string; role: Role; is_active: boolean };
const empty: AccountForm = { email: '', full_name: '', role: 'developer', is_active: true };
const labels: Record<Role, string> = {
  administrator: 'Administrador', manager: 'Gestor', developer: 'Developer',
};

export function UsersPanel() {
  const { configuration } = useServices();
  const { data: accounts, error: loadError, reload } = useResource({ kind: 'list', resource: 'users' });
  const [form, setForm] = useState<AccountForm>(empty);
  const [editing, setEditing] = useState<Account | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [busy, setBusy] = useState(false);

  function edit(account?: Account) {
    setEditing(account ?? null);
    setForm(account ? {
      email: account.email, full_name: account.full_name ?? '', role: account.role, is_active: account.is_active,
    } : empty);
    setError(''); setSuccess(''); setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const email = form.email.trim();
      const fullName = form.full_name.trim() || null;
      if (editing) {
        const changes: Partial<Omit<Account, 'id'>> = {};
        if (email !== editing.email) changes.email = email;
        if (fullName !== editing.full_name) changes.full_name = fullName;
        if (form.role !== editing.role) changes.role = form.role;
        if (form.is_active !== editing.is_active) changes.is_active = form.is_active;
        if (Object.keys(changes).length) {
          await configuration.saveAccount(editing.id, changes);
        }
        setSuccess('Usuario actualizado.');
      } else {
        await configuration.saveAccount(undefined, { email, full_name: fullName, role: form.role });
        setSuccess('Usuario creado. La invitación se ha enviado al servidor de correo.');
      }
      setOpen(false);
      await reload();
    } catch (reason) { setError(message(reason)); await reload(); }
    finally { setBusy(false); }
  }

  async function reissue(account: Account) {
    if (!window.confirm(`¿Invalidar la invitación anterior de ${account.email} y crear otra?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.sendInvitation(account.id);
      setSuccess('Invitación enviada al servidor de correo.');
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function revoke(account: Account) {
    if (!window.confirm(`¿Revocar la invitación de ${account.email}?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.revokeInvitation(account.id);
      setSuccess('Invitación revocada.');
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  async function remove(account: Account) {
    if (!window.confirm(`¿Eliminar la cuenta ${account.email}?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await configuration.removeAccount(account.id);
      setSuccess('Usuario eliminado.');
      await reload();
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-5">
    <div className="flex justify-end"><Button disabled={busy} onClick={() => edit()}>Crear usuario</Button></div>
    <Notice error={loadError || (!open ? error : '')}>{success}</Notice>
    <Card><CardContent>
      {!accounts && !loadError ? <p>Cargando usuarios...</p> : accounts?.length === 0 ? <p>No hay usuarios.</p> :
        <Table>
          <TableHeader><TableRow><TableHead>Correo</TableHead><TableHead>Nombre</TableHead><TableHead>Rol</TableHead><TableHead>Estado</TableHead><TableHead>Acciones</TableHead></TableRow></TableHeader>
          <TableBody>{accounts?.map((account) => <TableRow key={account.id}>
            <TableCell>{account.email}</TableCell><TableCell>{account.full_name || '—'}</TableCell>
            <TableCell>{labels[account.role]}</TableCell><TableCell>{account.is_active ? 'Activo' : 'Inactivo'}</TableCell>
            <TableCell><div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" disabled={busy} onClick={() => edit(account)}>Editar</Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void reissue(account)}>Nueva invitación</Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => void revoke(account)}>Revocar invitación</Button>
              <Button size="sm" variant="destructive" disabled={busy} onClick={() => void remove(account)}>Eliminar</Button>
            </div></TableCell>
          </TableRow>)}</TableBody>
        </Table>}
    </CardContent></Card>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader><DialogTitle>{editing ? 'Editar usuario' : 'Crear usuario'}</DialogTitle>
          <DialogDescription>El usuario recibirá una invitación por correo para establecer su contraseña.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <Field label="Correo"><Input type="email" required maxLength={255} value={form.email}
            onChange={(event) => setForm({ ...form, email: event.target.value })} /></Field>
          <Field label="Nombre completo"><Input maxLength={255} value={form.full_name}
            onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></Field>
          <Field label="Rol"><select className={selectClass} value={form.role}
            onChange={(event) => setForm({ ...form, role: event.target.value as Role })}>
            {Object.entries(labels).map(([role, label]) => <option key={role} value={role}>{label}</option>)}
          </select></Field>
          {editing && <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_active}
            onChange={(event) => setForm({ ...form, is_active: event.target.checked })} /> Cuenta activa</label>}
          {editing && <p className="text-sm text-slate-500">Cambiar correo, rol o estado invalida las sesiones existentes.</p>}
          <Notice error={error} />
          <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar usuario'}</Button>
        </form>
      </DialogContent>
    </Dialog>
  </div>;
}
