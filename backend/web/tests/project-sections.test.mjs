import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

function projectEditor(editing, projects = [], { failId, confirm = true, agentItems, assignedAgents, savedDraft = false } = {}) {
  const require = createRequire(import.meta.url);
  const component = { exports: {} };
  let stateIndex = 0;
  let form;
  let error = '';
  let success = '';
  let selected = [];
  const removed = [];
  const saves = [];
  let open = true;
  let reloads = 0;
  const assignment = { agent_id: 'agent', prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {}, parent_agent_ids: [] };
  const agent = { id: 'agent', name: 'Agente de prueba', role: 'router', is_draft: false, allowed_mcp_ids: [] };
  const resources = agentItems ?? [agent];
  const initialAssignments = assignedAgents ?? [assignment];
  const wrapper = ({ children }) => React.createElement('div', null, children);
  const bulk = { exports: {} };
  const publication = { exports: {} };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/application/publication-save.ts', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS, target: typescript.ScriptTarget.ES2022 } },
  ).outputText, { exports: publication.exports });
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/application/bulk-delete.ts', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS } },
  ).outputText, { exports: bulk.exports, require: () => ({ message: (error) => error.message }) });
  const modules = {
    react: { ...React, useState: (initial) => {
      stateIndex += 1;
      if (stateIndex === 2) {
        form ??= { ...initial, agents: initialAssignments };
        return [form, (next) => { form = typeof next === 'function' ? next(form) : next; }];
      }
      if (stateIndex === 3) return [editing ? 'project' : null, () => {}];
      if (stateIndex === 4) return [open, (next) => { open = next; }];
      if (stateIndex === 6) return [error, (next) => { error = next; }];
      if (stateIndex === 7) return [success, (next) => { success = next; }];
      if (editing && stateIndex === 13) return [0, () => {}];
      if (editing && stateIndex === 15) return [1, () => {}];
      if (stateIndex === 16) return [selected, (next) => { selected = typeof next === 'function' ? next(selected) : next; }];
      return [initial, () => {}];
    } },
    'next/link': { default: wrapper },
    '@/components/services-context': { useServices: () => ({
      configuration: {}, projectConfiguration: {
        save: async (...args) => {
          saves.push(args);
          if (savedDraft) throw new publication.exports.DraftSavedError('Jerarquía incompleta.');
        },
        remove: async (id) => { removed.push(id); if (id === failId) throw new Error('conflicto'); },
      },
    }) },
    '@/components/configuration-common': {
      Field: ({ label, children }) => React.createElement('label', null, label, children),
      Notice: wrapper,
      selectClass: '',
      useResource: ({ resource }) => ({
        data: resource === 'agents' ? resources : resource === 'projects' ? projects : [], error: '',
        reload: () => { reloads += 1; },
      }),
    },
    '@/components/mcp-tool-picker': { MCPToolPicker: () => React.createElement('div', null, 'Selector MCP') },
    '@/components/project-workflows': { ProjectWorkflows: wrapper },
    '@/components/publication-controls': { PublicationControls: wrapper },
    '@/components/publication-badge': { PublicationBadge: ({ state }) => React.createElement('span', null, state) },
    '@/components/bulk-selection': { BulkSelection: () => null },
    '@/application/bulk-delete': bulk.exports,
    '@/application/publication-save': publication.exports,
    '@/components/resource-combo': { ResourceCombo: ({ label }) => React.createElement('div', null, label) },
    '@/components/ui/badge': { Badge: wrapper },
    '@/components/ui/button': { Button: ({ children, variant, ...props }) => React.createElement('button', props, children) },
    '@/components/ui/card': { Card: ({ className, children }) => React.createElement('div', { className }, children), CardContent: wrapper },
    '@/components/ui/dialog': {
      Dialog: ({ open, children }) => open ? children : null,
      DialogContent: wrapper, DialogDescription: wrapper, DialogHeader: wrapper, DialogTitle: wrapper,
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/components/ui/textarea': { Textarea: (props) => React.createElement('textarea', props) },
    '@/application/configuration': { message: String },
  };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/components/projects-panel.tsx', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX } },
  ).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name),
    window: { confirm: () => confirm } });
  function tree() {
    stateIndex = 0;
    return component.exports.ProjectsPanel();
  }
  return { tree, html: () => renderToStaticMarkup(tree()), form: () => form, error: () => error,
    success: () => success, selected: () => selected, removed, saves,
    open: () => open, reloads: () => reloads };
}

