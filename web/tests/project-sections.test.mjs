import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

function renderProjectForm(editing) {
  const require = createRequire(import.meta.url);
  const component = { exports: {} };
  let stateIndex = 0;
  const assignment = { agent_id: 'agent', prompt_id: null, skill_ids: [], allowed_mcp_ids: [], mcp_tools_json: {} };
  const agent = { id: 'agent', name: 'Agente de prueba', is_draft: false, allowed_mcp_ids: [] };
  const wrapper = ({ children }) => React.createElement('div', null, children);
  const modules = {
    react: { ...React, useState: (initial) => {
      stateIndex += 1;
      if (stateIndex === 2) return [{ ...initial, agents: [assignment] }, () => {}];
      if (stateIndex === 3) return [editing ? 'project' : null, () => {}];
      if (stateIndex === 4) return [true, () => {}];
      return [initial, () => {}];
    } },
    'next/link': { default: wrapper },
    '@/components/services-context': { useServices: () => ({ configuration: {}, projectConfiguration: {} }) },
    '@/components/configuration-common': {
      Field: ({ label, children }) => React.createElement('label', null, label, children),
      Notice: wrapper,
      selectClass: '',
      useResource: ({ resource }) => ({ data: resource === 'agents' ? [agent] : [], error: '', reload: () => {} }),
    },
    '@/components/mcp-tool-picker': { MCPToolPicker: () => React.createElement('div', null, 'Selector MCP') },
    '@/components/project-workflows': { ProjectWorkflows: wrapper },
    '@/components/publication-controls': { PublicationControls: wrapper },
    '@/components/resource-combo': { ResourceCombo: ({ label }) => React.createElement('div', null, label) },
    '@/components/ui/badge': { Badge: wrapper },
    '@/components/ui/button': { Button: ({ children, type }) => React.createElement('button', { type }, children) },
    '@/components/ui/card': { Card: wrapper, CardContent: wrapper },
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
  return renderToStaticMarkup(React.createElement(component.exports.ProjectsPanel));
}

for (const editing of [false, true]) {
  test(`project sections start collapsed when ${editing ? 'editing' : 'creating'}`, () => {
    const html = renderProjectForm(editing);
    const sections = [...html.matchAll(/<details([^>]*)>[\s\S]*?<summary[^>]*>(.*?)<\/summary>/g)];
    assert.deepEqual(sections.map((match) => match[2]), [
      'Datos generales', 'Agentes del proyecto', 'Prompts del proyecto', 'Skills del proyecto',
      'Proveedores IA del proyecto', 'MCP disponibles para este proyecto',
      'Agente de prueba · configuración en este proyecto',
    ]);
    assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
    assert.match(html, /required=""/);
    assert.match(html, /Prompt para este proyecto/);
  });
}
