import { LoginForm } from '@/components/login-form';
import Image from 'next/image';
import { connection } from 'next/server';
import { SsoProviders } from '@/components/sso-providers';
import { ThemeSelector } from '@/components/theme-selector';
import { ssoProviders } from '@/lib/sso';
import type { SsoProvider } from '@/domain/sso';
import argosLogo from '@/assets/argos-logo.png';

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ sso?: string }> }) {
  await connection();
  const identityMode = process.env.IDENTITY_ENABLED?.trim().toLowerCase() ?? 'false';
  const showDemo = ['false', '0', 'no', 'off'].includes(identityMode);
  let providers: SsoProvider[] = [];
  let unavailable = false;
  if (!showDemo) {
    try { providers = await ssoProviders(); }
    catch { unavailable = true; }
  }
  const { sso } = await searchParams;
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <Image src={argosLogo} alt="" width={48} height={48} className="mx-auto mb-4 size-12 rounded-2xl" />
          <p className="text-sm font-medium tracking-wide text-indigo-600 dark:text-indigo-300">ARGOS DELIVERY CONTROL</p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight">Bienvenido</h1>
          <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">Accede al panel de administración.</p>
        </div>
        <div className="mb-6">
          <ThemeSelector />
        </div>
        <LoginForm showDemo={showDemo} />
        {sso === 'activated' && <p role="status" className="mt-4 text-sm text-slate-700 dark:text-slate-200">
          Cuenta activada. Inicia sesión con tu proveedor de inicio de sesión único.
        </p>}
        {(sso === 'error' || sso === 'unlinked' || unavailable) && <p role="status" className="mt-4 text-sm text-slate-700 dark:text-slate-200">
          {sso === 'error' ? 'No se pudo completar el inicio de sesión único. Comprueba que la cuenta esté vinculada.' :
            sso === 'unlinked' ? 'Cuenta desvinculada. Inicia sesión de nuevo.' :
              'No se pueden cargar los proveedores de inicio de sesión único.'}
        </p>}
        {providers.length > 0 && <section aria-labelledby="sso-login-title" className="mt-8">
          <div className="mb-4 flex items-center gap-3 text-xs uppercase tracking-wide text-slate-500 dark:text-slate-400">
            <span className="h-px flex-1 bg-slate-300 dark:bg-slate-700" />
            <span>Inicio de sesión único</span>
            <span className="h-px flex-1 bg-slate-300 dark:bg-slate-700" />
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-5 text-slate-900 shadow-xl dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100">
            <h2 id="sso-login-title" className="text-sm font-semibold text-slate-900 dark:text-slate-100">Accede con tu cuenta corporativa o personal</h2>
            <SsoProviders providers={providers} mode="login" />
          </div>
        </section>}
        {showDemo && <p className="mt-6 text-center text-xs text-slate-500 dark:text-slate-400">
          Entorno de desarrollo · No utilices credenciales demo en producción.
        </p>}
      </div>
    </main>
  );
}
