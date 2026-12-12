import { randomBytes } from 'node:crypto';
import * as path from 'node:path';
import * as vscode from 'vscode';
import type { SidebarDependencies } from '../application/sidebar-dependencies';
import { passwordError } from '../domain/password';
import { type SsoProvider } from '../domain/types';

type AuthStep =
  'identify' | 'password' | 'activation' | 'initial_administrator' | 'password_change';

function textField(message: Record<string, unknown>, key: string): string {
  const value = message[key];
  return typeof value === 'string' ? value : '';
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Error desconocido.';
}

export class SidebarProvider implements vscode.WebviewViewProvider {
  private view?: vscode.WebviewView;
  private authStep: AuthStep = 'identify';
  private authEmail = '';
  private authCurrentPassword?: string;
  private authChangeToken?: string;
  private providers: SsoProvider[] = [];
  // The bundle lives in <extension>/dist, so media sits one level up regardless of the launch folder.
  private readonly mediaRoot = vscode.Uri.file(path.join(__dirname, '..', 'media'));

  constructor(
    private readonly context: vscode.ExtensionContext,
    private readonly dependencies: SidebarDependencies,
    private readonly onSignedIn: () => Promise<void>
  ) {}

  private get logger() {
    return this.dependencies.logger;
  }

  dispose(): void {
    this.view = undefined;
  }

