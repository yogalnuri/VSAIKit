import { readdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import ts from 'typescript';

const source = path.resolve('src');
const errors = [];
function files(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const name = path.join(dir, entry.name);
    return entry.isDirectory() ? files(name) : /\.tsx?$/.test(name) ? [name] : [];
  });
}
function layer(file) {
  return path.relative(source, file).split(path.sep)[0];
}
for (const file of files(source)) {
  const owner = layer(file);
  if (!['domain', 'application', 'components'].includes(owner)) continue;
  const tree = ts.createSourceFile(file, readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
  function inspect(node) {
    let target;
    if ((ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier && ts.isStringLiteral(node.moduleSpecifier)) target = node.moduleSpecifier.text;
    if (ts.isCallExpression(node) && (node.expression.kind === ts.SyntaxKind.ImportKeyword || (ts.isIdentifier(node.expression) && node.expression.text === 'require')) && node.arguments[0] && ts.isStringLiteral(node.arguments[0])) target = node.arguments[0].text;
    if (target) {
      const resolved = target.startsWith('@/') ? path.join(source, target.slice(2)) : target.startsWith('.') ? path.resolve(path.dirname(file), target) : null;
      const dependency = resolved && layer(resolved);
      if ((owner === 'domain' && dependency && dependency !== 'domain') ||
          (owner === 'application' && dependency && !['domain', 'application'].includes(dependency)) ||
          (['domain', 'application'].includes(owner) && !resolved) ||
          (owner === 'components' && dependency && ['infrastructure', 'composition'].includes(dependency)) ||
          (owner === 'components' && resolved && /[\\/]lib[\\/](configuration-api|playground-api|backend|session)(\.|$)/.test(resolved))) {
        errors.push(`${path.relative(source, file)}: forbidden import ${target}`);
      }
    }
    if (ts.isCallExpression(node) || ts.isNewExpression(node)) {
      const expression = node.expression;
      const name = ts.isIdentifier(expression) ? expression.text :
        ts.isPropertyAccessExpression(expression) && ts.isIdentifier(expression.expression) &&
        ['window', 'globalThis'].includes(expression.expression.text) ? expression.name.text : '';
      if (['fetch', 'EventSource', 'WebSocket'].includes(name)) {
        errors.push(`${path.relative(source, file)}: ${name} in ${owner}`);
      }
    }
    ts.forEachChild(node, inspect);
  }
  inspect(tree);
}
if (errors.length) { console.error(errors.join('\n')); process.exitCode = 1; }
else console.log('Web dependency boundaries verified.');
