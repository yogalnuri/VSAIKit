import { NextRequest, NextResponse } from 'next/server';

import { PASSWORD_CHANGE_COOKIE, SESSION_COOKIE } from '@/lib/session';
import { isSameOrigin } from '@/lib/same-origin';

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: 'Origen no autorizado.' }, { status: 403 });
  }
  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE, '', {
    httpOnly: true,
    sameSite: 'strict',
    secure: process.env.NODE_ENV === 'production',
    path: '/',
    maxAge: 0,
  });
  response.cookies.set(PASSWORD_CHANGE_COOKIE, '', {
    httpOnly: true, sameSite: 'strict', secure: process.env.NODE_ENV === 'production', path: '/', maxAge: 0,
  });
  return response;
}
