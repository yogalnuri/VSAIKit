import type { ReactNode } from 'react';

const styles = {
  published: 'border-emerald-700 bg-emerald-100 text-emerald-900',
  draft: 'border-amber-700 bg-amber-100 text-amber-950',
  inactive: 'border-slate-500 bg-slate-100 text-slate-800',
};

const labels = { published: 'Publicado', draft: 'Borrador', inactive: 'Inactivo' };

export function PublicationBadge({ state, children }: {
  state: keyof typeof styles; children?: ReactNode;
}) {
  return <span className={`inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-semibold ${styles[state]}`}>
    {children ?? labels[state]}
  </span>;
}
