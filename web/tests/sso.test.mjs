import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import http from 'node:http';
import { setTimeout as sleep } from 'node:timers/promises';
import test from 'node:test';

async function listen(server) {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return server.address().port;
}

test('SSO browser routes preserve the transaction and reject cross-origin starts', { timeout: 60000 }, async (t) => {
  let linkAuthorization;
  let activationBody;
  const nativeTransaction = 'eyJhbGciOiJIUzI1NiJ9.native';
  const backend = http.createServer(async (request, response) => {
    let raw = '';
    for await (const chunk of request) raw += chunk;
    if (request.url === '/api/v1/auth/sso/providers') {
      return response.writeHead(200, { 'content-type': 'application/json' }).end(
        JSON.stringify([{ id: 'google', name: 'Google' }]),
      );
    }
    if (request.url === '/api/v1/auth/sso/start') {
      const body = JSON.parse(raw);
      if (body.mode === 'link') linkAuthorization = request.headers.authorization;
      if (body.mode === 'activate') activationBody = body;
      return response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({
        authorization_url: 'https://idp.example/authorize?state=state',
        transaction: body.mode === 'activate' ? 'activate-transaction' : 'signed-transaction',
      }));
    }
    if (request.url === '/api/v1/auth/sso/callback') {
      const body = JSON.parse(raw);
      if (body.transaction === 'activate-transaction' && body.state === 'state' && body.code === 'code') {
        return response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({ mode: 'activate' }));
      }
      if (body.transaction === nativeTransaction && body.state === nativeTransaction && body.code === 'code') {
        return response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({
          mode: 'native', code: 'native-code', return_uri: 'http://127.0.0.1:43123/done',
        }));
      }
      if (body.transaction !== 'signed-transaction' || body.state !== 'state' || body.code !== 'code') {
        return response.writeHead(401).end();
      }
      return response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({
        mode: 'login', access_token: 'header.payload.signature', token_type: 'bearer', scope: 'configuration',
      }));
    }
    response.writeHead(404).end();
  });
  const backendPort = await listen(backend);
  t.after(() => { backend.closeAllConnections(); backend.close(); });
  const reservation = http.createServer();
  const port = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const origin = `http://127.0.0.1:${port}`;
  const app = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(port)], {
    env: { ...process.env, BACKEND_INTERNAL_URL: `http://127.0.0.1:${backendPort}`, IDENTITY_ENABLED: 'true' },
    stdio: 'ignore',
  });
  t.after(() => app.kill());
  for (let attempt = 0; attempt < 100; attempt++) {
    try { if ((await fetch(`${origin}/login`)).ok) break; }
    catch { await sleep(200); }
    if (attempt === 99) throw new Error('Web server did not start');
  }
  const form = 'provider=google&mode=login';
  const crossOrigin = await fetch(`${origin}/api/auth/sso/start`, {
    method: 'POST', headers: { origin: 'https://attacker.example', 'content-type': 'application/x-www-form-urlencoded' },
    body: form, redirect: 'manual',
  });
  assert.equal(crossOrigin.status, 403);
  const start = await fetch(`${origin}/api/auth/sso/start`, {
    method: 'POST', headers: { origin, 'content-type': 'application/x-www-form-urlencoded' },
    body: form, redirect: 'manual',
  });
  assert.equal(start.status, 303);
  assert.equal(start.headers.get('location'), 'https://idp.example/authorize?state=state');
  const cookies = start.headers.getSetCookie();
  assert.ok(cookies.some((value) => value.startsWith('argos_sso_transaction=') && /httponly/i.test(value) && /samesite=lax/i.test(value)));
  const transactionCookies = cookies.map((value) => value.split(';')[0]).join('; ');
  const callback = await fetch(`${origin}/api/auth/sso/callback?code=code&state=state`, {
    headers: { cookie: transactionCookies }, redirect: 'manual',
  });
  assert.equal(callback.status, 303);
  assert.equal(callback.headers.get('location'), '/agents');
  assert.ok(callback.headers.getSetCookie().some((value) =>
    value.startsWith('argos_session=header.payload.signature') && /httponly/i.test(value) && /samesite=lax/i.test(value)));
  const missingState = await fetch(`${origin}/api/auth/sso/callback?code=code`, {
    headers: { cookie: transactionCookies }, redirect: 'manual',
  });
  assert.equal(missingState.headers.get('location'), '/login?sso=error');
  const link = await fetch(`${origin}/api/auth/sso/start`, {
    method: 'POST', headers: { origin, cookie: 'argos_session=header.payload.signature',
      'content-type': 'application/x-www-form-urlencoded' },
    body: 'provider=google&mode=link', redirect: 'manual',
  });
  assert.equal(link.status, 303);
  assert.equal(linkAuthorization, 'Bearer header.payload.signature');
  const noToken = await fetch(`${origin}/api/auth/sso/start`, {
    method: 'POST', headers: { origin, 'content-type': 'application/x-www-form-urlencoded' },
    body: 'provider=google&mode=activate', redirect: 'manual',
  });
  assert.equal(noToken.status, 400);
  const activateStart = await fetch(`${origin}/api/auth/sso/start`, {
    method: 'POST', headers: { origin, 'content-type': 'application/x-www-form-urlencoded' },
    body: 'provider=google&mode=activate&token=invite-token', redirect: 'manual',
  });
  assert.equal(activateStart.status, 303);
  assert.equal(activationBody.token, 'invite-token');
  const activateCookies = activateStart.headers.getSetCookie().map((value) => value.split(';')[0]).join('; ');
  const activated = await fetch(`${origin}/api/auth/sso/callback?code=code&state=state`, {
    headers: { cookie: activateCookies }, redirect: 'manual',
  });
  assert.equal(activated.headers.get('location'), '/login?sso=activated');
  const activationFailed = await fetch(`${origin}/api/auth/sso/callback?code=code&state=wrong`, {
    headers: { cookie: activateCookies }, redirect: 'manual',
  });
  assert.equal(activationFailed.headers.get('location'), '/activate?sso=error');
  const native = await fetch(`${origin}/api/auth/sso/callback?code=code&state=${nativeTransaction}`, { redirect: 'manual' });
  assert.equal(native.status, 303);
  assert.equal(native.headers.get('location'), 'http://127.0.0.1:43123/done?code=native-code');
  assert.ok(!native.headers.getSetCookie().some((value) => value.startsWith('argos_session=')));
});
