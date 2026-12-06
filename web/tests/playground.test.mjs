import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import typescript from 'typescript';

async function loadModule(path) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const compiled = typescript.transpileModule(source, {
    compilerOptions: { module: typescript.ModuleKind.ES2022, target: typescript.ScriptTarget.ES2022 },
  }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);
}

const { SSEParser, postStream, getAllExecutions, getExecution, historyMetrics } = await loadModule('../src/infrastructure/playground-api.ts');
const { isSafeMermaid } = await loadModule('../src/components/playground-mermaid.ts');

test('SSE handles split CRLF, UTF-8, comments, multiple data lines and incomplete frames', async () => {
  const received = [];
  const parser = new SSEParser((name, data) => received.push([name, data]));
  for (const chunk of [': ping\r', '\nevent: test\r', '\ndata: á\r\ndata: dos\r', '\n\r', '\ndata: incomplete']) parser.push(chunk);
  parser.push('', true);
  assert.deepEqual(received, [['test', 'á\ndos']]);
});

test('POST streaming preserves backend contracts, fragmented bytes, approvals and completion', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const requests = [];
  const frames = [
    'event: execution_started\r\ndata: {"event":"execution_started","execution_id":"abc"}\r\n\r\n' +
    'event: node_started\r\ndata: {"event":"node_started","execution_id":"abc","node":"architect"}\r\n\r\n' +
    'event: node_completed\r\ndata: {"event":"node_completed","execution_id":"abc","node":"architect","output":{"summary":"diseño"}}\r\n\r\n' +
    'event: approval_required\r\ndata: {"event":"approval_required","execution_id":"abc","role":"architect","architect_proposal":{"summary":"diseño"}}\r\n\r\n',
    'event: approval_rejected\ndata: {"event":"approval_rejected","execution_id":"abc","role":"architect"}\n\n' +
    'event: approval_required\ndata: {"event":"approval_required","execution_id":"abc","role":"architect"}\n\n',
    'event: workflow_completed\ndata: {"event":"workflow_completed","execution_id":"abc","output":{"developer_proposal":{"file_patches":[]}}}\n\n',
  ];
  globalThis.fetch = async (url, init) => {
    requests.push([url, init]);
    const bytes = new TextEncoder().encode(frames.shift());
    return new Response(new ReadableStream({
      start(controller) {
        for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
        controller.close();
      },
    }), { headers: { 'content-type': 'text/event-stream; charset=utf-8' } });
  };
  const signal = new AbortController().signal;
  const events = [];
  await postStream('/stream', { ticket_text: 'ticket', workflow_type: 'auto', workspace_context: {} }, signal, (event) => events.push(event));
  await postStream('/abc/approve', { approved: false, feedback: 'Revisar' }, signal, (event) => events.push(event));
  await postStream('/abc/approve', { approved: true, feedback: null }, signal, (event) => events.push(event));
  assert.deepEqual(events.map((e) => e.event), ['execution_started', 'node_started', 'node_completed', 'approval_required', 'approval_rejected', 'approval_required', 'workflow_completed']);
  assert.equal(events[3].architect_proposal.summary, 'diseño');
  assert.deepEqual(requests.map(([url]) => url), ['/api/backend/executions/stream', '/api/backend/executions/abc/approve', '/api/backend/executions/abc/approve']);
  assert.equal(requests[0][1].method, 'POST');
  assert.deepEqual(JSON.parse(requests[1][1].body), { approved: false, feedback: 'Revisar' });
});

test('abort and detail retrieval propagate the signal and encode execution IDs', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const abort = new AbortController();
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/backend/executions/id%2Fvalue');
    assert.equal(init.signal, abort.signal);
    return Response.json({ id: 'id/value', status: 'waiting_approval' });
  };
  assert.equal((await getExecution('id/value', abort.signal)).status, 'waiting_approval');
  globalThis.fetch = async (_url, init) => {
    assert.equal(init.signal, abort.signal);
    throw new DOMException('Aborted', 'AbortError');
  };
  abort.abort();
  await assert.rejects(postStream('/stream', {}, abort.signal, () => {}), { name: 'AbortError' });
});

