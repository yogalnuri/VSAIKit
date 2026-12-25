import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import typescript from 'typescript';

function controls({ versions = [], error, statusError, initialStatus, kind = 'agents' } = {}) {
  const require = createRequire(import.meta.url);
  const component = { exports: {} };
  const badge = { exports: {} };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/components/publication-badge.tsx', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX } },
  ).outputText, { exports: badge.exports, require });
  const state = [];
  let index = 0;
  let effect;
  let status = initialStatus ?? { published_version: 1, draft_version: 2, draft_revision: 1 };
  let calls = 0;
  let published = 0;
  const getVersions = async () => {
    calls += 1;
    if (error) throw new Error(error);
    return versions;
  };
  const configuration = {
    publication: async () => {
      if (statusError) throw new Error(statusError);
      return status;
    },
    knowledgePublication: async () => status,
    publishedVersions: getVersions,
    knowledgePublishedVersions: getVersions,
    publish: async () => { status = { published_version: 2, draft_version: null, draft_revision: null }; },
  };
  const modules = {
    react: {
      ...React,
      useState: (initial) => {
        const slot = index++;
        if (!(slot in state)) state[slot] = initial;
        return [state[slot], (value) => { state[slot] = typeof value === 'function' ? value(state[slot]) : value; }];
      },
      useEffect: (callback) => { effect ??= callback; },
    },
    '@/application/configuration': { message: (reason) => reason.message },
    '@/components/configuration-common': { Notice: ({ error: value }) => value && React.createElement('div', null, value) },
    '@/components/publication-badge': badge.exports,
    '@/components/services-context': { useServices: () => ({ configuration }) },
    '@/components/ui/button': { Button: ({ children, variant, ...props }) => React.createElement('button', props, children) },
  };
  runInNewContext(typescript.transpileModule(
    readFileSync(new URL('../src/components/publication-controls.tsx', import.meta.url), 'utf8'),
    { compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX } },
  ).outputText, {
    exports: component.exports,
    require: (name) => modules[name] ?? require(name),
    window: { confirm: () => true },
  });
  function tree() {
    index = 0;
    return component.exports.PublicationControls({
      kind, id: 'resource', scope: {}, onPublished: () => { published += 1; },
    });
  }
  tree();
  effect();
  return {
    tree,
    html: () => renderToStaticMarkup(tree()),
    calls: () => calls,
    published: () => published,
  };
}

function findNode(node, predicate) {
  if (!node || typeof node !== 'object') return undefined;
  if (predicate(node)) return node;
  return React.Children.toArray(node.props?.children)
    .map((child) => findNode(child, predicate)).find(Boolean);
}

const settle = () => new Promise((resolve) => setImmediate(resolve));
const toggle = (editor) => findNode(editor.tree(), (item) => item.props?.role === 'switch');

for (const { name, status, expected, missing } of [
  { name: 'only a draft', status: { published_version: null, draft_version: 1, draft_revision: 1 },
    expected: ['Sin versión publicada', 'Borrador: v1', 'bg-amber-100'], missing: ['bg-emerald-100'] },
  { name: 'only a publication', status: { published_version: 1, draft_version: null, draft_revision: null },
    expected: ['Versión activa: v1', 'bg-emerald-100'], missing: ['Borrador:', 'bg-amber-100'] },
  { name: 'a publication and a pending draft', status: { published_version: 1, draft_version: 2, draft_revision: 1 },
    expected: ['Versión activa: v1', 'Borrador pendiente: v2', 'bg-emerald-100', 'bg-amber-100'], missing: [] },
]) {
  test(`publication status distinguishes ${name}`, async () => {
    const editor = controls({ initialStatus: status });
    await settle();
    const html = editor.html();
    for (const text of expected) assert.ok(html.includes(text), text);
    for (const text of missing) assert.ok(!html.includes(text), text);
  });
}

test('publication status does not invent versions while loading or on error', async () => {
  const editor = controls({ statusError: 'Error de publicación' });
  assert.doesNotMatch(editor.html(), /Versión activa:|Borrador:/);
  await settle();
  assert.match(editor.html(), /Error de publicación/);
  assert.doesNotMatch(editor.html(), /Versión activa:|Borrador:/);
});

test('history switch loads, hides and reloads published versions', async () => {
  const editor = controls({ versions: [{ version: 1, published_at: '2025-01-01T00:00:00Z' }] });
  await settle();
  assert.equal(toggle(editor).props['aria-checked'], false);
  toggle(editor).props.onClick();
  await settle();
  assert.equal(toggle(editor).props['aria-checked'], true);
  assert.match(editor.html(), /v1 · .* · Activa/);
  toggle(editor).props.onClick();
  assert.equal(toggle(editor).props['aria-checked'], false);
  assert.doesNotMatch(editor.html(), / · Activa/);
  toggle(editor).props.onClick();
  await settle();
  assert.equal(editor.calls(), 2);
  assert.equal(toggle(editor).props['aria-checked'], true);
});

test('knowledge history can show and hide an empty list', async () => {
  const editor = controls({ kind: 'knowledge' });
  await settle();
  toggle(editor).props.onClick();
  await settle();
  assert.equal(toggle(editor).props['aria-checked'], true);
  assert.match(editor.html(), /No hay publicaciones/);
  toggle(editor).props.onClick();
  assert.doesNotMatch(editor.html(), /No hay publicaciones/);
});

test('history errors are visible and leave the switch off', async () => {
  const editor = controls({ error: 'Error de historial' });
  await settle();
  toggle(editor).props.onClick();
  await settle();
  assert.equal(toggle(editor).props['aria-checked'], false);
  assert.match(editor.html(), /Error de historial/);
});

test('publishing closes the history and refreshes the active version', async () => {
  const editor = controls();
  await settle();
  toggle(editor).props.onClick();
  await settle();
  findNode(editor.tree(), (item) => item.props?.children?.includes?.('Publicar v'))
    .props.onClick();
  await settle();
  assert.equal(toggle(editor).props['aria-checked'], false);
  assert.match(editor.html(), /Versión activa: v2/);
  assert.doesNotMatch(editor.html(), /Borrador(?: pendiente)?:|bg-amber-100/);
  assert.equal(editor.published(), 1);
});
