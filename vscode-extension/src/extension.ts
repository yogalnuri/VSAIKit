import * as vscode from 'vscode';
import { ExtensionLogger } from './infrastructure/logger';
import { EditorActions } from './actions/editorActions';
import { SidebarProvider } from './presentation/sidebarProvider';
import { AccountSession } from './application/accounts';
import { SsoLogin } from './application/sso';
import { createLoopbackCallbackListener } from './infrastructure/loopbackCallback';
import { collectWorkspaceContext } from './context/workspaceCollector';
import { activateAccount, backendHealth, backendOrigin, BackendProvider, changePassword, identify, initialAdministrator, login, ssoExchange, ssoProviders, ssoStart, tokenKey } from './providers/backendProvider';
import { LocalGenkitProvider } from './providers/localGenkitProvider';

export function activate(context: vscode.ExtensionContext): void {
  const logger = ExtensionLogger.getInstance();
  const editor = new EditorActions();
  const origin = () => backendOrigin(vscode.workspace.getConfiguration('tfmAgents')
    .get<string>('backendUrl', 'http://127.0.0.1:8000'));
  const accounts = new AccountSession(
    { identify, login, activate: activateAccount, initialAdministrator, changePassword },
    {
      read: async (url) => context.secrets.get(tokenKey(url)),
      save: async (url, token) => { await context.secrets.store(tokenKey(url), token); },
      remove: async (url) => { await context.secrets.delete(tokenKey(url)); },
    },
    (url, token) => new BackendProvider(url, token),
  );
  const sso = new SsoLogin(
    { providers: ssoProviders, start: ssoStart, exchange: ssoExchange },
    {
      listen: createLoopbackCallbackListener(),
      openExternal: async (url) => {
        if (!await vscode.env.openExternal(vscode.Uri.parse(url))) throw new Error('No se pudo abrir el navegador para el inicio de sesión SSO.');
      },
    },
  );
  const sidebar = new SidebarProvider(context, {
    accounts, sso, editor, logger, origin, collectContext: collectWorkspaceContext,
    local: () => {
      const config = vscode.workspace.getConfiguration('tfmAgents');
      return new LocalGenkitProvider(config.get<string>('localOllamaModel', 'qwen2.5-coder:7b'),
        config.get<string>('ollamaUrl', 'http://127.0.0.1:11434'));
    },
    backendHealth: () => backendHealth(origin(), (message) => logger.error(message)),
  });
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
