import { record } from './types';
import { parseProjectWorkflows, type ProjectWorkflow } from './workflows';

export interface ProjectSummary {
  id: string;
  name: string;
  description: string;
  response_output_dir?: string;
  execution_target?: string;
  owner_id?: string;
  created_at?: string;
  updated_at?: string;
  agents?: ProjectAgentAssignment[];
  prompt_ids?: string[];
  system_prompt_id?: string | null;
  skill_ids?: string[];
  model_ids?: string[];
  allowed_mcp_ids?: string[];
  mcp_tools_json?: Record<string, string[]>;
}

export interface ProjectAgentAssignment {
  agent_id: string;
  prompt_id: string | null;
  skill_ids: string[];
  allowed_mcp_ids: string[];
  mcp_tools_json: Record<string, string[]>;
}

export interface BundleAgent {
  id: string;
  name: string;
  role: string;
  description: string;
  prompt_id: string | null;
  skill_ids: string[];
  response_template?: string;
  response_template_name?: string;
  version?: number;
  llm_model_id?: string | null;
  agent_sections?: Record<string, string>;
  template_content?: string;
  routing_instructions?: string;
  tools?: string[];
  requires_approval?: boolean;
  mcp_tools_json?: Record<string, string[]>;
}

export interface BundlePrompt {
  id: string;
  name: string;
  system_prompt: string;
  prompt_type?: 'system' | 'user';
  slug?: string;
  description?: string | null;
  version?: number;
  user_prompt_template?: string;
  output_schema_json?: Record<string, unknown> | null;
  tools?: string[];
}

export interface BundleSkill {
  id: string;
  name: string;
  entrypoint: string;
  files: Record<string, string>;
  title?: string;
  description?: string | null;
  format?: string;
  tools?: string[];
  mcp_tools_json?: Record<string, string[]>;
}

export interface BundleMcpServer {
  id: string;
  name: string;
  transport_type: string;
  enabled_tools: string[];
  description?: string;
}

export interface BundleModel {
  id: string;
  name: string;
  provider: string;
  model_identifier: string;
  temperature: number;
  max_tokens: number;
  is_available: boolean;
}

export interface BundleKnowledgeChunk {
  id: string;
  agent_id: string | null;
  source_name: string;
  content: string;
  chunk_index: number | null;
}

export interface ProjectBundle {
  bundle_version?: number;
  project: ProjectSummary;
  agents: BundleAgent[];
  prompts: BundlePrompt[];
  skills: BundleSkill[];
  mcp_servers: BundleMcpServer[];
  models?: BundleModel[];
  providers?: BundleProvider[];
  workflows?: ProjectWorkflow[];
  knowledge?: BundleKnowledgeChunk[];
}

export interface BundleProvider {
  kind: string;
  display_name: string;
  base_url: string | null;
}

