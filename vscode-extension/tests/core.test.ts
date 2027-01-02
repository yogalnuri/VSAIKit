import { strict as assert } from 'node:assert';
import http, {
  Agent,
  createServer,
  globalAgent,
  Server,
  type IncomingMessage,
  type RequestOptions,
} from 'node:http';
import { sendRequest } from '../src/providers/httpRequest';
import { vertexHeaders } from '../src/providers/vertexModels';
import { retiredModelFromError } from '../src/domain/retiredModels';
import { AddressInfo } from 'node:net';
import { link, mkdtemp, mkdir, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { runInNewContext } from 'node:vm';
import { after, before, test } from 'node:test';
import * as path from 'node:path';
import {
  activateAccount,
  backendOrigin,
  BackendProvider,
  changePassword,
  identify,
  initialAdministrator,
  login,
  tokenKey,
} from '../src/providers/backendProvider';
import { RagClient } from '../src/providers/ragClient';
import { ProjectsService, StoredProject, agentRuntime } from '../src/application/projects';
import { copilotSessionOptions } from '../src/providers/copilotSessionOptions';
import { SsoLogin } from '../src/application/sso';
import {
  ChatMessage,
  BundleProvider,
  InstallManifest,
  ProjectBundle,
  effectivePrompt,
  installFiles,
  parseInstallManifest,
  parseProjectBundle,
  parseRagAccess,
  pendingRequirements,
  ragDocumentText,
  requirementKey,
  safeRelativePath,
  type RagSearchHit,
} from '../src/domain/projects';
import { parseProjectWorkflows, type ProjectWorkflow } from '../src/domain/workflows';
import { readEnvFile } from '../src/infrastructure/envFile';
import { WorkspaceProjectStore } from '../src/infrastructure/workspaceProjectStore';
import { LocalGenkitProvider } from '../src/providers/localGenkitProvider';
import {
  apiKeySecretName,
  GenkitCloudAdapter,
  ModelRouter,
  OpenAiCompatibleAdapter,
  type ModelAdapter,
} from '../src/providers/modelAdapters';
import { createGenkitConnection } from '../src/providers/genkitPlugins';
import { providerDefinition } from '../src/domain/providerCatalog';
import { connectProvider } from '../src/providers/providerConnector';

test('a retired model error names the retired model and its replacement', () => {
  const error = 'NOT_FOUND: This model models/gemini-4-argon is no longer available to new users. Please update your code to use models/gemini-4-carbon for the latest features.';
  assert.deepEqual(retiredModelFromError(error), { modelId: 'gemini-4-argon', replacement: 'gemini-4-carbon' });
  assert.equal(retiredModelFromError('401 Unauthorized'), undefined);
});

test('connecting Bedrock asks only for the missing region and then verifies', async () => {
  const settings = new Map<string, string>();
  const asked: string[] = [];
  const verified: string[] = [];
  await connectProvider(
    { kind: 'amazon_bedrock', display_name: 'Bedrock' } as BundleProvider,
    {
      getSecret: async () => undefined,
      storeSecret: async () => {},
      getSetting: (name) => settings.get(name),
      storeSetting: async (name, value) => {
        settings.set(name, value);
      },
      askText: async (title) => {
        asked.push(title);
        return ' us-east-1 ';
      },
      signInGitHub: async () => {},
    },
    async (provider) => {
      verified.push(provider.kind);
    }
  );
  assert.equal(settings.get('AWS_REGION'), 'us-east-1');
  assert.equal(asked.length, 1);
  assert.deepEqual(verified, ['amazon_bedrock']);
});

test('connecting LM Studio asks for a token only when the server rejects the request', async () => {
  const server = createServer((request, response) => {
    if (request.headers.authorization !== 'Bearer token-local') return void response.writeHead(401).end();
    response.end('{"data":[{"id":"modelo-local"}]}');
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const secrets = new Map<string, string>();
  const asked: string[] = [];
  const router = new ModelRouter([new OpenAiCompatibleAdapter()], {
    get: async (kind) => secrets.get(apiKeySecretName(kind)),
  });
  const { port } = server.address() as AddressInfo;
  const provider = { kind: 'lm_studio', display_name: 'LM Studio', base_url: `http://127.0.0.1:${port}/v1` };
  const connect = () =>
    connectProvider(
      provider,
      {
        getSecret: async (name) => secrets.get(name),
        storeSecret: async (name, value) => void secrets.set(name, value),
        getSetting: () => undefined,
        storeSetting: async () => {},
        askText: async (title) => {
          asked.push(title);
          return 'token-local';
        },
        signInGitHub: async () => {},
      },
      (item) => router.verify(item, undefined)
    );
  try {
    await connect();
    await connect();
    assert.deepEqual(asked, ['Token de API de LM Studio']);
    assert.deepEqual(await router.listModels(provider), ['modelo-local']);
  } finally {
    server.close();
  }
});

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
      } else if (request.url === '/api/chat') {
        response.writeHead(200, { 'Content-Type': 'application/json' });
        response.end(
          JSON.stringify({ message: { role: 'assistant', content: 'respuesta local' } })
        );
      } else if (request.url === '/api/v1/projects/p1/workflows') {
        response.writeHead(200, { 'Content-Type': 'application/json' });
        response.end(JSON.stringify([workflow]));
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
  assert.equal(backendOrigin('http://127.0.0.1:8001'), 'http://127.0.0.1:8001');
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
  assert.equal(await sso.signIn('http://127.0.0.1:8001', 'google'), 'access-token');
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
  bundle_version: 2,
  project: { id: 'p1', name: 'Demo', description: '' },
  agents: [
    {
      id: 'a1',
      name: 'Agent',
      role: 'dev',
      description: '',
      prompt_id: 'pr1',
      skill_ids: ['s1'],
      llm_model_id: 'm1',
    },
  ],
  prompts: [{ id: 'pr1', name: 'Prompt', system_prompt: 'base' }],
  skills: [{ id: 's1', name: 'skill-one', entrypoint: 'main.md', files: { 'main.md': '# x' } }],
  mcp_servers: [],
  models: [
    {
      id: 'm1',
      name: 'Modelo',
      provider: 'ollama',
      model_identifier: 'ollama/demo',
      temperature: 0.2,
      max_tokens: 512,
      is_available: true,
    },
  ],
  workflows: [],
  providers: [{ kind: 'ollama', display_name: 'Ollama', base_url: null }],
};

const workflow: ProjectWorkflow = {
  id: 'w1',
  project_id: 'p1',
  name: 'Desarrollo',
  version: 1,
  router_agent_id: 'a1',
  initial_step_id: 's1',
  steps: [
    {
      id: 's1',
      name: 'Dudas',
      instructions: 'Analiza',
      agent_ids: ['a1', 'a2'],
      transitions: [{ target_step_id: 's2', condition: 'Aprobado' }],
    },
    { id: 's2', name: 'Desarrollo', instructions: '', agent_ids: ['a1'], transitions: [] },
  ],
};

function completeBundle() {
  return {
    bundle_version: 2,
    project: {
      ...bundle.project,
      response_output_dir: 'docs',
      execution_target: 'client',
      owner_id: 'owner',
      created_at: '2026-01-01',
      updated_at: '2026-01-01',
      agents: [
        {
          agent_id: 'a1',
          prompt_id: 'pr1',
          skill_ids: [],
          allowed_mcp_ids: [],
          mcp_tools_json: {},
        },
      ],
      prompt_ids: ['pr1'],
      skill_ids: ['s1'],
      model_ids: ['m1'],
      allowed_mcp_ids: ['c1'],
      mcp_tools_json: { c1: ['read'] },
    },
    agents: [
      {
        ...bundle.agents[0],
        version: 3,
        llm_model_id: 'm1',
        agent_sections: { objective: 'Analizar' },
        template_content: 'Instrucciones del agente',
        routing_instructions: 'Dirigir',
        tools: ['read'],
        requires_approval: true,
        mcp_tools_json: { c1: ['read'] },
        response_template: '# Resumen',
        response_template_name: 'formato.md',
      },
    ],
    prompts: [
      {
        ...bundle.prompts[0],
        slug: 'prompt',
        description: null,
        version: 2,
        user_prompt_template: 'Analiza {ticket}',
        output_schema_json: { type: 'object' },
        tools: ['read'],
      },
    ],
    skills: [
      {
        ...bundle.skills[0],
        title: 'Skill',
        description: null,
        format: 'agent_skill',
        tools: ['read'],
        mcp_tools_json: { c1: ['read'] },
      },
    ],
    mcp_servers: [
      {
        id: 'c1',
        name: 'Local',
        description: '',
        transport_type: 'stdio',
        enabled_tools: ['read'],
      },
    ],
    models: [
      {
        id: 'm1',
        name: 'Model',
        provider: 'ollama',
        model_identifier: 'demo',
        temperature: 0.2,
        max_tokens: 512,
        is_available: true,
      },
    ],
    providers: [{ kind: 'ollama', display_name: 'Ollama', base_url: null }],
    workflows: [
      { ...workflow, steps: workflow.steps.map((step) => ({ ...step, agent_ids: ['a1'] })) },
    ],
  };
}

test('complete project snapshots retain runtime configuration and scoped knowledge', async () => {
  const raw = completeBundle();
  const parsed = parseProjectBundle(raw);
  const store = memoryStore();
  let system = '';
  let selectedModel = '';
  const service = new ProjectsService(projectBackend(parsed), store, {
    chat: async (value, _messages, model) => {
      system = value;
      selectedModel = model?.id ?? '';
      return 'respuesta';
    },
  });
  await service.download('p1');
  await service.install('docs');
  const downloaded = store.current?.bundle;
  assert.equal(downloaded?.agents[0].agent_sections?.objective, 'Analizar');
  assert.equal(downloaded?.agents[0].requires_approval, true);
  assert.equal(downloaded?.prompts[0].user_prompt_template, 'Analiza {ticket}');
  assert.deepEqual(downloaded?.models, raw.models);
  assert.deepEqual(await service.listWorkflows(), raw.workflows);
  await service.selectAgents(['a1']);
  await service.chatWithAgent('a1', [{ role: 'user', content: 'arquitectura' }], SELECTION);
  assert.equal(selectedModel, 'ollama/llama3');
  assert.match(system, /Instrucciones del agente/);
  assert.match(system, /# x/);
  assert.throws(() => parseProjectBundle({ ...raw, models: [] }));
});

test('split prompts use the project SYSTEM and agent USER with local overrides', async () => {
  const raw = completeBundle();
  const systemPrompt = {
    ...raw.prompts[0],
    id: 'system1',
    slug: 'system1',
    prompt_type: 'system',
    system_prompt: 'Project instructions',
    user_prompt_template: '',
  };
  const userPrompt = {
    ...raw.prompts[0],
    prompt_type: 'user',
    system_prompt: '',
    user_prompt_template: 'Analiza {ticket}',
  };
  const parsed = parseProjectBundle({
    ...raw,
    project: { ...raw.project, system_prompt_id: 'system1', prompt_ids: ['pr1', 'system1'] },
    prompts: [userPrompt, systemPrompt],
  });
  let system = '';
  let messages: ChatMessage[] = [];
  const service = new ProjectsService(projectBackend(parsed), memoryStore(), {
    chat: async (value, input) => {
      system = value;
      messages = input;
      return 'respuesta';
    },
  });
  await service.download('p1');
  await service.install('docs');
  await service.savePrompt('system1', 'Local system');
  await service.savePrompt('pr1', 'Local user: {ticket}');
  await service.chatWithAgent('a1', [{ role: 'user', content: 'Mi tarea' }], SELECTION);
  assert.match(system, /Local system/);
  assert.doesNotMatch(system, /Local user/);
  assert.match(messages[messages.length - 1].content, /Local user: Mi tarea/);
  assert.throws(() =>
    parseProjectBundle({
      ...raw,
      project: { ...raw.project, system_prompt_id: 'pr1' },
      prompts: [userPrompt],
    })
  );
});

test('install requirements block until every step is approved', () => {
  const raw = completeBundle();
  const bundle = parseProjectBundle({
    ...raw,
    installation: {
      version: 'v1',
      prompt: 'Instala',
      requirements: [
        { kind: 'mcp_server', id: 'm1', name: 'MCP', action: 'Configurar' },
        { kind: 'skill', id: 's1', name: 'Skill', action: 'Copiar' },
      ],
    },
  });
  const key = requirementKey(bundle.installation!.requirements[0]);
  assert.equal(key, 'mcp_server:m1');
  const manifest = parseInstallManifest({
    project_id: bundle.project.id,
    selected_agent_ids: [],
    prompt_overrides: {},
    installation_version: 'v1',
  });
  assert.deepEqual(manifest.approved_requirements, []);
  assert.equal(pendingRequirements(bundle, manifest).length, 2);
  const partial = { ...manifest, approved_requirements: [key] };
  assert.equal(pendingRequirements(bundle, partial).length, 1);
  assert.throws(() =>
    parseProjectBundle({
      ...raw,
      installation: {
        version: 'v1',
        prompt: 'x',
        requirements: [{ kind: 'bad', id: 'a', name: 'a', action: 'a' }],
      },
    })
  );
});

test('install requirements keep their command and default it to empty', () => {
  const bundle = parseProjectBundle({
    ...completeBundle(),
    installation: {
      version: 'v1',
      prompt: 'Instala',
      requirements: [
        {
          kind: 'mcp_server',
          id: 'm1',
          name: 'MCP',
          action: 'Configurar',
          command: 'npx -y server',
        },
        { kind: 'skill', id: 's1', name: 'Skill', action: 'Copiar' },
      ],
    },
  });
  assert.equal(bundle.installation!.requirements[0].command, 'npx -y server');
  assert.equal(bundle.installation!.requirements[1].command, '');
});

test('accepts current backend bundles without the removed model catalog', () => {
  const raw = completeBundle();
  const parsed = parseProjectBundle({
    ...raw,
    models: undefined,
    project: { ...raw.project, model_ids: undefined },
    agents: raw.agents.map((agent) => ({ ...agent, llm_model_id: undefined })),
  });
  assert.equal(parsed.models, undefined);
  assert.equal(parsed.agents[0].llm_model_id, null);
});

test('RAG uploads accept only UTF-8 markdown or text within the backend limit', () => {
  assert.equal(ragDocumentText('notas.MD', new TextEncoder().encode('hola')), 'hola');
  assert.throws(() => ragDocumentText('datos.pdf', new Uint8Array([1])), /\.md o \.txt/);
  assert.throws(() => ragDocumentText('grande.txt', new Uint8Array(2 * 1024 * 1024 + 1)), /2 MiB/);
  assert.throws(() => ragDocumentText('bin.txt', new Uint8Array([0xff, 0xfe])), /UTF-8/);
});

test('RAG access from the backend requires an HTTPS or localhost URL without credentials', () => {
  const access = parseRagAccess({
    token: 't',
    rag_url: 'https://argos.example.com/rag/ventas/',
    access_level: 'read',
    expires_in: 900,
  });
  assert.equal(access.ragUrl, 'https://argos.example.com/rag/ventas');
  assert.equal(access.accessLevel, 'read');
  assert.throws(() =>
    parseRagAccess({ token: 't', rag_url: 'http://argos.example.com/rag/x', access_level: 'write', expires_in: 900 })
  );
  assert.throws(() =>
    parseRagAccess({ token: 't', rag_url: 'https://u:p@argos.example.com/rag/x', access_level: 'write', expires_in: 900 })
  );
});

test('Genkit uses the assigned Ollama model and generation settings', async () => {
  const provider = new LocalGenkitProvider('fallback', origin);
  assert.equal(
    await provider.chat('sistema', [{ role: 'user', content: 'hola' }], {
      id: 'm1',
      name: 'Modelo',
      provider: 'ollama',
      model_identifier: 'ollama_chat/demo:1',
      temperature: 0.3,
      max_tokens: 321,
      is_available: true,
    }),
    'respuesta local'
  );
  const request = captured as {
    model: string;
    options: { temperature: number; num_predict: number };
  };
  assert.equal(request.model, 'demo:1');
  assert.equal(request.options.temperature, 0.3);
  assert.equal(request.options.num_predict, 321);
});

test('chat requires a model chosen from the assigned providers', async () => {
  let called = false;
  const service = new ProjectsService(projectBackend(bundle), memoryStore(), {
    chat: async () => {
      called = true;
      return 'ok';
    },
  });
  await service.download('p1');
  await service.install('docs');
  await service.selectAgents(['a1']);
  await assert.rejects(
    service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }]),
    /Selecciona un modelo/
  );
  await assert.rejects(
    service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], {
      providerKind: 'openrouter',
      modelId: 'x',
    }),
    /openrouter/
  );
  assert.equal(called, false);
});

