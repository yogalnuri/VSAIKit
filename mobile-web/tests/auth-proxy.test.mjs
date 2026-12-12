import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import http from "node:http";
import test from "node:test";
import { setTimeout as sleep } from "node:timers/promises";

async function listen(server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  return server.address().port;
}

test("auth, restrictive proxy, health and unbuffered SSE", { timeout: 60000 }, async (t) => {
  const token = "header.payload.signature";
  const changeToken = "change.payload.signature";
  const identityToken = "identity.payload.signature";
  const id = "12345678-1234-1234-1234-123456789abc";
  let healthAuthorization;
  let proxiedAuthorization;
  let proxiedCookie;
  let mcpAuthorization;
  let finished = false;
  let passwordChanged = false;
  let activated = false;
  let userPasswordChanged = false;
  const backend = http.createServer(async (request, response) => {
    if (request.url === "/api/v1/health") {
      healthAuthorization = request.headers.authorization;
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ status: "ok", database: "ok" }));
    } else if (request.url === "/api/v1/auth/identify") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const { email } = JSON.parse(raw);
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ next: email === "invited@example.invalid" ? "activation" :
        email === "first@example.invalid" ? "initial_administrator" : "password" }));
    } else if (request.url === "/api/v1/auth/initial-administrator") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      response.writeHead(body.email === "first@example.invalid" && body.password === "Abc1!x" ? 204 : 409).end();
    } else if (request.url === "/api/v1/auth/login") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const credentials = JSON.parse(raw);
      if (credentials.password !== "test-password") {
        response.writeHead(401).end();
      } else if (credentials.email === "expired@example.invalid") {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({
          access_token: null, token_type: "bearer", password_change_required: true, change_token: changeToken,
        }));
      } else if (credentials.email === "identity@example.invalid") {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({ access_token: identityToken, token_type: "bearer" }));
      } else {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({ access_token: token, token_type: "bearer" }));
      }
    } else if (request.url === "/api/v1/auth/activate" && request.method === "POST") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      if (body.token === "invalid-response") {
        response.writeHead(200).end();
      } else if (!activated && body.token === "valid-invitation" && body.password === "new-password-long") {
        activated = true;
        response.writeHead(204).end();
      } else {
        response.writeHead(400).end();
      }
    } else if (request.url === "/api/v1/auth/password" && request.method === "POST") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const body = JSON.parse(raw);
      if (body.new_password === "invalid-response") {
        response.writeHead(200).end();
      } else if (!passwordChanged && request.headers.authorization === `Bearer ${changeToken}` &&
          body.current_password === "test-password" && body.new_password === "new-password-long") {
        passwordChanged = true;
        response.writeHead(204).end();
      } else if (!userPasswordChanged && request.headers.authorization === `Bearer ${identityToken}` &&
          body.current_password === "test-password" && body.new_password === "new-password-long") {
        userPasswordChanged = true;
        response.writeHead(204).end();
      } else {
        response.writeHead(401).end();
      }
    } else if (request.url === "/api/v1/auth/me") {
      if (request.headers.authorization === `Bearer ${identityToken}`) {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({ id, email: "identity@example.invalid", full_name: null, is_active: true, role: "developer" }));
      } else if (request.headers.authorization !== `Bearer ${token}`) {
        response.writeHead(401).end();
      } else {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({ id, email: "test@example.invalid", full_name: null, is_active: true }));
      }
    } else if (request.url === "/api/v1/models?limit=1") {
      proxiedAuthorization = request.headers.authorization;
      proxiedCookie = request.headers.cookie;
      response.writeHead(200, { "content-type": "application/json", "set-cookie": "unsafe=1" });
      response.end("[]");
    } else if (request.url === "/api/v1/mcp-servers") {
      mcpAuthorization = request.headers.authorization;
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify([{ id, name: "test MCP", is_active: true, env_vars_json: { SECRET: "********" }, command_or_url: "private-command" }]));
    } else if (request.url === `/api/v1/executions/${id}/events?after=2`) {
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.end("event: workflow_completed\ndata: {}\n\n");
    } else if (
      request.url === "/api/v1/executions/stream" ||
      request.url === `/api/v1/executions/${id}/approve`
    ) {
      finished = false;
      response.writeHead(200, { "content-type": "text/event-stream" });
      response.write("event: execution_started\ndata: {}\n\n");
      setTimeout(() => {
        finished = true;
        response.end("event: workflow_completed\ndata: {}\n\n");
      }, 700);
    } else {
      response.writeHead(409, { "content-type": "application/json" });
      response.end(JSON.stringify({ detail: "Not awaiting approval" }));
    }
  });
  const backendPort = await listen(backend);
  t.after(() => { backend.closeAllConnections(); backend.close(); });
  const reservation = http.createServer();
  const port = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const origin = `http://127.0.0.1:${port}`;
  const app = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", String(port)], {
    env: { ...process.env, NEXT_PUBLIC_API_URL: `http://127.0.0.1:${backendPort}/api/v1`, NEXT_TELEMETRY_DISABLED: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  app.stdout.on("data", (chunk) => { output += chunk; });
  app.stderr.on("data", (chunk) => { output += chunk; });
  t.after(() => app.kill());
  let ready = false;
  for (let attempt = 0; attempt < 100; attempt++) {
    if (app.exitCode !== null) break;
    try {
      if ((await fetch(`${origin}/api/health`)).ok) { ready = true; break; }
    } catch { /* Starting. */ }
    await sleep(100);
  }
  assert.ok(ready, `Next did not start: ${output}`);

  const health = await fetch(`${origin}/api/health`, { headers: { cookie: `argos_mobile_session=${token}` } });
  assert.deepEqual(await health.json(), { status: "ok", database: "ok" });
  assert.equal(healthAuthorization, undefined);
  assert.match(health.headers.get("cache-control"), /no-store/);
  assert.equal((await fetch(`${origin}/api/auth/me`)).status, 401);
  assert.equal((await fetch(`${origin}/api/auth/me`, { headers: { cookie: "argos_mobile_session=x.y.z" } })).status, 401);

  const credentials = { email: "test@example.invalid", password: "test-password" };
  const identify = (site, email) => fetch(`${origin}/api/auth/identify`, {
    method: "POST", headers: { origin: site, "content-type": "application/json" }, body: JSON.stringify({ email }),
  });
  assert.equal((await identify("https://attacker.invalid", credentials.email)).status, 403);
  for (const [email, next] of [[credentials.email, "password"], ["invited@example.invalid", "activation"],
    ["first@example.invalid", "initial_administrator"]]) {
    assert.deepEqual(await (await identify(origin, email)).json(), { next });
  }
  const firstAdmin = await fetch(`${origin}/api/auth/initial-administrator`, {
    method: "POST", headers: { origin, "content-type": "application/json" },
    body: JSON.stringify({ email: "first@example.invalid", password: "Abc1!x" }),
  });
  assert.deepEqual(await firstAdmin.json(), { ok: true });
  const login = (site, body) => fetch(`${origin}/api/auth/login`, {
    method: "POST", headers: { origin: site, "content-type": "application/json" }, body: JSON.stringify(body),
  });
  assert.equal((await login("https://attacker.invalid", credentials)).status, 403);
  assert.equal((await fetch(`${origin}/api/auth/login`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" })).status, 403);
  assert.equal((await login(origin, { ...credentials, password: "wrong" })).status, 401);
  assert.equal((await login(origin, { ...credentials, password: "x".repeat(5000) })).status, 413);
  const loggedIn = await login(origin, credentials);
  assert.equal(loggedIn.status, 200);
  assert.deepEqual(await loggedIn.json(), { ok: true });
  const setCookie = loggedIn.headers.get("set-cookie");
  assert.match(setCookie, /HttpOnly/i);
  assert.match(setCookie, /SameSite=Strict/i);
  assert.match(setCookie, /Secure/i);
  const cookie = setCookie.split(";")[0];
  const expired = await login(origin, { email: "expired@example.invalid", password: "test-password" });
  assert.equal(expired.status, 200);
  assert.deepEqual(await expired.json(), { password_change_required: true });
  const changeCookie = expired.headers.getSetCookie().find((item) => item.startsWith("argos_mobile_password_change="));
  assert.match(changeCookie, /HttpOnly/i);
  assert.match(changeCookie, /Max-Age=600/i);
  const changeCookieHeader = changeCookie.split(";")[0];
  const changePassword = (site, cookieValue) => fetch(`${origin}/api/auth/password`, {
    method: "POST",
    headers: { origin: site, cookie: cookieValue, "content-type": "application/json" },
    body: JSON.stringify({ current_password: "test-password", new_password: "new-password-long" }),
  });
  assert.equal((await changePassword("https://attacker.invalid", changeCookieHeader)).status, 403);
  assert.equal((await changePassword(origin, "")).status, 401);
  assert.equal((await fetch(`${origin}/api/auth/password`, {
    method: "POST", headers: { origin, cookie: changeCookieHeader, "content-type": "application/json" },
    body: JSON.stringify({ current_password: "test-password", new_password: "invalid-response" }),
  })).status, 502);
  const changed = await changePassword(origin, changeCookieHeader);
  assert.equal(changed.status, 200);
  assert.deepEqual(await changed.json(), { ok: true });
  assert.match(changed.headers.get("set-cookie"), /Max-Age=0/i);
  assert.equal((await changePassword(origin, changeCookieHeader)).status, 401);
  const identityLogin = await login(origin, { email: "identity@example.invalid", password: "test-password" });
  const identityCookie = identityLogin.headers.getSetCookie().find((item) => item.startsWith("argos_mobile_session=")).split(";")[0];
  const identityMe = await fetch(`${origin}/api/auth/me`, { headers: { cookie: identityCookie } });
  assert.equal((await identityMe.json()).role, "developer");
  assert.equal((await changePassword(origin, identityCookie)).status, 200);
  const activation = (site) => fetch(`${origin}/api/auth/activate`, {
    method: "POST", headers: { origin: site, "content-type": "application/json" },
    body: JSON.stringify({ token: "valid-invitation", password: "new-password-long", email: "invited@example.invalid" }),
  });
  assert.equal((await activation("https://attacker.invalid")).status, 403);
  assert.equal((await fetch(`${origin}/api/auth/activate`, {
    method: "POST", headers: { origin, "content-type": "application/json" },
    body: JSON.stringify({ token: "invalid-response", password: "new-password-long", email: "invited@example.invalid" }),
  })).status, 502);
  const activatedResponse = await activation(origin);
  assert.equal(activatedResponse.status, 200);
  assert.deepEqual(await activatedResponse.json(), { ok: true });
  assert.match(activatedResponse.headers.get("cache-control"), /no-store/);
  assert.equal((await activation(origin)).status, 400);
  const me = await fetch(`${origin}/api/auth/me`, { headers: { cookie } });
  assert.equal(me.status, 200);
  assert.doesNotMatch(JSON.stringify(await me.json()), /header\.payload\.signature/);
  assert.match(me.headers.get("cache-control"), /no-store/);
  assert.equal((await fetch(`${origin}/api/backend/models`)).status, 401);
  const models = await fetch(`${origin}/api/backend/models?limit=1`, {
    headers: { cookie, authorization: "Bearer attacker" },
  });
  assert.equal(models.status, 200);
  assert.equal(proxiedAuthorization, `Bearer ${token}`);
  assert.equal(proxiedCookie, undefined);
  assert.equal(models.headers.get("set-cookie"), null);
  assert.match(models.headers.get("cache-control"), /no-store/);
  assert.equal((await fetch(`${origin}/api/mcp-options`)).status, 401);
  const mcp = await fetch(`${origin}/api/mcp-options`, { headers: { cookie } });
  assert.equal(mcp.status, 200);
  assert.equal(mcpAuthorization, `Bearer ${token}`);
  assert.match(mcp.headers.get("cache-control"), /no-store/);
  assert.deepEqual(await mcp.json(), [{ id, name: "test MCP", is_active: true }]);

  for (const path of ["auth/me", "prompts", "mcp-servers", "knowledge/ingest", "agents/not-a-uuid", `models/${id}/test`]) {
    assert.equal((await fetch(`${origin}/api/backend/${path}`, { headers: { cookie } })).status, 404, path);
  }
  const mutation = (path, site, body = "{}") => fetch(`${origin}/api/backend/${path}`, {
    method: "POST", headers: { origin: site, cookie, "content-type": "application/json" }, body,
  });
  assert.equal((await mutation("executions/stream", "https://attacker.invalid")).status, 403);
  const replay = await fetch(`${origin}/api/backend/executions/${id}/events?after=2`, { headers: { cookie } });
  assert.equal(replay.status, 200);
  assert.match(await replay.text(), /workflow_completed/);
  assert.equal((await mutation(`executions/${id}/events`, origin)).status, 404);
  assert.equal((await mutation("executions/stream", origin, "x".repeat(3 * 1024 * 1024 + 1))).status, 413);
  const conflict = await fetch(`${origin}/api/backend/agents/${id}`, {
    method: "PATCH", headers: { origin, cookie, "content-type": "application/json" }, body: "{}",
  });
  assert.equal(conflict.status, 409);
  assert.equal((await conflict.json()).detail, "Not awaiting approval");

  for (const path of ["executions/stream", `executions/${id}/approve`]) {
    const stream = await mutation(path, origin);
    assert.equal(stream.status, 200);
    assert.match(stream.headers.get("content-type"), /text\/event-stream/);
    assert.equal(stream.headers.get("x-accel-buffering"), "no");
    const reader = stream.body.getReader();
    const first = await reader.read();
    assert.match(new TextDecoder().decode(first.value), /execution_started/);
    assert.equal(finished, false, "first event must arrive before stream completes");
    let tail = "";
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) break;
      tail += new TextDecoder().decode(chunk.value);
    }
    assert.match(tail, /workflow_completed/);
  }
  assert.equal((await fetch(`${origin}/api/auth/logout`, { method: "POST", headers: { cookie, origin: "https://attacker.invalid" } })).status, 403);
  const logout = await fetch(`${origin}/api/auth/logout`, { method: "POST", headers: { cookie, origin } });
  assert.match(logout.headers.get("set-cookie"), /Max-Age=0/i);

  backend.closeAllConnections();
  await new Promise((resolve) => backend.close(resolve));
  assert.equal((await fetch(`${origin}/api/health`)).status, 503);
  assert.equal((await fetch(`${origin}/api/auth/me`, { headers: { cookie } })).status, 503);
});

