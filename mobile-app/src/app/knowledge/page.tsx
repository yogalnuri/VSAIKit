'use client';

import { useQuery } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { useControlPlane } from '@/presentation/providers';
import { Shell } from '@/presentation/shell';

export default function Knowledge() {
  const [query, setQuery] = useState('');
  const [debounced, setDebounced] = useState('');
  const controlPlane = useControlPlane();
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), 400);
    return () => clearTimeout(timer);
  }, [query]);
  const search = useQuery({
    queryKey: ['knowledge', debounced], queryFn: () => controlPlane.searchKnowledge(debounced),
    enabled: debounced.length > 0, retry: false,
  });
  return <Shell title="Knowledge">
    <form className="card space-y-3" onSubmit={(event) => { event.preventDefault(); setDebounced(query.trim()); }}>
      <label className="field">Buscar en documentos<input value={query} onChange={(event) => setQuery(event.target.value)} maxLength={10000} required /></label>
      <button type="submit" className="button w-full" disabled={search.isFetching || !query.trim()}>{search.isFetching ? 'Buscando…' : 'Buscar'}</button>
    </form>
    {search.error && <p role="alert" className="text-red-300">{search.error.message}</p>}
    {search.data?.length === 0 && <p>No se encontraron resultados.</p>}
    {search.data?.map((item) => <article className="card space-y-2" key={item.id}>
      <h2 className="break-all font-semibold">{item.source_name}</h2>
      <p className="text-sm text-cyan-300">Similitud: {(item.score * 100).toFixed(1)} %</p>
      <p className="whitespace-pre-wrap break-words text-sm">{item.content}</p>
    </article>)}
  </Shell>;
}
