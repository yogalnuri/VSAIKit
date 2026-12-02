import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import typescript from 'typescript';

const source = readFileSync(new URL('../src/application/agents.ts', import.meta.url), 'utf8');
const compiled = typescript.transpileModule(source, {
  compilerOptions: { module: typescript.ModuleKind.ES2022, target: typescript.ScriptTarget.ES2022 },
}).outputText;
const { AgentConfiguration } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);

test('agent configuration saves only with an existing model and active prompt', async () => {
  const calls = [];
  const service = new AgentConfiguration({
    save: async (...args) => { calls.push(args); },
    remove: async (id) => { calls.push(['remove', id]); },
  });
  const changes = { llm_model_id: 'model', prompt_id: 'prompt' };
  await assert.rejects(service.save(undefined, changes, [], [{ id: 'prompt', is_active: true }]));
  await assert.rejects(service.save(undefined, changes, [{ id: 'model' }], [{ id: 'prompt', is_active: false }]));
  assert.deepEqual(calls, []);
  await service.save('agent', changes, [{ id: 'model' }], [{ id: 'prompt', is_active: true }]);
  await service.remove('agent');
  assert.deepEqual(calls, [['agent', changes], ['remove', 'agent']]);
});