export interface InstallManifest {
  project_id: string;
  selected_agent_ids: string[];
  prompt_overrides: Record<string, string>;
  response_output_dir?: string;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export type ProjectStatus =
  | { kind: 'none' }
  | { kind: 'downloaded'; bundle: ProjectBundle }
  | { kind: 'installed'; bundle: ProjectBundle; manifest: InstallManifest };

export const MAX_PROMPT_LENGTH = 20000;
const SAFE_NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;
const INVALID = 'La respuesta del proyecto no tiene el formato esperado.';

/** Rejects absolute paths, drive letters, backslashes, and any `.`/`..`/empty segment. */
export function safeRelativePath(value: string): string {
  if (!value || value.length > 260 || /[\\:\0]/.test(value) || value.startsWith('/')) {
    throw new Error(`Ruta no permitida en el proyecto: ${value}`);
  }
  for (const segment of value.split('/')) {
    if (!segment || segment === '.' || segment === '..') {
      throw new Error(`Ruta no permitida en el proyecto: ${value}`);
    }
  }
  return value;
}

export function responseDirectory(value: string): string {
  const normalized = value.trim().replace(/\\/g, '/');
  if (!normalized) return '';
  safeRelativePath(normalized);
  if (normalized.split('/')[0].toLowerCase() === '.argos') {
    throw new Error('La carpeta de respuestas no puede estar dentro de .argos.');
  }
  return normalized;
}

function text(item: Record<string, unknown> | null, key: string): string {
  const value = item?.[key];
  if (typeof value !== 'string') throw new Error(INVALID);
  return value;
}

function optionalText(item: Record<string, unknown> | null, key: string): string {
  const value = item?.[key];
  return typeof value === 'string' ? value : '';
}

function compatibleText(item: Record<string, unknown> | null, key: string): string {
  const value = item?.[key];
  if (value === undefined) return '';
  if (typeof value !== 'string') throw new Error(INVALID);
  return value;
}

function nullableText(item: Record<string, unknown> | null, key: string): string | null {
  const value = item?.[key];
  if (value === null || value === undefined) return null;
  if (typeof value !== 'string') throw new Error(INVALID);
  return value;
}

function textList(item: Record<string, unknown> | null, key: string): string[] {
  const value = item?.[key];
  if (!Array.isArray(value) || value.some((entry) => typeof entry !== 'string'))
    throw new Error(INVALID);
  return value as string[];
}

function textMap(item: Record<string, unknown> | null, key: string): Record<string, string> {
  const value = record(item?.[key]);
  if (!value || Object.values(value).some((entry) => typeof entry !== 'string'))
    throw new Error(INVALID);
  return value as Record<string, string>;
}

function list<T>(value: unknown, parse: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error(INVALID);
  return value.map(parse);
}

function optionalList<T>(
  item: Record<string, unknown> | null,
  key: string,
  parse: (item: unknown) => T
): T[] | undefined {
  return item?.[key] === undefined ? undefined : list(item[key], parse);
}

function optionalStringList(
  item: Record<string, unknown> | null,
  key: string
): string[] | undefined {
  return item?.[key] === undefined ? undefined : textList(item, key);
}

function optionalStringMap(
  item: Record<string, unknown> | null,
  key: string
): Record<string, string> | undefined {
  return item?.[key] === undefined ? undefined : textMap(item, key);
}

function optionalTools(
  item: Record<string, unknown> | null,
  key: string
): Record<string, string[]> | undefined {
  if (item?.[key] === undefined) return undefined;
  const value = record(item[key]);
  if (!value) throw new Error(INVALID);
  return Object.fromEntries(Object.keys(value).map((id) => [id, textList(value, id)]));
}

function optionalNumber(item: Record<string, unknown> | null, key: string): number | undefined {
  if (item?.[key] === undefined) return undefined;
  if (typeof item[key] !== 'number' || !Number.isFinite(item[key])) throw new Error(INVALID);
  return item[key];
}

function optionalBoolean(item: Record<string, unknown> | null, key: string): boolean | undefined {
  if (item?.[key] === undefined) return undefined;
  if (typeof item[key] !== 'boolean') throw new Error(INVALID);
  return item[key];
}

function optionalCompatibleText(
  item: Record<string, unknown> | null,
  key: string
): string | undefined {
  return item?.[key] === undefined ? undefined : compatibleText(item, key);
}

function parseAssignment(value: unknown): ProjectAgentAssignment {
  const item = record(value);
  const tools = optionalTools(item, 'mcp_tools_json');
  if (!tools) throw new Error(INVALID);
  return {
    agent_id: text(item, 'agent_id'),
    prompt_id: nullableText(item, 'prompt_id'),
    skill_ids: textList(item, 'skill_ids'),
    allowed_mcp_ids: textList(item, 'allowed_mcp_ids'),
    mcp_tools_json: tools,
  };
}

function parseProject(value: unknown): ProjectSummary {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    description: optionalText(item, 'description'),
    response_output_dir: compatibleText(item, 'response_output_dir'),
    execution_target: optionalCompatibleText(item, 'execution_target'),
    owner_id: optionalCompatibleText(item, 'owner_id'),
    created_at: optionalCompatibleText(item, 'created_at'),
    updated_at: optionalCompatibleText(item, 'updated_at'),
    agents: optionalList(item, 'agents', parseAssignment),
    prompt_ids: optionalStringList(item, 'prompt_ids'),
    system_prompt_id: item?.system_prompt_id === undefined ? undefined : nullableText(item, 'system_prompt_id'),
    skill_ids: optionalStringList(item, 'skill_ids'),
    model_ids: optionalStringList(item, 'model_ids'),
    allowed_mcp_ids: optionalStringList(item, 'allowed_mcp_ids'),
    mcp_tools_json: optionalTools(item, 'mcp_tools_json'),
  };
}

