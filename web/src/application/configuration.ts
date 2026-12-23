import type { Agent, KnowledgeResult, KnowledgeScope, KnowledgeSource, LLMProvider, LLMProviderModel, MCPRegistryServer, MCPServer, MCPTool, Prompt } from '@/domain/configuration';
import type { Resource } from '@/domain/resources';
import type { Project } from '@/domain/projects';
import type { Publication, PublicationKind, PublicationResources, PublishedVersion, InstallationPreview } from '@/domain/publications';
import type { RagDefinition, RagDefinitionInput } from '@/domain/rag';

export type ResourceKind = 'agents' | 'prompts' | 'skills';
export type GroupResourceKind = 'agent' | 'prompt' | 'mcp' | 'skill' | 'project';
export type Query =
  | { kind: 'list'; resource: ResourceKind | 'llm-providers' | 'mcp-servers' | 'projects' | 'groups' | 'users' | 'rags' }
  | { kind: 'mcp-page'; page: number; pageSize: number; group: 'local' | 'remote' | 'unconfigured'; query: string }
  | { kind: 'mcp-status' }
  | { kind: 'knowledge-sources'; scope: KnowledgeScope };
export type Skill = Resource & { name: string; title: string; is_active: boolean };
export type MCPPage = { items: MCPRegistryServer[]; total: number; page: number; page_size: number; kind: 'local' | 'remote' | 'unconfigured'; query: string };
export type MCPStatus = { synced_at: string | null; last_error: string | null };
type Lists = { agents: (Agent & Resource)[]; prompts: (Prompt & Resource)[]; skills: Skill[];
  'llm-providers': LLMProvider[]; 'mcp-servers': MCPServer[]; projects: Project[]; groups: Group[]; users: Account[]; rags: RagDefinition[] };
export type QueryResult<Q extends Query> = Q extends { kind: 'list'; resource: infer R extends keyof Lists } ? Lists[R] :
  Q extends { kind: 'mcp-page' } ? MCPPage : Q extends { kind: 'mcp-status' } ? MCPStatus :
  Q extends { kind: 'knowledge-sources' } ? KnowledgeSource[] : never;
export type Trash = { id: string; kind: ResourceKind; name: string; expires_at: string; restorable: boolean };
export type TrashEmptyResult = { deleted: number; blocked: { id: string; name: string; reason: string }[] };
export type MCPChanges = Pick<MCPServer, 'name' | 'transport_type' | 'command_or_url' | 'args_json' | 'env_vars_json' | 'enabled_tools_json' | 'is_active'> & {
  description: string; deployment_type: 'local' | 'remote'; registry_id: string | null; headers_json: Record<string, string>;
  is_draft?: boolean; expected_draft_revision?: number; expected_published_version?: number;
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
  projectInstallationPreview(id: string): Promise<InstallationPreview>;
  publish(kind: PublicationKind, id: string, draftRevision: number): Promise<void>;
  knowledgePublication(scope: KnowledgeScope): Promise<Publication>;
  ragDefinitions(): Promise<RagDefinition[]>;
  createRagDefinition(input: RagDefinitionInput): Promise<RagDefinition>;
  updateRagDefinition(id: string, input: RagDefinitionInput): Promise<RagDefinition>;
  assignProjectRag(projectId: string, ragId: string | null): Promise<void>;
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
  setLLMProviderEnabled(id: string, enabled: boolean): Promise<void>;
  providerModels(id: string): Promise<LLMProviderModel[]>;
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
  emptyTrash(kind: ResourceKind): Promise<TrashEmptyResult>;
}
export function message(error: unknown): string {
  return error instanceof Error ? error.message : 'La operación ha fallado.';
}

export function nextDraftRevision(before: Publication, after: Publication): number {
  const expectedVersion = before.draft_version ?? (before.published_version ?? 0) + 1;
  const expectedRevision = (before.draft_revision ?? 0) + 1;
  if (after.published_version !== before.published_version || after.draft_version !== expectedVersion ||
      after.draft_revision !== expectedRevision) {
    throw new Error('El borrador ha cambiado durante la operación. Revísalo antes de publicar.');
  }
  return expectedRevision;
}

export function filterResourcesByName<T extends Pick<Resource, 'name' | 'slug'>>(
  resources: readonly T[], query: string,
): T[] {
  const name = query.trim().toLowerCase();
  return resources.filter((item) => (item.name ?? item.slug ?? '').toLowerCase().includes(name));
}
