import { randomBytes } from 'node:crypto';
import * as vscode from 'vscode';
import { execute } from '../application/execution';
import type { SidebarDependencies } from '../application/sidebar-dependencies';
import { parsePatches, record, type AgentProfile, type BackendClient, type FilePatch, type ModelProfile, type WorkflowEvent, type WorkspaceContext } from '../domain/types';

export class SidebarProvider implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private busy = false;
  private executionId?: string;
  private design?: unknown;
  private patches: FilePatch[] = [];
  private root?: string;
  private agents: AgentProfile[] = [];
  private models: ModelProfile[] = [];
  private contextTimer?: NodeJS.Timeout;

  constructor(private readonly context: vscode.ExtensionContext, private readonly dependencies: SidebarDependencies) {}

  private get editor() { return this.dependencies.editor; }
  private get logger() { return this.dependencies.logger; }

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    view.webview.options = { enableScripts: true, localResourceRoots: [vscode.Uri.joinPath(this.context.extensionUri, 'media')] };
    const nonce = randomBytes(16).toString('base64');
    const css = view.webview.asWebviewUri(vscode.Uri.joinPath(this.context.extensionUri, 'media', 'sidebar.css'));
    const script = view.webview.asWebviewUri(vscode.Uri.joinPath(this.context.extensionUri, 'media', 'sidebar.js'));
    view.webview.html = `<!doctype html><html lang="es"><head><meta charset="UTF-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${view.webview.cspSource}; script-src 'nonce-${nonce}';">
      <meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="${css}">
      <title>AI Delivery</title></head><body>
      <h2>AI Delivery</h2><p id="status" role="status">Preparado.</p>
      <button id="login">Iniciar sesión</button><button id="sso">Iniciar sesión SSO</button><button id="logout">Cerrar sesión</button><button id="settings">Configuración</button>
      <label><input id="offline" type="checkbox"> Modo Offline (Genkit Local)</label>
      <label for="agent">Agente (configuración compartida)</label><select id="agent"></select>
      <label for="model">Modelo del agente</label><select id="model"></select><button id="assign">Guardar modelo del agente</button>
      <label for="ticket">Ticket o incidencia</label><textarea id="ticket" rows="5"></textarea>
      <button id="refresh">Actualizar contexto</button><p id="context" class="notice">Sin contexto.</p>
      <button id="run">Iniciar ejecución</button><h3>Timeline</h3><ol id="timeline"></ol>
      <section id="approval" hidden><h3>Aprobación requerida</h3><label for="feedback">Feedback</label><textarea id="feedback"></textarea>
      <button id="approve">Aprobar</button><button id="reject">Rechazar</button></section>
      <button id="design" hidden>Abrir diseño técnico</button><p id="result" class="notice"></p>
      <div id="patches"></div><button id="accept" hidden>Aceptar cambios revisados</button>
      <script nonce="${nonce}" src="${script}"></script></body></html>`;
    this.context.subscriptions.push(view.webview.onDidReceiveMessage((message: unknown) => {
      void this.handle(message).catch((error: unknown) => this.report(error));
    }));
  }

  async open(ticket?: string): Promise<void> {
    await vscode.commands.executeCommand('tfmAgents.sidebar.focus');
    if (ticket) await this.send({ type: 'ticket', value: ticket });
    await this.refreshContext();
  }

  contextChanged(): void {
    const active = vscode.window.activeTextEditor;
    if (!this.view || !active || active.document.uri.scheme !== 'file' ||
        !vscode.workspace.getWorkspaceFolder(active.document.uri)) return;
    if (this.contextTimer) clearTimeout(this.contextTimer);
    this.contextTimer = setTimeout(() => {
      const current = vscode.window.activeTextEditor;
      if (!current || current.document.uri.scheme !== 'file' ||
          !vscode.workspace.getWorkspaceFolder(current.document.uri)) return;
      void this.refreshContext().catch((error: unknown) => this.report(error));
    }, 300);
  }

  dispose(): void {
    if (this.contextTimer) clearTimeout(this.contextTimer);
  }

  private async send(message: unknown): Promise<void> {
    if (this.view) await this.view.webview.postMessage(message);
  }

  private async report(error: unknown): Promise<void> {
    const message = error instanceof Error ? error.message : 'Error desconocido.';
    this.logger.error('AI Delivery: operation failed');
    await this.send({ type: 'status', text: message });
    void vscode.window.showErrorMessage(message);
  }

  private get origin(): string {
    return this.dependencies.origin();
  }

  private backend(): Promise<BackendClient> {
    return this.dependencies.accounts.backend(this.origin);
  }

  async signIn(): Promise<void> {
    const email = await vscode.window.showInputBox({ prompt: `Email para ${this.origin}`, ignoreFocusOut: true });
    if (!email) return;
    const origin = this.origin;
    const next = await this.dependencies.accounts.identify(origin, email);
    if (next === 'activation' || next === 'initial_administrator') {
      let invitation: string | undefined;
      if (next === 'activation') {
        invitation = await vscode.window.showInputBox({
          prompt: 'Código de activación de un solo uso', password: true, ignoreFocusOut: true,
        });
        if (!invitation) return;
      }
      const newPassword = await this.promptNewPassword();
      if (!newPassword) return;
      if (next === 'activation') {
        if (!invitation) return;
        await this.dependencies.accounts.activate(origin, invitation, newPassword, email);
      } else {
        await this.dependencies.accounts.initialAdministrator(origin, email, newPassword);
      }
      const result = await this.dependencies.accounts.login(origin, email, newPassword);
      if (result.kind !== 'access') throw new Error('El backend no aceptó la nueva contraseña.');
      await this.send({ type: 'status', text: 'Sesión iniciada.' });
      await this.refreshProfiles();
      return;
    }
    const password = await vscode.window.showInputBox({ prompt: 'Contraseña', password: true, ignoreFocusOut: true });
    if (!password) return;
    let result = await this.dependencies.accounts.login(origin, email, password);
    if (result.kind === 'password_change') {
      this.agents = []; this.models = [];
      await this.send({ type: 'profiles', agents: [], models: [] });
      await this.send({ type: 'status', text: 'Es necesario actualizar la contraseña antes de iniciar sesión.' });
      const newPassword = await this.promptNewPassword();
      if (!newPassword) return;
      await this.dependencies.accounts.changeExpiredPassword(origin, result.token, password, newPassword);
      await this.send({ type: 'status', text: 'Contraseña actualizada; iniciando sesión.' });
      result = await this.dependencies.accounts.login(origin, email, newPassword);
      if (result.kind !== 'access') throw new Error('El backend no aceptó la nueva contraseña.');
    }
    await this.send({ type: 'status', text: 'Sesión iniciada.' });
    await this.refreshProfiles();
  }

  async signInSso(): Promise<void> {
    const origin = this.origin;
    const providers = await this.dependencies.sso.providers(origin);
    if (providers.length === 0) throw new Error('El backend no tiene proveedores SSO configurados.');
    const picked = providers.length === 1 ? providers[0] : await vscode.window.showQuickPick(
      providers.map((provider) => ({ label: provider.name, provider })), { placeHolder: 'Elige el proveedor de inicio de sesión' },
    ).then((item) => item?.provider);
    if (!picked) return;
    await this.send({ type: 'status', text: `Esperando el inicio de sesión con ${picked.name} en el navegador…` });
    const token = await this.dependencies.sso.signIn(origin, picked.id);
    await this.dependencies.accounts.saveAccessToken(origin, token);
    await this.send({ type: 'status', text: 'Sesión iniciada.' });
    await this.refreshProfiles();
  }

  private async promptNewPassword(): Promise<string | undefined> {
    const password = await vscode.window.showInputBox({
      prompt: 'Nueva contraseña (mínimo 6 caracteres, mayúscula, minúscula, número y símbolo)',
      password: true, ignoreFocusOut: true,
      validateInput: (value) => [...value].length < 6 || Buffer.byteLength(value, 'utf8') > 72 ||
        !/\p{Uppercase}/u.test(value) || !/\p{Lowercase}/u.test(value) ||
        !/\p{Decimal_Number}/u.test(value) || !/[^\p{L}\p{N}\s]/u.test(value)
        ? 'Usa al menos 6 caracteres con mayúscula, minúscula, número y símbolo; máximo 72 bytes UTF-8.' : undefined,
    });
    if (!password) return undefined;
    const confirmation = await vscode.window.showInputBox({
      prompt: 'Confirma la nueva contraseña', password: true, ignoreFocusOut: true,
      validateInput: (value) => value !== password ? 'Las contraseñas no coinciden.' : undefined,
    });
    return confirmation === password ? password : undefined;
  }

  async activateAccount(): Promise<void> {
    const origin = this.origin;
    const email = await vscode.window.showInputBox({ prompt: 'Correo de la cuenta', ignoreFocusOut: true });
    if (!email) return;
    const invitation = await vscode.window.showInputBox({
      prompt: 'Código de invitación de un solo uso', password: true, ignoreFocusOut: true,
    });
    if (!invitation) return;
    const password = await this.promptNewPassword();
    if (!password) return;
    await this.dependencies.accounts.activate(origin, invitation, password, email);
    void vscode.window.showInformationMessage('Cuenta activada. Inicia sesión.');
  }

  async changePassword(): Promise<void> {
    const origin = this.origin;
    await this.dependencies.accounts.requireToken(origin);
    const currentPassword = await vscode.window.showInputBox({
      prompt: 'Contraseña actual', password: true, ignoreFocusOut: true,
    });
    if (!currentPassword) return;
    const newPassword = await this.promptNewPassword();
    if (!newPassword) return;
    await this.dependencies.accounts.changePassword(origin, currentPassword, newPassword);
    await this.signOut(origin, true);
    void vscode.window.showInformationMessage('Contraseña actualizada. Inicia sesión de nuevo.');
  }

  async signOut(origin = this.origin, revoked = false): Promise<void> {
    await this.dependencies.accounts.logout(origin);
    this.agents = []; this.models = [];
    await this.send({ type: 'profiles', agents: [], models: [] });
    await this.send({ type: 'status', text: revoked
      ? 'Contraseña actualizada; inicia sesión de nuevo.'
      : 'Sesión local cerrada; el JWT sigue vigente hasta su vencimiento.' });
  }

  private async refreshContext(): Promise<void> {
    const data = await this.dependencies.collectContext();
    const details = [
      `Archivo: ${data.active_file ?? 'ninguno'}`, `Selección: ${data.selection.length} caracteres`,
      `Diagnósticos: ${data.diagnostics.length}`, `Diff: ${data.git_diff.length} caracteres`, ...data.warnings,
    ];
    await this.send({ type: 'context', text: details.join('\n') });
  }

  private async refreshProfiles(): Promise<void> {
    const { agents, models } = await (await this.backend()).profiles();
    this.agents = agents; this.models = models;
    await this.send({ type: 'profiles', agents, models });
  }

  private async event(event: WorkflowEvent): Promise<void> {
    if (event.execution_id) this.executionId = event.execution_id;
    if (event.event === 'node_completed' && event.node === 'architect') this.design = event.output;
    if (event.event === 'approval_required' && event.architect_proposal) this.design = event.architect_proposal;
    if (event.event === 'node_completed' && event.node === 'developer') {
      this.patches = parsePatches(event.output);
      const proposal = record(event.output);
      const explanation = typeof proposal?.explanation === 'string' ? proposal.explanation : '';
      const tests = typeof proposal?.unit_tests_code === 'string' ? proposal.unit_tests_code : '';
      await this.send({ type: 'proposal', paths: this.patches.map((p) => p.file_path), summary: `${explanation}\n\nTests propuestos:\n${tests}` });
    }
    if (this.design) await this.send({ type: 'design' });
    await this.send({ type: 'event', ...event });
    if (event.event === 'error') await this.send({ type: 'status', text: event.message || 'El flujo ha fallado.' });
    if (event.event === 'workflow_completed') await this.send({ type: 'status', text: 'Ejecución finalizada.' });
  }

  private async run(ticket: string): Promise<void> {
    if (!vscode.workspace.isTrusted) throw new Error('Confía en el workspace antes de ejecutar agentes.');
    if (!ticket.trim() || ticket.length > 50000) throw new Error('Introduce un ticket de hasta 50000 caracteres.');
    const editor = vscode.window.activeTextEditor;
    const folder = editor ? vscode.workspace.getWorkspaceFolder(editor.document.uri) : vscode.workspace.workspaceFolders?.[0];
    if (!folder || folder.uri.scheme !== 'file') throw new Error('Abre un workspace local.');
    const context: WorkspaceContext = await this.dependencies.collectContext();
    const offline = vscode.workspace.getConfiguration('tfmAgents').get<boolean>('offline', false);
    const destination = offline ? 'Ollama local' : this.origin;
    const confirm = await vscode.window.showWarningMessage(
      `Se enviarán el ticket, archivo activo, selección, diagnósticos y git diff a ${destination}. Revisa que no contengan secretos.`,
      { modal: true }, 'Enviar');
    if (confirm !== 'Enviar') return;
    this.executionId = undefined; this.design = undefined; this.patches = []; this.root = folder.uri.fsPath;
    this.editor.clear();
    await this.send({ type: 'reset' });
    await execute({
      backendHealth: () => this.dependencies.backendHealth(),
      confirmLocalFallback: async () => {
        const choice = await vscode.window.showWarningMessage(
          'El backend no responde. ¿Enviar este contexto a Ollama local mediante Genkit?',
          { modal: true }, 'Usar Ollama');
        return choice === 'Usar Ollama';
      },
      backend: () => this.backend(),
      local: () => this.dependencies.local(),
    }, offline, ticket, context, (event) => this.event(event));
  }

  private async handle(input: unknown): Promise<void> {
    const message = record(input);
    if (!message || typeof message.command !== 'string') throw new Error('Mensaje de la vista inválido.');
    switch (message.command) {
      case 'ready':
        await this.send({ type: 'offline', value: vscode.workspace.getConfiguration('tfmAgents').get<boolean>('offline', false) });
        await this.refreshContext();
        if (await this.dependencies.accounts.hasSession(this.origin)) await this.refreshProfiles();
        return;
      case 'refresh': await this.refreshContext(); return;
      case 'login': await this.signIn(); return;
      case 'sso': await this.signInSso(); return;
      case 'logout': await this.signOut(); return;
      case 'settings': await vscode.commands.executeCommand('tfmAgents.openSettings'); return;
      case 'offline':
        if (typeof message.value !== 'boolean') throw new Error('Modo offline inválido.');
        await vscode.workspace.getConfiguration('tfmAgents').update('offline', message.value, vscode.ConfigurationTarget.Global);
        return;
      case 'assign': {
        if (typeof message.agent !== 'string' || typeof message.model !== 'string' ||
            !this.agents.some((a) => a.id === message.agent) || !this.models.some((m) => m.id === message.model)) {
          throw new Error('Selecciona un agente y un modelo válidos.');
        }
        const choice = await vscode.window.showWarningMessage('Este cambio modifica la configuración compartida del agente para futuras ejecuciones.', { modal: true }, 'Guardar');
        if (choice === 'Guardar') {
          await (await this.backend()).assignModel(message.agent, message.model);
          await this.refreshProfiles();
          await this.send({ type: 'status', text: 'Modelo del agente actualizado.' });
        }
        return;
      }
      case 'design': await this.editor.openDesign(this.design); return;
      case 'preview':
        if (!this.root || typeof message.index !== 'number' || !Number.isInteger(message.index) || !this.patches[message.index]) throw new Error('Parche no válido.');
        await this.editor.preview(this.patches[message.index], this.root);
        await this.send({ type: 'preview' }); return;
      case 'accept': await this.accept(); return;
      case 'run':
      case 'approve':
        if (this.busy) throw new Error('Ya hay una ejecución en curso.');
        this.busy = true; await this.send({ type: 'busy', value: true });
        try {
          if (message.command === 'run') {
            if (typeof message.ticket !== 'string') throw new Error('Ticket inválido.');
            await this.run(message.ticket);
          } else {
            if (!this.executionId || typeof message.approved !== 'boolean' || typeof message.feedback !== 'string' || message.feedback.length > 10000) throw new Error('Aprobación inválida.');
            await (await this.backend()).approve(this.executionId, message.approved, message.feedback, (event) => this.event(event));
          }
        } finally {
          this.busy = false; await this.send({ type: 'busy', value: false });
        }
        return;
      default: throw new Error('Acción desconocida.');
    }
  }

  async accept(): Promise<void> {
    const choice = await vscode.window.showWarningMessage(
      'Se aplicará y guardará el parche revisado, junto con cualquier cambio pendiente del archivo.',
      { modal: true }, 'Aplicar y guardar');
    if (choice !== 'Aplicar y guardar') return;
    await this.editor.accept();
    await this.send({ type: 'accepted' });
  }
}
