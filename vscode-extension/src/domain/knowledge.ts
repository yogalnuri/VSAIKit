import type { BundleKnowledgeChunk } from './projects';

function terms(value: string): string[] {
  return (
    value
      .toLocaleLowerCase('es')
      .normalize('NFD')
      .replace(/\p{M}/gu, '')
      .match(/[\p{L}\p{N}]{3,}/gu) ?? []
  );
}

export function localKnowledge(
  chunks: BundleKnowledgeChunk[],
  agentId: string,
  query: string
): BundleKnowledgeChunk[] {
  const queryTerms = new Set(terms(query));
  if (!queryTerms.size) return [];
  return chunks
    .filter((chunk) => chunk.agent_id === null || chunk.agent_id === agentId)
    .map((chunk) => {
      const words = new Set(terms(chunk.content));
      const score = [...queryTerms].filter((term) => words.has(term)).length;
      return { chunk, score };
    })
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score || a.chunk.id.localeCompare(b.chunk.id))
    .slice(0, 5)
    .map((entry) => entry.chunk);
}
