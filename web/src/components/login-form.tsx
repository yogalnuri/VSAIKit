'use client';

import { useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowRight, LoaderCircle, Sparkles } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

export function LoginForm() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      });
      if (!response.ok) {
        const result: unknown = await response.json();
        setError(
          typeof result === 'object' && result !== null && 'error' in result && typeof result.error === 'string'
            ? result.error
            : 'No se pudo iniciar sesión. Inténtalo de nuevo.'
        );
        return;
      }
      router.replace('/playground');
    } catch {
      setError('No se puede conectar con la aplicación. Inténtalo de nuevo.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="border-slate-200 shadow-xl">
      <CardHeader>
        <CardTitle className="text-xl">Iniciar sesión</CardTitle>
        <CardDescription>Introduce tus credenciales para continuar.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-5">
          <div className="space-y-2">
            <label htmlFor="email" className="text-sm font-medium">Correo electrónico</label>
            <Input
              id="email" type="email" autoComplete="username" required maxLength={255}
              placeholder="nombre@ejemplo.com" value={email} onChange={(event) => setEmail(event.target.value)}
              className="h-10"
            />
          </div>
          <div className="space-y-2">
            <label htmlFor="password" className="text-sm font-medium">Contraseña</label>
            <Input
              id="password" type="password" autoComplete="current-password" required maxLength={1024}
              value={password} onChange={(event) => setPassword(event.target.value)} className="h-10"
            />
          </div>
          {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
          <Button type="submit" className="h-10 w-full bg-indigo-600 text-white hover:bg-indigo-700" disabled={submitting}>
            {submitting ? <LoaderCircle className="animate-spin" /> : <ArrowRight />}
            {submitting ? 'Accediendo...' : 'Entrar'}
          </Button>
          <Button
            type="button" variant="outline" className="h-10 w-full" disabled={submitting}
            onClick={() => {
              setEmail('demo@tfm-ai.dev');
              setPassword('DemoTFM2026!');
              setError('');
            }}
          >
            <Sparkles /> Autocompletar credenciales demo
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
