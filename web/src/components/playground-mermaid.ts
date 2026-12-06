// Only a deliberately small flowchart subset is rendered. The original source
// remains visible for unsupported diagrams; directives, HTML, links and CSS
// must never reach Mermaid's temporary DOM.
export function isSafeMermaid(source: string): boolean {
  if (source.length > 10000) return false;
  // Semicolons are statement separators, never permitted inside a label.
  const statements = source.trim().split(/[;\r\n]+/).map((line) => line.trim()).filter(Boolean);
  if (!/^(?:graph|flowchart)\s+(?:TD|TB|BT|RL|LR)$/.test(statements[0] || '') ||
      statements.length < 2 || statements.length > 100) return false;

  const label = String.raw`[\p{L}\p{N}_ .,!?()\-]{1,120}`;
  const node = String.raw`[A-Za-z_][A-Za-z0-9_]*(?:\[(?:${label}|"${label}")\])?`;
  const linePattern = new RegExp(`^${node}(?:\\s*(?:-->|---|==>|-\\.->)\\s*${node})*$`, 'u');
  const subgraphPattern = new RegExp(`^subgraph\\s+${node}$`, 'u');
  let depth = 0;
  let hasNode = false;
  for (const statement of statements.slice(1)) {
    if (subgraphPattern.test(statement)) {
      if (++depth > 8) return false;
    } else if (statement === 'end') {
      if (--depth < 0) return false;
    } else if (/^direction\s+(?:TD|TB|BT|RL|LR)$/.test(statement)) {
      if (!depth) return false;
    } else {
      if (/^(?:click|style|class|classDef|linkStyle|subgraph|end|direction)\b/i.test(statement) ||
          !linePattern.test(statement)) return false;
      hasNode = true;
    }
  }
  return hasNode && depth === 0;
}