const SELECTION = { providerKind: 'ollama', modelId: 'llama3' };

test('chat adds RAG fragments to the system prompt only for projects with a RAG', async () => {
  const hits: RagSearchHit[] = [
    { sourceName: 'pagos.md', chunkIndex: 2, content: 'Los pagos se reintentan dos veces.', score: 0.9 },
  ];
  const withRag: ProjectBundle = {
    ...bundle,
    rag: { id: 'r1', name: 'RAG demo', base_url: 'https://rag.example.test' },
    project: { ...bundle.project, system_prompt_id: 'pr1' },
  };
  const searches: string[] = [];
  let system = '';
  const service = new ProjectsService(
    {
      ...projectBackend(withRag, hits),
      searchRag: async (_projectId: string, query: string) => {
        searches.push(query);
        return hits;
      },
    },
    memoryStore(),
    {
      chat: async (value) => {
        system = value;
        return 'ok';
      },
    }
  );
  await service.download('p1');
  await service.install('docs');
  await service.selectAgents(['a1']);
  await service.chatWithAgent('a1', [{ role: 'user', content: 'pagos' }], SELECTION);
  assert.deepEqual(searches, ['pagos']);
  assert.match(system, /## Documentación del proyecto \(RAG\)\n\n### pagos\.md \(fragmento 2\)\nLos pagos/);
});

test('chat records the agent turn in the RAG and survives a recording failure', async () => {
  const hits: RagSearchHit[] = [
    { sourceName: 'pagos.md', chunkIndex: 2, content: 'Los pagos se reintentan dos veces.', score: 0.9 },
  ];
  const withRag: ProjectBundle = {
    ...bundle,
    rag: { id: 'r1', name: 'RAG demo', base_url: 'https://rag.example.test' },
  };
  const recorded: unknown[] = [];
  const warnings: string[] = [];
  const service = new ProjectsService(
    {
      ...projectBackend(withRag, hits),
      recordRagTurn: async (_projectId: string, turn) => {
        recorded.push(turn);
      },
    },
    memoryStore(),
    { chat: async () => 'respuesta' },
    async () => ({}),
    (message) => warnings.push(message)
  );
  await service.download('p1');
  await service.install('docs');
  await service.selectAgents(['a1']);
  assert.equal(
    await service.chatWithAgent('a1', [{ role: 'user', content: 'pagos' }], SELECTION, 'conv-1'),
    'respuesta'
  );
  assert.deepEqual(recorded, [
    { conversationId: 'conv-1', agentName: bundle.agents[0].name, question: 'pagos', answer: 'respuesta', sources: hits },
  ]);

  const failing = new ProjectsService(
    {
      ...projectBackend(withRag, hits),
      recordRagTurn: async () => {
        throw new Error('RAG caído');
      },
    },
    memoryStore(),
    { chat: async () => 'respuesta' },
    async () => ({}),
    (message) => warnings.push(message)
  );
  await failing.download('p1');
  await failing.install('docs');
  await failing.selectAgents(['a1']);
  assert.equal(
    await failing.chatWithAgent('a1', [{ role: 'user', content: 'pagos' }], SELECTION, 'conv-2'),
    'respuesta'
  );
  assert.equal(warnings.length, 1);
  assert.match(warnings[0], /RAG caído/);
});

test('system text carries every text property of the agent', async () => {
  const withText: ProjectBundle = {
    ...bundle,
    project: { ...bundle.project, system_prompt_id: 'pr1' },
    agents: [
      {
        ...bundle.agents[0],
        description: 'Rol de revisión',
        routing_instructions: 'Enruta pagos',
        agent_sections: { objective: 'Analizar' },
        tools: ['grep'],
        prompt_id: null,
        skill_ids: [],
      },
    ],
  };
  let system = '';
  const service = new ProjectsService(projectBackend(withText), memoryStore(), {
    chat: async (value) => {
      system = value;
      return 'ok';
    },
  });
  await service.download('p1');
  await service.install('docs');
  await service.selectAgents(['a1']);
  await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION);
  assert.match(system, /^base/);
  assert.match(system, /## Descripción\nRol de revisión/);
  assert.match(system, /## Instrucciones de enrutamiento\nEnruta pagos/);
  assert.match(system, /## objective\nAnalizar/);
  assert.match(system, /## Herramientas\ngrep/);
});

function projectBackend(project: ProjectBundle = bundle, ragHits: RagSearchHit[] = []) {
  return {
    listAccessible: async () => [],
    projectBundle: async () => project,
    projectWorkflows: async (_projectId: string): Promise<ProjectWorkflow[]> => [],
    ingestRagDocument: async (_projectId: string, fileName: string) => ({
      sourceName: fileName,
      chunksCreated: 1,
    }),
    searchRag: async (_projectId: string, _query: string, _limit: number): Promise<RagSearchHit[]> =>
      ragHits,
    recordRagTurn: async (_projectId: string, _turn: unknown): Promise<void> => undefined,
  };
}

test('workflow definitions are fetched with the project session', async () => {
  const provider = new BackendProvider(origin, 'synthetic-token');
  assert.deepEqual(await provider.projectWorkflows('p1'), [workflow]);
  assert.equal(authorization, 'Bearer synthetic-token');
});

test('workflow parser rejects malformed steps and unknown transitions', () => {
  assert.deepEqual(parseProjectWorkflows([workflow]), [workflow]);
  const first = workflow.steps[0];
  assert.throws(() => parseProjectWorkflows([{ ...workflow, initial_step_id: 'missing' }]));
  assert.throws(() =>
    parseProjectWorkflows([
      {
        ...workflow,
        steps: [{ ...first, transitions: [{ target_step_id: 'missing', condition: 'x' }] }],
      },
    ])
  );
  assert.throws(() =>
    parseProjectWorkflows([{ ...workflow, steps: [{ ...first, agent_ids: [] }] }])
  );
});

test('project panel asks for the response directory then shows only chat', async () => {
  class Element {
    children: Element[] = [];
    textContent = '';
    value = '';
    hidden = false;
    disabled = false;
    className = '';
    dataset: Record<string, string> = {};
    classList = {
      toggle: (_name: string, force?: boolean) => force ?? false,
    };
    onclick: () => void = () => {};
    onchange: () => void = () => {};
    setAttribute() {}
    append(...children: Element[]) {
      this.children.push(...children);
    }
    replaceChildren(...children: Element[]) {
      this.children = children;
    }
  }
  const elements = new Map<string, Element>();
  const byId = (id: string) => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id)!;
  };
  let onMessage!: (event: { data: unknown }) => void;
  const sent: { command: string; directory?: string }[] = [];
  const source = await readFile(path.join(process.cwd(), 'media', 'projects.js'), 'utf8');
  runInNewContext(source, {
    acquireVsCodeApi: () => ({
      postMessage: (message: { command: string; directory?: string }) => sent.push(message),
    }),
    document: { getElementById: byId, createElement: () => new Element(), activeElement: null },
    window: {
      addEventListener: (_name: string, handler: typeof onMessage) => {
        onMessage = handler;
      },
    },
  });
  onMessage({
    data: {
      type: 'state',
      state: {
        status: 'downloaded',
        projects: [],
        project: { ...bundle.project, response_output_dir: 'docs' },
        agents: [
          { id: 'a1', name: 'Analista', role: 'subagente_tipo_1', hasResponseTemplate: true },
        ],
        chats: {},
      },
    },
  });
  assert.equal(byId('current').hidden, false);
  assert.equal(byId('chat-box').hidden, true);
  assert.equal(byId('response-directory').value, 'docs');
  byId('response-directory').value = 'docs/respuestas';
  byId('install').onclick();
  assert.deepEqual(JSON.parse(JSON.stringify(sent[1])), {
    command: 'install',
    directory: 'docs/respuestas',
  });
  onMessage({
    data: {
      type: 'state',
      state: {
        status: 'installed',
        projects: [],
        project: bundle.project,
        agents: [{ id: 'a1', name: 'Analista', selected: false, promptId: 'pr1' }],
        providers: [{ kind: 'ollama', name: 'Ollama', key: 'provider:ollama', connected: true }],
        chats: {},
      },
    },
  });
  assert.equal(byId('choose').hidden, true);
  assert.equal(byId('current').hidden, true);
  assert.equal(byId('installed').hidden, false);
  assert.equal(byId('installed-name').textContent, bundle.project.name);
  assert.equal(byId('chat-box').hidden, false);
  assert.equal(byId('chat-agent').children[0].textContent, 'Analista');
  assert.equal(byId('chat-input').disabled, true, 'chat waits for the provider models');
  byId('chat-model').value = JSON.stringify(['ollama', 'llama3']);
  const request = sent.find((message) => message.command === 'chatModels') as
    | { command: string; requestKey: string; providerKind: string }
    | undefined;
  assert.equal(request?.providerKind, 'ollama');
  onMessage({
    data: {
      type: 'chatModels',
      requestKey: request?.requestKey,
      options: [{ providerKind: 'ollama', providerName: 'Ollama', modelId: 'llama3', available: true }],
    },
  });
  assert.equal(byId('chat-input').disabled, false);
  assert.equal(sent[0].command, 'load');
  assert.ok(sent.some((message) => message.command === 'chatModels'));
});

test('project chat requests and shows the models of the selected provider', async () => {
  class Element {
    children: Element[] = [];
    textContent = '';
    value = '';
    hidden = false;
    disabled = false;
    className = '';
    dataset: Record<string, string> = {};
    classList = { toggle: (_name: string, force?: boolean) => force ?? false };
    onclick: () => void = () => {};
    onchange: () => void = () => {};
    setAttribute() {}
    append(...children: Element[]) {
      this.children.push(...children);
    }
    replaceChildren(...children: Element[]) {
      this.children = children;
    }
  }
  const elements = new Map<string, Element>();
  const byId = (id: string) => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id)!;
  };
  let onMessage!: (event: { data: unknown }) => void;
  const sent: { command: string; providerKind?: string; requestKey?: string }[] = [];
  const source = await readFile(path.join(process.cwd(), 'media', 'projects.js'), 'utf8');
  runInNewContext(source, {
    acquireVsCodeApi: () => ({ postMessage: (message: { command: string }) => sent.push(message) }),
    document: { getElementById: byId, createElement: () => new Element(), activeElement: null },
    window: {
      addEventListener: (_name: string, handler: typeof onMessage) => {
        onMessage = handler;
      },
    },
  });
  onMessage({
    data: {
      type: 'state',
      state: {
        status: 'installed',
        projects: [],
        project: bundle.project,
        agents: [{ id: 'a1', name: 'Analista', promptId: 'pr1' }],
        providers: [
          { kind: 'ollama', name: 'Ollama', key: 'provider:ollama', connected: true },
          { kind: 'amazon_bedrock', name: 'AWS', key: 'provider:aws', connected: true },
        ],
        chats: {},
      },
    },
  });
  const first = sent.find((message) => message.command === 'chatModels')!;
  assert.equal(first.providerKind, 'ollama');
  onMessage({
    data: { type: 'chatModels', requestKey: first.requestKey, options: [{ providerKind: 'ollama', providerName: 'Ollama', modelId: 'llama3', available: true }] },
  });
  assert.deepEqual(byId('chat-model').children.map((option) => option.textContent), ['llama3']);

  byId('chat-provider').value = 'amazon_bedrock';
  byId('chat-provider').onchange();
  const second = sent.filter((message) => message.command === 'chatModels')[1];
  assert.equal(second.providerKind, 'amazon_bedrock');
  assert.deepEqual(byId('chat-model').children, []);
  onMessage({
    data: { type: 'chatModels', requestKey: second.requestKey, options: [{ providerKind: 'amazon_bedrock', providerName: 'AWS', modelId: 'claude-bedrock', available: true }] },
  });
  assert.deepEqual(byId('chat-model').children.map((option) => option.textContent), ['claude-bedrock']);
});

