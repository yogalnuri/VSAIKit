import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import * as vscode from 'vscode';
import { WorkspaceContext } from '../domain/types';

const execFileAsync = promisify(execFile);
const MAX_FILE = 50000;
const MAX_DIFF = 100000;

export async function collectWorkspaceContext(): Promise<WorkspaceContext> {
  const editor = vscode.window.activeTextEditor;
  const folder = editor
    ? vscode.workspace.getWorkspaceFolder(editor.document.uri)
    : vscode.workspace.workspaceFolders?.[0];
  if (!folder || folder.uri.scheme !== 'file') {
    throw new Error('Abre un archivo en un workspace local para recopilar el contexto.');
  }
  const warnings: string[] = [];
  const clip = (value: string, limit: number, label: string): string => {
    if (value.length > limit) warnings.push(`${label} se ha truncado a ${limit} caracteres.`);
    return value.slice(0, limit);
  };
  let diff = '';
  try {
    const result = await execFileAsync('git', ['diff', '--no-ext-diff', '--no-textconv', '--'], {
      cwd: folder.uri.fsPath, timeout: 10000, maxBuffer: 1024 * 1024,
      windowsHide: true,
    });
    diff = clip(result.stdout, MAX_DIFF, 'El diff');
  } catch (error) {
    warnings.push(`No se pudo obtener git diff: ${error instanceof Error ? error.message : 'error desconocido'}`);
  }
  const diagnostics = vscode.languages.getDiagnostics()
    .filter(([uri]) => vscode.workspace.getWorkspaceFolder(uri)?.uri.toString() === folder.uri.toString())
    .flatMap(([uri, entries]) => entries
      .filter((entry) => entry.severity === vscode.DiagnosticSeverity.Error ||
        entry.severity === vscode.DiagnosticSeverity.Warning)
      .map((entry) => ({
        file: vscode.workspace.asRelativePath(uri, false),
        line: entry.range.start.line + 1,
        severity: entry.severity === vscode.DiagnosticSeverity.Error ? 'error' : 'warning',
        message: entry.message.slice(0, 1000),
      })));
  if (diagnostics.length > 200) warnings.push('Los diagnósticos se han limitado a 200.');
  return {
    workspace: folder.name,
    active_file: editor ? vscode.workspace.asRelativePath(editor.document.uri, false) : null,
    file_content: editor ? clip(editor.document.getText(), MAX_FILE, 'El archivo activo') : null,
    selection: editor ? clip(editor.document.getText(editor.selection), MAX_FILE, 'La selección') : '',
    diagnostics: diagnostics.slice(0, 200),
    git_diff: diff,
    warnings,
  };
}
