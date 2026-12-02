'use client';

import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { useControlPlane } from '@/presentation/providers';

export default function LoginPage() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const query = useQueryClient();
  const controlPlane = useControlPlane();
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      await controlPlane.login(email, password);
      query.clear(); router.replace('/new');
    } catch (reason) { setError(reason instanceof Error ? reason.message : 'Error de conexión.'); }
    finally { setBusy(false); }
  }
  return <main className="mx-auto flex min-h-dvh max-w-md items-center p-4">
    <section className="card w-full">
      <p className="text-sm text-cyan-300">AI DELIVERY CONTROL PLANE</p>
      <h1 className="my-4 text-3xl font-bold">Iniciar sesión</h1>
      <form className="space-y-4" onSubmit={(event) => void submit(event)}>
        <label className="field">Correo<input required type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label className="field">Contraseña<input required type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        {error && <p role="alert" className="text-red-300">{error}</p>}
        <button className="button w-full" disabled={busy}>{busy ? 'Conectando…' : 'Entrar'}</button>
        <button type="button" className="button-secondary w-full" onClick={() => { setEmail('demo@tfm-ai.dev'); setPassword('DemoTFM2026!'); }}>Usar cuenta demo</button>
      </form>
      <p className="mt-4 text-xs text-slate-400">Cuenta demo solo para desarrollo. La sesión caduca según la configuración del backend.</p>
    </section>
  </main>;
}
