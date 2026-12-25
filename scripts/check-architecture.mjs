import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
// TypeScript is installed in vscode-extension, not at the repository root.
const ts = createRequire(path.join(root, 'vscode-extension', 'package.json'))('typescript');
const projects = ['backend/web', 'mobile-app', 'vscode-extension'];
const networkCalls = new Set(['fetch', 'EventSource', 'WebSocket', 'XMLHttpRequest']);
const networkModules = /^(?:axios(?:\/|$)|ky(?:\/|$)|got(?:\/|$)|node:(?:http|https|net)|genkit(?:\/|$)|@modelcontextprotocol\/)/;

function sources(directory) {
  if (!fs.existsSync(directory)) return [];
  return fs.readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const file = path.join(directory, entry.name);
    return entry.isDirectory() ? sources(file) : /\.tsx?$/.test(entry.name) ? [file] : [];
  });
}

function layerOf(project, file) {
  const relative = path.relative(path.join(root, project, 'src'), file).split(path.sep);
  if (relative[0] === 'extension.ts' || relative[0] === 'composition') return 'composition';
  if (relative[0] === 'components') return 'presentation';
  if (['providers', 'actions', 'context', 'lib'].includes(relative[0])) return 'infrastructure';
  return relative[0];
}

function configFor(project) {
  const file = path.join(root, project, 'tsconfig.json');
  const result = ts.readConfigFile(file, ts.sys.readFile);
  if (result.error) throw new Error(ts.flattenDiagnosticMessageText(result.error.messageText, '\n'));
  return ts.parseJsonConfigFileContent(result.config, ts.sys, path.dirname(file)).options;
}

function dependencyLayer(project, file, dependency, config) {
  const resolved = ts.resolveModuleName(dependency, file, config, ts.sys).resolvedModule?.resolvedFileName;
  if (resolved && !resolved.includes(`${path.sep}node_modules${path.sep}`)) return layerOf(project, resolved);
  if (dependency.startsWith('@/')) return layerOf(project, path.join(root, project, 'src', dependency.slice(2)));
  if (/^@(domain|application|infrastructure|presentation|shared)\//.test(dependency)) return dependency.split('/')[0].slice(1);
  if (dependency.startsWith('.')) return layerOf(project, path.resolve(path.dirname(file), dependency));
  return null;
}

function checkSource(project, file, text, config) {
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const layer = layerOf(project, file);
  const core = ['domain', 'application', 'shared'].includes(layer);
  const errors = [];
  const add = (node, reason) => errors.push({
    file: path.relative(root, file),
    line: source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1,
    reason,
  });
  function dependency(node, name) {
    const target = dependencyLayer(project, file, name, config);
    const allowed = ['shared', ...(layer !== 'shared' ? ['domain'] : []), ...(layer === 'application' ? ['application'] : [])];
    if (core && (!target || !allowed.includes(target))) add(node, `${layer} depends on outer module ${name}`);
    if (layer === 'infrastructure' && ['presentation', 'composition'].includes(target)) {
      add(node, `infrastructure depends on ${target}: ${name}`);
    }
    if (layer === 'presentation' && (['infrastructure', 'composition', 'app'].includes(target) || networkModules.test(name))) {
      add(node, `presentation imports concrete adapter/composition: ${name}`);
    }
  }
  function visit(node) {
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
        node.moduleSpecifier && ts.isStringLiteral(node.moduleSpecifier)) {
      dependency(node, node.moduleSpecifier.text);
    }
    if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument) &&
        ts.isStringLiteral(node.argument.literal)) {
      dependency(node, node.argument.literal.text);
    }
    if (ts.isCallExpression(node) && node.arguments.length && ts.isStringLiteral(node.arguments[0]) &&
        (node.expression.kind === ts.SyntaxKind.ImportKeyword ||
          (ts.isIdentifier(node.expression) && node.expression.text === 'require'))) {
      dependency(node, node.arguments[0].text);
    }
    if ((core || layer === 'presentation') && (ts.isCallExpression(node) || ts.isNewExpression(node))) {
      const expression = node.expression;
      const name = ts.isIdentifier(expression) ? expression.text :
        ts.isPropertyAccessExpression(expression) && ['window', 'globalThis'].includes(expression.expression.getText(source)) ?
          expression.name.text : '';
      if (networkCalls.has(name)) add(node, `${layer} performs network IO directly: ${name}`);
    }
    ts.forEachChild(node, visit);
  }
  visit(source);
  return errors;
}

if (process.argv.includes('--self-test')) {
  const project = 'backend/web';
  const config = configFor(project);
  const application = path.join(root, project, 'src', 'application', 'fixture.ts');
  assert.equal(checkSource(project, application, "import type { Project } from '@/domain/projects';", config).length, 0);
  assert.ok(checkSource(project, application, "import { api } from '@/infrastructure/http';", config).length);
  assert.ok(checkSource(project, application, 'fetch("/api");', config).length);
  assert.ok(checkSource(project, application, 'const sdk = import("next/headers");', config).length);
  assert.ok(checkSource(project, application, 'type Context = import("vscode").ExtensionContext;', config).length);
  assert.ok(checkSource(project, path.join(root, project, 'src', 'components', 'fixture.tsx'),
    "import { api } from '@/lib/configuration-api';", config).length);
  assert.ok(checkSource(project, path.join(root, project, 'src', 'components', 'fixture.tsx'),
    'import axios from "axios";', config).length);
  console.log('TypeScript architecture checker self-check passed');
}

const errors = [];
let count = 0;
for (const project of projects) {
  const config = configFor(project);
  for (const file of sources(path.join(root, project, 'src')).filter((file) => !file.includes(`${path.sep}tests${path.sep}`))) {
    count++;
    errors.push(...checkSource(project, file, fs.readFileSync(file, 'utf8'), config));
  }
}
console.log(`TypeScript architecture: ${count} modules checked, ${errors.length} violations`);
for (const error of errors.slice(0, 100)) console.error(`${error.file}:${error.line}: ${error.reason}`);
if (errors.length > 100) console.error(`${errors.length - 100} additional violations; all were included in the failure count`);
process.exitCode = errors.length ? 1 : 0;
