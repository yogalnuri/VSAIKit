'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { useControlPlane } from '@/presentation/providers';

export default function ActivationPage() {
  const token = useRef<HTMLInputElement>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [activated, setActivated] = useState(false);
  const controlPlane = useControlPlane();

  useEffect(() => {
    const fragment = window.location.hash.slice(1);
    if (fragment.startsWith('token=')) {
      if (token.current) token.current.value = new URLSearchParams(fragment).get('token') ?? '';
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
  }, []);

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (password !== confirmation) {
      setError('Las contraseñas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      await controlPlane.activate(token.current?.value ?? '', password, email);
      setPassword(''); setConfirmation(''); setActivated(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'No se pudo activar la cuenta.');
    } finally {
      setBusy(false);
    }
  }

  return <main className="mx-auto flex min-h-dvh max-w-md items-center p-4">
    <section className="card w-full">
      <h1 className="my-4 text-3xl font-bold">Activar cuenta</h1>
      {activated ? <p role="status">Cuenta activada. <Link href="/login">Inicia sesión</Link>.</p> :
        <form className="space-y-4" onSubmit={(event) => void submit(event)}>
          <label className="field">Confirma tu correo<input required type="email" autoComplete="username" maxLength={255} value={email} onChange={(event) => setEmail(event.target.value)} /></label>
          <label className="field">Código de invitación<input ref={token} required type="password" autoComplete="off" maxLength={128} /></label>
          <label className="field">Contraseña nueva<input required type="password" autoComplete="new-password" maxLength={1024} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
          <label className="field">Confirmar contraseña<input required type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>
          <p className="text-xs text-slate-400">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8.</p>
          {error && <p role="alert" className="text-red-300">{error}</p>}
          <button type="submit" className="button w-full" disabled={busy}>{busy ? 'Activando…' : 'Activar cuenta'}</button>
        </form>}
    </section>
  </main>;
}
