import {
  ChatMessage,
  InstallManifest,
  MAX_PROMPT_LENGTH,
  ProjectBundle,
  ProjectStatus,
  ProjectSummary,
  downloadFiles,
  effectivePrompt,
  installFiles,
  responseDirectory,
} from '../domain/projects';

export interface ProjectsBackend {
  listAccessible(): Promise<ProjectSummary[]>;
  projectBundle(projectId: string): Promise<ProjectBundle>;
}

export interface StoredProject {
  bundle: ProjectBundle;
  manifest?: InstallManifest;
}

export interface ProjectStore {
  load(): Promise<StoredProject | undefined>;
  write(files: Record<string, string>): Promise<void>;
  writeResponse(directory: string, agentId: string, content: string): Promise<string>;
  clear(): Promise<void>;
}

export interface AgentChat {
  chat(system: string, messages: ChatMessage[]): Promise<string>;
}

export class ProjectsService {
  constructor(
    private readonly backend: ProjectsBackend,
    private readonly store: ProjectStore,
    private readonly chat: AgentChat
  ) {}

  listAccessible(): Promise<ProjectSummary[]> {
    return this.backend.listAccessible();
  }

  async status(): Promise<ProjectStatus> {
    const stored = await this.store.load();
    if (!stored) return { kind: 'none' };
    return stored.manifest
      ? { kind: 'installed', bundle: stored.bundle, manifest: stored.manifest }
      : { kind: 'downloaded', bundle: stored.bundle };
  }

  async download(projectId: string): Promise<ProjectStatus> {
    if ((await this.status()).kind !== 'none') {
      throw new Error('Ya estás trabajando con un proyecto. Elimínalo antes de descargar otro.');
    }
    const bundle = await this.backend.projectBundle(projectId);
    if (bundle.project.id !== projectId)
      throw new Error('El proyecto descargado no coincide con el solicitado.');
    await this.store.write(downloadFiles(bundle));
    return { kind: 'downloaded', bundle };
  }

  async install(): Promise<ProjectStatus> {
    const current = await this.requireDownloaded();
    const manifest: InstallManifest = {
      project_id: current.bundle.project.id,
      selected_agent_ids: [],
      prompt_overrides: {},
      response_output_dir: current.bundle.project.response_output_dir ?? '',
    };
    await this.store.write(installFiles(current.bundle, manifest));
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async selectAgents(agentIds: string[]): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const known = new Set(current.bundle.agents.map((agent) => agent.id));
    if (agentIds.some((id) => !known.has(id)))
      throw new Error('Algún agente no pertenece al proyecto.');
    const manifest = { ...current.manifest, selected_agent_ids: [...new Set(agentIds)] };
    await this.store.write(installFiles(current.bundle, manifest));
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async savePrompt(promptId: string, text: string): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    if (!current.bundle.prompts.some((prompt) => prompt.id === promptId)) {
      throw new Error('El prompt no pertenece al proyecto.');
    }
    if (!text.trim() || text.length > MAX_PROMPT_LENGTH) {
      throw new Error(`El prompt debe tener entre 1 y ${MAX_PROMPT_LENGTH} caracteres.`);
    }
    const manifest = {
      ...current.manifest,
      prompt_overrides: { ...current.manifest.prompt_overrides, [promptId]: text },
    };
    await this.store.write(installFiles(current.bundle, manifest));
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async resetPrompt(promptId: string): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const overrides = { ...current.manifest.prompt_overrides };
    delete overrides[promptId];
    const manifest = { ...current.manifest, prompt_overrides: overrides };
    await this.store.write(installFiles(current.bundle, manifest));
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async saveResponseDirectory(directory: string): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const normalized = responseDirectory(directory);
    const manifest = { ...current.manifest, response_output_dir: normalized };
    await this.store.write(installFiles(current.bundle, manifest));
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async chatWithAgent(agentId: string, messages: ChatMessage[]): Promise<string> {
    const current = await this.requireInstalled();
    const agent = current.bundle.agents.find((item) => item.id === agentId);
    if (!agent) throw new Error('El agente no pertenece al proyecto.');
    if (!current.manifest.selected_agent_ids.includes(agentId)) {
      throw new Error('Selecciona el agente antes de usarlo en el chat.');
    }
    const template = agent.role === 'subagente_tipo_1' ? agent.response_template : '';
    if (!agent.prompt_id && !template) throw new Error('El agente no tiene prompt configurado.');
    if (messages.length === 0 || messages[messages.length - 1].role !== 'user') {
      throw new Error('El chat debe terminar con un mensaje del usuario.');
    }
    let system = agent.prompt_id ? effectivePrompt(current.bundle, current.manifest, agent.prompt_id) : '';
    let directory = '';
    if (template) {
      directory = responseDirectory(current.manifest.response_output_dir ?? current.bundle.project.response_output_dir ?? '');
      if (!directory) throw new Error('Configura la carpeta de respuestas Markdown antes de usar este agente.');
      system += `\n\nUtiliza la siguiente plantilla como formato de respuesta. Devuelve únicamente Markdown, sin un bloque de código envolvente:\n\n${template}`;
    }
    const response = await this.chat.chat(system, messages);
    if (template) await this.store.writeResponse(directory, agent.id, response);
    return response;
  }

  async leave(): Promise<ProjectStatus> {
    await this.store.clear();
    return { kind: 'none' };
  }

  private async requireDownloaded(): Promise<{ bundle: ProjectBundle }> {
    const status = await this.status();
    if (status.kind === 'none') throw new Error('Primero descarga un proyecto.');
    if (status.kind === 'installed') throw new Error('El proyecto ya está instalado.');
    return status;
  }

  private async requireInstalled(): Promise<{ bundle: ProjectBundle; manifest: InstallManifest }> {
    const status = await this.status();
    if (status.kind !== 'installed') throw new Error('Instala el proyecto antes de continuar.');
    return status;
  }
}
