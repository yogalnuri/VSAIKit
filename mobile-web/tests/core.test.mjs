import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

async function load(path) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 } }).outputText;
  return import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
}

const { SSEParser } = await load('../src/infrastructure/sse-parser.ts');
const { MobileControlPlane } = await load('../src/application/control-plane.ts');

test('SSE handles split CRLF, multiple data lines and incomplete frames', () => {
  const events = [];
  const parser = new SSEParser((name, data) => events.push([name, data]));
  for (const chunk of [': ping\r', '\nevent: test\r', '\ndata: uno\r\ndata: dos\r', '\n\r', '\ndata: incomplete']) parser.push(chunk);
  parser.push('', true);
  assert.deepEqual(events, [['test', 'uno\ndos']]);
});

test('application validates tickets, feedback and model assignments before using the port', async () => {
  const calls = [];
  const service = new MobileControlPlane({
    login: async (...args) => { calls.push(['login', ...args]); },
    start: async (...args) => { calls.push(['start', args[0], args[1]]); },
    approve: async (...args) => { calls.push(['approve', ...args.slice(0, 3)]); },
    assignModel: async (...args) => { calls.push(['assign', ...args]); },
  });
  assert.throws(() => service.start(' ', { workflowType: 'auto' }, () => {}), /ticket/);
  assert.throws(() => service.approve('id', false, ' ', () => {}), /feedback/);
  assert.throws(() => service.assignModel('agent', ''), /modelo/);
  assert.throws(() => service.login(' ', 'password'), /correo/);
  assert.deepEqual(calls, []);
  await service.start(' test ', { workflowType: 'consulta', modelId: 'model', mcpServerIds: [] }, () => {});
  await service.login(' test@example.invalid ', 'password');
  await service.approve('id', false, ' fix ', () => {});
  await service.assignModel('agent', 'model');
  assert.deepEqual(calls, [['start', 'test', { workflowType: 'consulta', modelId: 'model', mcpServerIds: [] }], ['login', 'test@example.invalid', 'password'], ['approve', 'id', false, 'fix'], ['assign', 'agent', 'model']]);
});
