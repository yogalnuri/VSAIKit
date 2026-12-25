'use client';

import { useServices } from '@/components/services-context';

import { useState, useSyncExternalStore, type FormEvent } from 'react';
import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { SsoProviders } from '@/components/sso-providers';
import type { SsoProvider } from '@/domain/sso';

function subscribeToHash(onChange: () => void) {
  window.addEventListener('hashchange', onChange);
  return () => window.removeEventListener('hashchange', onChange);
}

function readTokenFromHash() {
  const fragment = window.location.hash.slice(1);
  return fragment.startsWith('token=') ? new URLSearchParams(fragment).get('token') ?? '' : '';
}

export function ActivationForm({ providers = [], ssoError = false }: { providers?: SsoProvider[]; ssoError?: boolean }) {
  const { authentication } = useServices();
  const hashToken = useSyncExternalStore(subscribeToHash, readTokenFromHash, () => '');
  const [typedToken, setTypedToken] = useState<string | null>(null);
  const token = typedToken ?? hashToken;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [activated, setActivated] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    if (password !== confirmation) {
      setError('Las contraseñas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      const response = await authentication.submit('activate', { token, password, email });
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
            <Input id="activation-token" type="password" autoComplete="off" required maxLength={128}
              value={token} onChange={(event) => setTypedToken(event.target.value)} />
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
        {!activated && ssoError && <p role="alert" className="mt-4 text-red-700">
          No se pudo activar la cuenta con inicio de sesión único. Comprueba que el correo verificado coincida con la invitación.
        </p>}
        {!activated && <SsoProviders providers={providers} mode="activate" token={token} />}
      </CardContent>
    </Card>
  );
}
