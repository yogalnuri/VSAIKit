import type { Agent, KnowledgeResult, KnowledgeScope, KnowledgeSource, LLMProvider, MCPRegistryServer, MCPServer, MCPTool, Model, Prompt } from '@/domain/configuration';
import type { Resource } from '@/domain/resources';
import type { Project } from '@/domain/projects';
import type { Publication, PublicationKind, PublicationResources, PublishedVersion } from '@/domain/publications';

export type ResourceKind = 'agents' | 'prompts' | 'skills';
export type GroupResourceKind = 'agent' | 'prompt' | 'model' | 'mcp' | 'skill' | 'project';
export type Source = 'openrouter' | 'ollama' | 'lmstudio';
export type Query =
  | { kind: 'list'; resource: ResourceKind | 'models' | 'llm-providers' | 'mcp-servers' | 'projects' | 'groups' | 'users' }
  | { kind: 'model-page'; page: number; pageSize: number; source: Source | 'manual'; query: string }
  | { kind: 'model-catalogs' }
  | { kind: 'mcp-page'; page: number; pageSize: number; group: 'local' | 'remote' | 'unconfigured'; query: string }
  | { kind: 'mcp-status' }
  | { kind: 'knowledge-sources'; scope: KnowledgeScope };
export type Skill = Resource & { name: string; title: string; is_active: boolean };
export type ModelPage = { items: Model[]; total: number; page: number; page_size: number; source: Source | 'manual'; query: string };
export type ModelCatalog = { source: Source; synced_at: string | null; last_error: string | null };
export type MCPPage = { items: MCPRegistryServer[]; total: number; page: number; page_size: number; kind: 'local' | 'remote' | 'unconfigured'; query: string };
export type MCPStatus = { synced_at: string | null; last_error: string | null };
type Lists = { agents: (Agent & Resource)[]; prompts: (Prompt & Resource)[]; skills: Skill[];
  models: Model[]; 'llm-providers': LLMProvider[]; 'mcp-servers': MCPServer[]; projects: Project[]; groups: Group[]; users: Account[] };
export type QueryResult<Q extends Query> = Q extends { kind: 'list'; resource: infer R extends keyof Lists } ? Lists[R] :
  Q extends { kind: 'model-page' } ? ModelPage : Q extends { kind: 'model-catalogs' } ? ModelCatalog[] :
  Q extends { kind: 'mcp-page' } ? MCPPage : Q extends { kind: 'mcp-status' } ? MCPStatus :
  Q extends { kind: 'knowledge-sources' } ? KnowledgeSource[] : never;
