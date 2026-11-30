import { LoginForm } from '@/components/login-form';

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-indigo-500 text-xl font-bold text-white">
            AI
          </div>
          <p className="text-sm font-medium tracking-wide text-indigo-300">AI DELIVERY CONTROL PLANE</p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">Bienvenido</h1>
          <p className="mt-2 text-sm text-slate-400">Accede al panel de administración y al playground.</p>
        </div>
        <LoginForm />
        <p className="mt-6 text-center text-xs text-slate-500">
          Entorno de desarrollo · No utilices credenciales demo en producción.
        </p>
      </div>
    </main>
  );
}