test("SSO start and return use the native exchange without exposing secrets", { timeout: 60000 }, async (t) => {
  const sessionToken = "native.payload.signature";
  const seen = {};
  const backend = http.createServer(async (request, response) => {
    let body = "";
    for await (const chunk of request) body += chunk;
    if (request.url === "/api/v1/health") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ status: "ok", database: "ok" }));
    } else if (request.url === "/api/v1/auth/sso/providers") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify([{ id: "google", name: "Google", secret: "must-not-leak" }, { id: "", name: "bad" }]));
    } else if (request.url === "/api/v1/auth/sso/start") {
      seen.start = JSON.parse(body);
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ authorization_url: "https://accounts.google.com/o/oauth2/v2/auth?state=x", transaction: "t" }));
    } else if (request.url === "/api/v1/auth/sso/native/exchange") {
      seen.exchange = JSON.parse(body);
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ token_type: "bearer", scope: "configuration", access_token: sessionToken }));
    } else {
      response.writeHead(404).end();
    }
  });
  const backendPort = await listen(backend);
  t.after(() => { backend.closeAllConnections(); backend.close(); });
  const reservation = http.createServer();
  const port = await listen(reservation);
  await new Promise((resolve) => reservation.close(resolve));
  const origin = `http://127.0.0.1:${port}`;
  const app = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", String(port)], {
    env: { ...process.env, NEXT_PUBLIC_API_URL: `http://127.0.0.1:${backendPort}/api/v1`, NEXT_TELEMETRY_DISABLED: "1" },
    stdio: ["ignore", "pipe", "pipe"],
  });
  t.after(() => app.kill());
  let ready = false;
  for (let attempt = 0; attempt < 100 && app.exitCode === null; attempt++) {
    try {
      if ((await fetch(`${origin}/api/health`)).ok) { ready = true; break; }
    } catch { /* Starting. */ }
    await sleep(100);
  }
  assert.ok(ready, "Next did not start");

  const providers = await fetch(`${origin}/api/auth/sso/providers`);
  assert.equal(providers.status, 200);
  assert.deepEqual(await providers.json(), [{ id: "google", name: "Google" }]);

  const start = await fetch(`${origin}/api/auth/sso/start?provider=google`, { redirect: "manual" });
  assert.equal(start.status, 303);
  assert.equal(start.headers.get("location"), "https://accounts.google.com/o/oauth2/v2/auth?state=x");
  assert.equal(seen.start.client, "native");
  assert.equal(seen.start.mode, "login");
  const returnUri = new URL(seen.start.return_uri);
  assert.ok(["localhost", "127.0.0.1"].includes(returnUri.hostname));
  assert.equal(returnUri.port, String(port));
  assert.equal(returnUri.pathname, "/api/auth/sso/return");
  const verifierCookie = start.headers.get("set-cookie").split(";")[0];
  assert.match(verifierCookie, /^argos_mobile_sso_verifier=/);

  const callback = await fetch(`${origin}/api/auth/sso/return?code=header.payload.signature`, {
    redirect: "manual",
    headers: { cookie: verifierCookie },
  });
  assert.equal(callback.status, 303);
  const landing = new URL(callback.headers.get("location"));
  assert.equal(landing.port, String(port));
  assert.equal(landing.pathname, "/new");
  assert.equal(seen.exchange.code, "header.payload.signature");
  assert.equal(seen.exchange.code_verifier, decodeURIComponent(verifierCookie.split("=")[1]));
  assert.match(callback.headers.get("set-cookie"), /argos_mobile_session=native\.payload\.signature/);

  const rejected = await fetch(`${origin}/api/auth/sso/return?code=header.payload.signature`, { redirect: "manual" });
  const failed = new URL(rejected.headers.get("location"));
  assert.equal(failed.port, String(port));
  assert.equal(failed.pathname + failed.search, "/login?sso=error");
});

