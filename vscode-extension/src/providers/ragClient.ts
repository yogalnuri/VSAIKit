import { type RagAccess, type RagIngestResult } from '../domain/projects';
import { record } from '../domain/types';
import { sendRequest, type HttpResponse } from './httpRequest';

/** Uploads one document straight to the project's RAG service with the RAG-scoped token. */
export class RagClient {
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
}
