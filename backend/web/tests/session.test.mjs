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
  const changeToken = 'change.payload.signature';
  const identityToken = 'identity.payload.signature';
  const adminToken = 'admin.payload.signature';
  let upstreamAuthorization = '';
  let upstreamCookie = '';
  let forbiddenUpstreamRequests = 0;
  let lastLogin;
  let passwordChanged = false;
  let activated = false;
  let userPasswordChanged = false;
  let createdUser;
  let memberAssignment;
  let createdSkill;
  const workflowRequests = [];
  const backend = http.createServer(async (request, response) => {
    if (request.url === '/api/v1/auth/identify' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const { email } = JSON.parse(raw);
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ next: email === 'invited@example.invalid' ? 'activation' :
        email === 'first@example.invalid' ? 'initial_administrator' : 'password' }));
    } else if (request.url === '/api/v1/auth/initial-administrator' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      response.writeHead(body.email === 'first@example.invalid' && body.password === 'Abc1!x' ? 204 : 409).end();
    } else if (request.url === '/api/v1/auth/login' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const { email, password, scope } = JSON.parse(raw);
      lastLogin = { email, password, scope };
      if (email === 'expired@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({
          access_token: null, token_type: 'bearer', password_change_required: true, change_token: changeToken, scope,
        }));
      } else if (email === 'unscoped@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ access_token: token, token_type: 'bearer' }));
      } else if (email === 'identity@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ access_token: identityToken, token_type: 'bearer', scope }));
      } else if (email === 'admin@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ access_token: adminToken, token_type: 'bearer', scope }));
      } else if (email === 'test@example.invalid' && password === 'test-password') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ access_token: token, token_type: 'bearer', scope }));
      } else {
        response.writeHead(401);
        response.end();
      }
    } else if (request.url === '/api/v1/auth/activate' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      if (body.token === 'invalid-response') {
        response.writeHead(200).end();
      } else if (!activated && body.token === 'valid-invitation' && body.password === 'new-password-long') {
        activated = true;
        response.writeHead(204).end();
      } else {
        response.writeHead(400).end();
      }
    } else if (request.url === '/api/v1/auth/password' && request.method === 'POST') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      if (body.new_password === 'invalid-response') {
        response.writeHead(200).end();
      } else if (!passwordChanged && request.headers.authorization === `Bearer ${changeToken}` &&
          body.current_password === 'test-password' && body.new_password === 'new-password-long') {
        passwordChanged = true;
        response.writeHead(204).end();
      } else if (!userPasswordChanged && request.headers.authorization === `Bearer ${identityToken}` &&
          body.current_password === 'test-password' && body.new_password === 'new-password-long') {
        userPasswordChanged = true;
        response.writeHead(204).end();
      } else {
        response.writeHead(401).end();
      }
    } else if (request.url === '/api/v1/auth/me' && request.headers.authorization === `Bearer ${identityToken}`) {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ id: 'test-id', email: 'identity@example.invalid', full_name: 'Test', is_active: true, role: 'developer' }));
    } else if (request.url === '/api/v1/auth/me' && request.headers.authorization === `Bearer ${adminToken}`) {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ id: 'test-id', email: 'admin@example.invalid', full_name: 'Admin', is_active: true, role: 'administrator' }));
    } else if (request.url === '/api/v1/users' && request.headers.authorization === `Bearer ${adminToken}`) {
      if (request.method === 'GET') {
        response.writeHead(200, { 'content-type': 'application/json' });
        response.end(JSON.stringify(createdUser ? [createdUser] : []));
      } else if (request.method === 'POST') {
        let raw = '';
        for await (const chunk of request) raw += chunk;
        createdUser = { id: '12345678-1234-1234-1234-123456789abc', ...JSON.parse(raw), is_active: true };
        response.writeHead(201, { 'content-type': 'application/json' });
        response.end(JSON.stringify({ user: createdUser }));
      } else {
        response.writeHead(405).end();
      }
    } else if (request.url === '/api/v1/groups' && request.headers.authorization === `Bearer ${adminToken}`) {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify([{
        id: '12345678-1234-1234-1234-123456789abc', name: 'Team', description: null, can_manage: true,
      }]));
    } else if (request.url === '/api/v1/groups/12345678-1234-1234-1234-123456789abc/members/12345678-1234-1234-1234-123456789abc' &&
        request.method === 'PUT' && request.headers.authorization === `Bearer ${adminToken}`) {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      memberAssignment = JSON.parse(raw);
      response.writeHead(204).end();
    } else if (request.url === '/api/v1/projects/12345678-1234-1234-1234-123456789abc/workflows' ||
        request.url === '/api/v1/projects/12345678-1234-1234-1234-123456789abc/workflows/abcdefab-abcd-abcd-abcd-abcdefabcdef') {
      let raw = '';
      for await (const chunk of request) raw += chunk;
      workflowRequests.push({ method: request.method, url: request.url, authorization: request.headers.authorization,
        body: raw ? JSON.parse(raw) : null });
      if (request.method === 'DELETE') response.writeHead(204).end();
      else response.writeHead(request.method === 'POST' ? 201 : 200, { 'content-type': 'application/json' }).end('{}');
    } else if (request.url === '/api/v1/skills' && request.method === 'GET') {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify(createdSkill ? [{
        ...createdSkill, can_modify: request.headers.authorization === `Bearer ${adminToken}`,
      }] : []));
    } else if (request.url === '/api/v1/skills' && request.method === 'POST') {
      if (request.headers.authorization !== `Bearer ${adminToken}`) {
        response.writeHead(403).end();
      } else {
        let raw = '';
        for await (const chunk of request) raw += chunk;
        createdSkill = { id: '12345678-1234-1234-1234-123456789abc', ...JSON.parse(raw) };
        response.writeHead(201, { 'content-type': 'application/json' });
        response.end(JSON.stringify(createdSkill));
      }
    } else if (request.url === '/api/v1/skills/12345678-1234-1234-1234-123456789abc' &&
        request.headers.authorization === `Bearer ${adminToken}`) {
      if (request.method === 'PATCH') {
        let raw = '';
        for await (const chunk of request) raw += chunk;
        createdSkill = { ...createdSkill, ...JSON.parse(raw) };
        response.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify(createdSkill));
      } else if (request.method === 'DELETE') {
        createdSkill = undefined;
        response.writeHead(204).end();
      } else {
        response.writeHead(405).end();
      }
    } else if (request.url === '/api/v1/auth/me' && request.headers.authorization === `Bearer ${token}`) {
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify({ id: 'test-id', email: 'test@example.invalid', full_name: 'Test', is_active: true }));
    } else if (request.url === '/api/v1/models' && request.method === 'GET') {
      upstreamAuthorization = request.headers.authorization ?? '';
      upstreamCookie = request.headers.cookie ?? '';
      response.writeHead(200, { 'content-type': 'application/json' });
      response.end(JSON.stringify([{ id: '1', name: 'synthetic model' }]));
    } else if (request.url.startsWith('/api/v1/executions') || request.url.endsWith('/test')) {
      forbiddenUpstreamRequests++;
      response.writeHead(200).end();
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
      BACKEND_INTERNAL_URL: undefined,
      NEXT_TELEMETRY_DISABLED: '1',
      IDENTITY_ENABLED: 'false',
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
  const legacyLogin = await (await fetch(`${origin}/login`)).text();
  assert.match(legacyLogin, /Autocompletar credenciales demo/);

  const unauthenticated = await fetch(`${origin}/agents`, { redirect: 'manual' });
  assert.equal(unauthenticated.status, 307);
  assert.equal(unauthenticated.headers.get('location'), '/login');

  const login = (originHeader, body) => fetch(`${origin}/api/auth/login`, {
    method: 'POST',
    headers: { origin: originHeader, 'content-type': 'application/json' },
    body: JSON.stringify(body),
  });

  const credentials = { email: 'test@example.invalid', password: 'test-password' };
  const identify = (site, email) => fetch(`${origin}/api/auth/identify`, {
    method: 'POST', headers: { origin: site, 'content-type': 'application/json' }, body: JSON.stringify({ email }),
  });
  assert.equal((await identify('https://attacker.invalid', credentials.email)).status, 403);
  for (const [email, next] of [[credentials.email, 'password'], ['invited@example.invalid', 'activation'],
    ['first@example.invalid', 'initial_administrator']]) {
    assert.deepEqual(await (await identify(origin, email)).json(), { next });
  }
  const firstAdmin = await fetch(`${origin}/api/auth/initial-administrator`, {
    method: 'POST', headers: { origin, 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'first@example.invalid', password: 'Abc1!x' }),
  });
  assert.deepEqual(await firstAdmin.json(), { ok: true });
  const crossOrigin = await login('https://attacker.invalid', credentials);
  assert.equal(crossOrigin.status, 403);
  assert.equal(crossOrigin.headers.get('set-cookie'), null);
  assert.equal((await fetch(`${origin}/api/auth/login`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(credentials),
  })).status, 403);
  assert.equal((await login(origin, { ...credentials, password: 'wrong' })).status, 401);
  assert.equal((await login(origin, { ...credentials, password: '' })).status, 400);
  const unscoped = await login(origin, { email: 'unscoped@example.invalid', password: 'test-password' });
  assert.equal(unscoped.status, 503);
  assert.equal(unscoped.headers.get('set-cookie'), null);
  const loggedIn = await login(origin, credentials);
  assert.deepEqual(lastLogin, { ...credentials, scope: 'configuration' });
  assert.equal(loggedIn.status, 200);
  assert.deepEqual(await loggedIn.json(), { ok: true });
  const cookie = loggedIn.headers.get('set-cookie');
  assert.match(cookie, /HttpOnly/i);
  assert.match(cookie, /SameSite=Strict/i);
  assert.match(cookie, /Secure/i);
  assert.doesNotMatch(JSON.stringify(await (await login(origin, credentials)).json()), /header\.payload\.signature/);
  const cookieHeader = cookie.split(';')[0];

  const expired = await login(origin, { email: 'expired@example.invalid', password: 'test-password' });
  assert.equal(expired.status, 200);
  assert.deepEqual(await expired.json(), { password_change_required: true });
  const changeCookie = expired.headers.getSetCookie().find((item) => item.startsWith('argos_password_change='));
  assert.match(changeCookie, /HttpOnly/i);
  assert.match(changeCookie, /Max-Age=600/i);
  const changeCookieHeader = changeCookie.split(';')[0];
  const changePassword = (site, cookieValue) => fetch(`${origin}/api/auth/password`, {
    method: 'POST',
    headers: { origin: site, cookie: cookieValue, 'content-type': 'application/json' },
    body: JSON.stringify({ current_password: 'test-password', new_password: 'new-password-long' }),
  });
  assert.equal((await changePassword('https://attacker.invalid', changeCookieHeader)).status, 403);
  assert.equal((await changePassword(origin, '')).status, 401);
  assert.equal((await fetch(`${origin}/api/auth/password`, {
    method: 'POST', headers: { origin, cookie: changeCookieHeader, 'content-type': 'application/json' },
    body: JSON.stringify({ current_password: 'test-password', new_password: 'invalid-response' }),
  })).status, 502);
  const changed = await changePassword(origin, changeCookieHeader);
  assert.equal(changed.status, 200);
  assert.deepEqual(await changed.json(), { ok: true });
  assert.match(changed.headers.get('set-cookie'), /Max-Age=0/i);
  assert.equal((await changePassword(origin, changeCookieHeader)).status, 401);
  assert.equal((await fetch(`${origin}/account`, { headers: { cookie: cookieHeader } })).status, 404);
  const identityLogin = await login(origin, { email: 'identity@example.invalid', password: 'test-password' });
  const identityCookie = identityLogin.headers.getSetCookie().find((item) => item.startsWith('argos_session=')).split(';')[0];
  assert.equal((await fetch(`${origin}/account`, { headers: { cookie: identityCookie } })).status, 200);
  assert.equal((await fetch(`${origin}/users`, { headers: { cookie: identityCookie } })).status, 404);
  assert.equal((await fetch(`${origin}/users`, { headers: { cookie: cookieHeader } })).status, 404);
  assert.equal((await fetch(`${origin}/groups`, { headers: { cookie: identityCookie } })).status, 404);
  assert.equal((await fetch(`${origin}/skills`, { headers: { cookie: cookieHeader } })).status, 404);
  const developerSkills = await fetch(`${origin}/skills`, { headers: { cookie: identityCookie } });
  assert.equal(developerSkills.status, 200);
  assert.doesNotMatch(await developerSkills.text(), /Crear nuevo (?:<!-- -->)?skill/);
  const adminLogin = await login(origin, { email: 'admin@example.invalid', password: 'test-password' });
  const adminCookie = adminLogin.headers.getSetCookie().find((item) => item.startsWith('argos_session=')).split(';')[0];
  const workflowPath = '/projects/12345678-1234-1234-1234-123456789abc/workflows';
  const workflowItem = `${workflowPath}/abcdefab-abcd-abcd-abcd-abcdefabcdef`;
  const workflowRequest = (method, path, cookie = adminCookie, site = origin) => fetch(`${origin}/api/backend${path}`, {
    method, headers: { origin: site, ...(cookie ? { cookie } : {}), 'content-type': 'application/json' },
    ...(['POST', 'PUT', 'PATCH'].includes(method) ? { body: JSON.stringify({ name: 'Flujo' }) } : {}),
  });
  assert.equal((await workflowRequest('GET', workflowPath, '')).status, 401);
  assert.equal((await workflowRequest('POST', workflowPath, adminCookie, 'https://attacker.invalid')).status, 403);
  for (const [method, path] of [['GET', workflowPath], ['POST', workflowPath], ['PUT', workflowItem], ['DELETE', workflowItem]]) {
    assert.equal((await workflowRequest(method, path)).status, method === 'POST' ? 201 : method === 'DELETE' ? 204 : 200);
  }
  assert.deepEqual(workflowRequests.map(({ method, authorization, body }) => ({ method, authorization, body })), [
    { method: 'GET', authorization: `Bearer ${adminToken}`, body: null },
    { method: 'POST', authorization: `Bearer ${adminToken}`, body: { name: 'Flujo' } },
    { method: 'PUT', authorization: `Bearer ${adminToken}`, body: { name: 'Flujo' } },
    { method: 'DELETE', authorization: `Bearer ${adminToken}`, body: null },
  ]);
  for (const [method, path] of [
    ['DELETE', workflowPath], ['PATCH', workflowItem], ['GET', workflowItem],
    ['PUT', `${workflowPath}/invalid`], ['DELETE', `${workflowItem}/extra`],
  ]) {
    assert.equal((await workflowRequest(method, path)).status, 404, `${method} ${path}`);
  }
  assert.equal(workflowRequests.length, 4);
  const usersPage = await fetch(`${origin}/users`, { headers: { cookie: adminCookie } });
  assert.equal(usersPage.status, 200);
  assert.match(await usersPage.text(), /Crear usuario/);
  const groupsPage = await fetch(`${origin}/groups`, { headers: { cookie: adminCookie } });
  assert.equal(groupsPage.status, 200);
  assert.match(await groupsPage.text(), /Crear grupo/);
  const skillsPage = await fetch(`${origin}/skills`, { headers: { cookie: adminCookie } });
  assert.equal(skillsPage.status, 200);
  assert.match(await skillsPage.text(), /Crear nuevo (?:<!-- -->)?skill/);
  const skill = { name: 'Example', format: 'agent_skill', entrypoint: 'SKILL.md',
    files: { 'SKILL.md': '# Instructions', 'scripts/example.py': 'not executed' }, is_active: true };
  const skillRequest = (cookie, site, method, path, body) => fetch(`${origin}/api/backend${path}`, {
    method, headers: { origin: site, cookie, 'content-type': 'application/json' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  assert.equal((await skillRequest(adminCookie, 'https://attacker.invalid', 'POST', '/skills', skill)).status, 403);
  assert.equal((await skillRequest(identityCookie, origin, 'POST', '/skills', skill)).status, 403);
  assert.equal((await skillRequest(adminCookie, origin, 'POST', '/skills', skill)).status, 201);
  const skillPath = '/skills/12345678-1234-1234-1234-123456789abc';
  assert.equal((await skillRequest(adminCookie, origin, 'PATCH', skillPath, { name: 'Updated' })).status, 200);
  const visibleSkill = (await (await fetch(`${origin}/api/backend/skills`, { headers: { cookie: identityCookie } })).json())[0];
  assert.equal(visibleSkill.name, 'Updated');
  assert.equal(visibleSkill.can_modify, false);
  assert.equal((await skillRequest(adminCookie, origin, 'DELETE', `${skillPath}/unexpected`)).status, 404);
  assert.equal((await skillRequest(adminCookie, origin, 'DELETE', skillPath)).status, 204);
  const memberPath = '/api/backend/groups/12345678-1234-1234-1234-123456789abc/members/12345678-1234-1234-1234-123456789abc';
  assert.equal((await fetch(`${origin}${memberPath}`, {
    method: 'PUT', headers: { origin: 'https://attacker.invalid', cookie: adminCookie, 'content-type': 'application/json' },
    body: JSON.stringify({ is_manager: true }),
  })).status, 403);
  assert.equal((await fetch(`${origin}${memberPath}`, {
    method: 'PUT', headers: { origin, cookie: adminCookie, 'content-type': 'application/json' },
    body: JSON.stringify({ is_manager: true }),
  })).status, 204);
  assert.deepEqual(memberAssignment, { is_manager: true });
  const newUser = { email: 'new@example.invalid', full_name: 'New User', role: 'developer' };
  assert.equal((await fetch(`${origin}/api/backend/users`, {
    method: 'POST', headers: { origin: 'https://attacker.invalid', cookie: adminCookie, 'content-type': 'application/json' },
    body: JSON.stringify(newUser),
  })).status, 403);
  const created = await fetch(`${origin}/api/backend/users`, {
    method: 'POST', headers: { origin, cookie: adminCookie, 'content-type': 'application/json' }, body: JSON.stringify(newUser),
  });
  assert.equal(created.status, 201);
  assert.equal('activation_token' in (await created.json()), false);
  assert.deepEqual((await (await fetch(`${origin}/api/backend/users`, { headers: { cookie: adminCookie } })).json())[0], {
    id: '12345678-1234-1234-1234-123456789abc', ...newUser, is_active: true,
  });
  assert.equal((await changePassword(origin, identityCookie)).status, 200);
  const activation = (site) => fetch(`${origin}/api/auth/activate`, {
    method: 'POST', headers: { origin: site, 'content-type': 'application/json' },
    body: JSON.stringify({ token: 'valid-invitation', password: 'new-password-long', email: 'invited@example.invalid' }),
  });
  assert.equal((await activation('https://attacker.invalid')).status, 403);
  assert.equal((await fetch(`${origin}/api/auth/activate`, {
    method: 'POST', headers: { origin, 'content-type': 'application/json' },
    body: JSON.stringify({ token: 'invalid-response', password: 'new-password-long', email: 'invited@example.invalid' }),
  })).status, 502);
  const activatedResponse = await activation(origin);
  assert.equal(activatedResponse.status, 200);
  assert.deepEqual(await activatedResponse.json(), { ok: true });
  assert.match(activatedResponse.headers.get('cache-control'), /no-store/);
  assert.equal((await activation(origin)).status, 400);

  const routes = ['agents', 'prompts', 'models', 'mcp'];
  for (const route of routes) {
    const response = await fetch(`${origin}/${route}`, { headers: { cookie: cookieHeader }, redirect: 'manual' });
    assert.equal(response.status, 200, route);
    assert.doesNotMatch(await response.text(), /Disponible en una próxima tarea/);
  }
  assert.equal((await fetch(`${origin}/knowledge`, { headers: { cookie: identityCookie } })).status, 404);
  const knowledge = await fetch(`${origin}/knowledge`, { headers: { cookie: adminCookie } });
  assert.equal(knowledge.status, 200);
  assert.doesNotMatch(await knowledge.text(), /Disponible en una próxima tarea/);
  const proxied = await fetch(`${origin}/api/backend/models`, {
    headers: { cookie: cookieHeader, authorization: 'Bearer attacker-token' },
  });
  assert.equal(proxied.status, 200);
  assert.equal((await proxied.json())[0].name, 'synthetic model');
  assert.equal(upstreamAuthorization, `Bearer ${token}`);
  assert.equal(upstreamCookie, '');
  assert.equal((await fetch(`${origin}/api/backend/auth/me`, { headers: { cookie: cookieHeader } })).status, 404);
  assert.equal((await fetch(`${origin}/api/backend/models`, {
    method: 'POST', headers: { cookie: cookieHeader, origin: 'https://attacker.invalid', 'content-type': 'application/json' }, body: '{}',
  })).status, 403);
  assert.equal((await fetch(`${origin}/api/backend/models`, {
    method: 'POST', headers: { cookie: cookieHeader, origin, 'content-type': 'application/json' }, body: 'x'.repeat(3 * 1024 * 1024 + 1),
  })).status, 413);
  for (const route of ['playground', 'history']) {
    assert.equal((await fetch(`${origin}/${route}`, { headers: { cookie: cookieHeader } })).status, 404);
  }
  const modelPage = await fetch(`${origin}/models`, { headers: { cookie: cookieHeader } });
  assert.doesNotMatch(await modelPage.text(), /Probar conexión|Playground|Historial/);
  const id = '12345678-1234-1234-1234-123456789abc';
  for (const [method, path] of [
    ['POST', '/executions/stream'], ['POST', `/executions/${id}/approve`],
    ['GET', '/executions'], ['GET', `/executions/${id}`], ['GET', `/executions/${id}/events`],
    ['POST', `/models/${id}/test`],
  ]) {
    const response = await fetch(`${origin}/api/backend${path}`, {
      method, headers: { cookie: cookieHeader, origin, 'content-type': 'application/json' },
      ...(method === 'POST' ? { body: '{}' } : {}),
    });
    assert.equal(response.status, 404, path);
  }
  assert.equal(forbiddenUpstreamRequests, 0);
  assert.equal((await fetch(`${origin}/unknown`, { headers: { cookie: cookieHeader } })).status, 404);
  const invalidSession = await fetch(`${origin}/agents`, {
    headers: { cookie: 'argos_session=invalid' },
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

test('identity mode hides demo login at runtime', { timeout: 60000 }, async (t) => {
  const reservation = http.createServer();
  const port = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const origin = `http://127.0.0.1:${port}`;
  const app = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(port)], {
    env: { ...process.env, IDENTITY_ENABLED: 'true', NEXT_TELEMETRY_DISABLED: '1' },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let output = '';
  app.stdout.on('data', (data) => { output += data; });
  app.stderr.on('data', (data) => { output += data; });
  t.after(() => app.kill());

  let response;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (app.exitCode !== null) break;
    try {
      response = await fetch(`${origin}/login`);
      if (response.ok) break;
    } catch {
      // The server may not yet be listening.
    }
    await sleep(100);
  }
  assert.ok(response?.ok, `Next.js did not start: ${output}`);
  const html = await response.text();
  assert.doesNotMatch(html, /Autocompletar credenciales demo/);
  assert.doesNotMatch(html, /No utilices credenciales demo/);
  assert.match(html, /Correo electrónico/);
});

test('backend URL rejects unauthorized HTTP origins without falling back', { timeout: 60000 }, async (t) => {
  let upstreamRequests = 0;
  const backend = http.createServer((_request, response) => {
    upstreamRequests++;
    response.writeHead(500).end();
  });
  const backendPort = await listen(backend);
  t.after(() => {
    backend.closeAllConnections();
    if (backend.listening) backend.close();
  });
  for (const settings of [
    { BACKEND_INTERNAL_URL: 'http://untrusted.invalid:8000', NEXT_PUBLIC_API_URL: `http://127.0.0.1:${backendPort}` },
    { BACKEND_INTERNAL_URL: undefined, NEXT_PUBLIC_API_URL: 'http://backend:8000' },
  ]) {
    const reservation = http.createServer();
    const port = await listen(reservation);
    await new Promise((resolve) => reservation.close(resolve));
    const origin = `http://127.0.0.1:${port}`;
    const app = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(port)], {
      env: { ...process.env, ...settings, NEXT_TELEMETRY_DISABLED: '1' },
      stdio: 'ignore',
    });
    t.after(() => app.kill());
    let ready = false;
    for (let attempt = 0; attempt < 100; attempt++) {
      if (app.exitCode !== null) break;
      try {
        if ((await fetch(`${origin}/login`)).ok) { ready = true; break; }
      } catch {
        // The server may not yet be listening.
      }
      await sleep(100);
    }
    assert.ok(ready, 'Next.js did not start');
    const response = await fetch(`${origin}/api/auth/login`, {
      method: 'POST',
      headers: { origin, 'content-type': 'application/json' },
      body: JSON.stringify({ email: 'test@example.invalid', password: 'synthetic-password' }),
    });
    assert.equal(response.status, 503);
    assert.equal(upstreamRequests, 0);
    app.kill();
  }
});