test('project panel requests models only for connected providers', async () => {
  class Element {
    children: Element[] = [];
    textContent = '';
    value = '';
    hidden = false;
    disabled = false;
    className = '';
    dataset: Record<string, string> = {};
    classList = { toggle: (_name: string, force?: boolean) => force ?? false };
    onclick: () => void = () => {};
    onchange: () => void = () => {};
    setAttribute() {}
    append(...children: Element[]) {
      this.children.push(...children);
    }
    replaceChildren(...children: Element[]) {
      this.children = children;
    }
  }
  const elements = new Map<string, Element>();
  const byId = (id: string) => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id)!;
  };
  let onMessage!: (event: { data: unknown }) => void;
  const sent: { command: string }[] = [];
  const source = await readFile(path.join(process.cwd(), 'media', 'projects.js'), 'utf8');
  runInNewContext(source, {
    acquireVsCodeApi: () => ({ postMessage: (message: { command: string }) => sent.push(message) }),
    document: { getElementById: byId, createElement: () => new Element(), activeElement: null },
    window: {
      addEventListener: (_name: string, handler: typeof onMessage) => {
        onMessage = handler;
      },
    },
  });
  onMessage({
    data: {
      type: 'state',
      state: {
        status: 'installed',
        projects: [],
        project: bundle.project,
        agents: [{ id: 'a1', name: 'Analista', promptId: 'pr1' }],
        providers: [{ kind: 'amazon_bedrock', name: 'AWS', key: 'provider:aws', connected: false }],
        chats: {},
      },
    },
  });
  assert.equal(sent.some((message) => message.command === 'chatModels'), false);
  assert.equal(byId('connect-provider').hidden, false);
  assert.equal(sent.filter((message) => message.command === 'checkVersion').length, 1);
  onMessage({ data: { type: 'state', state: { status: 'installed', projects: [], project: bundle.project, agents: [], providers: [], chats: {} } } });
  assert.equal(sent.filter((message) => message.command === 'checkVersion').length, 2);
  assert.equal(byId('chat-input').disabled, true);
});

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
    'bundle.json',
    'manifest.json',
    'mcp.json',
    'skills/skill-one/main.md',
  ]);
  const unsafeSkill = { ...bundle, skills: [{ ...bundle.skills[0], name: '../escape' }] };
  assert.throws(() => installFiles(unsafeSkill, manifest));
});