export function parseProjectList(value: unknown): ProjectSummary[] {
  return list(value, parseProject);
}

function parseAgent(value: unknown): BundleAgent {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    role: text(item, 'role'),
    description: optionalText(item, 'description'),
    prompt_id: nullableText(item, 'prompt_id'),
    skill_ids: textList(item, 'skill_ids'),
    response_template: compatibleText(item, 'response_template'),
    response_template_name: optionalCompatibleText(item, 'response_template_name'),
    version: optionalNumber(item, 'version'),
    llm_model_id: nullableText(item, 'llm_model_id'),
    agent_sections: optionalStringMap(item, 'agent_sections'),
    template_content: optionalCompatibleText(item, 'template_content'),
    routing_instructions: optionalCompatibleText(item, 'routing_instructions'),
    tools: optionalStringList(item, 'tools'),
    requires_approval: optionalBoolean(item, 'requires_approval'),
    mcp_tools_json: optionalTools(item, 'mcp_tools_json'),
  };
}

function parsePrompt(value: unknown): BundlePrompt {
  const item = record(value);
  if (item?.prompt_type !== undefined && item.prompt_type !== 'system' && item.prompt_type !== 'user')
    throw new Error(INVALID);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    system_prompt: text(item, 'system_prompt'),
    prompt_type: item?.prompt_type,
    slug: optionalCompatibleText(item, 'slug'),
    description: nullableText(item, 'description'),
    version: optionalNumber(item, 'version'),
    user_prompt_template: optionalCompatibleText(item, 'user_prompt_template'),
    output_schema_json:
      item?.output_schema_json === undefined || item.output_schema_json === null
        ? null
        : (record(item.output_schema_json) ?? invalid()),
    tools: optionalStringList(item, 'tools'),
  };
}

function parseSkill(value: unknown): BundleSkill {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    entrypoint: text(item, 'entrypoint'),
    files: textMap(item, 'files'),
    title: optionalCompatibleText(item, 'title'),
    description: nullableText(item, 'description'),
    format: optionalCompatibleText(item, 'format'),
    tools: optionalStringList(item, 'tools'),
    mcp_tools_json: optionalTools(item, 'mcp_tools_json'),
  };
}

function parseMcpServer(value: unknown): BundleMcpServer {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    transport_type: text(item, 'transport_type'),
    enabled_tools: textList(item, 'enabled_tools'),
    description: optionalCompatibleText(item, 'description'),
  };
}

function invalid(): never {
  throw new Error(INVALID);
}

function parseProvider(value: unknown): BundleProvider {
  const item = record(value);
  if (!item) throw new Error(INVALID);
  const baseUrl = item.base_url;
  if (baseUrl !== null && typeof baseUrl !== 'string') throw new Error(INVALID);
  return { kind: text(item, 'kind'), display_name: text(item, 'display_name'), base_url: baseUrl };
}

