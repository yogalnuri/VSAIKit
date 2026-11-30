import type { NextRequest } from 'next/server';

export function isSameOrigin(request: NextRequest): boolean {
  const host = request.headers.get('host');
  const protocol = request.headers.get('x-forwarded-proto')?.split(',')[0].trim()
    ?? request.nextUrl.protocol.slice(0, -1);
  return Boolean(host && (protocol === 'http' || protocol === 'https')
    && request.headers.get('origin') === `${protocol}://${host}`);
}
