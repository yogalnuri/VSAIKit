'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

export function PasswordForm() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [changed, setChanged] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (next !== confirmation) {
      setError('Las contraseñas nuevas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      const response = await fetch('/api/auth/password', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: current, new_password: next }),
      });
      const body: unknown = await response.json();
      if (!response.ok) {
        setError(typeof body === 'object' && body !== null && 'error' in body && typeof body.error === 'string'
          ? body.error : 'No se pudo cambiar la contraseña.');
        return;
      }
      if (typeof body !== 'object' || body === null || !('ok' in body) || body.ok !== true) {
        throw new Error('Respuesta inválida.');
      }
      setCurrent(''); setNext(''); setConfirmation(''); setChanged(true);
    } catch {
      setError('No se puede conectar con la aplicación.');
    } finally {
      setBusy(false);
    }
  }

  if (changed) return <p role="status">Contraseña actualizada. <Link href="/login">Inicia sesión de nuevo</Link>.</p>;
  return <form onSubmit={submit} className="space-y-4">
    <label htmlFor="current-password">Contraseña actual</label>
    <Input id="current-password" type="password" autoComplete="current-password" required maxLength={1024}
      value={current} onChange={(event) => setCurrent(event.target.value)} />
    <label htmlFor="new-password">Nueva contraseña</label>
    <Input id="new-password" type="password" autoComplete="new-password" required maxLength={1024}
      value={next} onChange={(event) => setNext(event.target.value)} />
    <label htmlFor="confirm-password">Confirmar nueva contraseña</label>
    <Input id="confirm-password" type="password" autoComplete="new-password" required maxLength={1024}
      value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
    <p className="text-sm text-slate-500">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8.</p>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    <Button type="submit" disabled={busy}>{busy ? 'Actualizando...' : 'Cambiar contraseña'}</Button>
  </form>;
}
