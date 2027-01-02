import { randomBytes } from 'node:crypto';
import * as path from 'node:path';
import * as vscode from 'vscode';
import type { ChatModelSelection, ProjectsService } from '../application/projects';
import {
  MAX_PROMPT_LENGTH,
  pendingRequirements,
  requirementKey,
  type ChatMessage,
  type ProjectStatus,
} from '../domain/projects';
import { record } from '../domain/types';

function requireString(message: Record<string, unknown>, key: string): string {
  const value = message[key];
  if (typeof value !== 'string') throw new Error('Mensaje del panel inválido.');
  return value;
}

function requireModelSelection(message: Record<string, unknown>): ChatModelSelection {
  const value = message.model;
  if (typeof value !== 'string') throw new Error('Selecciona un modelo para chatear.');
  const parsed: unknown = JSON.parse(value);
  if (!Array.isArray(parsed) || typeof parsed[0] !== 'string' || typeof parsed[1] !== 'string')
    throw new Error('Selección de modelo inválida.');
  return { providerKind: parsed[0], modelId: parsed[1] };
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Error desconocido.';
}

export class ProjectsPanel {
  private panel?: vscode.WebviewPanel;
  private readonly chats = new Map<string, ChatMessage[]>();
  /** Identifies the current chat session per agent in the project's RAG conversation log. */
  private readonly conversationIds = new Map<string, string>();
  // The bundle lives in <extension>/dist, so media sits one level up regardless of the launch folder.
  private readonly mediaRoot = vscode.Uri.file(path.join(__dirname, '..', 'media'));

  constructor(
    private readonly context: vscode.ExtensionContext,
    private readonly service: ProjectsService,
    private readonly logger: { error(message: string): void },
    private readonly onSignOut: () => Promise<void>
  ) {}

