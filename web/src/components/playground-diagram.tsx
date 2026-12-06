'use client';

import { useEffect, useState } from 'react';
import { isSafeMermaid } from '@/components/playground-mermaid';

export function PlaygroundDiagram({ source }: { source: string }) {
  const [result, setResult] = useState<{ source: string; svg?: string; error?: string } | null>(null);

  useEffect(() => {
    let active = true;
    if (!isSafeMermaid(source)) return;
    async function render() {
      try {
        const mermaid = (await import('mermaid')).default;
        mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true });
        const { svg } = await mermaid.render(`playground-${crypto.randomUUID()}`, source);
        if (active) setResult({ source, svg });
      } catch {
        if (active) setResult({ source, error: 'No se pudo representar el diagrama.' });
      }
    }
    void render();
    return () => { active = false; };
  }, [source]);

  const safe = isSafeMermaid(source);
  const current = result?.source === source ? result : null;
  return (
    <section className="space-y-2">
      <h3 className="font-semibold">Diagrama Mermaid</h3>
      {!safe && <p>Diagrama no representado: solo se admite un subconjunto seguro de diagramas de flujo.</p>}
      {current?.error && <p role="alert">{current.error}</p>}
      {safe && !current && <p>Generando diagrama…</p>}
      {current?.svg && (
        <iframe title="Diagrama Mermaid" sandbox="" className="h-80 w-full rounded border bg-white"
          srcDoc={`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'">${current.svg}`} />
      )}
      <details><summary>Ver fuente del diagrama</summary><pre className="overflow-auto whitespace-pre-wrap">{source}</pre></details>
    </section>
  );
}
