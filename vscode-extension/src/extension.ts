import * as vscode from 'vscode';
import { ExtensionLogger } from './infrastructure/logger';
import { EditorActions } from './actions/editorActions';
import { SidebarProvider } from './presentation/sidebarProvider';

export function activate(context: vscode.ExtensionContext): void {
  const logger = ExtensionLogger.getInstance();
  const editor = new EditorActions();
  const sidebar = new SidebarProvider(context, editor);
  const run = (action: () => Promise<void>) => async () => {
    try { await action(); } catch (error) {
      logger.error('AI Delivery: command failed');
      void vscode.window.showErrorMessage(error instanceof Error ? error.message : 'Error desconocido.');
    }
  };
  context.subscriptions.push(
    sidebar,
    vscode.workspace.registerTextDocumentContentProvider('tfm-proposed', editor),
    vscode.window.registerWebviewViewProvider('tfmAgents.sidebar', sidebar),
    vscode.window.onDidChangeActiveTextEditor(() => sidebar.contextChanged()),
    vscode.languages.onDidChangeDiagnostics(() => sidebar.contextChanged()),
    vscode.commands.registerCommand('tfmAgents.analyzeSelection', run(() => sidebar.open('Analiza la selección del archivo activo y propone una solución.'))),
    vscode.commands.registerCommand('tfmAgents.solveIssue', run(() => sidebar.open())),
    vscode.commands.registerCommand('tfmAgents.openSettings', run(async () => { await vscode.commands.executeCommand('workbench.action.openSettings', 'tfmAgents'); })),
    vscode.commands.registerCommand('tfmAgents.login', run(() => sidebar.signIn())),
    vscode.commands.registerCommand('tfmAgents.activateAccount', run(() => sidebar.activateAccount())),
    vscode.commands.registerCommand('tfmAgents.changePassword', run(() => sidebar.changePassword())),
    vscode.commands.registerCommand('tfmAgents.logout', run(() => sidebar.signOut())),
    vscode.commands.registerCommand('tfmAgents.acceptPatch', run(() => sidebar.accept())),
  );
  logger.info('AI Delivery Control Plane activated');
}
