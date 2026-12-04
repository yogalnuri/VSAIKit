'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import type { LoginStep } from '@/application/control-plane';
import { useControlPlane } from '@/presentation/providers';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [code, setCode] = useState('');
  const [step, setStep] = useState<'identify' | 'password_change' | LoginStep>('identify');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const query = useQueryClient();
  const controlPlane = useControlPlane();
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
        {step === 'identify' && <button type="button" className="button-secondary w-full" onClick={() => { setEmail('demo@tfm-ai.dev'); setPassword('DemoTFM2026!'); }}>Usar cuenta demo</button>}
      </form>
      <p className="mt-4 text-xs text-slate-400">Cuenta demo solo para desarrollo. La sesión caduca según la configuración del backend.</p>
    </section>
  </main>;
}
