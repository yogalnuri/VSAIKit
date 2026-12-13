'use client';

import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { message, type IdentityProvider, type IdentityProviderChanges, type IdentityProviders } from '@/application/configuration';
import { Field, Notice, selectClass } from '@/components/configuration-common';
import { useServices } from '@/components/services-context';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

const empty: IdentityProviderChanges = {
  id: '', name: '', issuer: '', client_id: '', client_secret: '',
  token_auth_method: 'client_secret_basic', pkce_s256_supported: false,
  trust_email_claim: false, is_enabled: true,
};

export function IdentityProvidersPanel() {
  const { configuration } = useServices();
  const [data, setData] = useState<IdentityProviders>();
  const [form, setForm] = useState(empty);
  const [editing, setEditing] = useState<IdentityProvider>();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const reload = useCallback(async () => {
    setData(await configuration.identityProviders());
  }, [configuration]);

  useEffect(() => {
    let active = true;
    configuration.identityProviders().then((value) => {
      if (active) setData(value);
    }).catch((reason: unknown) => {
      if (active) setError(message(reason));
    });
    return () => { active = false; };
  }, [configuration]);

  function edit(provider?: IdentityProvider) {
    setEditing(provider);
    setForm(provider ? {
      id: provider.id, name: provider.name, issuer: provider.issuer, client_id: provider.client_id,
      token_auth_method: provider.token_auth_method, pkce_s256_supported: provider.pkce_s256_supported,
      trust_email_claim: provider.trust_email_claim, is_enabled: provider.is_enabled, client_secret: '',
    } : { ...empty });
    setError(''); setSuccess(''); setOpen(true);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const { client_secret: secret, ...values } = form;
      await configuration.saveIdentityProvider(editing?.id, {
        ...values, ...(secret ? { client_secret: secret } : {}),
      });
      setForm({ ...empty }); setOpen(false);
      await reload();
      setSuccess('Proveedor guardado. Los cambios se aplican a los nuevos accesos SSO.');
    } catch (reason) { setError(message(reason)); }
    finally { setBusy(false); }
  }

  return <div className="space-y-5">
    <div className="flex justify-end"><Button disabled={busy || !data} onClick={() => edit()}>Añadir IdP</Button></div>
    <Notice error={!open ? error : ''}>{success}</Notice>
    <p className="text-sm">Registra esta URI de redirección en el IdP: <code>{data?.redirect_uri || 'SSO_REDIRECT_URI no configurada en el backend'}</code>.
      Se requiere OpenID Connect con PKCE S256 y firmas RS256.</p>
    <Card><CardContent>
      {!data ? <p>Cargando proveedores...</p> : !data.providers.length ? <p>No hay proveedores configurados.</p> :
        <Table>
          <TableHeader><TableRow><TableHead>Nombre</TableHead><TableHead>Issuer</TableHead><TableHead>Estado</TableHead><TableHead>Origen</TableHead><TableHead>Acciones</TableHead></TableRow></TableHeader>
          <TableBody>{data.providers.map((provider) => <TableRow key={provider.id}>
            <TableCell>{provider.name}<p className="text-xs text-slate-500">{provider.id}</p></TableCell>
            <TableCell className="break-all">{provider.issuer}</TableCell>
            <TableCell>{provider.is_enabled ? 'Activo' : 'Desactivado'}</TableCell>
            <TableCell>{provider.source === 'environment' ? 'Variable de entorno' : 'Administración'}</TableCell>
            <TableCell><Button variant="outline" disabled={busy || provider.source === 'environment'} onClick={() => edit(provider)}>Editar</Button></TableCell>
          </TableRow>)}</TableBody>
        </Table>}
    </CardContent></Card>
    <p className="text-sm text-slate-600">Los proveedores del entorno, incluido Google si ya está configurado, se conservan y se editan en SSO_PROVIDERS_JSON.
      Desactivar un IdP impide nuevos accesos, pero no revoca sesiones existentes ni elimina sus vinculaciones.</p>
    <Dialog open={open} onOpenChange={(value) => {
      if (busy) return;
      setOpen(value);
      if (!value) setForm({ ...empty });
    }}>
      <DialogContent>
        <DialogHeader><DialogTitle>{editing ? 'Editar IdP' : 'Añadir IdP'}</DialogTitle>
          <DialogDescription>El identificador y el issuer no se pueden cambiar después de crear el proveedor. El secreto nunca se devuelve en las respuestas.</DialogDescription>
        </DialogHeader>
        <form onSubmit={save} className="space-y-3">
          <Notice error={error} />
          <Field label="Identificador"><Input required disabled={busy || !!editing} pattern="[a-z0-9][a-z0-9_-]{0,31}" maxLength={32} value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} placeholder="entra" /></Field>
          <Field label="Nombre visible"><Input required disabled={busy} maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Issuer HTTPS (sin / final)"><Input required type="url" disabled={busy || !!editing} maxLength={512} value={form.issuer} onChange={(e) => setForm({ ...form, issuer: e.target.value })} placeholder="https://idp.example/realms/equipo" /></Field>
          <Field label="ID del cliente"><Input required disabled={busy} maxLength={512} value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })} /></Field>
          <Field label={editing ? 'Nuevo secreto (vacío para conservar el actual)' : 'Secreto del cliente'}><Input type="password" required={!editing} disabled={busy} autoComplete="new-password" maxLength={4096} value={form.client_secret ?? ''} onChange={(e) => setForm({ ...form, client_secret: e.target.value })} /></Field>
          <Field label="Autenticación del cliente"><select className={selectClass} disabled={busy} value={form.token_auth_method}
            onChange={(e) => setForm({ ...form, token_auth_method: e.target.value === 'client_secret_post' ? 'client_secret_post' : 'client_secret_basic' })}>
            <option value="client_secret_basic">client_secret_basic</option><option value="client_secret_post">client_secret_post</option>
          </select></Field>
          <label className="flex gap-2 text-sm"><input type="checkbox" disabled={busy} checked={form.is_enabled} onChange={(e) => setForm({ ...form, is_enabled: e.target.checked })} />Proveedor activo</label>
          <label className="flex gap-2 text-sm"><input type="checkbox" disabled={busy} checked={form.pkce_s256_supported} onChange={(e) => setForm({ ...form, pkce_s256_supported: e.target.checked })} />PKCE S256 confirmado aunque no esté anunciado en discovery</label>
          <label className="flex gap-2 text-sm"><input type="checkbox" disabled={busy} checked={form.trust_email_claim} onChange={(e) => setForm({ ...form, trust_email_claim: e.target.checked })} />Confiar en email cuando el IdP omite email_verified</label>
          <p className="text-xs text-slate-600">Activa la confianza en email solo si el IdP garantiza que el correo está verificado; puede vincular automáticamente cuentas existentes.</p>
          <Button type="submit" disabled={busy}>{busy ? 'Guardando...' : 'Guardar proveedor'}</Button>
        </form>
      </DialogContent>
    </Dialog>
  </div>;
}
