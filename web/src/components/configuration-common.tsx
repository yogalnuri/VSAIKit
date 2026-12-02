'use client';

import { useCallback, useEffect, useState, type ReactNode } from 'react';

import { api, message } from '@/lib/configuration-api';

export function useResource<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const reload = useCallback(async () => {
    try {
      setData(await api<T>(path));
      setError('');
    } catch (error) {
      setError(message(error));
    }
  }, [path]);
  useEffect(() => {
    let active = true;
    api<T>(path).then((value) => {
      if (active) { setData(value); setError(''); }
    }).catch((reason: unknown) => {
      if (active) setError(message(reason));
    });
    return () => { active = false; };
  }, [path]);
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

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid gap-1.5 text-sm font-medium text-slate-700">{label}{children}</label>;
}

export const selectClass = 'h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 focus-visible:outline-2 focus-visible:outline-indigo-500';