  resolveWebviewView(view: vscode.WebviewView): void {
    this.view = view;
    view.webview.options = {
      enableScripts: true,
      localResourceRoots: [this.mediaRoot],
    };
    const nonce = randomBytes(16).toString('base64');
    const css = view.webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'sidebar.css'));
    const script = view.webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'sidebar.js'));
    view.webview.html = `<!doctype html><html lang="es"><head><meta charset="UTF-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${view.webview.cspSource}; script-src ${view.webview.cspSource} 'nonce-${nonce}';">
      <meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="${css}">
      <title>AI Delivery</title></head><body>
      <h2>AI Delivery</h2><p id="status" role="status">Preparado.</p>
      <section id="auth" class="box">
        <h3 id="auth-title">Iniciar sesión</h3><p id="auth-description" class="notice">Introduce tu correo para continuar.</p>
        <form id="auth-form">
          <div id="field-email" class="field"><label for="auth-email">Correo electrónico</label><input id="auth-email" type="email" autocomplete="username" maxlength="255" placeholder="nombre@ejemplo.com"></div>
          <div id="field-password" class="field" hidden><label for="auth-password">Contraseña</label><input id="auth-password" type="password" autocomplete="current-password" maxlength="1024"></div>
          <div id="field-code" class="field" hidden><label for="auth-code">Código de activación</label><input id="auth-code" type="password" autocomplete="off" maxlength="128"></div>
          <div id="field-new" class="field" hidden><label for="auth-new">Nueva contraseña</label><input id="auth-new" type="password" autocomplete="new-password" maxlength="1024"><p class="hint">Mínimo 6 caracteres, con mayúscula, minúscula, número y símbolo; máximo 72 bytes UTF-8.</p></div>
          <div id="field-confirm" class="field" hidden><label for="auth-confirm">Confirmar nueva contraseña</label><input id="auth-confirm" type="password" autocomplete="new-password" maxlength="1024"></div>
          <button id="auth-submit" type="submit">Continuar</button><button id="auth-reset" type="button" class="secondary" hidden>Cambiar usuario</button>
        </form>
        <p id="auth-notice" role="status" class="success" hidden></p><p id="auth-error" role="alert" class="error" hidden></p>
      </section>
      <section id="sso-box" class="box" hidden>
        <div class="divider"><span>O continúa con</span></div>
        <div id="sso-providers"></div>
      </section>
      <section id="session" hidden>
        <p class="notice">Sesión iniciada. Abre el panel de proyectos para continuar.</p>
        <button id="open-projects">Abrir panel de proyectos</button>
        <button id="settings" class="secondary">Configuración</button>
        <button id="logout" class="secondary">Cerrar sesión</button>
      </section>
      <script nonce="${nonce}" src="${script}"></script></body></html>`;
    this.context.subscriptions.push(
      view.webview.onDidReceiveMessage((message: unknown) => {
        void this.handle(message).catch((error: unknown) => this.report(error));
      })
    );
  }

  private async send(message: unknown): Promise<void> {
    if (this.view) await this.view.webview.postMessage(message);
  }

  private async report(error: unknown): Promise<void> {
    const message = errorText(error);
    this.logger.error('AI Delivery: operation failed');
    await this.send({ type: 'status', text: message });
    void vscode.window.showErrorMessage(message);
  }

  private get origin(): string {
    return this.dependencies.origin();
  }

  async signIn(): Promise<void> {
    await vscode.commands.executeCommand('argosAgents.sidebar.focus');
    this.resetAuth();
    if (await this.renderAuth()) await this.onSignedIn();
  }

  private resetAuth(): void {
    this.authStep = 'identify';
    this.authEmail = '';
    this.authCurrentPassword = undefined;
    this.authChangeToken = undefined;
  }

  private async renderAuth(notice = '', error = ''): Promise<boolean> {
    const origin = this.origin;
    if (await this.dependencies.accounts.hasSession(origin)) {
      this.resetAuth();
      await this.send({ type: 'auth', loggedIn: true });
      return true;
    }
    let providerError = '';
    if (this.providers.length === 0) {
      try {
        this.providers = await this.dependencies.sso.providers(origin);
      } catch (failure) {
        providerError = `No se pudieron cargar los métodos de inicio de sesión único: ${errorText(failure)}`;
      }
    }
    await this.send({
      type: 'auth',
      loggedIn: false,
      step: this.authStep,
      email: this.authEmail,
      providers: this.providers,
      notice,
      error: error || providerError,
    });
    return false;
  }

  private async submitAuth(message: Record<string, unknown>): Promise<void> {
    let notice = '';
    try {
      notice = await this.advanceAuth(message);
    } catch (error) {
      await this.renderAuth('', errorText(error));
      return;
    }
    if (await this.renderAuth(notice)) await this.onSignedIn();
  }

  private async advanceAuth(message: Record<string, unknown>): Promise<string> {
    const origin = this.origin;
    const accounts = this.dependencies.accounts;
    switch (this.authStep) {
      case 'identify': {
        const email = textField(message, 'email').trim();
        if (!email) throw new Error('Introduce tu correo electrónico.');
        this.authEmail = email;
        this.authStep = await accounts.identify(origin, email);
        return '';
      }
      case 'password': {
        const password = textField(message, 'password');
        if (!password) throw new Error('Introduce tu contraseña.');
        const result = await accounts.login(origin, this.authEmail, password);
        if (result.kind === 'password_change') {
          this.authCurrentPassword = password;
          this.authChangeToken = result.token;
          this.authStep = 'password_change';
          return 'Tu contraseña ha caducado. Define una nueva para continuar.';
        }
        return '';
      }
      case 'activation': {
        const code = textField(message, 'code');
        if (!code) throw new Error('Introduce el código de activación.');
        const newPassword = this.newPasswordFrom(message);
        await accounts.activate(origin, code, newPassword, this.authEmail);
        await this.loginWith(this.authEmail, newPassword);
        return '';
      }
      case 'initial_administrator': {
        const newPassword = this.newPasswordFrom(message);
        await accounts.initialAdministrator(origin, this.authEmail, newPassword);
        await this.loginWith(this.authEmail, newPassword);
        return '';
      }
      case 'password_change': {
        const newPassword = this.newPasswordFrom(message);
        if (!this.authChangeToken || this.authCurrentPassword === undefined) {
          throw new Error(
            'La solicitud de cambio de contraseña ha caducado. Vuelve a iniciar sesión.'
          );
        }
        await accounts.changeExpiredPassword(
          origin,
          this.authChangeToken,
          this.authCurrentPassword,
          newPassword
        );
        await this.loginWith(this.authEmail, newPassword);
        return '';
      }
    }
  }

  private newPasswordFrom(message: Record<string, unknown>): string {
    const next = textField(message, 'newPassword');
    const problem = passwordError(next);
    if (problem) throw new Error(problem);
    if (next !== textField(message, 'confirm')) throw new Error('Las contraseñas no coinciden.');
    return next;
  }

  private async loginWith(email: string, password: string): Promise<void> {
    const result = await this.dependencies.accounts.login(this.origin, email, password);
    if (result.kind !== 'access') throw new Error('El backend no aceptó la nueva contraseña.');
  }

  private async startSso(id: string): Promise<void> {
    const origin = this.origin;
    const provider = this.providers.find((item) => item.id === id);
    if (!provider) throw new Error('Proveedor SSO no disponible.');
    await this.renderAuth(`Esperando el inicio de sesión con ${provider.name} en el navegador…`);
    try {
      const token = await this.dependencies.sso.signIn(origin, provider.id);
      await this.dependencies.accounts.saveAccessToken(origin, token);
    } catch (error) {
      await this.renderAuth('', errorText(error));
      return;
    }
    if (await this.renderAuth()) await this.onSignedIn();
  }

  private async promptNewPassword(): Promise<string | undefined> {
    const password = await vscode.window.showInputBox({
      prompt: 'Nueva contraseña (mínimo 6 caracteres, mayúscula, minúscula, número y símbolo)',
      password: true,
      ignoreFocusOut: true,
      validateInput: passwordError,
    });
    if (!password) return undefined;
    const confirmation = await vscode.window.showInputBox({
      prompt: 'Confirma la nueva contraseña',
      password: true,
      ignoreFocusOut: true,
      validateInput: (value) => (value !== password ? 'Las contraseñas no coinciden.' : undefined),
    });
    return confirmation === password ? password : undefined;
  }

  async activateAccount(): Promise<void> {
    const origin = this.origin;
    const email = await vscode.window.showInputBox({
      prompt: 'Correo de la cuenta',
      ignoreFocusOut: true,
    });
    if (!email) return;
    const invitation = await vscode.window.showInputBox({
      prompt: 'Código de invitación de un solo uso',
      password: true,
      ignoreFocusOut: true,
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
      prompt: 'Contraseña actual',
      password: true,
      ignoreFocusOut: true,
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
    this.resetAuth();
    await this.renderAuth(
      revoked ? 'Contraseña actualizada; inicia sesión de nuevo.' : 'Sesión cerrada.'
    );
  }

  private async handle(input: unknown): Promise<void> {
    const message = input as Record<string, unknown> | null;
    if (!message || typeof message.command !== 'string')
      throw new Error('Mensaje de la vista inválido.');
    switch (message.command) {
      case 'ready':
        await this.renderAuth();
        return;
      case 'authSubmit':
        await this.submitAuth(message);
        return;
      case 'authReset':
        this.resetAuth();
        await this.renderAuth();
        return;
      case 'ssoStart':
        if (typeof message.id !== 'string') throw new Error('Proveedor SSO inválido.');
        await this.startSso(message.id);
        return;
      case 'openProjects':
        await this.onSignedIn();
        return;
      case 'logout':
        await this.signOut();
        return;
      case 'settings':
        await vscode.commands.executeCommand('argosAgents.openSettings');
        return;
      default:
        throw new Error('Acción desconocida.');
    }
  }
}
