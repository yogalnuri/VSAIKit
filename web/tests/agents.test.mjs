import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import typescript from 'typescript';

const source = readFileSync(new URL('../src/application/agents.ts', import.meta.url), 'utf8');
const compiled = typescript.transpileModule(source, {
  compilerOptions: { module: typescript.ModuleKind.ES2022, target: typescript.ScriptTarget.ES2022 },
}).outputText;
const { AgentConfiguration } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`);

const configurationSource = readFileSync(new URL('../src/application/configuration.ts', import.meta.url), 'utf8');
const configurationCompiled = typescript.transpileModule(configurationSource, {
  compilerOptions: { module: typescript.ModuleKind.ES2022, target: typescript.ScriptTarget.ES2022 },
}).outputText;
const { filterResourcesByName } = await import(`data:text/javascript;base64,${Buffer.from(configurationCompiled).toString('base64')}`);

test('resource name search is partial, case-insensitive and preserves order and drafts', () => {
  const resources = [
    { id: 'architect', name: 'Backend Architect', is_draft: true },
    { id: 'designer', name: 'UX Designer', description: 'Backend work' },
    { id: 'developer', name: 'backend developer', is_draft: false },
  ];
  assert.deepEqual(filterResourcesByName(resources, '  BACKEND  ').map((item) => item.id),
    ['architect', 'developer']);
  assert.deepEqual(filterResourcesByName(resources, 'arch'), [resources[0]]);
  assert.equal(resources.length, 3);
});

test('prompt name search uses the slug only when the name is missing', () => {
  const prompts = [
    { id: 'named', name: 'Release Planner', slug: 'hidden-slug', is_active: false },
    { id: 'legacy', slug: 'legacy-release' },
  ];
  assert.deepEqual(filterResourcesByName(prompts, 'RELEASE'), prompts);
  assert.deepEqual(filterResourcesByName(prompts, 'hidden-slug'), []);
  assert.deepEqual(filterResourcesByName(prompts, 'legacy'), [prompts[1]]);
  assert.deepEqual(filterResourcesByName(prompts, '   '), prompts);
});

test('resource name search treats special characters literally and returns no matches explicitly', () => {
  const resources = [{ name: 'Plan [50%_complete]' }, { name: 'Plan complete' }];
  assert.deepEqual(filterResourcesByName(resources, '[50%_'), [resources[0]]);
  assert.deepEqual(filterResourcesByName(resources, 'missing'), []);
});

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
