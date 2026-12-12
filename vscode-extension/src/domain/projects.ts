import { record } from './types';

export interface ProjectSummary {
  id: string;
  name: string;
  description: string;
  response_output_dir?: string;
}

export interface BundleAgent {
  id: string;
  name: string;
  role: string;
  description: string;
  prompt_id: string | null;
  skill_ids: string[];
  response_template?: string;
}

export interface BundlePrompt {
  id: string;
  name: string;
  system_prompt: string;
}

export interface BundleSkill {
  id: string;
  name: string;
  entrypoint: string;
  files: Record<string, string>;
}

export interface BundleMcpServer {
  id: string;
  name: string;
  transport_type: string;
  enabled_tools: string[];
}

export interface ProjectBundle {
  project: ProjectSummary;
  agents: BundleAgent[];
  prompts: BundlePrompt[];
  skills: BundleSkill[];
  mcp_servers: BundleMcpServer[];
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

function parseProject(value: unknown): ProjectSummary {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    description: optionalText(item, 'description'),
    response_output_dir: compatibleText(item, 'response_output_dir'),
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
  };
}

function parsePrompt(value: unknown): BundlePrompt {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    system_prompt: text(item, 'system_prompt'),
  };
}

function parseSkill(value: unknown): BundleSkill {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    entrypoint: text(item, 'entrypoint'),
    files: textMap(item, 'files'),
  };
}

function parseMcpServer(value: unknown): BundleMcpServer {
  const item = record(value);
  return {
    id: text(item, 'id'),
    name: text(item, 'name'),
    transport_type: text(item, 'transport_type'),
    enabled_tools: textList(item, 'enabled_tools'),
  };
}

export function parseProjectBundle(value: unknown): ProjectBundle {
  const root = record(value);
  if (!root) throw new Error(INVALID);
  return {
    project: parseProject(root.project),
    agents: list(root.agents, parseAgent),
    prompts: list(root.prompts, parsePrompt),
    skills: list(root.skills, parseSkill),
    mcp_servers: list(root.mcp_servers, parseMcpServer),
  };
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
    response_output_dir: item?.response_output_dir === undefined ? undefined : compatibleText(item, 'response_output_dir'),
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
  return prompt.system_prompt;
}
