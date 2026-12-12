'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState } from 'react';
import type { LoginStep } from '@/application/control-plane';
import type { SsoProvider } from '@/domain/types';
import { useControlPlane } from '@/presentation/providers';

function GoogleLogo() {
  return <svg aria-hidden="true" viewBox="0 0 48 48" className="h-4 w-4">
    <path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.6 17.7 9.5 24 9.5z" />
    <path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.6 5.9c4.4-4.1 7-10.1 7-17.6z" />
    <path fill="#FBBC05" d="M10.5 28.7c-.5-1.5-.8-3-.8-4.7s.3-3.2.8-4.7l-7.9-6.1C.9 16.5 0 20.1 0 24s.9 7.5 2.6 10.8l7.9-6.1z" />
    <path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.8 2.3-8.3 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.1C6.5 42.6 14.6 48 24 48z" />
  </svg>;
}

export default function LoginPage() {
  return <Suspense fallback={null}><LoginForm /></Suspense>;
}

function LoginForm() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [code, setCode] = useState('');
  const [step, setStep] = useState<'identify' | 'password_change' | LoginStep>('identify');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [providers, setProviders] = useState<SsoProvider[]>([]);
  const ssoFailed = useSearchParams().get('sso') === 'error';
  const router = useRouter();
  const query = useQueryClient();
  const controlPlane = useControlPlane();
  useEffect(() => {
    controlPlane.ssoProviders().then(setProviders).catch(() => setProviders([]));
  }, [controlPlane]);
  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(''); setNotice('');
    if (['activation', 'initial_administrator', 'password_change'].includes(step) && newPassword !== confirmation) {
      setError('Las contraseñas nuevas no coinciden.');
      return;
    }
    setBusy(true);
    try {
      if (step === 'identify') {
        setStep(await controlPlane.identify(email));
        return;
      }
      if (step === 'password_change' || step === 'activation' || step === 'initial_administrator') {
        if (step === 'password_change') await controlPlane.changePassword(password, newPassword);
        else if (step === 'activation') await controlPlane.activate(code, newPassword, email);
        else await controlPlane.initialAdministrator(email, newPassword);
        setPassword(''); setNewPassword(''); setConfirmation('');
        setCode(''); setStep('password');
        setNotice('Contraseña establecida. Inicia sesión.');
        return;
      }
      if (await controlPlane.login(email, password) === 'password_change_required') {
        setStep('password_change');
        return;
      }
      query.clear(); router.replace('/new');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Error de conexión.'); }
    finally { setBusy(false); }
  }
  return <main className="mx-auto flex min-h-dvh max-w-md items-center p-4">
    <div className="w-full space-y-4">
    <section className="card w-full">
      <p className="text-sm text-cyan-300">AI DELIVERY CONTROL PLANE</p>
      <h1 className="my-4 text-3xl font-bold">{step === 'password_change' ? 'Actualizar contraseña' :
        step === 'activation' || step === 'initial_administrator' ? 'Establecer contraseña' : 'Iniciar sesión'}</h1>
      <form className="space-y-4" onSubmit={(event) => void submit(event)}>
        {step === 'identify' && <label className="field">Correo<input required type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} /></label>}
        {step !== 'identify' && <p className="text-sm">Usuario: {email}</p>}
        {(step === 'password' || step === 'password_change') && <label className="field">Contraseña<input required type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>}
        {step === 'activation' && <label className="field">Código de activación<input required type="password" autoComplete="off" maxLength={128} value={code} onChange={(event) => setCode(event.target.value)} /></label>}
        {(step === 'password_change' || step === 'activation' || step === 'initial_administrator') && <>
          <label className="field">Nueva contraseña<input required type="password" autoComplete="new-password" maxLength={1024} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
          <label className="field">Confirmar nueva contraseña<input required type="password" autoComplete="new-password" maxLength={1024} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} /></label>
          <p className="text-xs text-slate-400">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8.</p>
        </>}
        {error && <p role="alert" className="text-red-300">{error}</p>}
        {notice && <p role="status" className="text-green-300">{notice}</p>}
        <button type="submit" className="button w-full" disabled={busy}>{busy ? 'Procesando…' : step === 'identify' ? 'Continuar' : step === 'password' ? 'Entrar' : 'Guardar contraseña'}</button>
        {step !== 'identify' && <button type="button" className="button-secondary w-full" disabled={busy} onClick={() => {
          setStep('identify'); setError(''); setPassword(''); setNewPassword(''); setConfirmation(''); setCode('');
        }}>Cambiar usuario</button>}
        {step === 'identify' && <button type="button" className="button-secondary w-full" onClick={() => { setEmail('demo@argos-ai.dev'); setPassword('DemoArgos2026!'); }}>Usar cuenta demo</button>}
      </form>
      <p className="mt-4 text-xs text-slate-400">Cuenta demo solo para desarrollo. La sesión caduca según la configuración del backend.</p>
    </section>
    {providers.length > 0 && <section aria-labelledby="sso-login-title" className="card w-full">
      <h2 id="sso-login-title" className="text-lg font-semibold">Inicio de sesión único</h2>
      <p className="mt-1 text-sm text-slate-400">Entra con la cuenta de tu proveedor si ya está vinculada a tu usuario.</p>
      <div className="mt-4 space-y-3">
        {providers.map((provider) => <a key={provider.id} className="button-secondary flex w-full items-center justify-center gap-2"
          href={`/api/auth/sso/start?provider=${encodeURIComponent(provider.id)}`}>
          {provider.id === 'google' && <GoogleLogo />}
          Continuar con {provider.name}
        </a>)}
      </div>
      {ssoFailed && <p role="alert" className="mt-3 text-red-300">No se pudo completar el inicio de sesión único. Inténtalo de nuevo.</p>}
    </section>}
    </div>
  </main>;
}
