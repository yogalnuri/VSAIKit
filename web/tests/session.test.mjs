import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import http from 'node:http';
import { once } from 'node:events';
import { setTimeout as sleep } from 'node:timers/promises';
import test from 'node:test';

async function listen(server) {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  return server.address().port;
}

test('session protects navigation and keeps the JWT in an HttpOnly cookie', { timeout: 60000 }, async (t) => {
  const token = 'header.payload.signature';
  const backend = http.createServer(async (request, response) => {
    if (request.url === '/api/v1/auth/login' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const { email, password } = JSON.parse(raw);
      if (email === 'test@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ access_token: token, token_type: 'bearer' }));
      } else {
        response.writeHead(401);
        response.end();
      }
    } else if (request.url === '/api/v1/auth/me' && request.headers.authorization === `Bearer ${token}`) {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ id: 'test-id', email: 'test@example.invalid', full_name: 'Test', is_active: true }));
    } else {
      response.writeHead(401);
      response.end();
    }
  });
  const backendPort = await listen(backend);
  t.after(() => {
    backend.closeAllConnections();
    if (backend.listening) backend.close();
  });

  const portReservation = http.createServer();
  const webPort = await listen(portReservation);
  await new Promise((resolve) => portReservation.close(resolve));
  const origin = `http://127.0.0.1:${webPort}`;
  const app = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(webPort)], {
    env: {
      ...process.env,
      NEXT_PUBLIC_API_URL: `http://127.0.0.1:${backendPort}`,
      NEXT_TELEMETRY_DISABLED: '1',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let output = '';
  app.stdout.on('data', (data) => { output += data; });
  app.stderr.on('data', (data) => { output += data; });
  t.after(() => app.kill());

  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (app.exitCode !== null) break;
    try {
      if ((await fetch(`${origin}/login`)).ok) {
        ready = true;
        break;
      }
    } catch {
      // The server may not yet be listening.
    }
    await sleep(100);
  }
  assert.ok(ready, `Next.js did not start: ${output}`);

  const unauthenticated = await fetch(`${origin}/agents`, { redirect: 'manual' });
  assert.equal(unauthenticated.status, 307);
  assert.equal(unauthenticated.headers.get('location'), '/login');

  const login = (originHeader, body) => fetch(`${origin}/api/auth/login`, {
    method: 'POST',
    headers: { origin: originHeader, 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });
  const credentials = { email: 'test@example.invalid', password: 'test-password' };
  const crossOrigin = await login('https://attacker.invalid', credentials);
  assert.equal(crossOrigin.status, 403);
  assert.equal(crossOrigin.headers.get('set-cookie'), null);
  assert.equal((await fetch(`${origin}/api/auth/login`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(credentials),
  })).status, 403);
  assert.equal((await login(origin, { ...credentials, password: 'wrong' })).status, 401);
  assert.equal((await login(origin, { ...credentials, password: '' })).status, 400);
  const loggedIn = await login(origin, credentials);
  assert.equal(loggedIn.status, 200);
  assert.deepEqual(await loggedIn.json(), { ok: true });
  const cookie = loggedIn.headers.get('set-cookie');
  assert.match(cookie, /HttpOnly/i);
  assert.match(cookie, /SameSite=Strict/i);
  assert.match(cookie, /Secure/i);
  assert.doesNotMatch(JSON.stringify(await (await login(origin, credentials)).json()), /header\.payload\.signature/);
  const cookieHeader = cookie.split(';')[0];

  const routes = ['playground', 'agents', 'prompts', 'models', 'mcp', 'knowledge', 'history'];
  for (const route of routes) {
    const response = await fetch(`${origin}/${route}`, { headers: { cookie: cookieHeader }, redirect: 'manual' });
    assert.equal(response.status, 200, route);
    assert.match(await response.text(), /Disponible en una próxima tarea/);
  }
  assert.equal((await fetch(`${origin}/unknown`, { headers: { cookie: cookieHeader } })).status, 404);
  const invalidSession = await fetch(`${origin}/agents`, {
    headers: { cookie: 'tfm_session=invalid' },
    redirect: 'manual',
  });
  assert.equal(invalidSession.status, 307);
  assert.equal(invalidSession.headers.get('location'), '/login');

  const forbiddenLogout = await fetch(`${origin}/api/auth/logout`, {
    method: 'POST', headers: { origin: 'https://attacker.invalid', cookie: cookieHeader },
  });
  assert.equal(forbiddenLogout.status, 403);
  const logout = await fetch(`${origin}/api/auth/logout`, {
    method: 'POST', headers: { origin, cookie: cookieHeader },
  });
  assert.equal(logout.status, 200);
  assert.match(logout.headers.get('set-cookie'), /Max-Age=0/i);

  backend.closeAllConnections();
  await new Promise((resolve) => backend.close(resolve));
  const unavailable = await fetch(`${origin}/agents`, { headers: { cookie: cookieHeader } });
  assert.match(await unavailable.text(), /No se puede verificar la sesión/);
  assert.equal((await login(origin, credentials)).status, 503);
});
