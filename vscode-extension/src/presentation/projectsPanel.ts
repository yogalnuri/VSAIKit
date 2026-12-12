import { randomBytes } from 'node:crypto';
import * as path from 'node:path';
import * as vscode from 'vscode';
import type { ProjectsService } from '../application/projects';
import {
  MAX_PROMPT_LENGTH,
  effectivePrompt,
  type ChatMessage,
  type ProjectStatus,
} from '../domain/projects';
import { record } from '../domain/types';

function requireString(message: Record<string, unknown>, key: string): string {
  const value = message[key];
  if (typeof value !== 'string') throw new Error('Mensaje del panel inválido.');
  return value;
}

function requireStrings(message: Record<string, unknown>, key: string): string[] {
  const value = message[key];
  if (!Array.isArray(value) || !value.every((item) => typeof item === 'string'))
    throw new Error('Mensaje del panel inválido.');
  return value;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : 'Error desconocido.';
}

export class ProjectsPanel {
  private panel?: vscode.WebviewPanel;
  private readonly chats = new Map<string, ChatMessage[]>();
  // The bundle lives in <extension>/dist, so media sits one level up regardless of the launch folder.
  private readonly mediaRoot = vscode.Uri.file(path.join(__dirname, '..', 'media'));

  constructor(
    private readonly context: vscode.ExtensionContext,
    private readonly service: ProjectsService,
    private readonly logger: { error(message: string): void }
  ) {}

  open(): void {
    if (this.panel) {
      this.panel.reveal(vscode.ViewColumn.Active);
      void this.refresh();
      return;
    }
    const panel = vscode.window.createWebviewPanel(
      'argosAgents.projects',
      'AI Delivery · Proyectos',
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

  private html(webview: vscode.Webview): string {
    const nonce = randomBytes(16).toString('base64');
    const css = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'sidebar.css'));
    const projectsCss = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'projects.css'));
    const script = webview.asWebviewUri(vscode.Uri.joinPath(this.mediaRoot, 'projects.js'));
    return `<!doctype html><html lang="es"><head><meta charset="UTF-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; script-src ${webview.cspSource} 'nonce-${nonce}';">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="${css}"><link rel="stylesheet" href="${projectsCss}">
      <title>AI Delivery · Proyectos</title></head><body>
      <h2>AI Delivery · Proyectos</h2>
      <p id="status" role="status">Cargando…</p>
      <p id="error" role="alert" class="error" hidden></p>
      <section id="choose" class="box" hidden>
        <h3>Proyectos disponibles</h3>
        <label for="project-select">Proyecto</label>
        <select id="project-select"></select>
        <button id="download" type="button">Descargar proyecto</button>
      </section>
      <section id="current" class="box" hidden>
        <h3 id="project-name"></h3>
        <p id="project-description" class="notice"></p>
        <p id="project-state" class="notice"></p>
        <button id="install" type="button" hidden>Instalar proyecto</button>
        <button id="leave" type="button" class="secondary">Eliminar proyecto local</button>
        <div id="response-settings" hidden>
          <label for="response-directory">Carpeta para respuestas Markdown (relativa al proyecto)</label>
          <input id="response-directory" type="text" maxlength="260" placeholder="documentacion/respuestas">
          <button id="save-response-directory" type="button">Guardar carpeta local</button>
          <p class="hint">Los agentes con plantilla guardan una nueva versión en esta carpeta.</p>
        </div>
      </section>
      <section id="agents" class="box" hidden>
        <h3>Agentes y prompts</h3>
        <div id="agent-list"></div>
      </section>
      <section id="chat-box" class="box" hidden>
        <h3>Chat con agente</h3>
        <p id="chat-empty" class="notice" hidden>Selecciona al menos un agente para chatear.</p>
        <label for="chat-agent">Agente</label>
        <select id="chat-agent"></select>
        <div id="chat-log" class="chat-log" role="log" aria-live="polite"></div>
        <label for="chat-input">Mensaje</label>
        <textarea id="chat-input" rows="4" maxlength="${MAX_PROMPT_LENGTH}"></textarea>
        <button id="chat-send" type="button">Enviar</button>
        <p class="hint">El agente usa el prompt guardado. Guarda los cambios del prompt antes de chatear.</p>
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
        await this.service.install();
        break;
      case 'leave':
        await this.service.leave();
        this.chats.clear();
        break;
      case 'selectAgents':
        await this.service.selectAgents(requireStrings(message, 'ids'));
        break;
      case 'savePrompt':
        await this.service.savePrompt(
          requireString(message, 'promptId'),
          requireString(message, 'text')
        );
        break;
      case 'resetPrompt':
        await this.service.resetPrompt(requireString(message, 'promptId'));
        break;
      case 'saveResponseDirectory':
        await this.service.saveResponseDirectory(requireString(message, 'directory'));
        break;
      case 'chat':
        await this.chat(requireString(message, 'agentId'), requireString(message, 'content'));
        break;
      default:
        throw new Error('Acción desconocida.');
    }
    await this.refresh();
  }

  private async chat(agentId: string, content: string): Promise<void> {
    const text = content.trim();
    if (!text || text.length > MAX_PROMPT_LENGTH)
      throw new Error(`El mensaje debe tener entre 1 y ${MAX_PROMPT_LENGTH} caracteres.`);
    const history: ChatMessage[] = [
      ...(this.chats.get(agentId) ?? []),
      { role: 'user', content: text },
    ];
    const reply = await this.service.chatWithAgent(agentId, history);
    this.chats.set(agentId, [...history, { role: 'assistant', content: reply }]);
  }

  private async refresh(): Promise<void> {
    if (!this.panel) return;
    const chats = Object.fromEntries(this.chats);
    let status: ProjectStatus;
    try {
      status = await this.service.status();
    } catch (error) {
      this.logger.error(`AI Delivery: projects status failed: ${errorText(error)}`);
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
    const base = { status: status.kind, project: bundle.project, projects: [], chats };
    if (status.kind === 'downloaded') return { ...base, agents: [], prompts: [] };
    const { manifest } = status;
    const selected = new Set(manifest.selected_agent_ids);
    return {
      ...base,
      responseDirectory: manifest.response_output_dir ?? bundle.project.response_output_dir ?? '',
      agents: bundle.agents.map((agent) => ({
        id: agent.id,
        name: agent.name,
        role: agent.role,
        description: agent.description,
        promptId: agent.prompt_id,
        hasResponseTemplate: agent.role === 'subagente_tipo_1' && Boolean(agent.response_template),
        selected: selected.has(agent.id),
      })),
      prompts: bundle.prompts.map((prompt) => ({
        id: prompt.id,
        name: prompt.name,
        text: effectivePrompt(bundle, manifest, prompt.id),
        overridden: prompt.id in manifest.prompt_overrides,
      })),
    };
  }

  private async report(error: unknown): Promise<void> {
    this.logger.error(`AI Delivery: projects operation failed: ${errorText(error)}`);
    await this.panel?.webview.postMessage({ type: 'error', text: errorText(error) });
  }
}
