import type { ConfigurationPort, Query, GroupDetails, ProjectAssignments } from '@/application/configuration';
import { api } from './configuration-http';
import type { KnowledgeScope } from '@/domain/configuration';

function knowledgeParams(scope: KnowledgeScope = {}): URLSearchParams {
  const params = new URLSearchParams();
  if (scope.project_id) params.set('project_id', scope.project_id);
  if (scope.agent_id) params.set('agent_id', scope.agent_id);
  return params;
}

function queryPath(query: Query): string {
  switch (query.kind) {
    case 'list': return `/${query.resource}`;
    case 'mcp-status': return '/mcp-servers/catalog/status';
    case 'mcp-page': return `/mcp-servers/catalog/page?kind=${query.group}&page=${query.page}&page_size=${query.pageSize}&q=${encodeURIComponent(query.query)}`;
    case 'knowledge-sources': return `/knowledge/sources?${knowledgeParams(query.scope)}`;
  }
}
export const configurationHttp: ConfigurationPort = {
  publication: (kind, id) => api(`/publications/${kind}/${id}`),
  publishedVersions: (kind, id) => api(`/publications/${kind}/${id}/versions`),
  projectInstallationPreview: (id) => api(`/publications/projects/${id}/installation`),
  async publish(kind, id, draftRevision) {
    await api(`/publications/${kind}/${id}/publish`, { method: 'POST', body: { expected_draft_revision: draftRevision } });
  },
  knowledgePublication: (scope) => api(`/knowledge/publication?${knowledgeParams(scope)}`),
  knowledgePublishedVersions: (scope) => api(`/knowledge/publication/versions?${knowledgeParams(scope)}`),
  async publishKnowledge(scope, draftRevision) {
    await api(`/knowledge/publication/publish?${knowledgeParams(scope)}`,
      { method: 'POST', body: { expected_draft_revision: draftRevision } });
  },
  ragDefinitions: () => api('/rags'),
  createRagDefinition: (input) => api('/rags', { method: 'POST', body: input }),
  updateRagDefinition: (id, input) => api(`/rags/${encodeURIComponent(id)}`, { method: 'PUT', body: input }),
  async assignProjectRag(projectId, ragId) {
    await api(`/rags/projects/${encodeURIComponent(projectId)}`, { method: 'PUT', body: { rag_definition_id: ragId } });
  },
  identityProviders: () => api('/auth/sso/admin/providers'),
  async saveIdentityProvider(id, body) {
    await api(id ? `/auth/sso/admin/providers/${encodeURIComponent(id)}` : '/auth/sso/admin/providers',
      { method: id ? 'PUT' : 'POST', body });
  },
  load: (query) => api(queryPath(query)),
  async groupDetails(id) {
    const [members, users, grants, agent, prompt, mcp, skill, project] = await Promise.all([
      api<GroupDetails['members']>(`/groups/${id}/members`), api<GroupDetails['users']>('/users'),
      api<GroupDetails['grants']>(`/groups/${id}/resources`), api<GroupDetails['resources']['agent']>('/agents'),
      api<GroupDetails['resources']['prompt']>('/prompts'),
      api<GroupDetails['resources']['mcp']>('/mcp-servers'), api<GroupDetails['resources']['skill']>('/skills'),
      api<GroupDetails['resources']['project']>('/projects'),
    ]);
    return { members, users, grants, resources: { agent, prompt, mcp, skill, project } };
  },
  async saveGroup(id, body) { await api(id ? `/groups/${id}` : '/groups', { method: id ? 'PATCH' : 'POST', body }); },
  async removeGroup(id) { await api(`/groups/${id}`, { method: 'DELETE' }); },
  async setMember(group, user, manager) { await api(`/groups/${group}/members/${user}`, { method: manager === null ? 'DELETE' : 'PUT', body: manager === null ? undefined : { is_manager: manager } }); },
  async setGrant(group, kind, id, assigned) { await api(`/groups/${group}/resources/${kind}/${id}`, { method: assigned ? 'PUT' : 'DELETE' }); },
  projects: () => api<GroupDetails['resources']['project']>('/projects'),
  userProjects: (user) => api<string[]>(`/users/${user}/resources/project`),
  projectAssignments: (project) => api<ProjectAssignments>(`/resources/project/${project}/assignments`),
  async setUserProject(user, project, assigned) { await api(`/users/${user}/resources/project/${project}`, { method: assigned ? 'PUT' : 'DELETE' }); },
  async saveAccount(id, body) { await api(id ? `/users/${id}` : '/users', { method: id ? 'PATCH' : 'POST', body }); },
  async sendInvitation(id) { await api(`/users/${id}/activation`, { method: 'POST' }); },
  async revokeInvitation(id) { await api(`/users/${id}/activation`, { method: 'DELETE' }); },
  async removeAccount(id) { await api(`/users/${id}`, { method: 'DELETE' }); },
  async setLLMProviderEnabled(id, enabled) { await api(`/llm-providers/${id}`, { method: 'PATCH', body: { enabled } }); },
  providerModels: (id) => api(`/llm-providers/${id}/models`),
  refreshMCP: () => api('/mcp-servers/catalog/refresh', { method: 'POST' }),
  async saveMCP(id, body) { await api(id ? `/mcp-servers/${id}` : '/mcp-servers', { method: id ? 'PATCH' : 'POST', body }); },
  discoverMCP: (id) => api(`/mcp-servers/${id}/discover`, { method: 'POST' }),
  async removeMCP(id) { await api(`/mcp-servers/${id}`, { method: 'DELETE' }); },
  ingest(file, scope) { const body = new FormData(); body.append('file', file); return api(`/knowledge/ingest?${knowledgeParams(scope)}`, { method: 'POST', body }); },
  searchKnowledge(query, scope) { const params = knowledgeParams(scope); params.set('q', query.trim()); params.set('top_k', '5'); return api(`/knowledge/search?${params}`); },
  async removeKnowledge(source, scope) { await api(`/knowledge/${source.split('/').map(encodeURIComponent).join('/')}?${knowledgeParams(scope)}`, { method: 'DELETE' }); },
  reindexKnowledge(source, scope) { const params = knowledgeParams(scope); params.set('source_name', source); return api(`/knowledge/reindex?${params}`, { method: 'POST' }); },
  assignKnowledge(source, scope) { return api('/knowledge/assign', { method: 'POST', body: { source_name: source, ...scope } }); },
  async removeResource(kind, id) { await api(`/${kind}/${id}`, { method: 'DELETE' }); },
  trash: () => api('/trash'),
  async restore(kind, id) { await api(`/trash/${kind}/${id}/restore`, { method: 'POST' }); },
  emptyTrash: (kind) => api(`/trash/${kind}/empty`, { method: 'POST' }),
};
