'use client';

import { useState, type FormEvent } from 'react';

import { Field, Notice } from '@/components/configuration-common';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { api, message, type KnowledgeResult } from '@/lib/configuration-api';

export function KnowledgePanel() {
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<KnowledgeResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      if (!/\.(md|txt)$/i.test(file.name)) throw new Error('Solo se admiten archivos Markdown o TXT.');
      if (file.size > 2 * 1024 * 1024) throw new Error('El archivo no puede superar 2 MiB.');
      const body = new FormData();
      body.append('file', file);
      const result = await api<{ source_name: string; chunks_created: number }>('/knowledge/ingest', { method: 'POST', body });
      setSuccess(`Documento ${result.source_name} añadido: ${result.chunks_created} fragmentos.`);
      setFile(null); setFileKey((key) => key + 1);
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(''); setSuccess('');
    try {
      const params = new URLSearchParams({ q: query.trim(), top_k: '5' });
      setResults(await api<KnowledgeResult[]>(`/knowledge/search?${params}`));
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  async function remove(source: string) {
    if (!window.confirm(`¿Eliminar todos los fragmentos de "${source}"?`)) return;
    setBusy(true); setError(''); setSuccess('');
    try {
      await api<void>(`/knowledge/${source.split('/').map(encodeURIComponent).join('/')}`, { method: 'DELETE' });
      setResults((previous) => previous?.filter((item) => item.source_name !== source) ?? null);
      setSuccess('Documento eliminado.');
    } catch (error) { setError(message(error)); }
    finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <Notice error={error}>{success}</Notice>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardContent><form onSubmit={upload} className="space-y-4">
          <h2 className="text-lg font-semibold">Subir documentación</h2>
          <p className="text-sm text-slate-500">Markdown o TXT UTF-8, hasta 2 MiB. Subir de nuevo añade fragmentos; no reemplaza los existentes.</p>
          <Field label="Archivo"><Input key={fileKey} type="file" accept=".md,.txt" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          <Button type="submit" disabled={busy || !file}>{busy ? 'Procesando...' : 'Ingerir documento'}</Button>
        </form></CardContent></Card>
        <Card><CardContent><form onSubmit={search} className="space-y-4">
          <h2 className="text-lg font-semibold">Búsqueda semántica</h2>
          <Field label="Consulta"><Input required maxLength={10000} value={query} onChange={(e) => setQuery(e.target.value)} /></Field>
          <Button type="submit" disabled={busy || !query.trim()}>{busy ? 'Buscando...' : 'Buscar'}</Button>
        </form></CardContent></Card>
      </div>
      {results && <section className="space-y-3">
        <h2 className="text-lg font-semibold">Resultados</h2>
        {results.length === 0 && <p>No se encontraron fragmentos.</p>}
        {results.map((result) => <Card key={result.id}><CardContent className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="break-all font-medium">{result.source_name}</h3><span className="text-sm text-slate-500">Similitud: {result.score.toFixed(3)}</span></div>
          <p className="whitespace-pre-wrap break-words text-sm">{result.content}</p>
          <Button type="button" size="sm" variant="destructive" disabled={busy} onClick={() => void remove(result.source_name)}>Eliminar documento</Button>
        </CardContent></Card>)}
      </section>}
    </div>
  );
}
