import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import typescript from 'typescript';

const require = createRequire(import.meta.url);
const commonApp = load('../src/application/configuration.ts');
const wrapper = ({ children }) => React.createElement('div', null, children);
const button = { Button: ({ children, variant, size, ...props }) => React.createElement('button', props, children) };
const common = {
  Field: ({ children }) => React.createElement('label', null, children),
  Notice: wrapper, selectClass: '',
  useResource: () => ({ data: [], error: '', reload: async () => {} }),
};

function load(path, modules = {}, globals = {}) {
  const component = { exports: {} };
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  runInNewContext(typescript.transpileModule(source, {
    compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX },
  }).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name), ...globals });
  return component.exports;
}

function findNode(node, predicate) {
  if (!node || typeof node !== 'object') return undefined;
  if (predicate(node)) return node;
  return React.Children.toArray(node.props?.children)
    .map((child) => findNode(child, predicate)).find(Boolean);
}

function hooks(initialValues = {}) {
  const values = [];
  let index = 0;
  return {
    react: {
      ...React, useEffect: () => {},
      useState: (initial) => {
        const slot = index++;
        if (!(slot in values)) values[slot] = slot in initialValues ? initialValues[slot] : initial;
        return [values[slot], (value) => {
          values[slot] = typeof value === 'function' ? value(values[slot]) : value;
        }];
      },
    },
    reset: () => { index = 0; },
    values,
  };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
const formEvent = { currentTarget: { form: { reportValidity: () => true } } };
const ui = {
  '@/components/configuration-common': common,
  '@/components/ui/button': button,
  '@/components/ui/card': { Card: wrapper, CardContent: wrapper },
  '@/components/ui/dialog': {
    Dialog: ({ open, children }) => open ? children : null,
    DialogContent: wrapper, DialogDescription: wrapper, DialogHeader: wrapper, DialogTitle: wrapper,
  },
  '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
  '@/components/ui/textarea': { Textarea: (props) => React.createElement('textarea', props) },
  '@/components/publication-controls': { PublicationControls: wrapper },
  '@/application/configuration': commonApp,
};

function mcpEditor(editing) {
  const state = hooks({
    0: { name: 'Servidor', description: '', deployment_type: 'local', registry_id: null,
      transport_type: 'stdio', command_or_url: 'mcp', args: '[]', tools: '[]', env: [], headers: [], is_active: false },
    1: editing ? { id: 'mcp', env_vars_json: {}, headers_json: {} } : null,
    2: true,
    11: editing ? 0 : undefined,
    13: editing ? 1 : undefined,
  });
  const saves = [];
  const component = load('../src/components/mcp-panel.tsx', {
    ...ui, react: state.react,
    '@/components/services-context': { useServices: () => ({
      configuration: { saveMCP: async (...args) => { saves.push(args); } },
    }) },
    '@/components/mcp-catalog-panel': { MCPCatalogPanel: wrapper },
    '@/components/ui/badge': { Badge: wrapper },
    '@/components/ui/table': { Table: wrapper, TableBody: wrapper, TableCell: wrapper, TableHead: wrapper, TableHeader: wrapper, TableRow: wrapper },
  });
  return {
    tree: () => { state.reset(); return component.MCPPanel({ role: 'administrator' }); },
    state: state.values, saves,
  };
}

for (const editing of [false, true]) {
  for (const draft of [false, true]) {
    test(`MCP ${editing ? 'edit' : 'creation'} ${draft ? 'saves a draft' : 'publishes directly'}`, async () => {
      const editor = mcpEditor(editing);
      const tree = editor.tree();
      if (draft) findNode(tree, (item) => item.props?.children === 'Guardar como borrador').props.onClick(formEvent);
      else findNode(tree, (item) => item.type === 'form').props.onSubmit({ preventDefault() {} });
      await settle();
      assert.equal(editor.saves[0][0], editing ? 'mcp' : undefined);
      assert.equal(editor.saves[0][1].is_draft, draft);
      if (editing) {
        assert.equal(editor.saves[0][1].expected_draft_revision, 0);
        assert.equal(editor.saves[0][1].expected_published_version, 1);
      }
    });
  }
}

test('MCP draft rejects a blank command', async () => {
  const editor = mcpEditor(false);
  editor.tree();
  editor.state[0].command_or_url = ' ';
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar como borrador').props.onClick(formEvent);
  await settle();
  assert.equal(editor.saves.length, 0);
  assert.match(editor.state[4], /nombre y el comando/);
});

function workflowEditor({ conflict = false, rejectPublish = false, confirm = true } = {}) {
  const workflow = { name: 'Flujo', router_agent_id: 'agent', initial_step_id: 'step',
    steps: [{ id: 'step', name: 'Paso', instructions: '', agent_ids: ['agent'], transitions: [] }] };
  const saved = { ...workflow, id: 'workflow', project_id: 'project', version: 1 };
  const state = hooks({ 0: [], 2: workflow });
  const events = [];
  let revision = null;
  let publicationAttempts = 0;
  const component = load('../src/components/project-workflows.tsx', {
    ...ui, react: state.react,
    '@/components/resource-combo': { ResourceCombo: wrapper },
    '@/components/services-context': { useServices: () => ({
      projectConfiguration: {
        saveWorkflow: async (...args) => {
          events.push(['save', ...args]);
          revision = (revision ?? 0) + (conflict ? 2 : 1);
          return { ...saved, version: revision };
        },
        workflows: async () => [saved],
      },
      configuration: {
        publication: async () => ({ published_version: 1, draft_version: revision === null ? null : 2, draft_revision: revision }),
        publish: async (...args) => {
          events.push(['publish', ...args]);
          if (rejectPublish && publicationAttempts++ === 0) throw new Error('conflicto');
        },
      },
    }) },
  }, { window: { confirm: () => confirm } });
  return {
    tree: () => { state.reset(); return component.ProjectWorkflows({
      project: { id: 'project', name: 'Proyecto', agents: [{ agent_id: 'agent' }] },
      agentName: () => 'Agente', onClose: () => {},
    }); },
    events, state: state.values,
  };
}

test('workflow can publish the complete project after confirmation', async () => {
  const editor = workflowEditor();
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar y publicar proyecto').props.onClick(formEvent);
  await settle();
  assert.deepEqual(editor.events.map((event) => event[0]), ['save', 'publish']);
  assert.deepEqual(editor.events[1].slice(1), ['projects', 'project', 1]);
});

test('workflow publication detects concurrent drafts and keeps the saved workflow for retry', async () => {
  const editor = workflowEditor({ conflict: true });
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar y publicar proyecto').props.onClick(formEvent);
  await settle();
  assert.deepEqual(editor.events.map((event) => event[0]), ['save']);
  assert.match(editor.state[4], /guardado en borrador.*ha cambiado/);
  assert.equal(editor.state[1].id, 'workflow');
});

test('workflow can retry after publication fails without creating a duplicate', async () => {
  const editor = workflowEditor({ rejectPublish: true });
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar y publicar proyecto').props.onClick(formEvent);
  await settle();
  assert.match(editor.state[4], /Flujo guardado en borrador, pero no se pudo publicar/);
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar y publicar proyecto').props.onClick(formEvent);
  await settle();
  assert.deepEqual(editor.events.map((event) => event[0]), ['save', 'publish', 'save', 'publish']);
  assert.equal(editor.events[2][3].id, 'workflow');
  assert.equal(editor.events[2][3].version, 1);
  assert.equal(editor.events[3][3], 2);
});

test('workflow publication can be cancelled without saving', async () => {
  const editor = workflowEditor({ confirm: false });
  findNode(editor.tree(), (item) => item.props?.children === 'Guardar y publicar proyecto').props.onClick(formEvent);
  await settle();
  assert.equal(editor.events.length, 0);
});

function knowledgeEditor({ conflict = false, rejectPublish = false, confirm = true } = {}) {
  const state = hooks({ 3: { name: 'documento.txt', size: 12 } });
  const events = [];
  let revision = null;
  const component = load('../src/components/knowledge-panel.tsx', {
    ...ui, react: state.react,
    '@/components/services-context': { useServices: () => ({
      knowledge: { ingest: async () => { events.push('ingest'); revision = conflict ? 2 : 1; return { source_name: 'documento.txt', chunks_created: 1 }; } },
      configuration: {
        knowledgePublication: async () => ({ published_version: null, draft_version: revision === null ? null : 1, draft_revision: revision }),
        publishKnowledge: async () => { events.push('publish'); if (rejectPublish) throw new Error('conflicto'); },
      },
    }) },
  }, { window: { confirm: () => confirm } });
  return {
    tree: () => { state.reset(); return component.KnowledgePanel({ role: 'administrator' }); },
    state: state.values, events,
  };
}

test('document can publish the entire corpus after confirmation', async () => {
  const editor = knowledgeEditor();
  findNode(editor.tree(), (item) => item.props?.children === 'Ingerir y publicar corpus').props.onClick(formEvent);
  await settle();
  assert.deepEqual(editor.events, ['ingest', 'publish']);
  assert.match(editor.state[9], /publicado en el corpus/);
});

for (const options of [{ conflict: true }, { rejectPublish: true }]) {
  test(`failed corpus publication retains the ingested draft (${Object.keys(options)[0]})`, async () => {
    const editor = knowledgeEditor(options);
    findNode(editor.tree(), (item) => item.props?.children === 'Ingerir y publicar corpus').props.onClick(formEvent);
    await settle();
    assert.match(editor.state[8], /Documento guardado en borrador, pero no se pudo publicar/);
    assert.equal(editor.state[3], null);
    if (options.conflict) assert.deepEqual(editor.events, ['ingest']);
  });
}

test('corpus publication can be cancelled without ingesting', async () => {
  const editor = knowledgeEditor({ confirm: false });
  findNode(editor.tree(), (item) => item.props?.children === 'Ingerir y publicar corpus').props.onClick(formEvent);
  await settle();
  assert.equal(editor.events.length, 0);
});
