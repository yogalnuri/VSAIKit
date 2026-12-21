import { DraftSavedError } from '@/application/publication-save';
import { api, ApiError } from './configuration-http';

export async function saveWithDraftFallback(
  path: string, method: 'POST' | 'PATCH' | 'PUT', body: { is_draft?: boolean },
): Promise<void> {
  try {
    await api(path, { method, body });
  } catch (reason) {
    if (!(reason instanceof ApiError) || reason.status !== 422 || body.is_draft !== false) throw reason;
    try {
      await api(path, { method, body: { ...body, is_draft: true } });
    } catch (draftError) {
      const detail = draftError instanceof Error ? draftError.message : String(draftError);
      throw new Error(`No se pudo publicar: ${reason.message} No se pudo guardar el borrador: ${detail}`, { cause: draftError });
    }
    throw new DraftSavedError(reason.message);
  }
}
