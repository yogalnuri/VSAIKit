/** A model a provider reports as retired, with the replacement the error message names, if any. */
export interface RetiredModel {
  replacement?: string;
}

const RETIRED_MESSAGE = /no longer available/i;
const MODEL_REFERENCE = /models\/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)/g;

/**
 * Reads a provider error such as "This model models/gemini-4-argon is no longer available ...
 * use models/gemini-4-carbon". The first reference is the retired model, the second its replacement.
 */
export function retiredModelFromError(message: string): { modelId: string; replacement?: string } | undefined {
  if (!RETIRED_MESSAGE.test(message)) return undefined;
  const references = [...message.matchAll(MODEL_REFERENCE)].map((match) => match[1]);
  if (references.length === 0) return undefined;
  return { modelId: references[0], replacement: references[1] };
}
