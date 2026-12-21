import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

const require = createRequire(import.meta.url);
function load(path, modules = {}) {
  const component = { exports: {} };
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  runInNewContext(typescript.transpileModule(source, {
    compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX },
  }).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name) });
  return component.exports;
}

test('skill template sections start collapsed and do not render old fields', () => {
  const domain = load('../src/domain/skill-template.ts');
  const component = load('../src/components/skill-template-fields.tsx', {
    '@/domain/skill-template': domain,
    '@/components/configuration-common': {
      Field: ({ label, children }) => React.createElement('label', null, label, children),
    },
    '@/components/ui/textarea': { Textarea: (props) => React.createElement('textarea', props) },
  });
  const html = renderToStaticMarkup(React.createElement(component.SkillTemplateFields, {
    value: { ...domain.emptySkillSections, legacy_instructions: 'old text', legacy_metadata: 'old metadata' },
    onChange: () => {},
  }));
  const sections = [...html.matchAll(/<details([^>]*)>[\s\S]*?<summary[^>]*>(.*?)<\/summary>/g)];
  assert.deepEqual(sections.map((match) => match[2]), [
    '1. Cuándo activar esta Skill', '2. Recursos incluidos en esta carpeta',
    '3. Procedimiento Paso a Paso', '4. Criterios de Calidad',
  ]);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  const procedure = html.match(/<details[^>]*><summary[^>]*>3\. Procedimiento Paso a Paso<\/summary>[\s\S]*?<\/details>/)[0];
  assert.deepEqual([...procedure.matchAll(/<label>(\d+)\. /g)].map((match) => Number(match[1])),
    [1, 2, 3, 4, 5, 6, 7]);
  assert.doesNotMatch(html, /old text|old metadata|Contenido anterior conservado/);
});

test('skill editor groups general data, files and MCP into collapsible sections', () => {
  const domain = load('../src/domain/skill-template.ts');
  const wrapper = ({ children }) => React.createElement('div', null, children);
  const common = {
    Field: ({ label, children }) => React.createElement('label', null, label, children),
    Notice: wrapper,
    selectClass: '',
    useResource: () => ({ data: [], error: '', reload: () => {} }),
  };
  const fields = load('../src/components/skill-template-fields.tsx', {
    '@/domain/skill-template': domain,
    '@/components/configuration-common': common,
    '@/components/ui/textarea': { Textarea: (props) => React.createElement('textarea', props) },
  });
  let stateIndex = 0;
  const component = load('../src/components/resource-panel.tsx', {
    react: { ...React, useState: (initial) => {
      stateIndex += 1;
      return [stateIndex === 4 ? true : typeof initial === 'function' ? initial() : initial, () => {}];
    } },
    '@/components/services-context': { useServices: () => ({ configuration: {} }) },
    '@/components/configuration-common': common,
    '@/components/ui/button': { Button: ({ children, type }) => React.createElement('button', { type }, children) },
    '@/components/ui/card': { Card: wrapper, CardContent: wrapper },
    '@/components/ui/dialog': {
      Dialog: ({ open, children }) => open ? children : null,
      DialogContent: wrapper, DialogDescription: wrapper, DialogHeader: wrapper, DialogTitle: wrapper,
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/components/ui/textarea': { Textarea: (props) => React.createElement('textarea', props) },
    '@/application/configuration': { message: String },
    '@/components/agent-template-fields': { AgentTemplateFields: wrapper },
    '@/domain/agent-template': { agentTemplateSections: [], emptyAgentSections: {} },
    '@/components/resource-version-history': { ResourceVersionHistory: wrapper },
    '@/components/prompt-template-fields': { PromptTemplateFields: wrapper },
    '@/domain/prompt-template': { emptyPromptSections: {} },
    '@/components/skill-template-fields': fields,
    '@/domain/skill-template': domain,
    '@/application/skills': { parseSkillFiles: JSON.parse },
    '@/components/mcp-tool-picker': { MCPToolPicker: () => React.createElement('div', null, 'Selector MCP') },
    '@/components/publication-controls': { PublicationControls: wrapper },
    '@/components/publication-badge': { PublicationBadge: wrapper },
    '@/components/bulk-selection': { BulkSelection: () => null },
    '@/application/bulk-delete': { deleteMultiple: () => {} },
    '@/application/publication-save': load('../src/application/publication-save.ts'),
  });
  const html = renderToStaticMarkup(React.createElement(component.ResourcePanel, {
    kind: 'skills', role: 'administrator',
  }));
  const sections = [...html.matchAll(/<details([^>]*)>[\s\S]*?<summary[^>]*>(.*?)<\/summary>/g)];
  assert.deepEqual(sections.map((match) => match[2]), [
    'Datos generales', '1. Cuándo activar esta Skill', '2. Recursos incluidos en esta carpeta',
    '3. Procedimiento Paso a Paso', '4. Criterios de Calidad', 'Archivos y publicación', 'Requisitos MCP',
  ]);
  assert.ok(sections.every((match) => !/\bopen\b/.test(match[1])));
  assert.match(html, /Archivo principal/);
  assert.match(html, /Selector MCP/);
});
