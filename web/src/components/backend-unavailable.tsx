import { Button } from '@/components/ui/button';

export function BackendUnavailable() {
  return (
    <div role="alert" className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="max-w-md rounded-xl border bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold">No se puede verificar la sesión</h1>
        <p className="mt-2 text-sm text-slate-600">
          Comprueba que el backend esté disponible y vuelve a intentarlo.
        </p>
        <form action="/playground" method="get">
          <Button type="submit" className="mt-5">Reintentar</Button>
        </form>
      </div>
    </div>
  );
}