test('installFiles adds the project RAG to mcp.json without writing the token', () => {
  const manifest: InstallManifest = {
    project_id: 'p1',
    selected_agent_ids: [],
    prompt_overrides: {},
  };
  const withRag = {
    ...bundle,
    rag: { id: 'r1', name: 'Docs', base_url: 'https://rag.example.com' },
  };
  const mcp = JSON.parse(installFiles(withRag, manifest)['mcp.json']);
  const entry = mcp.servers.find((server: { id: string }) => server.id === 'argos-rag');
  assert.equal(entry.env.ARGOS_RAG_URL, 'https://rag.example.com');
  assert.equal(entry.env.ARGOS_RAG_TOKEN, '${env:ARGOS_RAG_TOKEN}');
  const fromEnv = JSON.parse(
    installFiles(withRag, manifest, { ARGOS_RAG_TOKEN: 'from-dotenv' })['mcp.json']
  );
  assert.equal(
    fromEnv.servers.find((server: { id: string }) => server.id === 'argos-rag').env.ARGOS_RAG_TOKEN,
    'from-dotenv'
  );
});

test('Vertex AI needs the project from the extension .env and each cloud key stays on its catalog endpoint', () => {
  const vertex = providerDefinition('google_vertex_ai');
  assert.ok(vertex);
  assert.throws(() => createGenkitConnection(vertex, undefined, {}), /GOOGLE_CLOUD_PROJECT/);
  const connection = createGenkitConnection(vertex, undefined, { GOOGLE_CLOUD_PROJECT: 'proj' });
  assert.equal(connection.namespace, 'vertexai');
  const deepseek = providerDefinition('deepseek');
  assert.equal(deepseek?.baseUrl, 'https://api.deepseek.com/v1');
  assert.deepEqual(
    new GenkitCloudAdapter().kinds.includes('ollama'),
    false,
    'Ollama is served by its own adapter'
  );
});

