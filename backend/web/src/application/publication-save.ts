export class DraftSavedError extends Error {
  constructor(reason: string) {
    super(`Guardado como borrador. No se puede publicar: ${reason}`);
    this.name = 'DraftSavedError';
  }
}
