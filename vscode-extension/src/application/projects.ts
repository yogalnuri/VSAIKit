import {
  ChatMessage,
  BundleAgent,
  BundleModel,
  BundleProvider,
  InstallManifest,
  MAX_PROMPT_LENGTH,
  ProjectBundle,
  ProjectStatus,
  ProjectSummary,
  downloadFiles,
  approvalFiles,
  connectedProviders,
  effectivePrompt,
  installFiles,
  pendingRequirements,
  ragContextSection,
  ragDocumentText,
  requirementKey,
  responseDirectory,
  type LocalRuntime,
  type AgentRuntime,
  type RagIngestResult,
  type RagConversationTurn,
  type RagSearchHit,
} from '../domain/projects';
import type { ProjectWorkflow } from '../domain/workflows';
import { providerSupportsTemperature } from '../domain/providerCatalog';
import { retiredModelFromError, type RetiredModel } from '../domain/retiredModels';

export interface ProjectsBackend {
  listAccessible(): Promise<ProjectSummary[]>;
  projectBundle(projectId: string): Promise<ProjectBundle>;
  projectWorkflows(projectId: string): Promise<ProjectWorkflow[]>;
  ingestRagDocument(projectId: string, fileName: string, content: string): Promise<RagIngestResult>;
  searchRag(projectId: string, query: string, limit: number): Promise<RagSearchHit[]>;
  recordRagTurn(projectId: string, turn: RagConversationTurn): Promise<void>;
}

const RAG_CONTEXT_RESULTS = 5;
const RAG_QUERY_MAX_CHARS = 2000;

export interface ProjectVersionCheck {
  installed: string;
  published: string;
  updateAvailable: boolean;
}

export interface StoredProject {
  bundle: ProjectBundle;
  manifest?: InstallManifest;
  approved?: string[];
}

export interface ProjectStore {
  load(): Promise<StoredProject | undefined>;
  write(files: Record<string, string>): Promise<void>;
  writeResponse(directory: string, agentId: string, content: string): Promise<string>;
  clear(): Promise<void>;
  localRuntime(): Promise<LocalRuntime>;
}

export interface AgentChat {
  chat(
    system: string,
    messages: ChatMessage[],
    model?: BundleModel,
    provider?: BundleProvider,
    runtime?: AgentRuntime
  ): Promise<string>;
  /** Asks the user for the access the provider needs and checks it; used when the user connects a provider. */
  connect?(provider: BundleProvider): Promise<void>;
  verify?(provider: BundleProvider): Promise<void>;
  listModels?(provider: BundleProvider): Promise<string[]>;
}

export interface ChatModelOption {
  providerKind: string;
  providerName: string;
  modelId: string;
  temperatureSupported: boolean;
  /** False for catalog models the provider no longer lists; they cannot be chatted with. */
  available: boolean;
  /** Set when a chat failed because the provider retired this model; the model stays selectable with a warning. */
  retired?: RetiredModel;
}

/** Retired models remembered per `providerKind/modelId`, so they are marked before the next failed request. */
export interface RetiredModelMemory {
  read(): Readonly<Record<string, RetiredModel>>;
  remember(key: string, value: RetiredModel): Promise<void>;
}

export interface ChatModelSelection {
  providerKind: string;
  modelId: string;
}

const CHAT_TEMPERATURE = 0.2;
const CHAT_MAX_TOKENS = 4096;
// Reasoning models (OpenAI o-series, GPT-5 class) can take several minutes before answering.
const CHAT_TIMEOUT_MS = 2 * 60_000;

