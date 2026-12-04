'use client';

import { useState } from 'react';
import { useControlPlane } from './providers';

export function PasswordForm({ onChanged, disabled }: { onChanged: () => void; disabled: boolean }) {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const controlPlane = useControlPlane();

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (next !== confirmation) {
      setError('Las contraseñas nuevas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      await controlPlane.changePassword(current, next);
      setCurrent(''); setNext(''); setConfirmation('');
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'No se pudo cambiar la contraseña.');
    } finally {
      setBusy(false);
    }
  }

  return <form className="card space-y-4" onSubmit={(event) => void submit(event)}>
    <h2 className="text-lg font-semibold">Cambiar contraseña</h2>
    <label className="field">Contraseña actual<input required type="password" autoComplete="current-password" maxLength={1024} value={current} onChange={(event) => setCurrent(event.target.value)} /></label>
    <label className="field">Nueva contraseña<input required type="password" autoComplete="new-password" maxLength={1024} value={next} onChange={(event) => setNext(event.target.value)} /></label>
    <label className="field">Confirmar nueva contraseña<input required type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>
    <p className="text-xs text-slate-400">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8. Tendrás que iniciar sesión de nuevo.</p>
    {error && <p role="alert" className="text-red-300">{error}</p>}
    <button className="button w-full" type="submit" disabled={busy || disabled}>{busy ? 'Actualizando…' : 'Cambiar contraseña'}</button>
  </form>;
}
