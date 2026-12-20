'use client';

import type { AuthAction } from '@/application/authentication';
import { useServices } from '@/components/services-context';

import { useState, type FormEvent } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowRight, LoaderCircle, Sparkles } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';

type Step = 'identify' | 'password' | 'activation' | 'initial_administrator' | 'password_change';

export function LoginForm({ showDemo }: { showDemo: boolean }) {
  const { authentication } = useServices();
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [code, setCode] = useState('');
  const [step, setStep] = useState<Step>('identify');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError('');
    setNotice('');
    if (['activation', 'initial_administrator', 'password_change'].includes(step) && newPassword !== confirmPassword) {
      setError('Las contraseñas nuevas no coinciden.');
      return;
    }
    setSubmitting(true);
    try {
      const paths: Record<Step, AuthAction> = {
        identify: 'identify', password: 'login', activation: 'activate',
        initial_administrator: 'initial-administrator', password_change: 'password',
      };
      const data = {
        identify: { email },
        password: { email, password },
        activation: { email, token: code, password: newPassword },
        initial_administrator: { email, password: newPassword },
        password_change: { current_password: password, new_password: newPassword },
      }[step];
      const response = await authentication.submit(paths[step], data);
      if (!response.ok) {
        const result = response.body;
        setError(
          typeof result === 'object' && result !== null && 'error' in result && typeof result.error === 'string'
            ? result.error
            : 'No se pudo iniciar sesión. Inténtalo de nuevo.'
        );
        return;
      }
      const result = response.body;
      if (step === 'identify') {
        if (typeof result !== 'object' || result === null || !('next' in result) ||
            (result.next !== 'password' && result.next !== 'activation' && result.next !== 'initial_administrator')) {
          throw new Error('Respuesta de identificación no válida.');
        }
        setStep(result.next);
        return;
      }
      if (step === 'password_change' || step === 'activation' || step === 'initial_administrator') {
        if (typeof result !== 'object' || result === null || !('ok' in result) || result.ok !== true) {
          throw new Error('Respuesta de activación no válida.');
        }
        setPassword('');
        setNewPassword('');
        setConfirmPassword('');
        setCode('');
        setStep('password');
        setNotice('Contraseña establecida. Inicia sesión.');
        return;
      }
      if (typeof result === 'object' && result !== null &&
          'password_change_required' in result && result.password_change_required === true) {
        setStep('password_change');
        return;
      }
      if (typeof result !== 'object' || result === null || !('ok' in result) || result.ok !== true) {
        throw new Error('Respuesta de inicio de sesión no válida.');
      }
      router.replace('/projects');
    } catch {
      setError('No se puede conectar con la aplicación. Inténtalo de nuevo.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="border-slate-200 bg-white text-slate-900 shadow-xl dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100">
      <CardHeader>
        <CardTitle className="text-xl">{step === 'password_change' ? 'Actualizar contraseña' :
          step === 'activation' || step === 'initial_administrator' ? 'Establecer contraseña' : 'Iniciar sesión'}</CardTitle>
        <CardDescription>
          {step === 'identify' ? 'Introduce tu correo para continuar.' :
            step === 'activation' ? 'Introduce el código facilitado por el administrador.' :
              step === 'initial_administrator' ? 'Establece la contraseña del primer administrador.' :
                step === 'password_change' ? 'Tu contraseña ha caducado.' : `Usuario: ${email}`}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-5">
          {step === 'identify' && <div className="space-y-2">
            <label htmlFor="email" className="text-sm font-medium">Correo electrónico</label>
            <Input
              id="email" type="email" autoComplete="username" required maxLength={255}
              placeholder="nombre@ejemplo.com" value={email} onChange={(event) => setEmail(event.target.value)}
              className="h-10"
            />
          </div>}
          {(step === 'password' || step === 'password_change') && <div className="space-y-2">
            <label htmlFor="password" className="text-sm font-medium">Contraseña</label>
            <Input
              id="password" type="password" autoComplete="current-password" required maxLength={1024}
              value={password} onChange={(event) => setPassword(event.target.value)} className="h-10"
            />
          </div>}
          {step === 'activation' && <div className="space-y-2">
            <label htmlFor="activation-code" className="text-sm font-medium">Código de activación</label>
            <Input id="activation-code" type="password" autoComplete="off" required maxLength={128}
              value={code} onChange={(event) => setCode(event.target.value)} />
          </div>}
          {(step === 'activation' || step === 'initial_administrator' || step === 'password_change') && <>
            <div className="space-y-2">
              <label htmlFor="new-password" className="text-sm font-medium">Nueva contraseña</label>
              <Input id="new-password" type="password" autoComplete="new-password" required
                maxLength={1024} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} />
              <p className="text-xs text-slate-500">Mínimo 6 caracteres, con mayúscula, minúscula, número y carácter especial; máximo 72 bytes UTF-8.</p>
            </div>
            <div className="space-y-2">
              <label htmlFor="confirm-password" className="text-sm font-medium">Confirmar nueva contraseña</label>
              <Input id="confirm-password" type="password" autoComplete="new-password" required
                maxLength={1024} value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} />
            </div>
          </>}
          {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
          {notice && <p role="status" className="rounded-lg bg-green-50 px-3 py-2 text-sm text-green-700">{notice}</p>}
          <Button type="submit" className="h-10 w-full bg-indigo-600 text-white hover:bg-indigo-700" disabled={submitting}>
            {submitting ? <LoaderCircle className="animate-spin" /> : <ArrowRight />}
            {submitting ? 'Procesando...' : step === 'identify' ? 'Continuar' :
              step === 'password' ? 'Entrar' : 'Guardar contraseña'}
          </Button>
          {step !== 'identify' && <Button type="button" variant="outline" className="h-10 w-full"
            disabled={submitting} onClick={() => { setStep('identify'); setError(''); setPassword(''); setNewPassword(''); setConfirmPassword(''); setCode(''); }}>
            Cambiar usuario
          </Button>}
          {showDemo && step === 'identify' && <Button
            type="button" variant="outline" className="h-10 w-full" disabled={submitting}
            onClick={() => {
              setEmail('demo@argos-ai.dev');
              setPassword('DemoArgos2026!');
              setError('');
            }}
          >
            <Sparkles /> Autocompletar credenciales demo
          </Button>}
        </form>
      </CardContent>
    </Card>
  );
}
