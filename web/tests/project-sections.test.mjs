import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

function projectEditor(editing, projects = []) {
  const require = createRequire(import.meta.url);
  const component = { exports: {} };
  let stateIndex = 0;
  let form;
  let error = '';
  const saves = [];
  const assignment = { agent_id: 'agent', prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {} };
  const agent = { id: 'agent', name: 'Agente de prueba', is_draft: false, allowed_mcp_ids: [] };
  const wrapper = ({ children }) => React.createElement('div', null, children);
  const modules = {
    react: { ...React, useState: (initial) => {
      stateIndex += 1;
      if (stateIndex === 2) {
        form ??= { ...initial, agents: [assignment] };
        return [form, (next) => { form = typeof next === 'function' ? next(form) : next; }];
      }
      if (stateIndex === 3) return [editing ? 'project' : null, () => {}];
      if (stateIndex === 4) return [true, () => {}];
      if (stateIndex === 6) return [error, (next) => { error = next; }];
      if (editing && stateIndex === 13) return [0, () => {}];
      if (editing && stateIndex === 15) return [1, () => {}];
      return [initial, () => {}];
    } },
    'next/link': { default: wrapper },
    '@/components/services-context': { useServices: () => ({
      configuration: {}, projectConfiguration: { save: async (...args) => { saves.push(args); } },
    }) },
    '@/components/configuration-common': {
      Field: ({ label, children }) => React.createElement('label', null, label, children),
      Notice: wrapper,
      selectClass: '',
      useResource: ({ resource }) => ({ data: resource === 'agents' ? [agent] : resource === 'projects' ? projects : [], error: '', reload: () => {} }),
    },
    '@/components/mcp-tool-picker': { MCPToolPicker: () => React.createElement('div', null, 'Selector MCP') },
    '@/components/project-workflows': { ProjectWorkflows: wrapper },
    '@/components/publication-controls': { PublicationControls: wrapper },
    '@/components/publication-badge': { PublicationBadge: ({ state }) => React.createElement('span', null, state) },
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
  ).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name) });
  function tree() {
    stateIndex = 0;
    return component.exports.ProjectsPanel();
  }
  return { tree, html: () => renderToStaticMarkup(tree()), form: () => form, error: () => error, saves };
}

test('project cards distinguish drafts from published projects', () => {
  const project = { description: '', agents: [], prompt_ids: [], skill_ids: [], provider_kinds: [], allowed_mcp_ids: [] };
  const html = projectEditor(false, [
    { ...project, id: 'one', name: 'Proyecto borrador', is_draft: true },
    { ...project, id: 'two', name: 'Proyecto publicado', is_draft: false },
  ]).html();
  assert.match(html, /border-l-amber-700[^>]*>[\s\S]*?Proyecto borrador[\s\S]*?<span>draft<\/span>/);
  assert.match(html, /border-l-emerald-700[^>]*>[\s\S]*?Proyecto publicado[\s\S]*?<span>published<\/span>/);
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
