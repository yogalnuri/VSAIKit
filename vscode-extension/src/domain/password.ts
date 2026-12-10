export function passwordError(value: string): string | undefined {
  return [...value].length < 6 ||
    Buffer.byteLength(value, 'utf8') > 72 ||
    !/\p{Uppercase}/u.test(value) ||
    !/\p{Lowercase}/u.test(value) ||
    !/\p{Decimal_Number}/u.test(value) ||
    !/[^\p{L}\p{N}\s]/u.test(value)
    ? 'Usa al menos 6 caracteres con mayúscula, minúscula, número y símbolo; máximo 72 bytes UTF-8.'
    : undefined;
}
