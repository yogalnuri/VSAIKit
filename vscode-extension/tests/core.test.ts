import { strict as assert } from 'node:assert';
import { createServer, Server } from 'node:http';
import { AddressInfo } from 'node:net';
import { after, before, test } from 'node:test';
import * as path from 'node:path';
import {
  activateAccount,
  backendOrigin,
  changePassword,
  identify,
  initialAdministrator,
  login,
  tokenKey,
} from '../src/providers/backendProvider';
import { ProjectsService, StoredProject } from '../src/application/projects';
import { SsoLogin } from '../src/application/sso';
import {
  InstallManifest,
  ProjectBundle,
  effectivePrompt,
  installFiles,
  safeRelativePath,
} from '../src/domain/projects';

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
        response.end(
          JSON.stringify(
            email === 'expired@example.test'
              ? {
                  token_type: 'bearer',
                  password_change_required: true,
                  change_token: 'synthetic-change-token',
                }
              : { token_type: 'bearer', access_token: 'synthetic-token' }
          )
        );
      } else if (
        request.url === '/api/v1/auth/activate' ||
        request.url === '/api/v1/auth/password'
      ) {
        response.writeHead((captured as { token?: string }).token === 'invalid' ? 200 : 204);
        response.end();
      } else {
        response.writeHead(404);
        response.end();
      }
    });
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  origin = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});
after(async () => {
  await new Promise<void>((resolve, reject) =>
    server.close((error) => (error ? reject(error) : resolve()))
  );
});

test('backend origin and tokens cannot silently cross origins', () => {
  assert.equal(backendOrigin('http://127.0.0.1:8000'), 'http://127.0.0.1:8000');
  assert.equal(backendOrigin('https://example.test'), 'https://example.test');
  for (const unsafe of [
    'http://example.test',
    'https://user:pass@example.test',
    'https://example.test/path',
  ]) {
    assert.throws(() => backendOrigin(unsafe));
  }
  assert.notEqual(tokenKey('https://a.test'), tokenKey('https://b.test'));
});

test('backend login returns an access token for valid credentials', async () => {
  const result = await login(origin, 'synthetic@example.test', 'synthetic-password');
  assert.equal(result.kind, 'access');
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
  assert.deepEqual(captured, {
    token: 'synthetic-invitation',
    password: 'new-password',
    email: 'invited@example.test',
  });
  await assert.rejects(
    activateAccount(origin, 'invalid', 'new-password', 'invited@example.test'),
    /HTTP 200/
  );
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
      openExternal: async (url) => {
        calls.push({ opened: url });
      },
      createPkce: () => ({
        verifier: 'fixed-verifier',
        challenge: createHash('sha256').update('fixed-verifier').digest('base64url'),
      }),
    }
  );
  assert.equal(await sso.signIn('http://127.0.0.1:8000', 'google'), 'access-token');
  const start = calls[0].start as { codeChallenge: string; returnUri: string };
  const exchange = calls[2] as { code: string; verifier: string };
  assert.equal(
    start.codeChallenge,
    createHash('sha256').update(exchange.verifier).digest('base64url')
  );
  assert.equal(start.returnUri, 'http://127.0.0.1:9999/callback');
  assert.equal(exchange.code, 'one-time-code');
  assert.deepEqual(calls[3], { closed: true });
});

const bundle: ProjectBundle = {
  project: { id: 'p1', name: 'Demo', description: '' },
  agents: [
    { id: 'a1', name: 'Agent', role: 'dev', description: '', prompt_id: 'pr1', skill_ids: ['s1'] },
  ],
  prompts: [{ id: 'pr1', name: 'Prompt', system_prompt: 'base' }],
  skills: [{ id: 's1', name: 'skill-one', entrypoint: 'main.md', files: { 'main.md': '# x' } }],
  mcp_servers: [],
};

test('safeRelativePath rejects traversal, absolute and backslash paths', () => {
  assert.equal(safeRelativePath('docs/a.md'), 'docs/a.md');
  for (const unsafe of ['../x', 'a/../b', '/abs', 'C:\\x', 'a\\b', '', 'a//b']) {
    assert.throws(() => safeRelativePath(unsafe));
  }
});

test('installFiles writes manifest, MCP config and skill files under skills/<name>/', () => {
  const manifest: InstallManifest = {
    project_id: 'p1',
    selected_agent_ids: [],
    prompt_overrides: {},
  };
  assert.deepEqual(Object.keys(installFiles(bundle, manifest)).sort(), [
    'manifest.json',
    'mcp.json',
    'skills/skill-one/main.md',
  ]);
  const unsafeSkill = { ...bundle, skills: [{ ...bundle.skills[0], name: '../escape' }] };
  assert.throws(() => installFiles(unsafeSkill, manifest));
});

test('effectivePrompt prefers the user override and falls back to the bundle prompt', () => {
  const manifest: InstallManifest = {
    project_id: 'p1',
    selected_agent_ids: [],
    prompt_overrides: {},
  };
  assert.equal(effectivePrompt(bundle, manifest, 'pr1'), 'base');
  assert.equal(
    effectivePrompt(bundle, { ...manifest, prompt_overrides: { pr1: 'mine' } }, 'pr1'),
    'mine'
  );
});

function memoryStore() {
  let stored: StoredProject | undefined;
  let bundleCache: ProjectBundle | undefined;
  let manifestCache: InstallManifest | undefined;
  return {
    load: async () => {
      if (!bundleCache) return undefined;
      return { bundle: bundleCache, manifest: manifestCache };
    },
    write: async (files: Record<string, string>) => {
      if (files['bundle.json']) bundleCache = JSON.parse(files['bundle.json']);
      if (files['manifest.json']) manifestCache = JSON.parse(files['manifest.json']);
      stored = bundleCache ? { bundle: bundleCache, manifest: manifestCache } : undefined;
    },
    clear: async () => {
      bundleCache = undefined;
      manifestCache = undefined;
      stored = undefined;
    },
    get current() {
      return stored;
    },
  };
}

test('ProjectsService requires download before install and selection before chat', async () => {
  const store = memoryStore();
  const replies: string[] = [];
  const service = new ProjectsService(
    { listAccessible: async () => [], projectBundle: async () => bundle },
    store,
    {
      chat: async (system) => {
        replies.push(system);
        return 'ok';
      },
    }
  );
  await assert.rejects(service.install(), /Primero descarga/);
  await service.download('p1');
  await assert.rejects(service.download('p1'), /Ya estás/);
  await service.install();
  await assert.rejects(
    service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }]),
    /Selecciona el agente/
  );
  await assert.rejects(service.selectAgents(['missing']), /no pertenece/);
  await service.selectAgents(['a1']);
  await service.savePrompt('pr1', 'mi prompt');
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }]), 'ok');
  assert.deepEqual(replies, ['mi prompt']);
  await service.leave();
  assert.equal(store.current, undefined);
});
