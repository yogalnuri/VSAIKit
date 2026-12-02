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
  const id = "12345678-1234-1234-1234-123456789abc";
  let healthAuthorization;
  let proxiedAuthorization;
  let proxiedCookie;
  let mcpAuthorization;
  let finished = false;
  const backend = http.createServer(async (request, response) => {
    if (request.url === "/api/v1/health") {
      healthAuthorization = request.headers.authorization;
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify({ status: "ok", database: "ok" }));
    } else if (request.url === "/api/v1/auth/login") {
      let raw = "";
      for await (const chunk of request) raw += chunk;
      const credentials = JSON.parse(raw);
      if (credentials.password !== "test-password") {
        response.writeHead(401).end();
      } else {
        response.writeHead(200, { "content-type": "application/json" });
        response.end(JSON.stringify({ access_token: token, token_type: "bearer" }));
      }
    } else if (request.url === "/api/v1/auth/me") {
      if (request.headers.authorization !== `Bearer ${token}`) {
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

  const health = await fetch(`${origin}/api/health`, { headers: { cookie: `tfm_mobile_session=${token}` } });
  assert.deepEqual(await health.json(), { status: "ok", database: "ok" });
  assert.equal(healthAuthorization, undefined);
  assert.match(health.headers.get("cache-control"), /no-store/);
  assert.equal((await fetch(`${origin}/api/auth/me`)).status, 401);
  assert.equal((await fetch(`${origin}/api/auth/me`, { headers: { cookie: "tfm_mobile_session=x.y.z" } })).status, 401);

  const credentials = { email: "test@example.invalid", password: "test-password" };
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