export type Trash = { id: string; kind: ResourceKind; name: string; expires_at: string };
export type LLMProviderChanges = Pick<LLMProvider, 'kind' | 'display_name' | 'base_url' | 'enabled' | 'notes'>;
export type ModelChanges = Pick<Model, 'name' | 'provider' | 'model_identifier' | 'temperature' | 'max_tokens' | 'is_default'>;
export type MCPChanges = Pick<MCPServer, 'name' | 'transport_type' | 'command_or_url' | 'args_json' | 'env_vars_json' | 'enabled_tools_json' | 'is_active'> & {
  description: string; deployment_type: 'local' | 'remote'; registry_id: string | null; headers_json: Record<string, string>;
  is_draft?: boolean; expected_draft_revision?: number;
};
export type Role = 'administrator' | 'manager' | 'developer';
export type Account = {
  id: string; email: string; full_name: string | null; role: Role; is_active: boolean; session_minutes: number | null;
  external_providers: { id: string; name: string }[];
};
export type Group = { id: string; name: string; description: string | null; can_manage: boolean };
export type GroupUser = { id: string; email: string; role: Role; is_active: boolean };
export type Member = GroupUser & { is_manager: boolean };
export type Grant = { resource_type: GroupResourceKind; resource_id: string };
export type GroupResource = { id: string; name?: string; slug?: string; version?: number };
export type GroupDetails = { members: Member[]; users: GroupUser[]; grants: Grant[]; resources: Record<GroupResourceKind, GroupResource[]> };
export type ProjectAssignments = { group_ids: string[]; user_ids: string[] };
export type IdentityProvider = {
  id: string; name: string; issuer: string; client_id: string;
  token_auth_method: 'client_secret_basic' | 'client_secret_post';
  pkce_s256_supported: boolean; trust_email_claim: boolean; is_enabled: boolean;
  source: 'environment' | 'database';
};
export type IdentityProviderChanges = Omit<IdentityProvider, 'source'> & { client_secret?: string };
export type IdentityProviders = { providers: IdentityProvider[]; redirect_uri: string };
export interface ConfigurationPort {
  publication<K extends PublicationKind>(kind: K, id: string): Promise<Publication<PublicationResources[K]>>;
  publishedVersions(kind: PublicationKind, id: string): Promise<PublishedVersion[]>;
  publish(kind: PublicationKind, id: string, draftRevision: number): Promise<void>;
  knowledgePublication(scope: KnowledgeScope): Promise<Publication>;
  knowledgePublishedVersions(scope: KnowledgeScope): Promise<PublishedVersion[]>;
  publishKnowledge(scope: KnowledgeScope, draftRevision: number): Promise<void>;
  identityProviders(): Promise<IdentityProviders>;
  saveIdentityProvider(id: string | undefined, changes: IdentityProviderChanges): Promise<void>;
  load<Q extends Query>(query: Q): Promise<QueryResult<Q>>;
  groupDetails(id: string): Promise<GroupDetails>;
  saveGroup(id: string | undefined, changes: { name: string; description: string | null }): Promise<void>;
  removeGroup(id: string): Promise<void>;
  setMember(groupId: string, userId: string, manager: boolean | null): Promise<void>;
  setGrant(groupId: string, kind: GroupResourceKind, resourceId: string, assigned: boolean): Promise<void>;
  projects(): Promise<GroupResource[]>;
  userProjects(userId: string): Promise<string[]>;
  setUserProject(userId: string, projectId: string, assigned: boolean): Promise<void>;
  projectAssignments(projectId: string): Promise<ProjectAssignments>;
  saveAccount(id: string | undefined, changes: Partial<Omit<Account, 'id'>>): Promise<void>;
  sendInvitation(id: string): Promise<void>;
  revokeInvitation(id: string): Promise<void>;
  removeAccount(id: string): Promise<void>;
  syncModels(source: Source): Promise<{ models: number }>;
  saveModel(id: string | null, changes: ModelChanges): Promise<void>;
  saveLLMProvider(id: string | null, changes: LLMProviderChanges): Promise<void>;
  removeModel(id: string): Promise<void>;
  refreshMCP(): Promise<{ servers: number }>;
  saveMCP(id: string | undefined, changes: MCPChanges): Promise<void>;
  discoverMCP(id: string): Promise<MCPTool[]>;
  removeMCP(id: string): Promise<void>;
  ingest(file: File, scope?: KnowledgeScope): Promise<{ source_name: string; chunks_created: number }>;
  searchKnowledge(query: string, scope?: KnowledgeScope): Promise<KnowledgeResult[]>;
  removeKnowledge(source: string, scope?: KnowledgeScope): Promise<void>;
  reindexKnowledge(source: string, scope: KnowledgeScope): Promise<{ source_name: string; chunks_created: number }>;
  assignKnowledge(source: string, scope: KnowledgeScope): Promise<{ source_name: string; chunks_created: number }>;
  removeResource(kind: ResourceKind, id: string): Promise<void>;
  trash(): Promise<Trash[]>;
  restore(kind: ResourceKind, id: string): Promise<void>;
}
export function message(error: unknown): string {
  return error instanceof Error ? error.message : 'La operación ha fallado.';
}

export function filterResourcesByName<T extends Pick<Resource, 'name' | 'slug'>>(
  resources: readonly T[], query: string,
): T[] {
  const name = query.trim().toLowerCase();
  return resources.filter((item) => (item.name ?? item.slug ?? '').toLowerCase().includes(name));
}
