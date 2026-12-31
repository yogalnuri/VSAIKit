import {
  parseRagSearchHits,
  type RagAccess,
  type RagConversationTurn,
  type RagIngestResult,
  type RagSearchHit,
} from '../domain/projects';
import { record } from '../domain/types';
import { sendRequest, type HttpResponse } from './httpRequest';

/** Talks straight to the project's RAG service with the RAG-scoped token. */
export class RagClient {
  async search(access: RagAccess, query: string, limit: number): Promise<RagSearchHit[]> {
    let response: HttpResponse;
    try {
      response = await sendRequest(`${access.ragUrl}/v1/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${access.token}` },
        body: JSON.stringify({ query, limit }),
      });
    } catch (error) {
      throw new Error(
        `No se puede conectar con el RAG: ${error instanceof Error ? error.message : 'error de red'}`
      );
    }
    if (response.status === 401) throw new Error('El acceso al RAG ha caducado.');
    if (!response.ok) throw new Error(`El RAG rechazó la búsqueda (HTTP ${response.status}).`);
    try {
      return parseRagSearchHits(await response.json());
    } catch {
      throw new Error('El RAG devolvió una respuesta no válida.');
    }
  }

  async ingest(access: RagAccess, sourceName: string, content: string): Promise<RagIngestResult> {
    let response: HttpResponse;
    try {
      response = await sendRequest(`${access.ragUrl}/v1/documents`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${access.token}` },
        body: JSON.stringify({ source_name: sourceName, content }),
      });
    } catch (error) {
      throw new Error(
        `No se puede conectar con el RAG: ${error instanceof Error ? error.message : 'error de red'}`
      );
    }
    if (response.status === 401)
      throw new Error('El acceso al RAG ha caducado o no permite escribir.');
    if (response.status === 422) throw new Error('El RAG rechazó el documento.');
    if (!response.ok) throw new Error(`El RAG rechazó la solicitud (HTTP ${response.status}).`);
    const data = record(await response.json());
    if (typeof data?.source_name !== 'string' || typeof data.chunks !== 'number')
      throw new Error('El RAG devolvió una respuesta no válida.');
    return { sourceName: data.source_name, chunksCreated: data.chunks };
  }

  /** Records one agent exchange in the RAG. Best-effort: callers must not fail the chat on error. */
  async recordTurn(access: RagAccess, turn: RagConversationTurn): Promise<void> {
    let response: HttpResponse;
    try {
      response = await sendRequest(`${access.ragUrl}/v1/conversations/turns`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${access.token}` },
        body: JSON.stringify({
          conversation_id: turn.conversationId,
          agent_name: turn.agentName,
          question: turn.question,
          answer: turn.answer,
          sources: turn.sources.map((hit) => ({
            source_name: hit.sourceName,
            chunk_index: hit.chunkIndex,
            content: hit.content,
            score: hit.score,
          })),
        }),
      });
    } catch (error) {
      throw new Error(
        `No se puede conectar con el RAG: ${error instanceof Error ? error.message : 'error de red'}`
      );
    }
    if (!response.ok) throw new Error(`El RAG no guardó la conversación (HTTP ${response.status}).`);
  }
}
