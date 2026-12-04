'use client';

import { useEffect, useState } from 'react';

function validStatement(statement: string, depth: number, line: RegExp): boolean {
  if (/^direction\s+(?:TD|TB|BT|RL|LR)$/.test(statement)) return depth > 0;
  return !/^(?:click|style|class|classDef|linkStyle|subgraph|end|direction)\b/i.test(statement) &&
    line.test(statement);
}

function validStatements(statements: string[]): boolean {
  const label = String.raw`[\p{L}\p{N}_ .,!?()\-]{1,120}`;
  const node = String.raw`[A-Za-z_][A-Za-z0-9_]*(?:\[(?:${label}|"${label}")\])?`;
  const line = new RegExp(String.raw`^${node}(?:\s*(?:-->|---|==>|-\.->)\s*${node})*$`, 'u');
  const subgraph = new RegExp(String.raw`^subgraph\s+${node}$`, 'u');
  let depth = 0;
  let hasNode = false;
  for (const statement of statements.slice(1)) {
    if (subgraph.test(statement)) {
      if (++depth > 8) return false;
      continue;
    }
    if (statement === 'end') {
      if (--depth < 0) return false;
      continue;
    }
    if (!validStatement(statement, depth, line)) return false;
    hasNode ||= line.test(statement);
  }
  return hasNode && depth === 0;
}

function isSafe(source: string) {
  if (source.length > 10000) return false;
  const statements = source.trim().split(/[;\r\n]+/).map((line) => line.trim()).filter(Boolean);
  if (!/^(?:graph|flowchart)\s+(?:TD|TB|BT|RL|LR)$/.test(statements[0] || '') ||
      statements.length < 2 || statements.length > 100) return false;
  return validStatements(statements);
}

export function Diagram({ source }: Readonly<{ source: string }>) {
  const [result, setResult] = useState<{ source: string; svg?: string; error?: string } | null>(null);
  const safe = isSafe(source);
  useEffect(() => {
    let active = true;
    if (!safe) return;
    void (async () => {
      try {
        const mermaid = (await import('mermaid')).default;
        mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true });
        const { svg } = await mermaid.render(`mobile-${crypto.randomUUID()}`, source);
        if (active) setResult({ source, svg });
      } catch {
        if (active) setResult({ source, error: 'No se pudo representar el diagrama.' });
      }
    })();
    return () => { active = false; };
  }, [source, safe]);
  const current = result?.source === source ? result : null;
  return <section className="space-y-2">
    <h3 className="font-semibold">Diagrama</h3>
    {!safe && <p>Diagrama no compatible; se muestra la fuente.</p>}
    {current?.error && <p role="alert">{current.error}</p>}
    {safe && !current && <p>Generando diagrama…</p>}
    {current?.svg && <iframe title="Diagrama Mermaid" sandbox="" className="h-72 w-full rounded bg-white"
      srcDoc={`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'none'; base-uri 'none'; form-action 'none'">${current.svg}`} />}
    <details><summary>Ver fuente</summary><pre className="overflow-x-auto text-xs">{source}</pre></details>
  </section>;
}
