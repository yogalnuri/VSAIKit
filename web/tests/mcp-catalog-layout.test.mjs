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

function renderCatalog(role, isAvailable = true) {
  const server = {
    id: 'mcp-1', title: 'Servidor de prueba', registry_name: 'proveedor/servidor',
    is_available: isAvailable, packages: [{ registryType: 'npm', identifier: 'package' }],
    remotes: [], version: '1', description: 'Descripción',
  };
  const wrapper = ({ children, ...props }) => React.createElement('div', props, children);
  const panel = load('../src/components/mcp-catalog-panel.tsx', {
    react: { ...React, useState: (initial) => [initial, () => {}] },
    '@/components/services-context': { useServices: () => ({ configuration: {} }) },
    '@/components/configuration-common': {
      Notice: wrapper, selectClass: '',
      useResource: (query) => ({ data: query?.kind === 'mcp-page'
        ? { kind: 'local', query: '', page: 1, page_size: 25, total: 1, items: [server] }
        : {}, error: '', reload: () => {} }),
    },
    '@/components/ui/badge': { Badge: wrapper },
    '@/components/ui/button': { Button: ({ children, variant, size, ...props }) =>
      React.createElement('button', props, children) },
    '@/components/ui/card': load('../src/components/ui/card.tsx'),
    '@/components/ui/table': load('../src/components/ui/table.tsx'),
    '@/components/ui/dialog': {
      Dialog: () => null, DialogContent: wrapper, DialogDescription: wrapper,
      DialogHeader: wrapper, DialogTitle: wrapper,
    },
    '@/components/ui/input': { Input: (props) => React.createElement('input', props) },
    '@/application/configuration': { message: String },
  });
  return renderToStaticMarkup(React.createElement(panel.MCPCatalogPanel, {
    role, disabled: false, selected: 'local', onSelect: () => {}, onConfigure: () => {},
    query: '', onQueryChange: () => {},
  }));
}

test('catalog keeps its action buttons in the visible sticky column', () => {
  const html = renderCatalog('administrator');
  const header = html.match(/<th[^>]*>Acciones<\/th>/)?.[0];
  const cell = html.match(/<td[^>]*><div class="flex flex-col gap-2"><button[^>]*>Información<\/button><button[^>]*>Configurar<\/button><\/div><\/td>/)?.[0];
  assert.ok(header);
  assert.ok(cell);
  for (const item of [header, cell]) {
    assert.match(item, /\bsticky\b/);
    assert.match(item, /\bright-0\b/);
    assert.match(item, /\bbg-card\b/);
  }
  assert.match(html, /data-slot="table-container" class="[^"]*overflow-x-auto/);
});

test('configuration permissions and availability are unchanged', () => {
  assert.doesNotMatch(renderCatalog('developer'), />Configurar<\/button>/);
  assert.match(renderCatalog('administrator', false), /<button[^>]*disabled=""[^>]*>Configurar<\/button>/);
});