  open(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.Active);
      void this.refresh();
      return;
    }
    const panel = vscode.window.createWebviewPanel(
      'argosAgents.projects',
      'Argos · Proyectos',
      vscode.ViewColumn.Active,
      {
        enableScripts: true,
        retainContextWhenHidden: true,
        localResourceRoots: [this.mediaRoot],
      }
    );
    panel.webview.html = this.html(panel.webview);
    panel.webview.onDidReceiveMessage((message: unknown) => {
      void this.handle(message).catch((error: unknown) => this.report(error));
    });
    panel.onDidDispose(
      () => {
        this.panel = undefined;
        this.chats.clear();
      },
      null,
      this.context.subscriptions
    );
    this.panel = panel;
    this.context.subscriptions.push(panel);
  }

  /** Makes the open panel ask again for model lists, for example after an API key changes. */
  async reloadModels(): Promise<void> {
    await this.panel?.webview.postMessage({ type: 'reloadModels' });
  }

  /** Runs a step's install command in a terminal only after the user confirms the full command; approval is recorded after that. */
  private async approveRequirement(key: string): Promise<void> {
    const status = await this.service.status();
    const requirement =
      status.kind === 'none'
        ? undefined
        : status.bundle.installation?.requirements.find((item) => requirementKey(item) === key);
    if (requirement?.command) {
      const choice = await vscode.window.showWarningMessage(
        `Se ejecutará en la terminal de VS Code:\n\n${requirement.command}`,
        { modal: true },
        'Ejecutar y aprobar'
      );
      if (choice !== 'Ejecutar y aprobar') return;
      const terminal = vscode.window.createTerminal({ name: `Argos · ${requirement.name}` });
      terminal.show();
      terminal.sendText(requirement.command, true);
    }
    await this.service.approveRequirement(key);
  }

  private html(webview: vscode.Webview): string {
    const nonce = randomBytes(16).toString('base64');
    const css = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'base.css'));
    const projectsCss = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'projects.css'));
    const script = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'projects.js'));
    return `<!doctype html><html lang="es"><head><meta charset="UTF-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; img-src ${webview.cspSource}; script-src ${webview.cspSource} 'nonce-${nonce}';">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="${css}"><link rel="stylesheet" href="${projectsCss}">
      <title>Argos · Proyectos</title></head><body>
      <header class="topbar">
        <h2 id="heading">Argos · Proyectos</h2>
        <button id="logout" type="button" class="secondary">Cerrar sesión</button>
      </header>
      <p id="status" role="status">Cargando…</p>
      <p id="error" role="alert" class="error" hidden></p>
      <div class="dashboard">
        <section id="project-card" class="box">
          <section id="choose" hidden>
            <h3>Proyectos disponibles</h3>
            <label for="project-select">Proyecto</label>
            <select id="project-select"></select>
            <button id="download" type="button">Descargar proyecto</button>
          </section>
          <section id="current" hidden>
            <h3 id="project-name"></h3>
            <p id="project-state" class="notice"></p>
            <h4>Agentes del proyecto</h4>
            <ul id="agent-list" class="notice"></ul>
            <div id="response-settings">
              <label for="response-directory">Carpeta para respuestas Markdown (relativa al proyecto)</label>
              <input id="response-directory" type="text" maxlength="260" placeholder="documentacion/respuestas" required>
              <p class="hint">Los agentes con plantilla guardan una nueva versión en esta carpeta.</p>
            </div>
            <button id="install" type="button">Instalar proyecto</button>
          </section>
          <section id="installed" hidden>
            <h3 id="installed-name"></h3>
            <p class="notice">Estado: instalado</p>
            <div class="field-row">
              <div>
                <label for="chat-provider">Proveedor de IA</label>
                <select id="chat-provider"></select>
                <button id="connect-provider" type="button" class="secondary" hidden>Conectar</button>
              </div>
              <div>
                <div class="label-row">
                  <label for="chat-model">Modelo</label>
                  <span id="models-loading" class="inline-loading" role="status" hidden><span class="spinner" aria-hidden="true"></span>Cargando modelos…</span>
                </div>
                <select id="chat-model"></select>
              </div>
            </div>
            <p id="chat-temperature-notice" class="notice" hidden>La temperatura no es configurable para este modelo de Anthropic.</p>
            <p id="chat-retired-notice" class="notice warning" hidden></p>
            <button id="check-version" type="button" class="secondary">Comprobar versión publicada</button>
            <p id="version-info" class="notice" hidden></p>
            <button id="update-project" type="button" hidden>Actualizar proyecto</button>
          </section>
        </section>
        <section id="rag-card" class="box disabled" aria-disabled="true">
          <h3>Alimentación del RAG</h3>
          <p id="rag-name" class="notice"></p>
          <p id="rag-sources" class="notice"></p>
          <button id="rag-upload" type="button" disabled>Subir documento (.md, .txt)</button>
          <p id="rag-loading" class="inline-loading" role="status" hidden><span class="spinner" aria-hidden="true"></span>Subiendo documento e indexándolo…</p>
          <p id="rag-notice" class="notice" hidden></p>
        </section>
      </div>
      <section id="install-box" class="box chat-full" hidden>
        <h3>Pasos de instalación</h3>
        <p id="install-pending" class="notice"></p>
        <ul id="requirement-list"></ul>
      </section>
      <section id="chat-box" class="box chat-full" hidden>
        <h3>Chat con agente</h3>
        <p id="chat-empty" class="notice" hidden>No hay agentes con instrucciones disponibles para chatear.</p>
        <label for="chat-agent">Agente</label>
        <select id="chat-agent"></select>
        <div id="chat-log" class="chat-log" role="log" aria-live="polite"></div>
        <label for="chat-input">Mensaje</label>
        <textarea id="chat-input" rows="4" maxlength="${MAX_PROMPT_LENGTH}"></textarea>
        <button id="chat-send" type="button">Enviar</button>
      </section>
      <script nonce="${nonce}" src="${script}"></script></body></html>`;
  }

  private async handle(input: unknown): Promise<void> {
    const message = record(input);
    if (!message || typeof message.command !== 'string')
      throw new Error('Mensaje del panel inválido.');
    switch (message.command) {
      case 'load':
        break;
      case 'download':
        this.chats.clear();
        await this.service.download(requireString(message, 'projectId'));
        break;
      case 'install':
        await this.service.install(requireString(message, 'directory'));
        break;
      case 'approveRequirement':
        await this.approveRequirement(requireString(message, 'key'));
        break;
      case 'checkVersion':
        // Returns before refresh(): re-posting the state would make the webview ask for a version check again, looping forever.
        try {
          await this.panel?.webview.postMessage({ type: 'versionCheck', check: await this.service.checkVersion() });
        } catch (error) {
          this.logger.error(`Argos: version check failed: ${errorText(error)}`);
          await this.panel?.webview.postMessage({ type: 'versionCheck', error: errorText(error) });
        }
        return;
      case 'updateProject':
        await this.service.update();
        break;
      case 'chat':
        await this.chat(
          requireString(message, 'agentId'),
          requireString(message, 'content'),
          requireModelSelection(message)
        );
        break;
      case 'chatModels': {
        const requestKey = requireString(message, 'requestKey');
        const providerKind = requireString(message, 'providerKind');
        try {
          const options = await this.service.chatModels(providerKind);
          await this.panel?.webview.postMessage({ type: 'chatModels', requestKey, options });
        } catch (error) {
          this.logger.error(`Argos: chat models failed: ${errorText(error)}`);
          // Cache the failure for this provider so the chat shows the reason instead of loading forever.
          await this.panel?.webview.postMessage({
            type: 'chatModels',
            requestKey,
            options: [],
            error: errorText(error),
          });
        }
        return;
      }
      case 'logout':
        this.panel?.dispose();
        await this.onSignOut();
        return;
      case 'uploadRag':
        await this.uploadRagDocument();
        break;
      default:
        throw new Error('Acción desconocida.');
    }
    await this.refresh();
  }

  private async uploadRagDocument(): Promise<void> {
    const picked = await vscode.window.showOpenDialog({
      canSelectMany: false,
      openLabel: 'Subir al RAG',
      filters: { Documentos: ['md', 'txt'] },
    });
    const uri = picked?.[0];
    if (!uri) return;
    const fileName = path.basename(uri.fsPath);
    const result = await this.service.uploadRagDocument(
      fileName,
      await vscode.workspace.fs.readFile(uri)
    );
    await this.panel?.webview.postMessage({
      type: 'ragNotice',
      text: `${fileName}: ${result.chunksCreated} fragmento(s) procesados.`,
    });
  }

  async removeLocalProject(): Promise<void> {
    const status = await this.service.status();
    if (status.kind === 'none')
      throw new Error('No hay ningún proyecto local instalado o descargado.');
    const choice = await vscode.window.showWarningMessage(
      'Se eliminará el proyecto local y sus cambios de prompts. Las respuestas Markdown se conservarán.',
      { modal: true },
      'Eliminar proyecto local'
    );
    if (choice !== 'Eliminar proyecto local') return;
    await this.service.leave();
    this.chats.clear();
    await this.refresh();
  }

  private async chat(
    agentId: string,
    content: string,
    selection: ChatModelSelection
  ): Promise<void> {
    const text = content.trim();
    if (!text || text.length > MAX_PROMPT_LENGTH)
      throw new Error(`El mensaje debe tener entre 1 y ${MAX_PROMPT_LENGTH} caracteres.`);
    let conversationId = this.conversationIds.get(agentId);
    if (!conversationId || !this.chats.get(agentId)?.length) {
      conversationId = randomBytes(16).toString('hex');
      this.conversationIds.set(agentId, conversationId);
    }
    const history: ChatMessage[] = [
      ...(this.chats.get(agentId) ?? []),
      { role: 'user', content: text },
    ];
    const reply = await this.service.chatWithAgent(agentId, history, selection, conversationId);
    this.chats.set(agentId, [...history, { role: 'assistant', content: reply }]);
  }

  private async refresh(): Promise<void> {
    if (!this.panel) return;
    const chats = Object.fromEntries(this.chats);
    let status: ProjectStatus;
    try {
      status = await this.service.status();
    } catch (error) {
      this.logger.error(`Argos: projects status failed: ${errorText(error)}`);
      await this.panel.webview.postMessage({
        type: 'state',
        state: { status: 'none', projects: [], projectsError: errorText(error), chats },
      });
      return;
    }
    let projects: { id: string; name: string; description: string }[] = [];
    let projectsError = '';
    if (status.kind === 'none') {
      try {
        projects = await this.service.listAccessible();
      } catch (error) {
        projectsError = `No se pudieron cargar los proyectos: ${errorText(error)}`;
      }
    }
    await this.panel.webview.postMessage({
      type: 'state',
      state: this.viewState(status, projects, projectsError),
    });
  }

  private viewState(
    status: ProjectStatus,
    projects: { id: string; name: string; description: string }[],
    projectsError: string
  ): Record<string, unknown> {
    const chats = Object.fromEntries(this.chats);
    if (status.kind === 'none') return { status: 'none', projects, projectsError, chats };
    const { bundle } = status;
    const base = {
      status: status.kind,
      project: bundle.project,
      projects: [],
      chats,
      rag: bundle.rag ? { name: bundle.rag.name } : null,
    };
    const installation = bundle.installation;
    const pending = new Set(
      status.kind === 'installed'
        ? pendingRequirements(bundle, status.manifest).map(requirementKey)
        : (installation?.requirements ?? [])
            .map(requirementKey)
            .filter((key) => !status.approved.includes(key))
    );
    return {
      ...base,
      installation: installation && {
        prompt: installation.prompt,
        requirements: installation.requirements.map((requirement) => ({
          key: requirementKey(requirement),
          name: requirement.name,
          kind: requirement.kind,
          action: requirement.action,
          command: requirement.command,
          approved: !pending.has(requirementKey(requirement)),
        })),
      },
      providers: (bundle.providers ?? []).map((provider) => {
        const requirement = (installation?.requirements ?? []).find(
          (item) => item.kind === 'provider' && item.name === provider.display_name
        );
        const key = requirement ? requirementKey(requirement) : null;
        return {
          kind: provider.kind,
          name: provider.display_name,
          key,
          connected: key !== null && !pending.has(key),
        };
      }),
      agents: bundle.agents.map((agent) => ({
        id: agent.id,
        name: agent.name,
        role: agent.role,
        description: agent.description,
        promptId: agent.prompt_id,
        hasResponseTemplate: agent.role === 'subagente_tipo_1' && Boolean(agent.response_template),
        hasAgentInstructions: Boolean(agent.template_content),
      })),
    };
  }

  private async report(error: unknown): Promise<void> {
    this.logger.error(`Argos: projects operation failed: ${errorText(error)}`);
    await this.panel?.webview.postMessage({ type: 'error', text: errorText(error) });
  }
}