function parseModel(value: unknown): BundleModel {
  const item = record(value);
  const temperature = optionalNumber(item, 'temperature');
  const maxTokens = optionalNumber(item, 'max_tokens');
  const available = optionalBoolean(item, 'is_available');
  if (
    temperature === undefined ||
    maxTokens === undefined ||
    available === undefined ||
    !Number.isSafeInteger(maxTokens) ||
    maxTokens < 1
  )
    throw new Error(INVALID);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    provider: text(item, 'provider'),
    model_identifier: text(item, 'model_identifier'),
    temperature,
    max_tokens: maxTokens,
    is_available: available,
  };
}

function parseKnowledge(value: unknown): BundleKnowledgeChunk {
  const item = record(value);
  if (!item || item.agent_id === undefined) throw new Error(INVALID);
  const index = item?.chunk_index;
  if (index !== null && (typeof index !== 'number' || !Number.isSafeInteger(index) || index < 0))
    throw new Error(INVALID);
  return {
    id: text(item, 'id'),
    agent_id: nullableText(item, 'agent_id'),
    source_name: text(item, 'source_name'),
    content: text(item, 'content'),
    chunk_index: index,
  };
}

function requireFields(value: unknown, fields: string[]): void {
  const item = record(value);
  if (!item || fields.some((field) => !(field in item))) throw new Error(INVALID);
}

export function parseProjectBundle(value: unknown): ProjectBundle {
  const root = record(value);
  if (!root) throw new Error(INVALID);
  const version = optionalNumber(root, 'bundle_version') ?? 1;
  if (version !== 1 && version !== 2) throw new Error('Versión del proyecto no compatible.');
  if (
    version === 2 &&
    ((root.models !== undefined && !Array.isArray(root.models)) ||
      !Array.isArray(root.providers) ||
      !Array.isArray(root.workflows) ||
      !Array.isArray(root.knowledge))
  )
    throw new Error(INVALID);
  if (version === 2) {
    requireFields(root.project, [
      'execution_target',
      'owner_id',
      'created_at',
      'updated_at',
      'agents',
      'prompt_ids',
      'skill_ids',
      'allowed_mcp_ids',
      'mcp_tools_json',
      'response_output_dir',
    ]);
    for (const agent of list(root.agents, (entry) => entry))
      requireFields(agent, [
        'version',
        'agent_sections',
        'template_content',
        'routing_instructions',
        'tools',
        'requires_approval',
        'mcp_tools_json',
        'response_template',
        'response_template_name',
      ]);
    for (const prompt of list(root.prompts, (entry) => entry))
      requireFields(prompt, [
        'slug',
        'description',
        'version',
        'user_prompt_template',
        'output_schema_json',
        'tools',
      ]);
    for (const skill of list(root.skills, (entry) => entry))
      requireFields(skill, ['title', 'description', 'format', 'tools', 'mcp_tools_json']);
    for (const server of list(root.mcp_servers, (entry) => entry))
      requireFields(server, ['description']);
  }
  const result: ProjectBundle = {
    bundle_version: version,
    project: parseProject(root.project),
    agents: list(root.agents, parseAgent),
    prompts: list(root.prompts, parsePrompt),
    skills: list(root.skills, parseSkill),
    mcp_servers: list(root.mcp_servers, parseMcpServer),
    models: version === 2 && root.models !== undefined ? list(root.models, parseModel) : undefined,
    providers: version === 2 ? list(root.providers, parseProvider) : undefined,
    workflows: version === 2 ? parseProjectWorkflows(root.workflows) : undefined,
    knowledge: version === 2 ? list(root.knowledge, parseKnowledge) : undefined,
  };
  if (
    result.knowledge?.some(
      (chunk) =>
        chunk.agent_id !== null && !result.agents.some((agent) => agent.id === chunk.agent_id)
    ) ||
    result.workflows?.some((workflow) => workflow.project_id !== result.project.id)
  )
    throw new Error(INVALID);
  if (version === 2) {
    const agents = new Set(result.agents.map((agent) => agent.id));
    const models = new Set(result.models?.map((model) => model.id));
    const prompts = new Set(result.prompts.map((prompt) => prompt.id));
    const skills = new Set(result.skills.map((skill) => skill.id));
    const servers = new Set(result.mcp_servers.map((server) => server.id));
    if (
      result.agents.some(
        (agent) =>
          (agent.llm_model_id != null && !models.has(agent.llm_model_id)) ||
          (agent.prompt_id !== null && !prompts.has(agent.prompt_id)) ||
          agent.skill_ids.some((id) => !skills.has(id)) ||
          Object.keys(agent.mcp_tools_json ?? {}).some((id) => !servers.has(id))
      ) ||
      result.project.model_ids?.some((id) => !models.has(id)) ||
      result.project.prompt_ids?.some((id) => !prompts.has(id)) ||
      (result.project.system_prompt_id != null &&
        !result.prompts.some((prompt) => prompt.id === result.project.system_prompt_id && prompt.prompt_type === 'system')) ||
      result.agents.some((agent) => agent.prompt_id != null &&
        result.prompts.find((prompt) => prompt.id === agent.prompt_id)?.prompt_type === 'system') ||
      result.project.skill_ids?.some((id) => !skills.has(id)) ||
      result.project.allowed_mcp_ids?.some((id) => !servers.has(id)) ||
      result.skills.some((skill) => !(skill.entrypoint in skill.files)) ||
      result.workflows?.some(
        (workflow) =>
          !agents.has(workflow.router_agent_id) ||
          workflow.steps.some((step) => step.agent_ids.some((id) => !agents.has(id)))
      )
    )
      throw new Error(INVALID);
  }
  return result;
}

