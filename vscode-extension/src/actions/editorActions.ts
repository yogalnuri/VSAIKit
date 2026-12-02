import * as fs from 'node:fs/promises';
import * as path from 'node:path';
import * as vscode from 'vscode';
import { applyPatchText, resolvePatchPath } from './patch';
import { FilePatch, record } from '../domain/types';

interface PendingPatch {
  root: string;
  patch: FilePatch;
  target: vscode.Uri;
  original: string;
  proposed: string;
  version?: number;
}

export class EditorActions implements vscode.TextDocumentContentProvider {
  private readonly contents = new Map<string, string>();
  private pending?: PendingPatch;

  clear(): void {
    this.pending = undefined;
    this.contents.clear();
  }

  provideTextDocumentContent(uri: vscode.Uri): string {
    const content = this.contents.get(uri.toString());
    if (content === undefined) throw new Error('La propuesta ya no está disponible.');
    return content;
  }

  private async target(root: string, patch: FilePatch): Promise<vscode.Uri> {
    const target = resolvePatchPath(root, patch.file_path);
    const realRoot = await fs.realpath(root);
    const checkedPath = patch.is_new_file ? path.dirname(target) : target;
    const realPath = await fs.realpath(checkedPath);
    const relative = path.relative(realRoot, realPath);
    if (relative === '..' || relative.startsWith('..' + path.sep) || path.isAbsolute(relative)) {
      throw new Error('El parche apunta fuera del workspace mediante un enlace simbólico.');
    }
    if (patch.is_new_file) {
      try {
        await fs.lstat(target);
      } catch (error) {
        if (error instanceof Error && 'code' in error && error.code === 'ENOENT') return vscode.Uri.file(target);
        throw error;
      }
      throw new Error('El archivo propuesto ya existe.');
    }
    return vscode.Uri.file(target);
  }

  async preview(patch: FilePatch, root: string): Promise<void> {
    this.pending = undefined;
    const target = await this.target(root, patch);
    const document = patch.is_new_file ? undefined : await vscode.workspace.openTextDocument(target);
    const original = document?.getText() ?? '';
    const proposed = applyPatchText(original, patch);
    const nonce = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const before = document?.uri ?? vscode.Uri.parse(`tfm-proposed:/original-${nonce}`);
    const after = vscode.Uri.parse(`tfm-proposed:/propuesta-${nonce}/${encodeURIComponent(path.basename(target.fsPath))}`);
    this.contents.clear();
    if (!document) this.contents.set(before.toString(), original);
    this.contents.set(after.toString(), proposed);
    this.pending = { root, patch, target, original, proposed, version: document?.version };
    await vscode.commands.executeCommand('vscode.diff', before, after, `Propuesta Agente IA: ${patch.file_path}`);
  }

  async accept(): Promise<void> {
    const pending = this.pending;
    if (!pending) throw new Error('Primero revisa un parche en el diff.');
    await this.target(pending.root, pending.patch);
    const edit = new vscode.WorkspaceEdit();
    if (pending.patch.is_new_file) {
      edit.createFile(pending.target, { overwrite: false, ignoreIfExists: false });
      edit.insert(pending.target, new vscode.Position(0, 0), pending.proposed);
    } else {
      const document = await vscode.workspace.openTextDocument(pending.target);
      if (document.version !== pending.version || document.getText() !== pending.original) {
        throw new Error('El archivo cambió desde la revisión. Abre de nuevo el diff.');
      }
      const last = document.positionAt(document.getText().length);
      edit.replace(pending.target, new vscode.Range(new vscode.Position(0, 0), last), pending.proposed);
    }
    if (!await vscode.workspace.applyEdit(edit)) throw new Error('VS Code no pudo aplicar el parche.');
    this.pending = undefined;
    const document = await vscode.workspace.openTextDocument(pending.target);
    if (!await document.save()) throw new Error('El parche se aplicó en el editor, pero no se pudo guardar.');
    await vscode.window.showTextDocument(document);
    void vscode.window.showInformationMessage('Parche aplicado y guardado.');
  }

  async openDesign(value: unknown): Promise<void> {
    const proposal = record(value);
    if (!proposal || typeof proposal.summary !== 'string' || typeof proposal.mermaid_diagram !== 'string') {
      throw new Error('No hay un diseño técnico válido para abrir.');
    }
    const components = Array.isArray(proposal.affected_components)
      ? proposal.affected_components.filter((item): item is string => typeof item === 'string') : [];
    const tasks = Array.isArray(proposal.tasks) ? proposal.tasks : [];
    const lines = tasks.map((item) => {
      const row = record(item);
      return row ? `| ${String(row.title ?? '').replace(/\|/g, '\\|')} | ${String(row.hours_min ?? '')} | ${String(row.hours_max ?? '')} | ${String(row.risk ?? '').replace(/\|/g, '\\|')} |` : '';
    });
    const doc = await vscode.workspace.openTextDocument({
      language: 'markdown',
      content: `# Diseño técnico\n\n${proposal.summary}\n\n## Componentes\n\n${components.map((x) => `- ${x}`).join('\n')}\n\n## Diagrama\n\n\`\`\`mermaid\n${proposal.mermaid_diagram}\n\`\`\`\n\n## Estimación\n\n| Tarea | Mín. | Máx. | Riesgo |\n| --- | --- | --- | --- |\n${lines.join('\n')}\n`,
    });
    await vscode.window.showTextDocument(doc);
    await vscode.commands.executeCommand('markdown.showPreviewToSide', doc.uri);
  }
}
