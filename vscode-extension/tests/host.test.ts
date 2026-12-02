import { strict as assert } from 'node:assert';
import { execFileSync } from 'node:child_process';
import { createServer } from 'node:http';
import { AddressInfo } from 'node:net';
import * as fs from 'node:fs/promises';
import * as path from 'node:path';
import * as vscode from 'vscode';
import { EditorActions } from '../src/actions/editorActions';
import { collectWorkspaceContext } from '../src/context/workspaceCollector';
import { BackendProvider } from '../src/providers/backendProvider';
import { parsePatches } from '../src/domain/types';

export async function run(): Promise<void> {
  const root = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
  assert.ok(root, 'Se necesita un workspace sintético.');
  const file = path.join(root, 'sample.txt');
  await fs.writeFile(file, 'old\n', 'utf8');
  execFileSync('git', ['init', '-q'], { cwd: root });
  execFileSync('git', ['add', '--', 'sample.txt'], { cwd: root });
  await fs.writeFile(file, 'old\nchanged\n', 'utf8');

  const extension = vscode.extensions.getExtension('tfm-local.ai-delivery-control-plane');
  assert.ok(extension, 'La extensión debe estar instalada.');
  await extension.activate();
  const commands = await vscode.commands.getCommands(true);
  for (const command of ['tfmAgents.analyzeSelection', 'tfmAgents.solveIssue', 'tfmAgents.acceptPatch']) {
    assert.ok(commands.includes(command), `Falta ${command}`);
  }
  await vscode.commands.executeCommand('tfmAgents.sidebar.focus');
  const document = await vscode.workspace.openTextDocument(file);
  const active = await vscode.window.showTextDocument(document);
  active.selection = new vscode.Selection(0, 0, 0, 3);
  const diagnostics = vscode.languages.createDiagnosticCollection('synthetic');
  diagnostics.set(document.uri, [
    new vscode.Diagnostic(new vscode.Range(0, 0, 0, 3), 'Synthetic warning', vscode.DiagnosticSeverity.Warning),
  ]);
  const context = await collectWorkspaceContext();
  assert.equal(context.active_file, 'sample.txt');
  assert.equal(context.selection, 'old');
  assert.ok(context.git_diff.includes('+changed'));
  assert.ok(context.diagnostics.some((entry) => entry.message === 'Synthetic warning'));

  const editor = new EditorActions();
  const disposable = vscode.workspace.registerTextDocumentContentProvider('tfm-proposed', editor);
  const server = createServer((request, response) => {
    response.writeHead(200, { 'Content-Type': 'text/event-stream' });
    if (request.url === '/api/v1/executions/stream') {
      response.end('event: approval_required\ndata: {"event":"approval_required","execution_id":"synthetic"}\n\n');
    } else {
      const output = { explanation: 'Synthetic', unit_tests_code: '', file_patches: [
        { file_path: 'sample.txt', search_block: 'old', replace_block: 'new', is_new_file: false },
      ] };
      response.end(`event: node_completed\ndata: ${JSON.stringify({ event: 'node_completed', node: 'developer', output })}\n\nevent: workflow_completed\ndata: {"event":"workflow_completed"}\n\n`);
    }
  });
  await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', resolve));
  const provider = new BackendProvider(`http://127.0.0.1:${(server.address() as AddressInfo).port}`, 'synthetic');
  let output: unknown;
  try {
    await provider.start('synthetic ticket', context, async () => {});
    await provider.approve('synthetic', true, '', async (event) => {
      if (event.node === 'developer') output = event.output;
    });
  } finally {
    await new Promise<void>((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
  }
  const patch = parsePatches(output)[0];
  await editor.preview(patch, root);
  await editor.accept();
  assert.equal(await fs.readFile(file, 'utf8'), 'new\nchanged\n');

  await editor.preview({ ...patch, search_block: 'new', replace_block: 'other' }, root);
  const edit = new vscode.WorkspaceEdit();
  edit.insert(document.uri, new vscode.Position(0, 0), 'changed ');
  assert.equal(await vscode.workspace.applyEdit(edit), true);
  await assert.rejects(() => editor.accept(), /cambió desde la revisión/);
  diagnostics.dispose();
  disposable.dispose();
  console.log('TFM_HOST_TEST_PASS: activation, context, SSE approval, diff, persistence and stale-patch protection');
}