test('readEnvFile parses KEY=VALUE lines and tolerates a missing file', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'argos-env-'));
  try {
    const file = path.join(dir, '.env');
    await writeFile(file, '# comentario\nARGOS_RAG_TOKEN="abc=123"\nexport OTHER= plain \n');
    assert.deepEqual(await readEnvFile(file), { ARGOS_RAG_TOKEN: 'abc=123', OTHER: 'plain' });
    assert.deepEqual(await readEnvFile(path.join(dir, 'missing.env')), {});
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('parseProjectBundle rejects RAG URLs that embed credentials', () => {
  const raw = completeBundle();
  assert.throws(() =>
    parseProjectBundle({
      ...raw,
      rag: { id: 'r1', name: 'Docs', base_url: 'https://user:secret@rag.example.com' },
    })
  );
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
  let approvedCache: string[] = [];
  return {
    load: async () => {
      if (!bundleCache) return undefined;
      return { bundle: bundleCache, manifest: manifestCache, approved: approvedCache };
    },
    write: async (files: Record<string, string>) => {
      if (files['bundle.json']) bundleCache = JSON.parse(files['bundle.json']);
      if (files['manifest.json']) manifestCache = JSON.parse(files['manifest.json']);
      if (files['approvals.json'])
        approvedCache = JSON.parse(files['approvals.json']).approved_requirements;
      stored = bundleCache ? { bundle: bundleCache, manifest: manifestCache, approved: approvedCache } : undefined;
    },

    writeResponse: async (_directory: string, _agentId: string, _content: string) => 'respuesta.md',
    clear: async () => {
      bundleCache = undefined;
      manifestCache = undefined;
      stored = undefined;
    },
    localRuntime: async () => ({ skillDirectories: [], mcpServers: {} }),
    get current() {
      return stored;
    },
  };
}

test('ProjectsService approvals made while downloaded gate install and carry into the manifest', async () => {
  const withRequirement: ProjectBundle = {
    ...bundle,
    installation: {
      version: 'v1',
      prompt: 'Instala',
      requirements: [{ kind: 'skill', id: 's1', name: 'Skill', action: 'Copiar', command: '' }],
    },
  };
  const store = memoryStore();
  const service = new ProjectsService(projectBackend(withRequirement), store, { chat: async () => 'ok' });
  await service.download('p1');
  await assert.rejects(service.install('docs'), /Aprueba todos/);
  const approved = await service.approveRequirement('skill:s1');
  assert.deepEqual(approved.kind === 'downloaded' && approved.approved, ['skill:s1']);
  await service.install('docs');
  const installed = await service.status();
  assert.equal(installed.kind, 'installed');
  assert.deepEqual(installed.kind === 'installed' && installed.manifest.approved_requirements, ['skill:s1']);
});

test('ProjectsService blocks approving a provider requirement when its connection check fails', async () => {
  const withProvider: ProjectBundle = {
    ...bundle,
    providers: [{ kind: 'ollama', display_name: 'Ollama', base_url: null }],
    installation: {
      version: 'v1',
      prompt: 'Instala',
      requirements: [{ kind: 'provider', id: 'pv1', name: 'Ollama', action: 'Arrancar Ollama', command: '' }],
    },
  };
  const store = memoryStore();
  const chat = {
    chat: async () => 'ok',
    verify: async () => {
      throw new Error('No se puede conectar con Ollama.');
    },
  };
  const service = new ProjectsService(projectBackend(withProvider), store, chat);
  await service.download('p1');
  await assert.rejects(service.approveRequirement('provider:pv1'), /No se puede conectar/);
  const status = await service.status();
  assert.deepEqual(status.kind === 'downloaded' && status.approved, []);
});

test('ProjectsService reports an update only when the published installation version changed', async () => {
  const published: ProjectBundle = {
    ...bundle,
    installation: { version: 'v2', prompt: 'Nuevo', requirements: [] },
  };
  const store = memoryStore();
  const service = new ProjectsService(projectBackend(bundle), store, { chat: async () => 'ok' });
  await service.download('p1');
  await service.install('docs');
  const current = await service.checkVersion();
  assert.equal(current.updateAvailable, false);
  const newer = new ProjectsService(projectBackend(published), store, { chat: async () => 'ok' });
  const check = await newer.checkVersion();
  assert.equal(check.updateAvailable, true);
  assert.equal(check.published, 'v2');
});

test('ProjectsService installs all agents and enables chat without selection', async () => {
  const store = memoryStore();
  const replies: string[] = [];
  const service = new ProjectsService(
    projectBackend({
      ...bundle,
      agents: [...bundle.agents, { ...bundle.agents[0], id: 'a2', name: 'Otro' }],
    }),
    store,
    {
      chat: async (system) => {
        replies.push(system);
        return 'ok';
      },
    }
  );
  await assert.rejects(service.install('docs'), /Primero descarga/);
  await service.download('p1');
  await assert.rejects(service.download('p1'), /Ya estás/);
  await assert.rejects(service.install(''), /Indica la carpeta/);
  await assert.rejects(service.install('../fuera'), /Ruta no permitida/);
  assert.equal((await service.status()).kind, 'downloaded');
  await service.install('docs\\salidas');
  assert.deepEqual(store.current?.manifest?.selected_agent_ids, ['a1', 'a2']);
  assert.equal(store.current?.manifest?.response_output_dir, 'docs/salidas');
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION), 'ok');
  await service.selectAgents([]);
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION), 'ok');
  assert.equal(await service.chatWithAgent('a2', [{ role: 'user', content: 'hola' }], SELECTION), 'ok');
  await assert.rejects(service.selectAgents(['missing']), /no pertenece/);
  await service.selectAgents(['a1']);
  await service.savePrompt('pr1', 'mi prompt');
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION), 'ok');
  assert.deepEqual(replies, [
    'base\n\n## Skill: skill-one\n# x',
    'base\n\n## Skill: skill-one\n# x',
    'base\n\n## Skill: skill-one\n# x',
    'mi prompt\n\n## Skill: skill-one\n# x',
  ]);
  await service.leave();
  assert.equal(store.current, undefined);
});

