import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import * as React from 'react';
import typescript from 'typescript';

const require = createRequire(import.meta.url);
const component = { exports: {} };
runInNewContext(typescript.transpileModule(
  readFileSync(new URL('../src/components/bulk-selection.tsx', import.meta.url), 'utf8'),
  { compilerOptions: { module: typescript.ModuleKind.CommonJS, jsx: typescript.JsxEmit.ReactJSX,
    target: typescript.ScriptTarget.ES2022 } },
).outputText, { exports: component.exports, require: (name) =>
  name === '@/components/ui/button' ? { Button: () => null } : require(name) });

test('select all affects visible items without dropping hidden selections', () => {
  let selection;
  const render = (selected) => component.exports.BulkSelection({
    visibleIds: ['a', 'b'], selected, disabled: false, onChange: (value) => { selection = value; }, onDelete: () => {},
  });
  const checkbox = (tree) => React.Children.toArray(tree.props.children)[0].props.children[0];
  checkbox(render(['hidden', 'a'])).props.onChange();
  assert.deepEqual(Array.from(selection), ['hidden', 'a', 'b']);
  checkbox(render(selection)).props.onChange();
  assert.deepEqual(Array.from(selection), ['hidden']);
});
