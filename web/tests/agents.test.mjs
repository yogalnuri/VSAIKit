import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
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

test('Markdown template controls render inside response format without replacing its fields', () => {
  const require = createRequire(import.meta.url);
  const domain = { exports: {} };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/domain/agent-template.ts', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS } },
  ).outputText, { exports: domain.exports });
  const component = { exports: {} };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/components/agent-template-fields.tsx', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX } },
  ).outputText, { exports: component.exports, require: (name) => {
    if (name === '@/domain/agent-template') return domain.exports;
    if (name === '@/components/configuration-common') return {
      Field: ({ label, children }) => createElement('label', null, label, children),
    };
    if (name === '@/components/ui/textarea') return { Textarea: (props) => createElement('textarea', props) };
    return require(name);
  } });
  const html = renderToStaticMarkup(createElement(component.exports.AgentTemplateFields, {
    value: { ...domain.exports.emptyAgentSections, legacy_instructions: 'Texto antiguo' }, onChange: () => {},
    startIndex: 3,
    responseFormat: createElement('input', { type: 'file', 'aria-label': 'Plantilla Markdown' }),
  }));
  const sections = html.match(/<details\b[\s\S]*?<\/details>/g);
  assert.deepEqual([...html.matchAll(/<summary[^>]*>(.*?)<\/summary>/g)].map((match) => match[1]), [
    '3. Rol y Especialidad',
    '4. Contexto del Proyecto y Convenciones',
    '5. Flujo de Trabajo (Workflow)',
    '6. Reglas y Guardrails (Límites)',
    '7. Formato de Respuesta',
  ]);
  assert.equal(sections.filter((section) => section.includes('Plantilla Markdown')).length, 1);
  const format = sections.find((section) => section.includes('Formato de Respuesta'));
  assert.match(format, /Plantilla Markdown/);
  assert.match(format, /Resumen de cambios/);
  assert.match(format, /Resultado de verificación/);
  assert.match(format, /Siguientes pasos/);
  assert.doesNotMatch(html, /Contenido anterior conservado|Texto antiguo/);
  assert.equal('legacy_instructions' in domain.exports.emptyAgentSections, false);
});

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