export function parseInstallManifest(value: unknown): InstallManifest {
  const item = record(value);
  const overrides = record(item?.prompt_overrides);
  if (!overrides || Object.values(overrides).some((entry) => typeof entry !== 'string'))
    throw new Error(INVALID);
  return {
    project_id: text(item, 'project_id'),
    selected_agent_ids: textList(item, 'selected_agent_ids'),
    prompt_overrides: overrides as Record<string, string>,
    response_output_dir:
      item?.response_output_dir === undefined
        ? undefined
        : compatibleText(item, 'response_output_dir'),
  };
}

/** Files written when a project is downloaded; the bundle is kept as-is so it can be re-read later. */
export function downloadFiles(bundle: ProjectBundle): Record<string, string> {
  return { 'bundle.json': JSON.stringify(bundle, null, 2) };
}

/** Files written on install: manifest, MCP servers, and skill files under skills/<name>/. */
export function installFiles(
  bundle: ProjectBundle,
  manifest: InstallManifest
): Record<string, string> {
  const files: Record<string, string> = {
    'manifest.json': JSON.stringify(manifest, null, 2),
    'mcp.json': JSON.stringify({ servers: bundle.mcp_servers }, null, 2),
  };
  for (const skill of bundle.skills) {
    if (!SAFE_NAME.test(skill.name)) throw new Error(`Nombre de skill no permitido: ${skill.name}`);
    for (const [file, content] of Object.entries(skill.files)) {
      files[`skills/${skill.name}/${safeRelativePath(file)}`] = content;
    }
  }
  return files;
}

/** The prompt an agent runs with: the user's override when present, otherwise the bundle prompt. */
export function effectivePrompt(
  bundle: ProjectBundle,
  manifest: InstallManifest,
  promptId: string
): string {
  const override = manifest.prompt_overrides[promptId];
  if (override !== undefined) return override;
  const prompt = bundle.prompts.find((item) => item.id === promptId);
  if (!prompt) throw new Error('El prompt del agente no existe en el proyecto.');
  return prompt.prompt_type === 'user' ? prompt.user_prompt_template ?? '' : prompt.system_prompt;
}