test('templated subagents require a directory and pass the template to the local model', async () => {
  const project = {
    ...bundle,
    agents: [{ ...bundle.agents[0], role: 'subagente_tipo_1', response_template: '# Resultado' }],
  };
  const store = memoryStore();
  const written: string[] = [];
  store.writeResponse = async (directory: string, agentId: string, content: string) => {
    written.push(`${directory}:${agentId}:${content}`);
    return 'respuesta.md';
  };
  const systems: string[] = [];
  const service = new ProjectsService(projectBackend(project), store, {
    chat: async (system) => {
      systems.push(system);
      return '# Hecho';
    },
  });
  await service.download('p1');
  await service.install('docs');
  await assert.rejects(service.saveResponseDirectory('../fuera'), /Ruta no permitida/);
  await assert.rejects(service.saveResponseDirectory('.argos/salidas'), /no puede estar dentro/);
  await service.saveResponseDirectory('docs\\salidas');
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION), '# Hecho');
  assert.match(systems[0], /# Resultado/);
  assert.deepEqual(written, ['docs/salidas:a1:# Hecho']);
  store.writeResponse = async () => {
    throw new Error('Disco lleno');
  };
  await assert.rejects(
    service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION),
    /Disco lleno/
  );
});

test('a templated subagent can chat without an associated prompt', async () => {
  const project = {
    ...bundle,
    project: { ...bundle.project, response_output_dir: 'docs' },
    agents: [
      {
        ...bundle.agents[0],
        role: 'subagente_tipo_1',
        prompt_id: null,
        response_template: '# Resumen',
      },
    ],
  };
  const service = new ProjectsService(projectBackend(project), memoryStore(), {
    chat: async (system) => {
      assert.match(system, /# Resumen/);
      return '# Hecho';
    },
  });
  await service.download('p1');
  await service.install('docs');
  await service.selectAgents(['a1']);
  assert.equal(await service.chatWithAgent('a1', [{ role: 'user', content: 'hola' }], SELECTION), '# Hecho');
});

test('an agent only gets its own MCP servers, with the tools it may use', () => {
  const local = {
    skillDirectories: ['/w/.argos/skills'],
    mcpServers: {
      m1: { type: 'stdio' as const, command: 'node', args: ['s.js'] },
      m2: { type: 'http' as const, url: 'http://127.0.0.1:9000/mcp' },
    },
  };
  const agent = { ...bundle.agents[0], mcp_tools_json: { m1: ['leer'] } };
  const runtime = agentRuntime(local, agent);
  assert.deepEqual(runtime.mcpServers, { m1: { ...local.mcpServers.m1, tools: ['leer'] } });
  assert.deepEqual(runtime.skillDirectories, ['/w/.argos/skills']);
  assert.deepEqual(copilotSessionOptions(runtime).tools, { availableTools: ['mcp:*'] });
  assert.deepEqual(copilotSessionOptions({ skillDirectories: [], mcpServers: {} }).tools, { availableTools: [] });
});

test('project download does not write through an .argos directory link', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'argos-project-'));
  const outside = await mkdtemp(path.join(tmpdir(), 'argos-outside-'));
  try {
    await symlink(outside, path.join(root, '.argos'), 'junction');
    const store = new WorkspaceProjectStore(() => root);
    await assert.rejects(store.write({ 'bundle.json': 'sensible' }), /enlaces simbólicos/);
    await assert.rejects(readFile(path.join(outside, 'bundle.json')), { code: 'ENOENT' });
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(outside, { recursive: true, force: true });
  }
});

