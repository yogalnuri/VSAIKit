import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

const require = createRequire(import.meta.url);
function load(path, modules = {}, globals = {}) {
  const component = { exports: {} };
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  runInNewContext(typescript.transpileModule(source, {
    compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX, target: typescript.ScriptTarget.ES2022 },
  }).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name), ...globals });
  return component.exports;
}

const wrapper = ({ children }) => React.createElement('div', null, children);
const common = {
  Field: ({ label, children }) => React.createElement('label', null, label, children),
  Notice: wrapper,
  selectClass: '',
  useResource: () => ({ data: [], error: '', reload: () => {} }),
};
const textarea = { Textarea: (props) => React.createElement('textarea', props) };
const domain = load('../src/domain/prompt-template.ts');
const publication = load('../src/application/publication-save.ts');
const fields = load('../src/components/prompt-template-fields.tsx', {
  '@/domain/prompt-template': domain,
  '@/components/configuration-common': common,
  '@/components/ui/textarea': textarea,
});

function sectionSummaries(html) {
  return [...html.matchAll(/<details([^>]*)>[\s\S]*?<summary[^>]*>(.*?)<\/summary>/g)];
}

test('SYSTEM sections start collapsed and do not render USER fields', () => {
  const html = renderToStaticMarkup(React.createElement(fields.PromptTemplateFields, {
    type: 'system',
    value: { ...domain.emptyPromptSections, role: 'Architect', legacy_system: 'Previous system', title: 'User title' },
    onChange: () => {},
  }));
  const sections = sectionSummaries(html);
  assert.deepEqual(sections.map((match) => match[2]), [
    '1. Rol y Objetivo', '2. Reglas y Restricciones',
    '3. Formato de Salida Obligatorio', '4. Ejemplo de Referencia (Few-Shot)',
    '5. Instrucciones anteriores conservadas',
  ]);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  assert.match(html, /Architect/);
  assert.match(html, /Previous system/);
  assert.doesNotMatch(html, /User title/);
});

test('USER sections start collapsed and do not render SYSTEM fields', () => {
  const html = renderToStaticMarkup(React.createElement(fields.PromptTemplateFields, {
    type: 'user',
    value: { ...domain.emptyPromptSections, role: 'Architect', title: 'User title' },
    onChange: () => {},
  }));
  const sections = sectionSummaries(html);
  assert.deepEqual(sections.map((match) => match[2]), ['1. Datos dinámicos de entrada']);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  assert.match(html, /User title/);
  assert.doesNotMatch(html, /Architect/);
});

test('only sections belonging to the selected type are submitted', () => {
  const sections = {
    ...domain.emptyPromptSections, role: 'Architect', title: 'Request',
    legacy_system: 'Old system', legacy_user: 'Old user', legacy_documentation: 'Docs',
  };
  const system = domain.sectionsForPromptType(sections, 'system');
  const user = domain.sectionsForPromptType(sections, 'user');
  assert.equal(system.role, 'Architect');
  assert.equal(system.title, '');
  assert.equal(system.legacy_system, 'Old system');
  assert.equal(system.legacy_user, '');
  assert.equal(user.role, '');
  assert.equal(user.title, 'Request');
  assert.equal(user.legacy_system, '');
  assert.equal(user.legacy_user, 'Old user');
  assert.equal(user.legacy_documentation, 'Docs');
  assert.equal(sections.role, 'Architect');
  assert.equal(sections.title, 'Request');
});