test('stream errors, malformed events, bad content type and disconnect are explicit', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const signal = new AbortController().signal;
  globalThis.fetch = async () => new Response('', { status: 409 });
  await assert.rejects(postStream('/x/approve', {}, signal, () => {}), /409/);
  globalThis.fetch = async () => new Response('oops');
  await assert.rejects(postStream('/stream', {}, signal, () => {}), /SSE/);
  globalThis.fetch = async () => new Response('data: nope\n\n', { headers: { 'content-type': 'text/event-stream' } });
  await assert.rejects(postStream('/stream', {}, signal, () => {}), /inválido/);
  globalThis.fetch = async () => new Response('data: {"event":"node_started"}\n\n', { headers: { 'content-type': 'text/event-stream' } });
  await assert.rejects(postStream('/stream', {}, signal, () => {}), /estado final/);
});

test('history paginates until a short page and averages actual model samples only', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const calls = [];
  const execution = (id, trace_json = []) => ({ id, trace_json, total_tokens: 2, estimated_cost_usd: 0.1 });
  const records = Array.from({ length: 201 }, (_, index) => execution(String(index)));
  records[0].trace_json = [
    { event: 'llm_completed', model_id: 'a', model_name: 'Modelo A', duration_ms: 10 },
    { event: 'llm_completed', model_id: 'a', model_name: 'Modelo A', duration_ms: 30 },
    { event: 'llm_completed', model_id: 'b', model_name: 'Modelo B', duration_ms: 0 },
    { event: 'llm_completed', duration_ms: 99 },
    { event: 'llm_completed', model_id: 'b', model_name: 'Modelo B', duration_ms: -1 },
  ];
  globalThis.fetch = async (url) => {
    calls.push(url);
    const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset'));
    return Response.json(records.slice(offset, offset + 100));
  };
  const all = await getAllExecutions();
  assert.deepEqual(calls, [0, 100, 200].map((offset) => `/api/backend/executions?limit=100&offset=${offset}`));
  const metrics = historyMetrics(all);
  assert.equal(metrics.count, 201);
  assert.equal(metrics.tokens, 402);
  assert.ok(Math.abs(metrics.cost - 20.1) < 0.00001);
  assert.deepEqual(metrics.latencies, [
    { id: 'a', name: 'Modelo A', count: 2, averageMs: 20 },
    { id: 'b', name: 'Modelo B', count: 1, averageMs: 0 },
  ]);
});

test('Mermaid accepts safe flowcharts, quoted labels and balanced subgraphs', () => {
  for (const source of [
    'graph TD; A-->B',
    'flowchart LR\nA[Entrada] --> B[Diseño técnico]',
    'graph TD; A["Inicio seguro"] --> B["Diseño técnico"];',
    'flowchart TD\nsubgraph frontend["Interfaz web"]\ndirection LR\nA["Usuario"] --> B["Panel"]\nend\nB --> C[Servidor]',
    'graph LR; subgraph outer[Exterior]; direction TB; subgraph inner["Interior"]; direction LR; A-->B; end; end',
  ]) assert.equal(isSafeMermaid(source), true, source);
});

test('Mermaid rejects active content, unsafe labels and malformed subgraphs', () => {
  for (const source of [
    'graph TD\nA-->B\nclick A "https://example.invalid"',
    'graph TD; A-->B; click A "https://example.invalid"',
    'graph TD\nA[<img src=x>]-->B',
    'graph TD; A["<img src=x>"]-->B',
    'graph TD; A["https://example.invalid"]-->B',
    'graph TD; A["x; click A evil"]-->B',
    'graph TD; A["x"]:::danger-->B',
    'graph TD\n%%{init: {"securityLevel":"loose"}}%%\nA-->B',
    'graph TD; %%{init: {"securityLevel":"loose"}}%%; A-->B',
    'graph TD\nA-->B\nstyle A fill:red',
    'graph TD; subgraph x["<script>"]; A-->B; end',
    'graph TD; subgraph x; A-->B',
    'graph TD; A-->B; end',
    'graph TD; direction LR; A-->B',
    'graph TD; subgraph x; direction sideways; A-->B; end',
    'sequenceDiagram\nAlice->>Bob: hola',
  ]) assert.equal(isSafeMermaid(source), false, source);
});
