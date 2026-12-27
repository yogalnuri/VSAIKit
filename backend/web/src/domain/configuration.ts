import type { AgentSections } from './agent-template';
import type { PromptSections } from './prompt-template';
import type { PromptType } from './prompt-template';

export type LLMProvider = {
  id: string; kind: string; display_name: string; base_url: string | null;
  enabled: boolean; is_local: boolean; auth_type: string; notes: string | null;
};

export type LLMProviderModel = { id: string; name: string; context_length: number | null };

export type Prompt = {
  id: string; slug: string; version: number; prompt_type: PromptType; system_prompt: string;
  user_prompt_template: string; output_schema_json: Record<string, unknown> | null; is_active: boolean;
  is_draft?: boolean; template_content?: string;
  name?: string; description?: string | null;
  tools?: string[]; variables?: string[]; prompt_sections?: PromptSections;
  expected_draft_revision?: number; expected_published_version?: number;
};

export type MCPServer = {
  id: string; name: string; transport_type: 'stdio' | 'sse' | 'streamable-http'; command_or_url: string;
  install_command?: string;
  args_json: string[]; env_vars_json: Record<string, string>; enabled_tools_json: string[]; is_active: boolean;
  description?: string; deployment_type?: 'local' | 'remote'; registry_id?: string | null;
  headers_json?: Record<string, string>; discovered_tools_json?: MCPTool[];
};

export type MCPTool = { name: string; description: string | null; inputSchema?: Record<string, unknown> };
export type MCPTransport = { type: string; url?: string; headers?: { name: string }[] };
export type MCPPackage = {
  registryType: string; identifier: string; version?: string; runtimeHint?: string;
  transport: MCPTransport; environmentVariables?: { name: string }[];
};
export type MCPRegistryServer = {
  id: string; registry_name: string; title: string; description: string; version: string;
  packages: MCPPackage[]; remotes: MCPTransport[]; metadata_json: Record<string, unknown>; is_available: boolean;
};
export type Agent = {
  id: string; name: string; role: string; description: string | null;
  prompt_id: string | null; allowed_mcp_ids: string[]; requires_approval: boolean;
  temperature?: number; max_tokens?: number;
  routing_instructions?: string;
  response_template?: string; response_template_name?: string;
  is_draft?: boolean; template_content?: string;
  tools?: string[]; agent_sections?: AgentSections;
  mcp_tools_json?: Record<string, string[]>;
  version?: number;
  expected_draft_revision?: number; expected_published_version?: number;
};

export type VersionSummary = {
  version: number; source_version: number | null; created_at: string; is_draft: boolean;
};
export type AgentVersionSummary = VersionSummary;
export type VersionContext = { expected_version: number; source_version: number };

export type AgentVersion = Agent & {
  version: number; current_version: number; source_version: number | null;
  is_draft: boolean; template_content: string; can_modify: boolean;
};

export type PromptVersion = Prompt & {
  current_version: number; source_version: number | null;
  is_draft: boolean; template_content: string; can_modify: boolean;
};

export type KnowledgeResult = {
  id: string; source_name: string; content: string; metadata_json: Record<string, unknown>; score: number;
  project_id?: string | null; agent_id?: string | null;
};

export type KnowledgeScope = { project_id?: string; agent_id?: string };
export type KnowledgeSource = {
  source_name: string; project_id: string | null; agent_id: string | null; chunks: number; pending: number;
};