test('project editor reports a saved draft and never reports publication success on validation failure', async () => {
  const editor = projectEditor(false, [], { savedDraft: true });
  editor.tree();
  editor.form().name = 'Incomplete';
  findNode(editor.tree(), (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
  await new Promise((resolve) => setImmediate(resolve));
  assert.match(editor.error(), /Guardado como borrador.*Jerarquía incompleta/);
  assert.equal(editor.success(), '');
  assert.equal(editor.open(), false);
  assert.equal(editor.reloads(), 1);
});
test('project cards distinguish drafts from published projects', () => {
  const project = { description: '', agents: [], prompt_ids: [], skill_ids: [], provider_kinds: [], allowed_mcp_ids: [] };
  const html = projectEditor(false, [
    { ...project, id: 'one', name: 'Proyecto borrador', is_draft: true },
    { ...project, id: 'two', name: 'Proyecto publicado', is_draft: false },
  ]).html();
  assert.match(html, /border-l-amber-700[^>]*>[\s\S]*?Proyecto borrador[\s\S]*?<span>draft<\/span>/);
  assert.match(html, /border-l-emerald-700[^>]*>[\s\S]*?Proyecto publicado[\s\S]*?<span>published<\/span>/);
});

test('projects let users assign valid parents to subagents and save the hierarchy', async () => {
  const agentItems = [
    { id: 'router', name: 'Router', role: 'router', is_draft: false },
    { id: 'type-1', name: 'Tipo 1', role: 'subagente_tipo_1', is_draft: false },
    { id: 'type-2', name: 'Tipo 2', role: 'subagente_tipo_2', is_draft: false },
  ];
  const assignedAgents = agentItems.map((item) => ({
    agent_id: item.id, prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {}, parent_agent_ids: [],
  }));
  const editor = projectEditor(false, [], { agentItems, assignedAgents });
  editor.tree();
  editor.form().name = 'Proyecto';

  let routerParent = findNode(editor.tree(), (item) => item.props?.['aria-label'] === 'Usar Router como agente padre');
  assert.ok(routerParent);
  routerParent.props.onChange({ currentTarget: { checked: true } });
  let type1Parent = findNode(editor.tree(), (item) => item.props?.['aria-label'] === 'Usar Tipo 1 como agente padre');
  assert.ok(type1Parent);
  type1Parent.props.onChange({ currentTarget: { checked: true } });

  findNode(editor.tree(), (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(Array.from(editor.saves[0][1].agents, (item) => Array.from(item.parent_agent_ids)),
    [[], ['router'], ['type-1']]);
});

test('incomplete hierarchies reach the repository so validation errors can be saved as drafts', async () => {
  const agentItems = [
    { id: 'router', name: 'Router', role: 'router', is_draft: false },
    { id: 'type-1', name: 'Tipo 1', role: 'subagente_tipo_1', is_draft: false },
  ];
  const type1 = { agent_id: 'type-1', prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {}, parent_agent_ids: [] };
  const standalone = projectEditor(false, [], {
    agentItems: [agentItems[1]], assignedAgents: [type1],
  });
  standalone.tree();
  standalone.form().name = 'Proyecto independiente';
  findNode(standalone.tree(), (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(standalone.saves.length, 1);
  assert.deepEqual(Array.from(standalone.saves[0][1].agents[0].parent_agent_ids), []);

  const withRouter = projectEditor(false, [], {
    agentItems, assignedAgents: [
      { ...type1, agent_id: 'router' },
      type1,
    ],
  });
  withRouter.tree();
  withRouter.form().name = 'Proyecto con router';
  findNode(withRouter.tree(), (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
  assert.equal(withRouter.saves.length, 1);
  assert.equal(withRouter.saves[0][1].is_draft, false);
});

for (const editing of [false, true]) {
  test(`project sections start collapsed when ${editing ? 'editing' : 'creating'}`, () => {
    const html = projectEditor(editing).html();
    const sections = [...html.matchAll(/<details([^>]*)>[\s\S]*?<summary[^>]*>(.*?)<\/summary>/g)];
    assert.deepEqual(sections.map((match) => match[2]), [
      'Datos generales', 'Agentes del proyecto', 'Prompts del proyecto', 'Skills del proyecto',
      'Proveedores IA del proyecto', 'MCP disponibles para este proyecto',
      'Agente de prueba · configuración en este proyecto',
    ]);
    assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
    assert.match(html, /required=""/);
    assert.match(html, /Prompt para este proyecto/);
    assert.match(html, /Los MCP son opcionales/);
  });
}

function findNode(node, predicate) {
  if (!node || typeof node !== 'object') return undefined;
  if (predicate(node)) return node;
  return React.Children.toArray(node.props?.children)
    .map((child) => findNode(child, predicate)).find(Boolean);
}

test('bulk project deletion reports failures and keeps failed selections', async () => {
  const project = { description: '', agents: [], prompt_ids: [], skill_ids: [], provider_kinds: [], allowed_mcp_ids: [] };
  const editor = projectEditor(false, [
    { ...project, id: 'one', name: 'Uno' }, { ...project, id: 'two', name: 'Dos' },
  ], { failId: 'two' });
  findNode(editor.tree(), (item) => item.props?.visibleIds)?.props.onChange(['one', 'two']);
  findNode(editor.tree(), (item) => item.props?.visibleIds)?.props.onDelete();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(editor.removed, ['one', 'two']);
  assert.deepEqual(Array.from(editor.selected()), ['two']);
  assert.match(editor.error(), /1 proyectos eliminados.*Dos: conflicto/);
});

test('bulk project deletion can be cancelled', async () => {
  const project = { id: 'one', name: 'Uno', description: '', agents: [], prompt_ids: [], skill_ids: [], provider_kinds: [], allowed_mcp_ids: [] };
  const editor = projectEditor(false, [project], { confirm: false });
  findNode(editor.tree(), (item) => item.props?.visibleIds)?.props.onChange(['one']);
  findNode(editor.tree(), (item) => item.props?.visibleIds)?.props.onDelete();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(editor.removed, []);
});

test('new projects can be saved as drafts and validate their name', async () => {
  const editor = projectEditor(false);
  let tree = editor.tree();
  assert.ok(findNode(tree, (item) => item.props?.children === 'Publicar'));
  const draft = findNode(tree, (item) => item.props?.children === 'Guardar como borrador');
  assert.equal(draft.props.disabled, false);
  draft.props.onClick({ currentTarget: { form: { reportValidity: () => false } } });
  assert.equal(editor.error(), 'Completa el nombre del proyecto.');
  assert.equal(editor.saves.length, 0);

  editor.form().name = 'Proyecto';
  tree = editor.tree();
  findNode(tree, (item) => item.props?.children === 'Guardar como borrador')
    .props.onClick({ currentTarget: { form: { reportValidity: () => true } } });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(editor.saves[0][0], null);
  assert.equal(editor.saves[0][1].is_draft, true);
});

for (const editing of [false, true]) {
  test(`submitting ${editing ? 'an existing' : 'a new'} project publishes directly`, async () => {
    const editor = projectEditor(editing);
    editor.tree();
    editor.form().name = 'Proyecto';
    const tree = editor.tree();
    assert.ok(findNode(tree, (item) => item.props?.children === 'Publicar'));
    assert.ok(findNode(tree, (item) => item.props?.children === 'Guardar como borrador'));
    findNode(tree, (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(editor.saves[0][0], editing ? 'project' : null);
    assert.equal(editor.saves[0][1].is_draft, false);
    assert.equal(editor.saves[0][1].allowed_mcp_ids.length, 0);
    assert.equal(Object.keys(editor.saves[0][1].mcp_tools_json).length, 0);
    if (editing) {
      assert.equal(editor.saves[0][1].expected_draft_revision, 0);
      assert.equal(editor.saves[0][1].expected_published_version, 1);
    }
  });
}

test('existing projects can still be saved as drafts', async () => {
  const editor = projectEditor(true);
  editor.tree();
  editor.form().name = 'Proyecto';
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar como borrador')
    .props.onClick({ currentTarget: { form: { reportValidity: () => true } } });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(editor.saves[0][0], 'project');
  assert.equal(editor.saves[0][1].is_draft, true);
  assert.equal(editor.saves[0][1].expected_published_version, 1);
});
