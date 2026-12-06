'use client';

import { useServices } from '@/components/services-context';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

export function ActivationForm() {
  const { authentication } = useServices();
  const token = useRef<HTMLInputElement>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [activated, setActivated] = useState(false);

  useEffect(() => {
    const fragment = window.location.hash.slice(1);
    if (fragment.startsWith('token=')) {
      if (token.current) token.current.value = new URLSearchParams(fragment).get('token') ?? '';
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (password !== confirmation) {
      setError('Las contraseñas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      const response = await authentication.submit('activate', { token: token.current?.value ?? '', password, email });
      const result = response.body;
      if (!response.ok) {
        setError(typeof result === 'object' && result !== null && 'error' in result && typeof result.error === 'string'
          ? result.error : 'No se pudo activar la cuenta.');
        return;
      }
      if (typeof result !== 'object' || result === null || !('ok' in result) || result.ok !== true) {
        throw new Error('Respuesta de activación no válida.');
      }
      setPassword(''); setConfirmation(''); setActivated(true);
    } catch {
      setError('No se puede conectar con la aplicación.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Activar cuenta</CardTitle>
        <CardDescription>Utiliza la invitación de un solo uso y establece tu contraseña.</CardDescription>
      </CardHeader>
      <CardContent>
        {activated ? <p role="status">Cuenta activada. <Link href="/login">Inicia sesión</Link>.</p> :
          <form onSubmit={submit} className="space-y-4">
            <label htmlFor="activation-email" className="text-sm font-medium">Confirma tu correo</label>
            <Input id="activation-email" type="email" autoComplete="username" required maxLength={255}
              value={email} onChange={(event) => setEmail(event.target.value)} />
            <label htmlFor="activation-token" className="text-sm font-medium">Código de invitación</label>
            <Input id="activation-token" ref={token} type="password" autoComplete="off" required maxLength={128} />
            <label htmlFor="activation-password" className="text-sm font-medium">Contraseña nueva</label>
            <Input id="activation-password" type="password" autoComplete="new-password" required maxLength={1024}
              value={password} onChange={(event) => setPassword(event.target.value)} />
            <label htmlFor="activation-confirmation" className="text-sm font-medium">Confirmar contraseña</label>
            <Input id="activation-confirmation" type="password" autoComplete="new-password" required maxLength={1024}
              value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
            <p className="text-xs text-slate-500">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8.</p>
            {error && <p role="alert" className="text-red-700">{error}</p>}
            <Button type="submit" className="w-full" disabled={busy}>{busy ? 'Activando...' : 'Activar cuenta'}</Button>
          </form>}
      </CardContent>
    </Card>
  );
}