function resourceEditor(kind, type = 'user', editing = false, resources = [], {
  failId, confirm = true, trashItems = [], role = 'administrator', savedDraft = false,
} = {}) {
  let stateIndex = 0;
  let form;
  let error = '';
  let selected = [];
  let trash = null;
  let trashResult;
  let bulkSuccess = '';
  const removed = [];
  const emptied = [];
  const saves = [];
  let open = true;
  let reloads = 0;
  const save = async (...args) => {
    saves.push(args);
    if (savedDraft) throw new publication.DraftSavedError('Configuración incompleta.');
  };
  const bulk = load('../src/application/bulk-delete.ts', {
    '@/application/configuration': { message: (reason) => reason.message },
  });
  const remove = async (id) => { removed.push(id); if (id === failId) throw new Error('conflicto'); };
  const component = load('../src/components/resource-panel.tsx', {
    react: { ...React, useState: (initial) => {
      stateIndex += 1;
      const value = typeof initial === 'function' ? initial() : initial;
      if (stateIndex === 2 && editing) return [{ id: 'existing', version: 1 }, () => {}];
      if (stateIndex === 3) {
        form ??= { ...value, promptType: type };
        return [form, (next) => { form = typeof next === 'function' ? next(form) : next; }];
      }
      if (stateIndex === 4) return [open, (next) => { open = next; }];
      if (stateIndex === 6) return [error, (next) => { error = next; }];
      if (stateIndex === 7) return [trash, (next) => { trash = next; }];
      if (editing && stateIndex === 9) return [0, () => {}];
      if (editing && stateIndex === 11) return [1, () => {}];
      if (stateIndex === 12) return [selected, (next) => { selected = typeof next === 'function' ? next(selected) : next; }];
      if (stateIndex === 13) return [bulkSuccess, (next) => { bulkSuccess = next; }];
      if (stateIndex === 14) return [trashResult, (next) => { trashResult = next; }];
      return [stateIndex === 4 ? true : value, () => {}];
    } },
    '@/components/services-context': { useServices: () => ({
      configuration: {
        removeResource: async (_kind, id) => remove(id),
        trash: async () => trashItems,
        emptyTrash: async (selectedKind) => {
          emptied.push(selectedKind);
          return { deleted: 1, blocked: [{ id: 'blocked', name: 'Bloqueado', reason: 'Está asignado a un agente.' }] };
        },
      },
      agentConfiguration: { save, remove },
      promptConfiguration: { save },
      skillConfiguration: { save },
    }) },
    '@/components/configuration-common': { ...common, useResource: (query) => ({
      data: query?.resource === kind ? resources : [], error: '', reload: () => { reloads += 1; },
    }) },
    '@/components/ui/button': { Button: ({ children, variant, ...props }) => React.createElement('button', props, children) },
    '@/components/ui/card': { Card: ({ className, children }) => React.createElement('div', { className }, children), CardContent: wrapper },
    '@/components/ui/dialog': {
      Dialog: ({ open, children }) => open ? children : null,
      DialogContent: wrapper, DialogDescription: wrapper, DialogHeader: wrapper, DialogTitle: wrapper,
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/components/ui/textarea': textarea,
    '@/application/configuration': { message: String, filterResourcesByName: (items) => items },
    '@/components/agent-template-fields': { AgentTemplateFields: wrapper },
    '@/domain/agent-template': { agentTemplateSections: [], emptyAgentSections: {} },
    '@/components/resource-version-history': { ResourceVersionHistory: wrapper },
    '@/components/prompt-template-fields': fields,
    '@/domain/prompt-template': domain,
    '@/components/skill-template-fields': { SkillTemplateFields: wrapper },
    '@/domain/skill-template': { emptySkillSections: {} },
    '@/application/skills': { parseSkillFiles: JSON.parse },
    '@/components/mcp-tool-picker': { MCPToolPicker: wrapper },
    '@/components/publication-controls': { PublicationControls: wrapper },
    '@/components/publication-badge': { PublicationBadge: ({ state }) => React.createElement('span', null, state) },
    '@/components/bulk-selection': { BulkSelection: () => null },
    '@/application/bulk-delete': bulk,
    '@/application/publication-save': publication,
  }, { window: { confirm: () => confirm } });
  function tree() {
    stateIndex = 0;
    return component.ResourcePanel({ kind, role });
  }
  return { tree, html: () => renderToStaticMarkup(tree()), form: () => form, error: () => error,
    selected: () => selected, result: () => trashResult, removed, emptied, saves,
    open: () => open, reloads: () => reloads };
}

for (const kind of ['agents', 'prompts', 'skills']) {
  test(`${kind} editor reports automatic draft persistence instead of publication success`, async () => {
    const editor = resourceEditor(kind, 'user', false, [], { savedDraft: true });
    editor.tree();
    editor.form().name = 'example';
    editor.form().slug = 'example';
    findNode(editor.tree(), (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
    await new Promise((resolve) => setImmediate(resolve));
    assert.match(editor.error(), /Guardado como borrador.*Configuración incompleta/);
    assert.equal(editor.open(), false);
    assert.equal(editor.reloads(), 1);
  });
}

function promptEditor(type) {
  return resourceEditor('prompts', type);
}

for (const kind of ['agents', 'prompts', 'skills']) {
  test(`${kind} cards distinguish drafts, publications and inactive resources`, () => {
    const html = resourceEditor(kind, 'user', false, [
      { id: 'one', name: 'Primer recurso', is_draft: true },
      { id: 'two', name: 'Segundo recurso', is_draft: false, is_active: false },
    ]).html();
    assert.match(html, /border-l-amber-700[^>]*>[\s\S]*?Primer recurso[\s\S]*?<span>draft<\/span>/);
    assert.match(html, /border-l-emerald-700[^>]*>[\s\S]*?Segundo recurso[\s\S]*?<span>published<\/span><span>inactive<\/span>/);
  });
}

function findNode(node, predicate) {
  if (!node || typeof node !== 'object') return undefined;
  if (predicate(node)) return node;
  return React.Children.toArray(node.props?.children)
    .map((child) => findNode(child, predicate)).find(Boolean);
}

for (const kind of ['agents', 'prompts', 'skills']) {
  test(`${kind} bulk deletion moves selected items and reports partial failures`, async () => {
    const editor = resourceEditor(kind, 'user', false, [
      { id: 'one', name: 'Uno', is_draft: true },
      { id: 'two', name: 'Dos', is_draft: true },
    ], { failId: 'two' });
    findNode(editor.tree(), (item) => item.props?.visibleIds).props.onChange(['one', 'two']);
    findNode(editor.tree(), (item) => item.props?.visibleIds).props.onDelete();
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual(editor.removed, ['one', 'two']);
    assert.deepEqual(Array.from(editor.selected()), ['two']);
    assert.match(editor.error(), /1 elementos movidos.*Dos: conflicto/);
  });
}

test('empty trash only requests the displayed section and reports blocked items', async () => {
  const editor = resourceEditor('prompts', 'user', false, [], {
    trashItems: [{ id: 'blocked', kind: 'prompts', name: 'Bloqueado',
      expires_at: '2020-01-01T00:00:00Z', restorable: false }],
  });
  findNode(editor.tree(), (item) => item.props?.children === 'Papelera').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(findNode(editor.tree(), (item) => item.props?.children === 'Restaurar').props.disabled, true);
  findNode(editor.tree(), (item) => item.props?.children === 'Vaciar papelera').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(editor.emptied, ['prompts']);
  assert.equal(editor.result().deleted, 1);
  assert.match(editor.html(), /Bloqueado: Está asignado a un agente/);
});

test('trash emptying can be cancelled and bulk actions are hidden from developers', async () => {
  const item = { id: 'one', kind: 'agents', name: 'Uno', expires_at: '2030-01-01T00:00:00Z', restorable: true };
  const editor = resourceEditor('agents', 'user', false, [], { trashItems: [item], confirm: false });
  findNode(editor.tree(), (node) => node.props?.children === 'Papelera').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  findNode(editor.tree(), (node) => node.props?.children === 'Vaciar papelera').props.onClick();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(editor.emptied, []);
  const developer = resourceEditor('agents', 'user', false, [], { role: 'developer' });
  assert.equal(findNode(developer.tree(), (node) => node.props?.visibleIds), undefined);
  assert.equal(findNode(developer.tree(), (node) =>
    node.props?.children === 'Papelera' && typeof node.props.onClick === 'function'), undefined);
});

function findField(node, label) {
  return findNode(node, (item) => item.props?.label === label);
}

for (const kind of ['agents', 'prompts', 'skills']) {
  test(`${kind} edits can be published directly or saved as drafts`, async () => {
    for (const draft of [false, true]) {
      const editor = resourceEditor(kind, 'user', true);
      editor.tree();
      editor.form().name = 'editado';
      editor.form().slug = 'editado';
      const tree = editor.tree();
      if (draft) {
        findNode(tree, (item) => item.props?.children === 'Guardar como borrador')
          .props.onClick({ currentTarget: { form: { reportValidity: () => true } } });
      } else {
        findNode(tree, (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
      }
      await new Promise((resolve) => setImmediate(resolve));
      assert.equal(editor.saves[0][0], 'existing');
      assert.equal(editor.saves[0][1].is_draft, draft);
      assert.equal(editor.saves[0][1].expected_draft_revision, 0);
      assert.equal(editor.saves[0][1].expected_published_version, 1);
    }
  });
}

test('prompt type selector is visible and USER editor sections are collapsible', () => {
  const html = promptEditor('user').html();
  const sections = sectionSummaries(html);
  assert.deepEqual(sections.map((match) => match[2]), [
    '1. Datos generales', '2. Herramientas y variables',
    '3. Datos dinámicos de entrada', '4. Salida y publicación',
  ]);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  assert.match(html, /Slug \/ identificador/);
  assert.match(html, /Esquema JSON de salida/);
  assert.match(html, /Activo al publicar/);
  assert.ok(html.indexOf('Tipo de prompt') < html.indexOf('<details'));
  assert.match(html, /USER · tareas del agente/);
  assert.match(html, /SYSTEM · contexto del proyecto/);
  assert.doesNotMatch(html, /1\. Rol y Objetivo/);
});

test('SYSTEM editor shows system sections instead of USER fields', () => {
  const html = promptEditor('system').html();
  const sections = sectionSummaries(html);
  assert.deepEqual(sections.map((match) => match[2]), [
    '1. Datos generales', '2. Herramientas y variables',
    '3. Rol y Objetivo', '4. Reglas y Restricciones',
    '5. Formato de Salida Obligatorio', '6. Ejemplo de Referencia (Few-Shot)',
    '7. Salida y publicación',
  ]);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  assert.doesNotMatch(html, /Datos dinámicos de entrada/);
});

test('changing prompt type switches fields without erasing unsubmitted content', () => {
  const editor = promptEditor('user');
  const selector = findField(editor.tree(), 'Tipo de prompt');
  assert.ok(selector);
  editor.form().promptSections.title = 'Request';
  selector.props.children.props.onChange({ target: { value: 'system' } });
  assert.match(editor.html(), /3\. Rol y Objetivo/);
  assert.doesNotMatch(editor.html(), /Datos dinámicos de entrada/);
  editor.form().promptSections.role = 'Architect';
  findField(editor.tree(), 'Tipo de prompt').props.children.props.onChange({ target: { value: 'user' } });
  const html = editor.html();
  assert.match(html, /Datos dinámicos de entrada/);
  assert.doesNotMatch(html, /1\. Rol y Objetivo/);
  assert.equal(editor.form().promptSections.title, 'Request');
  assert.equal(editor.form().promptSections.role, 'Architect');
});

for (const type of ['user', 'system']) {
  test(`${type} prompt numbering stays consecutive with preserved content`, () => {
    const editor = promptEditor(type);
    editor.tree();
    editor.form().promptSections[`legacy_${type}`] = 'Previous instructions';
    editor.form().promptSections.legacy_documentation = 'Previous documentation';
    const summaries = sectionSummaries(editor.html()).map((match) => match[2]);
    assert.deepEqual(summaries.map((title) => Number(title.match(/^(\d+)\. /)?.[1])),
      summaries.map((_, index) => index + 1));
    assert.deepEqual(summaries.slice(-3), type === 'user' ? [
      '4. Instrucciones anteriores conservadas', '5. Documentación anterior conservada', '6. Salida y publicación',
    ] : [
      '7. Instrucciones anteriores conservadas', '8. Documentación anterior conservada', '9. Salida y publicación',
    ]);
  });
}

test('draft action is enabled and explains missing required identity', () => {
  const editor = promptEditor('user');
  const button = findNode(editor.tree(), (item) => item.props?.children === 'Guardar como borrador');
  assert.ok(button);
  assert.equal(button.props.disabled, false);
  button.props.onClick({ currentTarget: { form: { reportValidity: () => false } } });
  assert.equal(editor.error(), 'Completa el nombre y el identificador del prompt.');
  assert.equal(editor.saves.length, 0);
});

test('draft saves incomplete content and publish uses the requested label', async () => {
  const editor = promptEditor('user');
  let tree = editor.tree();
  assert.ok(findNode(tree, (item) => item.props?.children === 'Publicar'));
  editor.form().name = 'Borrador';
  editor.form().slug = 'borrador';
  tree = editor.tree();
  findNode(tree, (item) => item.props?.children === 'Guardar como borrador')
    .props.onClick({ currentTarget: { form: { reportValidity: () => true } } });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(editor.saves.length, 1);
  assert.equal(editor.saves[0][1].is_draft, true);
  assert.equal(editor.saves[0][1].slug, 'borrador');
  assert.equal(editor.saves[0][1].prompt_sections.user_instruction, '');
});

for (const kind of ['agents', 'skills']) {
  test(`${kind} allow a draft, validate required fields and publish explicitly`, async () => {
    const editor = resourceEditor(kind);
    let tree = editor.tree();
    assert.ok(findNode(tree, (item) => item.props?.children === 'Publicar'));
    const draft = findNode(tree, (item) => item.props?.children === 'Guardar como borrador');
    assert.equal(draft.props.disabled, false);
    draft.props.onClick({ currentTarget: { form: { reportValidity: () => false } } });
    assert.match(editor.error(), /Completa/);
    assert.equal(editor.saves.length, 0);

    editor.form().name = 'borrador';
    tree = editor.tree();
    findNode(tree, (item) => item.props?.children === 'Guardar como borrador')
      .props.onClick({ currentTarget: { form: { reportValidity: () => true } } });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(editor.saves[0][1].is_draft, true);

    const published = resourceEditor(kind);
    published.tree();
    published.form().name = 'publicado';
    findNode(published.tree(), (item) => item.type === 'form')
      .props.onSubmit({ preventDefault() {} });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(published.saves[0][1].is_draft, false);
  });
}