test('updating the local bundle replaces a hard link without modifying its other target', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'argos-project-'));
  try {
    await mkdir(path.join(root, '.argos'));
    const original = path.join(root, 'original.json');
    await writeFile(original, 'original');
    await link(original, path.join(root, '.argos', 'bundle.json'));
    const store = new WorkspaceProjectStore(() => root);
    await store.write({ 'bundle.json': 'actualizado' });
    assert.equal(await readFile(original, 'utf8'), 'original');
    assert.equal(await readFile(path.join(root, '.argos', 'bundle.json'), 'utf8'), 'actualizado');
    await store.write({ 'bundle.json': 'nueva version' });
    assert.equal(await readFile(path.join(root, '.argos', 'bundle.json'), 'utf8'), 'nueva version');
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test('response files are numbered without overwriting even when created concurrently', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'argos-responses-'));
  try {
    const store = new WorkspaceProjectStore(() => root);
    const files = await Promise.all([
      store.writeResponse('docs/salidas', 'a1', 'primera'),
      store.writeResponse('docs/salidas', 'a1', 'segunda'),
    ]);
    assert.deepEqual(files.map((file) => path.basename(file)).sort(), [
      'respuesta-a1.v1.md',
      'respuesta-a1.v2.md',
    ]);
    const contents = await Promise.all(
      files.map((file) => readFile(path.join(root, file), 'utf8'))
    );
    assert.deepEqual(contents.sort(), ['primera', 'segunda']);
    await assert.rejects(store.writeResponse('../fuera', 'a1', 'x'), /Ruta no permitida/);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test('response output does not follow directory links outside the project', async () => {
  const root = await mkdtemp(path.join(tmpdir(), 'argos-links-'));
  const outside = await mkdtemp(path.join(tmpdir(), 'argos-outside-'));
  try {
    await mkdir(path.join(root, 'docs'));
    await symlink(outside, path.join(root, 'docs', 'link'), 'junction');
    const store = new WorkspaceProjectStore(() => root);
    await assert.rejects(store.writeResponse('docs/link', 'a1', 'x'), /enlaces simbólicos/);
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(outside, { recursive: true, force: true });
  }
});

test('project bundle accepts server MCP metadata without commands or credentials', () => {
  const parsed = parseProjectBundle({
    ...bundle,
    bundle_version: 1,
    mcp_servers: [{ id: 'm1', name: 'MCP', transport_type: 'stdio', enabled_tools: [] }],
  });
  assert.equal(parsed.mcp_servers[0].name, 'MCP');
});

test('workflow lookup requires an installed project and rejects results for a different project', async () => {
  const backend = projectBackend();
  backend.projectWorkflows = async () => [workflow];
  const store = memoryStore();
  const service = new ProjectsService(backend, store, { chat: async () => '' });
  await assert.rejects(service.listWorkflows(), /Instala el proyecto/);
  await store.write({
    'bundle.json': JSON.stringify({ ...bundle, bundle_version: 1 }),
    'manifest.json': JSON.stringify({
      project_id: 'p1',
      selected_agent_ids: [],
      prompt_overrides: {},
    }),
  });
  assert.deepEqual(await service.listWorkflows(), [workflow]);
  backend.projectWorkflows = async () => [{ ...workflow, project_id: 'other' }];
  await assert.rejects(service.listWorkflows(), /otro proyecto/);
});

test('workflow lookup discards results if the local project changes during the request', async () => {
  const backend = projectBackend();
  let release!: (items: ProjectWorkflow[]) => void;
  let entered!: () => void;
  const started = new Promise<void>((resolve) => {
    entered = resolve;
  });
  backend.projectWorkflows = () =>
    new Promise((resolve) => {
      release = resolve;
      entered();
    });
  const store = memoryStore();
  const service = new ProjectsService(backend, store, { chat: async () => '' });
  await store.write({
    'bundle.json': JSON.stringify({ ...bundle, bundle_version: 1 }),
    'manifest.json': JSON.stringify({
      project_id: 'p1',
      selected_agent_ids: [],
      prompt_overrides: {},
    }),
  });
  const pending = service.listWorkflows();
  await started;
  await service.leave();
  release([workflow]);
  await assert.rejects(pending, /Instala el proyecto/);
});

test('Google AI Studio lists models without the global fetch', async () => {
  const original = globalThis.fetch;
  globalThis.fetch = (() => new Promise<Response>(() => {})) as typeof fetch;
  let authorization: string | undefined;
  const fake = createServer((request, response) => {
    authorization = request.headers.authorization;
    response.writeHead(200, { 'Content-Type': 'application/json' });
    response.end(JSON.stringify({ data: [{ id: 'models/gemini-2.5-flash' }] }));
  });
  await new Promise<void>((resolve) => fake.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = fake.address() as AddressInfo;
    const adapter = new GenkitCloudAdapter({
      baseUrls: { google_ai_studio: `http://127.0.0.1:${port}/v1` },
    });
    const ids = await adapter.listModels(
      { kind: 'google_ai_studio', display_name: 'Google AI Studio', base_url: null },
      'synthetic-google-key'
    );
    assert.deepEqual(ids, ['gemini-2.5-flash']);
    assert.equal(authorization, 'Bearer synthetic-google-key');
  } finally {
    globalThis.fetch = original;
    fake.close();
  }
});

test('ModelRouter reports a model list that never settles', async () => {
  const router = new ModelRouter(
    [
      {
        kinds: ['stuck'],
        chat: async () => '',
        listModels: () => new Promise<string[]>(() => {}),
      },
    ],
    { get: async () => undefined },
    20
  );
  await assert.rejects(
    router.listModels({ kind: 'stuck', display_name: 'Lento', base_url: null }),
    /Lento no respondió/
  );
});

test('sendRequest reports a request that never gets a socket', async () => {
  const agent = globalAgent as unknown as { addRequest: () => void };
  const original = agent.addRequest;
  agent.addRequest = () => {};
  try {
    await assert.rejects(
      sendRequest('http://127.0.0.1:1/', {}, 20),
      /tiempo de espera agotado \(fase: esperando socket/
    );
  } finally {
    agent.addRequest = original;
  }
});

test('sendRequest connects directly when VS Code proxy resolution never returns', async () => {
  const server = createServer((_request, response) => response.end('{"ok":true}'));
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const agent = globalAgent as unknown as { addRequest: () => void };
  const originalAddRequest = agent.addRequest;
  const patched = http as unknown as { __vscodeOriginal?: unknown };
  const realRequest = http.request;
  agent.addRequest = () => {};
  patched.__vscodeOriginal = {
    request: (url: URL, options: RequestOptions, callback: (res: IncomingMessage) => void) =>
      realRequest(url, { ...options, agent: new Agent() }, callback),
  };
  try {
    const { port } = server.address() as AddressInfo;
    const response = await sendRequest(`http://127.0.0.1:${port}/`, {}, 50);
    assert.deepEqual(await response.json(), { ok: true });
  } finally {
    agent.addRequest = originalAddRequest;
    delete patched.__vscodeOriginal;
    server.close();
  }
});

test('Vertex AI headers keep the quota project and explain a missing login', async () => {
  const auth = (headers: Record<string, string>) => ({
    getClient: async () => ({ getRequestHeaders: async () => headers }),
  });
  assert.deepEqual(await vertexHeaders('mi-proyecto', auth({ Authorization: 'Bearer token' })), {
    Authorization: 'Bearer token',
    'x-goog-user-project': 'mi-proyecto',
  });
  const quota = await vertexHeaders('mi-proyecto', auth({ 'x-goog-user-project': 'cuota' }));
  assert.equal(quota['x-goog-user-project'], 'cuota');
  await assert.rejects(
    vertexHeaders('mi-proyecto', {
      getClient: async () => {
        throw new Error('Could not load the default credentials');
      },
    }),
    /gcloud auth application-default login/
  );
});

test('GenkitCloudAdapter sends the key only to the configured provider endpoint', async () => {
  let received: { authorization?: string; model?: string } = {};
  const fake = createServer((request, response) => {
    const chunks: Buffer[] = [];
    request.on('data', (chunk: Buffer) => chunks.push(chunk));
    request.on('end', () => {
      const body = JSON.parse(Buffer.concat(chunks).toString());
      received = { authorization: request.headers.authorization, model: body.model };
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(
        JSON.stringify({
          id: 'x',
          object: 'chat.completion',
          created: 0,
          model: body.model,
          choices: [
            { index: 0, finish_reason: 'stop', message: { role: 'assistant', content: 'hola' } },
          ],
        })
      );
    });
  });
  await new Promise<void>((resolve) => fake.listen(0, '127.0.0.1', resolve));
  try {
    const { port } = fake.address() as AddressInfo;
    const adapter = new GenkitCloudAdapter({ baseUrls: { openai: `http://127.0.0.1:${port}/v1` } });
    const text = await adapter.chat({
      system: 'sistema',
      messages: [{ role: 'user', content: 'hola' }],
      model: {
        id: 'm1',
        name: 'GPT',
        provider: 'openai',
        model_identifier: 'gpt-x',
        temperature: 0.1,
        max_tokens: 50,
        is_available: true,
      },
      provider: { kind: 'openai', display_name: 'OpenAI', base_url: null },
      apiKey: 'synthetic-openai-key',
    });
    assert.equal(text, 'hola');
    assert.equal(received.authorization, 'Bearer synthetic-openai-key');
    assert.equal(received.model, 'gpt-x');
    await assert.rejects(
      adapter.chat({
        system: 's',
        messages: [],
        model: {
          id: 'm1',
          name: 'GPT',
          provider: 'openai',
          model_identifier: 'gpt-x',
          temperature: 0,
          max_tokens: 1,
          is_available: true,
        },
        provider: { kind: 'openai', display_name: 'OpenAI', base_url: null },
      }),
      /Guarda la API key de OpenAI/
    );
  } finally {
    await new Promise<void>((resolve) => fake.close(() => resolve()));
  }
});

test('model router dispatches by provider kind and passes the stored API key only to that adapter', async () => {
  const seen: { adapter: string; apiKey?: string }[] = [];
  const adapter = (name: string, kinds: string[]): ModelAdapter => ({
    kinds,
    chat: async (request) => {
      seen.push({ adapter: name, apiKey: request.apiKey });
      return `${name}:${request.model.model_identifier}`;
    },
  });
  const router = new ModelRouter(
    [adapter('anthropic', ['anthropic']), adapter('copilot', ['copilot'])],
    { get: async (kind) => (kind === 'anthropic' ? 'secret-key' : undefined) }
  );
  const model = {
    id: 'm1',
    name: 'Claude',
    provider: 'anthropic',
    model_identifier: 'claude-x',
    temperature: 0.2,
    max_tokens: 100,
    is_available: true,
  };
  const provider = { kind: 'anthropic', display_name: 'Anthropic', base_url: null };
  assert.equal(await router.chat('s', [], model, provider), 'anthropic:claude-x');
  assert.deepEqual(seen, [{ adapter: 'anthropic', apiKey: 'secret-key' }]);
  await assert.rejects(
    router.chat(
      's',
      [],
      { ...model, provider: 'antigravity' },
      { ...provider, kind: 'antigravity', display_name: 'Antigravity' }
    ),
    /Antigravity todavía no tiene un adaptador/
  );
});
