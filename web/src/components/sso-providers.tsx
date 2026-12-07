import type { SsoProvider } from '@/domain/sso';
import { SsoProviderLogo } from '@/components/sso-provider-logo';

type SsoMode = 'login' | 'link' | 'activate';

const LABELS: Record<SsoMode, { heading: string; action: string }> = {
  login: { heading: 'O continúa con', action: 'Continuar con' },
  link: { heading: 'Cuentas de inicio de sesión único', action: 'Vincular' },
  activate: { heading: 'O activa con', action: 'Activar con' },
};

export function SsoProviders({ providers, mode, token }: { providers: SsoProvider[]; mode: SsoMode; token?: string }) {
  if (!providers.length) return null;
  return <div className="mt-6 space-y-3">
    <p className="text-sm font-medium text-slate-900 dark:text-slate-100">{LABELS[mode].heading}</p>
    {providers.map((provider) => <div key={provider.id} className="flex items-center gap-2">
      {provider.linked ? <>
        <span className="flex-1 text-sm text-slate-900 dark:text-slate-100">{provider.name} · Vinculada</span>
        <form action="/api/auth/sso/unlink" method="post">
          <input type="hidden" name="provider" value={provider.id} />
          <button type="submit" className="rounded border border-slate-300 px-3 py-2 text-sm text-slate-900 dark:border-slate-600 dark:text-slate-100">Desvincular</button>
        </form>
      </> : <form action="/api/auth/sso/start" method="post" className="w-full">
        <input type="hidden" name="provider" value={provider.id} />
        <input type="hidden" name="mode" value={mode} />
        {mode === 'activate' && <input type="hidden" name="token" value={token ?? ''} />}
        <button type="submit" disabled={mode === 'activate' && !token}
          className="flex w-full items-center justify-center gap-2 rounded border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-900 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-600 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700">
          <SsoProviderLogo id={provider.id} />
          <span>{LABELS[mode].action} {provider.name}</span>
        </button>
      </form>}
    </div>)}
  </div>;
}
