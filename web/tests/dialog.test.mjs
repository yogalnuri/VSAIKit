import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

const require = createRequire(import.meta.url);
const primitive = (tag) => ({ children, asChild, ...props }) => asChild
  ? React.cloneElement(children, props)
  : React.createElement(tag, props, children);
const source = readFileSync(new URL('../src/components/ui/dialog.tsx', import.meta.url), 'utf8');
const component = { exports: {} };
const modules = {
  'radix-ui': { Dialog: {
    Root: primitive('div'), Trigger: primitive('button'), Portal: ({ children }) => children,
    Overlay: primitive('div'), Content: primitive('div'), Close: primitive('button'),
    Title: primitive('h2'), Description: primitive('p'),
  } },
  '@/components/ui/button': { Button: ({ children, variant, size, ...props }) =>
    React.createElement('button', props, children) },
  'lucide-react': { XIcon: () => React.createElement('svg') },
};
runInNewContext(typescript.transpileModule(source, {
  compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX },
}).outputText, { exports: component.exports, require: (name) => modules[name] ?? require(name) });

const { DialogContent, DialogHeader, DialogTitle, DialogDescription } = component.exports;

test('dialog keeps title, description and close control in the sticky header', () => {
  const html = renderToStaticMarkup(React.createElement(DialogContent, null,
    React.createElement(DialogHeader, null,
      React.createElement(DialogTitle, null, 'Nuevo agente'),
      React.createElement(DialogDescription, null, 'Configuración')),
    React.createElement('form', null, 'Contenido')));
  const header = html.match(/<div data-slot="dialog-header"[^>]*>[\s\S]*?<\/div>/)?.[0];
  assert.ok(header);
  assert.match(header, /\bsticky\b/);
  assert.match(header, /\btop-0\b/);
  assert.match(header, /Nuevo agente/);
  assert.match(header, /Configuración/);
  assert.match(header, /data-slot="dialog-close"/);
  assert.match(html, /overflow-y-auto/);
  assert.match(html, /max-h-\[90vh\]/);
  assert.match(html, /\bpt-0\b/);
});

test('close control still works without a header and can be disabled', () => {
  const withoutHeader = renderToStaticMarkup(React.createElement(DialogContent, null, 'Contenido'));
  const withoutClose = renderToStaticMarkup(React.createElement(DialogContent, { showCloseButton: false },
    React.createElement(DialogHeader, null, 'Cabecera')));
  assert.match(withoutHeader, /data-slot="dialog-close"/);
  assert.doesNotMatch(withoutHeader, /\bpt-0\b/);
  assert.doesNotMatch(withoutClose, /data-slot="dialog-close"/);
});
