import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { build } from 'esbuild';

const bundled = await build({
  entryPoints: [fileURLToPath(new URL('../src/infrastructure/control-plane-api.ts', import.meta.url))],
  bundle: true, platform: 'node', format: 'esm', write: false,
  tsconfig: fileURLToPath(new URL('../tsconfig.json', import.meta.url)),
});
const { mobileControlPlane } = await import(
  `data:text/javascript;base64,${Buffer.from(bundled.outputFiles[0].text).toString('base64')}`
);
const id = '12345678-1234-1234-1234-123456789abc';
const frame = (event, cursor) =>
  `event: ${event}\ndata: ${JSON.stringify({ event, cursor, execution_id: id })}\n\n`;
const sse = (body) => new Response(body, { headers: { 'content-type': 'text/event-stream' } });
const execution = () => Response.json({
  id, input_ticket: 'test', status: 'waiting_approval', trace_json: [{}],
  final_output_json: null, total_tokens: 0, estimated_cost_usd: 0, created_at: '2026-01-01T00:00:00Z',
});

test('reconnects after an interrupted stream without repeating creation', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push([url, init?.method ?? 'GET']);
    if (calls.length === 1) return sse(frame('execution_started', 0) + frame('node_started', 1));
    assert.equal(url, `/api/backend/executions/${id}/events?after=1`);
    return sse(frame('node_completed', 2) + frame('workflow_completed', 3));
  };
  const events = [];
  await mobileControlPlane.start('test', { workflowType: 'auto' }, (event) => events.push(event.event));
  assert.deepEqual(calls.map((call) => call[1]), ['POST', 'GET']);
  assert.deepEqual(events, ['execution_started', 'node_started', 'stream_reconnecting', 'node_completed', 'workflow_completed']);
});

test('approval transport failure observes history instead of repeating POST', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push([url, init?.method ?? 'GET']);
    if (calls.length === 1) return execution();
    if (calls.length === 2) throw new TypeError('connection lost');
    assert.equal(url, `/api/backend/executions/${id}/events?after=1`);
    return sse(frame('approval_approved', 2) + frame('workflow_completed', 3));
  };
  const events = [];
  await mobileControlPlane.approve(id, true, '', (event) => events.push(event.event));
  assert.deepEqual(calls.map((call) => call[1]), ['GET', 'POST', 'GET']);
  assert.deepEqual(events, ['stream_reconnecting', 'approval_approved', 'workflow_completed']);
});

test('does not retry creation without an execution identifier', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  let calls = 0;
  globalThis.fetch = async () => { calls++; throw new TypeError('connection lost'); };
  await assert.rejects(mobileControlPlane.start('test', { workflowType: 'auto' }, () => {}), /Actividad/);
  assert.equal(calls, 1);
});

test('rejects gaps and mismatched execution IDs without retrying', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  for (const [invalid, message] of [
    [frame('node_started', 2), /Faltan eventos/],
    [`event: node_started\ndata: ${JSON.stringify({ event: 'node_started', cursor: 1, execution_id: 'other' })}\n\n`, /Evento SSE inválido/],
  ]) {
    let calls = 0;
    globalThis.fetch = async () => { calls++; return sse(frame('execution_started', 0) + invalid); };
    await assert.rejects(mobileControlPlane.start('test', { workflowType: 'auto' }, () => {}), message);
    assert.equal(calls, 1);
  }
});

test('ignores duplicate replay events while preserving the ordered cursor', async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  globalThis.fetch = async () => sse(
    frame('node_started', 1) + frame('node_started', 1) + frame('workflow_completed', 2),
  );
  const events = [];
  await mobileControlPlane.observe(id, 0, (event) => events.push([event.event, event.cursor]));
  assert.deepEqual(events, [['node_started', 1], ['workflow_completed', 2]]);
});
