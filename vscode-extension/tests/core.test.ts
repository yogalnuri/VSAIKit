import { strict as assert } from 'node:assert';
import { createServer, Server } from 'node:http';
import { AddressInfo } from 'node:net';
import { after, before, test } from 'node:test';
import * as path from 'node:path';
import { execute, ExecutionDependencies } from '../src/application/execution';
import { applyPatchText, resolvePatchPath } from '../src/actions/patch';
import { activateAccount, backendOrigin, BackendProvider, changePassword, identify, initialAdministrator, login, tokenKey } from '../src/providers/backendProvider';
import { LocalGenkitProvider } from '../src/providers/localGenkitProvider';
import { SSEParser } from '../src/providers/sse';
import { SsoLogin } from '../src/application/sso';
import { WorkspaceContext } from '../src/domain/types';

const context: WorkspaceContext = {
  workspace: 'synthetic', active_file: 'sample.txt', file_content: 'old', selection: 'old',
  diagnostics: [], git_diff: '', warnings: [],
};
let server: Server;
let origin: string;
let captured: unknown;
let authorization: string | undefined;

before(async () => {
  server = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on('data', (chunk: Buffer) => chunks.push(chunk));
    request.on('end', () => {
      const body = Buffer.concat(chunks).toString();
      captured = body ? JSON.parse(body) : undefined;
      authorization = request.headers.authorization;
      if (request.url === '/api/v1/auth/identify') {
        response.writeHead(200, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify({ next: 'activation' }));
      } else if (request.url === '/api/v1/auth/initial-administrator') {
        response.writeHead(204).end();
      } else if (request.url === '/api/v1/auth/login') {
        response.writeHead(200, { 'Content-Type': 'application/json' });
        const email = (captured as { email: string }).email;
        response.end(JSON.stringify(email === 'expired@example.test'
          ? { token_type: 'bearer', password_change_required: true, change_token: 'synthetic-change-token' }
          : { token_type: 'bearer', access_token: 'synthetic-token' }));
      } else if (request.url === '/api/v1/auth/activate' || request.url === '/api/v1/auth/password') {
        response.writeHead((captured as { token?: string }).token === 'invalid' ? 200 : 204);
        response.end();
      } else if (request.url === '/api/v1/executions/stream' || request.url === '/api/v1/executions/test/approve') {
        if (request.headers.authorization !== 'Bearer synthetic-token') { response.writeHead(401); response.end(); return; }
        response.writeHead(200, { 'Content-Type': 'text/event-stream' });
        response.write('event: execution_started\r\ndata: {"event":"execution_started","execution_id":"test"}\r');
        response.write('\n\r\nevent: approval_required\ndata: {"event":"approval_required","execution_id":"test"}\n\n');
        response.end();
      } else if (request.url === '/api/chat') {
        response.writeHead(200, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify({ message: { role: 'assistant', content: JSON.stringify({
          explanation: 'Sintético', file_patches: [{ file_path: 'sample.txt', search_block: 'old',
            replace_block: 'new', is_new_file: false }], unit_tests_code: 'assert true',
        }) } }));
      } else { response.writeHead(404); response.end(); }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(async () => { await new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve())); });

test('patches require an unambiguous exact match and remain inside the workspace', () => {
  const patch = { file_path: 'app.txt', search_block: 'old', replace_block: 'new', is_new_file: false };
  assert.equal(applyPatchText('before old after', patch), 'before new after');
  assert.throws(() => applyPatchText('old old', patch), /varias veces/);
  assert.throws(() => applyPatchText('none', patch), /no existe/);
  assert.throws(() => applyPatchText('text', { ...patch, search_block: '' }), /vacío/);
  assert.throws(() => applyPatchText('', { ...patch, is_new_file: true }), /archivo nuevo/);
  const root = path.resolve('synthetic-workspace');
  assert.equal(resolvePatchPath(root, 'folder/file.ts'), path.join(root, 'folder', 'file.ts'));
  for (const unsafe of ['../other', '..\\other', 'C:\\outside', '/outside', 'x/../../outside']) {
    assert.throws(() => resolvePatchPath(root, unsafe));
  }
});

test('SSE handles split delimiters, comments and incomplete terminal frames', () => {
  const events: string[] = [];
  const parser = new SSEParser((name, data) => events.push(`${name}:${data}`));
  parser.push(': keepalive\r');
  parser.push('\nevent: test\r\ndata: one\r\ndata: two\r');
  parser.push('\n\r');
  parser.push('\nevent: unfinished\ndata: x', true);
  assert.deepEqual(events, ['test:one\ntwo']);
});

test('execution only falls back locally with explicit consent and rejects other backend errors', async () => {
  const calls: string[] = [];
  let health: number | undefined = 200;
  let consent = false;
  const provider = (name: string) => ({
    start: async () => { calls.push(name); },
  });
  const dependencies: ExecutionDependencies = {
    backendHealth: async () => health,
    confirmLocalFallback: async () => consent,
    backend: async () => provider('backend'),
    local: () => provider('local'),
  };
  const run = (offline = false) => execute(dependencies, offline, 'ticket', context, async () => {});
  await run();
  health = 503;
  await assert.rejects(run(), /cancelada/);
  assert.deepEqual(calls, ['backend']);
  consent = true;
  await run();
  health = undefined;
  await run();
  health = 401;
  await assert.rejects(run(), /HTTP 401/);
  await run(true);
  assert.deepEqual(calls, ['backend', 'local', 'local', 'local']);
});

test('backend origin and tokens cannot silently cross origins', () => {
  assert.equal(backendOrigin('http://127.0.0.1:8000'), 'http://127.0.0.1:8000');
  assert.equal(backendOrigin('https://example.test'), 'https://example.test');
  for (const unsafe of ['http://example.test', 'https://user:pass@example.test', 'https://example.test/path']) {
    assert.throws(() => backendOrigin(unsafe));
  }
  assert.notEqual(tokenKey('https://a.test'), tokenKey('https://b.test'));
});

test('backend login, streaming, and approval send the contract and consume ordered SSE', async () => {
  const result = await login(origin, 'synthetic@example.test', 'synthetic-password');
  assert.equal(result.kind, 'access');
  const provider = new BackendProvider(origin, result.token);
  const events: string[] = [];
  await provider.start('synthetic ticket', context, async (event) => { events.push(event.event); });
  assert.deepEqual(events, ['execution_started', 'approval_required']);
  assert.deepEqual(captured, { ticket_text: 'synthetic ticket', workflow_type: 'auto', workspace_context: context });
  await provider.approve('test', false, 'synthetic feedback', async () => {});
  assert.deepEqual(captured, { approved: false, feedback: 'synthetic feedback' });
});

test('identity activation and expired-password renewal use the identity contract', async () => {
  assert.equal(await identify(origin, 'invited@example.test'), 'activation');
  await initialAdministrator(origin, 'first@example.test', 'Abc1!x');
  assert.deepEqual(captured, { email: 'first@example.test', password: 'Abc1!x' });
  const result = await login(origin, 'expired@example.test', 'old-password');
  assert.deepEqual(result, { kind: 'password_change', token: 'synthetic-change-token' });
  await changePassword(origin, result.token, 'old-password', 'new-password');
  assert.equal(authorization, 'Bearer synthetic-change-token');
  assert.deepEqual(captured, { current_password: 'old-password', new_password: 'new-password' });
  await activateAccount(origin, 'synthetic-invitation', 'new-password', 'invited@example.test');
  assert.equal(authorization, undefined);
  assert.deepEqual(captured, { token: 'synthetic-invitation', password: 'new-password', email: 'invited@example.test' });
  await assert.rejects(activateAccount(origin, 'invalid', 'new-password', 'invited@example.test'), /HTTP 200/);
});

test('SSO login sends an S256 PKCE challenge and exchanges the loopback code with its verifier', async () => {
  const { createHash } = await import('node:crypto');
  const calls: Record<string, unknown>[] = [];
  const sso = new SsoLogin(
    {
      providers: async () => [{ id: 'google', name: 'Google' }],
      start: async (_origin, request) => {
        calls.push({ start: request });
        return 'https://accounts.example/auth';
      },
      exchange: async (_origin, code, verifier) => {
        calls.push({ code, verifier });
        return 'access-token';
      },
    },
    {
      listen: async () => ({
        redirectUri: 'http://127.0.0.1:9999/callback',
        wait: async () => new URLSearchParams({ code: 'one-time-code' }),
        close: () => calls.push({ closed: true }),
      }),
      openExternal: async (url) => { calls.push({ opened: url }); },
    },
  );
  assert.equal(await sso.signIn('http://127.0.0.1:8000', 'google'), 'access-token');
  const start = calls[0].start as { codeChallenge: string; returnUri: string };
  const exchange = calls[2] as { code: string; verifier: string };
  assert.equal(start.codeChallenge, createHash('sha256').update(exchange.verifier).digest('base64url'));
  assert.equal(start.returnUri, 'http://127.0.0.1:9999/callback');
  assert.equal(exchange.code, 'one-time-code');
  assert.deepEqual(calls[3], { closed: true });
});

test('Genkit invokes Ollama locally and yields a validated proposal', async () => {
  const provider = new LocalGenkitProvider('synthetic-model', origin);
  const events: string[] = [];
  await provider.start('synthetic ticket', context, async (event) => { events.push(event.event); });
  assert.deepEqual(events, ['node_started', 'node_completed', 'workflow_completed']);
  assert.equal((captured as { model: string }).model, 'synthetic-model');
});
