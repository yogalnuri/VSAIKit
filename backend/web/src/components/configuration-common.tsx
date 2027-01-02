'use client';

import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Info } from 'lucide-react';

import { message, type Query, type QueryResult } from '@/application/configuration';
import { useServices } from '@/components/services-context';

export function useResource<Q extends Query>(query: Q | null) {
  const { configuration } = useServices();
  const key = query === null ? null : JSON.stringify(query);
  const [data, setData] = useState<QueryResult<Q> | null>(null);
  const [error, setError] = useState('');
  const reload = useCallback(async () => {
    if (key === null) return;
    try {
      setData(await configuration.load(JSON.parse(key) as Q));
      setError('');
    } catch (error) {
      setError(message(error));
    }
  }, [configuration, key]);
  useEffect(() => {
    if (key === null) return;
    let active = true;
    configuration.load(JSON.parse(key) as Q).then((value) => {
      if (active) { setData(value); setError(''); }
    }).catch((reason: unknown) => {
      if (active) setError(message(reason));
    });
    return () => { active = false; };
  }, [configuration, key]);
  return { data, error, reload };
}

export function Notice({ error, children }: { error?: string; children?: ReactNode }) {
  if (!error && !children) return null;
  return (
    <p role={error ? 'alert' : 'status'} className={`rounded-lg px-4 py-3 text-sm ${error ? 'bg-red-50 text-red-700' : 'bg-emerald-50 text-emerald-700'}`}>
      {error || children}
    </p>
  );
}

export function Field({ label, hint, required, children }: { label: string; hint?: string; required?: boolean; children: ReactNode }) {
  return <label className="grid gap-1.5 text-sm font-medium text-slate-700">
    <span className="flex items-center gap-1.5">
      {label}
      {required && <span aria-label="Obligatorio" title="Obligatorio" className="text-red-600">*</span>}
      {hint && <span role="img" aria-label={`Ayuda: ${hint}`} title={hint} className="inline-flex cursor-help text-slate-400 hover:text-indigo-600"><Info className="size-3.5" aria-hidden="true" /></span>}
    </span>
    {children}
  </label>;
}

export const selectClass = 'h-10 w-full rounded-lg border border-slate-500 bg-white px-3 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-indigo-500 dark:border-slate-300';
