import { connection } from 'next/server';
import { ActivationForm } from '@/components/activation-form';
import { ssoProviders } from '@/lib/sso';
import type { SsoProvider } from '@/domain/sso';

export default async function ActivationPage({ searchParams }: { searchParams: Promise<{ sso?: string }> }) {
  await connection();
  let providers: SsoProvider[] = [];
  try { providers = await ssoProviders(); }
  catch { providers = []; }
  const { sso } = await searchParams;
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-10">
      <div className="w-full max-w-md">
        <ActivationForm providers={providers} ssoError={sso === 'error'} />
      </div>
    </main>
  );
}