/** Rejects if the model does not answer in time, so the chat never stays on "Consultando" forever. */
function withChatTimeout<T>(promise: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(
      () =>
        reject(
          new Error(
            `El modelo no respondió en ${CHAT_TIMEOUT_MS / 60_000} minutos. Revisa el proveedor de IA e inténtalo de nuevo.`
          )
        ),
      CHAT_TIMEOUT_MS
    );
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

/** Prompt type of a bundle prompt; `user` prompts are rendered as the user message, the rest go to the system text. */
function promptType(bundle: ProjectBundle, promptId: string): 'system' | 'user' {
  return bundle.prompts.find((item) => item.id === promptId)?.prompt_type ?? 'system';
}

/** Only the MCP servers this agent was given, with the tools it may use from each one. Skills are used only when installed. */
export function agentRuntime(local: LocalRuntime, agent: BundleAgent): AgentRuntime {
  const mcpServers: AgentRuntime['mcpServers'] = {};
  for (const [serverId, tools] of Object.entries(agent.mcp_tools_json ?? {})) {
    const connection = local.mcpServers[serverId];
    if (connection) mcpServers[serverId] = { ...connection, tools };
  }
  return { skillDirectories: local.skillDirectories, mcpServers };
}

/** Project SYSTEM prompt, then every text property of the agent, then its skills: the full system text sent to its model. */
function agentInstructions(bundle: ProjectBundle, manifest: InstallManifest, agent: BundleAgent): string {
  const parts: string[] = [];
  if (bundle.project.system_prompt_id) parts.push(effectivePrompt(bundle, manifest, bundle.project.system_prompt_id));
  if (agent.description) parts.push(`## Descripción\n${agent.description}`);
  if (agent.prompt_id && promptType(bundle, agent.prompt_id) === 'system')
    parts.push(effectivePrompt(bundle, manifest, agent.prompt_id));
  if (agent.routing_instructions) parts.push(`## Instrucciones de enrutamiento\n${agent.routing_instructions}`);
  for (const [section, text] of Object.entries(agent.agent_sections ?? {})) {
    if (text.trim()) parts.push(`## ${section}\n${text}`);
  }
  if (agent.tools?.length) parts.push(`## Herramientas\n${agent.tools.join('\n')}`);
  if (agent.template_content) parts.push(agent.template_content);
  if (bundle.bundle_version === 2) {
    for (const id of agent.skill_ids) {
      const skill = bundle.skills.find((item) => item.id === id);
      if (!skill || !(skill.entrypoint in skill.files))
        throw new Error('Una skill del agente no está disponible en el proyecto descargado.');
      parts.push(`## Skill: ${skill.name}\n${skill.files[skill.entrypoint]}`);
    }
  }
  return parts.join('\n\n');
}

/** Roles that a selected agent brings along: a router takes its type 1 and type 2 dependents, a type 1 its type 2 dependents. */
const DEPENDENT_ROLES: Record<string, string[]> = {
  router: ['subagente_tipo_1', 'subagente_tipo_2'],
  subagente_tipo_1: ['subagente_tipo_2'],
};

function dependentAgents(bundle: ProjectBundle, agent: BundleAgent): BundleAgent[] {
  const roles = DEPENDENT_ROLES[agent.role] ?? [];
  const team: BundleAgent[] = [];
  const seen = new Set([agent.id]);
  const queue = [agent.id];
  for (let parentId = queue.shift(); parentId; parentId = queue.shift()) {
    for (const child of bundle.agents) {
      if (seen.has(child.id) || !roles.includes(child.role) || !child.parent_agent_ids?.includes(parentId))
        continue;
      seen.add(child.id);
      team.push(child);
      queue.push(child.id);
    }
  }
  return team;
}

export class ProjectsService {
  constructor(
    private readonly backend: ProjectsBackend,
    private readonly store: ProjectStore,
    private readonly chat: AgentChat,
    private readonly environment: () => Promise<Record<string, string>> = async () => ({}),
    private readonly warn: (message: string) => void = () => undefined,
    private readonly retiredModels: RetiredModelMemory = { read: () => ({}), remember: async () => undefined }
  ) {}

  private async writeInstall(bundle: ProjectBundle, manifest: InstallManifest): Promise<void> {
    await this.store.write(installFiles(bundle, manifest, await this.environment()));
  }

  listAccessible(): Promise<ProjectSummary[]> {
    return this.backend.listAccessible();
  }

  async status(): Promise<ProjectStatus> {
    const stored = await this.store.load();
    if (!stored) return { kind: 'none' };
    return stored.manifest
      ? { kind: 'installed', bundle: stored.bundle, manifest: stored.manifest }
      : { kind: 'downloaded', bundle: stored.bundle, approved: stored.approved ?? [] };
  }

  async download(projectId: string): Promise<ProjectStatus> {
    if ((await this.status()).kind !== 'none') {
      throw new Error('Ya estás trabajando con un proyecto. Elimínalo antes de descargar otro.');
    }
    const bundle = await this.backend.projectBundle(projectId);
    if (bundle.project.id !== projectId)
      throw new Error('El proyecto descargado no coincide con el solicitado.');
    if (bundle.bundle_version !== 2)
      throw new Error('Actualiza el backend para descargar el proyecto completo.');
    await this.store.write(downloadFiles(bundle));
    return { kind: 'downloaded', bundle, approved: [] };
  }

  /** Compares the installed installation version with the one currently published in the backend. */
  async checkVersion(): Promise<ProjectVersionCheck> {
    const current = await this.requireInstalled();
    const published = await this.publishedBundle(current.bundle.project.id);
    const installed = current.manifest.installation_version ?? '';
    const latest = published.installation?.version ?? '';
    return { installed, published: latest, updateAvailable: installed !== latest };
  }

  /** Replaces the installed bundle with the published one, keeping selections, prompt edits and still-valid approvals. */
  async update(): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const latest = await this.publishedBundle(current.bundle.project.id);
    if ((current.manifest.installation_version ?? '') === (latest.installation?.version ?? ''))
      throw new Error('El proyecto ya está en la versión publicada.');
    const agentIds = new Set(latest.agents.map((agent) => agent.id));
    const requirementKeys = new Set((latest.installation?.requirements ?? []).map(requirementKey));
    const manifest: InstallManifest = {
      ...current.manifest,
      selected_agent_ids: current.manifest.selected_agent_ids.filter((id) => agentIds.has(id)),
      installation_version: latest.installation?.version,
      approved_requirements: (current.manifest.approved_requirements ?? []).filter((key) =>
        requirementKeys.has(key)
      ),
    };
    await this.writeInstall(latest, manifest);
    return { kind: 'installed', bundle: latest, manifest };
  }

  private async publishedBundle(projectId: string): Promise<ProjectBundle> {
    const bundle = await this.backend.projectBundle(projectId);
    if (bundle.project.id !== projectId)
      throw new Error('El proyecto publicado no coincide con el instalado.');
    if (bundle.bundle_version !== 2)
      throw new Error('Actualiza el backend para comprobar la versión del proyecto.');
    return bundle;
  }

  async uploadRagDocument(fileName: string, bytes: Uint8Array): Promise<RagIngestResult> {
    const current = await this.status();
    if (current.kind === 'none') throw new Error('Descarga un proyecto antes de alimentar su RAG.');
    if (!current.bundle.rag) throw new Error('Este proyecto no tiene RAG configurado.');
    const content = ragDocumentText(fileName, bytes);
    return this.backend.ingestRagDocument(current.bundle.project.id, fileName, content);
  }

  async install(directory: string): Promise<ProjectStatus> {
    const current = await this.status();
    if (current.kind === 'none') throw new Error('Primero descarga un proyecto.');
    if (current.kind === 'installed') throw new Error('El proyecto ya está instalado.');
    const normalized = responseDirectory(directory);
    if (!normalized) throw new Error('Indica la carpeta de respuestas Markdown antes de instalar.');
    const approved = current.approved;
    const pending = (current.bundle.installation?.requirements ?? []).filter(
      (item) => !approved.includes(requirementKey(item))
    );
    if (pending.length > 0) throw new Error('Aprueba todos los requisitos de agentes antes de instalar.');
    const manifest: InstallManifest = {
      project_id: current.bundle.project.id,
      selected_agent_ids: current.bundle.agents.map((agent) => agent.id),
      prompt_overrides: {},
      response_output_dir: normalized,
      installation_version: current.bundle.installation?.version,
      approved_requirements: approved,
    };
    await this.writeInstall(current.bundle, manifest);
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  /** Records the user's approval of one installation requirement; agents stay blocked until all are approved. */
  async approveRequirement(key: string): Promise<ProjectStatus> {
    const current = await this.status();
    if (current.kind === 'none') throw new Error('Descarga un proyecto antes de aprobar requisitos.');
    const requirement = current.bundle.installation?.requirements.find(
      (item) => requirementKey(item) === key
    );
    if (!requirement) throw new Error('El requisito no pertenece al proyecto.');
    if (requirement.kind === 'provider') {
      const provider = current.bundle.providers?.find(
        (item) => item.display_name === requirement.name
      );
      if (!provider) throw new Error('El proveedor ya no está asignado al proyecto.');
      const connect = this.chat.connect ?? this.chat.verify;
      if (connect) await connect.call(this.chat, provider);
    }
    if (current.kind === 'downloaded') {
      if (current.approved.includes(key)) return current;
      const approved = [...current.approved, key];
      await this.store.write(approvalFiles(approved));
      return { ...current, approved };
    }
    const approved = current.manifest.approved_requirements ?? [];
    if (approved.includes(key)) return current;
    const manifest = { ...current.manifest, approved_requirements: [...approved, key] };
    await this.writeInstall(current.bundle, manifest);
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async selectAgents(agentIds: string[]): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const known = new Set(current.bundle.agents.map((agent) => agent.id));
    if (agentIds.some((id) => !known.has(id)))
      throw new Error('Algún agente no pertenece al proyecto.');
    const manifest = { ...current.manifest, selected_agent_ids: [...new Set(agentIds)] };
    await this.writeInstall(current.bundle, manifest);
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
    await this.writeInstall(current.bundle, manifest);
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async resetPrompt(promptId: string): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const overrides = { ...current.manifest.prompt_overrides };
    delete overrides[promptId];
    const manifest = { ...current.manifest, prompt_overrides: overrides };
    await this.writeInstall(current.bundle, manifest);
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async saveResponseDirectory(directory: string): Promise<ProjectStatus> {
    const current = await this.requireInstalled();
    const normalized = responseDirectory(directory);
    const manifest = { ...current.manifest, response_output_dir: normalized };
    await this.writeInstall(current.bundle, manifest);
    return { kind: 'installed', bundle: current.bundle, manifest };
  }

  async listWorkflows(): Promise<ProjectWorkflow[]> {
    const current = await this.requireInstalled();
    const projectId = current.bundle.project.id;
    if (current.bundle.bundle_version === 2) {
      if (!current.bundle.workflows)
        throw new Error('Faltan los flujos en la descarga del proyecto.');
      return current.bundle.workflows;
    }
    const workflows = await this.backend.projectWorkflows(projectId);
    const latest = await this.requireInstalled();
    if (latest.bundle.project.id !== projectId)
      throw new Error('El proyecto local ha cambiado. Vuelve a cargar los flujos.');
    if (workflows.some((workflow) => workflow.project_id !== projectId))
      throw new Error('El backend devolvió flujos de otro proyecto.');
    return workflows;
  }

  async chatModels(providerKind: string): Promise<ChatModelOption[]> {
    const current = await this.requireInstalled();
    if (current.bundle.bundle_version !== 2) return [];
    if (!this.chat.listModels) throw new Error('El cliente de chat no puede listar modelos.');
    const provider = connectedProviders(current.bundle, current.manifest.approved_requirements ?? []).find(
      (item) => item.kind === providerKind
    );
    if (!provider) throw new Error('El proveedor seleccionado no está conectado en este proyecto.');
    const activeIds = await this.chat.listModels(provider);
    const active = new Set(activeIds);
    // Models kept in the project catalog after the provider stopped listing them are shown as unavailable.
    const catalogIds = [...new Set((current.bundle.models ?? [])
      .filter((model) => model.provider === provider.kind)
      .map((model) => model.model_identifier))];
    const retiredIds = catalogIds.filter((modelId) => !active.has(modelId));
    const remembered = this.retiredModels.read();
    return [...activeIds, ...retiredIds].map((modelId) => ({
      providerKind: provider.kind,
      providerName: provider.display_name,
      modelId,
      temperatureSupported: providerSupportsTemperature(provider.kind),
      available: active.has(modelId),
      retired: remembered[`${provider.kind}/${modelId}`],
    }));
  }

  async chatWithAgent(
    agentId: string,
    messages: ChatMessage[],
    selection?: ChatModelSelection,
    conversationId?: string
  ): Promise<string> {
    const current = await this.requireInstalled();
    if (pendingRequirements(current.bundle, current.manifest).length > 0)
      throw new Error('Completa la instalación del proyecto antes de usar sus agentes.');
    const agent = current.bundle.agents.find((item) => item.id === agentId);
    if (!agent) throw new Error('El agente no pertenece al proyecto.');
    const template = agent.role === 'subagente_tipo_1' ? agent.response_template : '';
    if (!agent.prompt_id && !template && !agent.template_content && !current.bundle.project.system_prompt_id)
      throw new Error('El agente no tiene instrucciones ni prompt configurados.');
    if (messages.length === 0 || messages[messages.length - 1].role !== 'user') {
      throw new Error('El chat debe terminar con un mensaje del usuario.');
    }
    const userPromptId = agent.prompt_id && promptType(current.bundle, agent.prompt_id) === 'user' ? agent.prompt_id : undefined;
    let system = agentInstructions(current.bundle, current.manifest, agent);
    let hits: RagSearchHit[] = [];
    if (current.bundle.rag) {
      const query = messages[messages.length - 1].content.trim().slice(0, RAG_QUERY_MAX_CHARS);
      hits = query
        ? await this.backend.searchRag(current.bundle.project.id, query, RAG_CONTEXT_RESULTS)
        : [];
      if (hits.length > 0) system += `\n\n${ragContextSection(hits)}`;
    }
    let directory = '';
    if (template) {
      directory = responseDirectory(
        current.manifest.response_output_dir ?? current.bundle.project.response_output_dir ?? ''
      );
      if (!directory)
        throw new Error('Configura la carpeta de respuestas Markdown antes de usar este agente.');
      system += `\n\nUtiliza la siguiente plantilla como formato de respuesta. Devuelve únicamente Markdown, sin un bloque de código envolvente:\n\n${template}`;
    }
    let model: BundleModel | undefined;
    let provider: BundleProvider | undefined;
    if (current.bundle.bundle_version === 2) {
      if (!selection) throw new Error('Selecciona un modelo del proveedor de IA para chatear.');
      provider = current.bundle.providers?.find((item) => item.kind === selection.providerKind);
      if (!provider)
        throw new Error(
          `El proveedor ${selection.providerKind} ya no está asignado al proyecto. Selecciona un modelo de los proveedores actuales.`
        );
      model = {
        id: `${provider.kind}/${selection.modelId}`,
        name: selection.modelId,
        provider: provider.kind,
        model_identifier: selection.modelId,
        temperature: agent.temperature ?? CHAT_TEMPERATURE,
        max_tokens: agent.max_tokens ?? CHAT_MAX_TOKENS,
        is_available: true,
      } as BundleModel;
    }
    if (provider?.kind === 'github_copilot' || provider?.kind === 'microsoft_copilot') {
      for (const dependent of dependentAgents(current.bundle, agent)) {
        const instructions = agentInstructions(current.bundle, current.manifest, dependent);
        if (instructions)
          system += `\n\n## Agente ${dependent.name} (${dependent.role})\n${instructions}`;
      }
    }
    let chatMessages = messages;
    if (userPromptId) {
      const input = messages[messages.length - 1].content;
      const values: Record<string, string> = {
        ticket: input, ticket_title: input.trim().split('\n')[0], ticket_description: input,
        documentation: '', architecture_context: '', workspace_context: '{}', human_feedback: '',
      };
      const userTemplate = effectivePrompt(current.bundle, current.manifest, userPromptId);
      const rendered = userTemplate.replace(/\{\{?([A-Za-z_][A-Za-z0-9_]*)\}?\}/g, (_match, field: string) => {
        if (!(field in values)) throw new Error(`Variable de prompt no compatible: ${field}`);
        return values[field];
      });
      const includesInput = /\{\{?(ticket|ticket_description)\}?\}/.test(userTemplate);
      chatMessages = [...messages.slice(0, -1), {
        role: 'user', content: includesInput ? rendered : `${rendered}\n\n${input}`,
      }];
    }
    let response: string;
    try {
      response = await withChatTimeout(
        this.chat.chat(
          system,
          chatMessages,
          model,
          provider,
          agentRuntime(await this.store.localRuntime(), agent)
        )
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      const retired = retiredModelFromError(message);
      if (!retired || !selection) throw error;
      const replacement = retired.replacement ? ` Usa ${retired.replacement}.` : '';
      await this.retiredModels.remember(`${selection.providerKind}/${selection.modelId}`, {
        replacement: retired.replacement,
      });
      throw new Error(`El modelo ${selection.modelId} está retirado por el proveedor.${replacement}`);
    }
    if (template) await this.store.writeResponse(directory, agent.id, response);
    if (current.bundle.rag && conversationId) {
      const question = messages[messages.length - 1].content;
      try {
        await this.backend.recordRagTurn(current.bundle.project.id, {
          conversationId,
          agentName: agent.name,
          question,
          answer: response,
          sources: hits,
        });
      } catch (error) {
        this.warn(`Argos: no se guardó la conversación en el RAG: ${error instanceof Error ? error.message : String(error)}`);
      }
    }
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
