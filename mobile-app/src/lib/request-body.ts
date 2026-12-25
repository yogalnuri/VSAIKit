export async function readBodyWithinLimit(request: Request, limit: number): Promise<ArrayBuffer | null> {
  if (!request.body) return null;
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  while (true) {
    // The body must be read sequentially.
    const { done, value } = await reader.read(); // NOSONAR
    if (done) break;
    length += value.byteLength;
    if (length > limit) {
      // Cancel the oversized request before rejecting it.
      await reader.cancel(); // NOSONAR
      throw new RangeError("Request body too large");
    }
    chunks.push(value);
  }
  const body = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body.buffer;
}
