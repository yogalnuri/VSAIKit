export type Model = {
  id: string; name: string; provider: string; model_identifier: string;
  temperature: number; max_tokens: number; is_default: boolean;
};

export type Prompt = {
  id: string; slug: string; version: number; system_prompt: string;
  user_prompt_template: string; output_schema_json: Record<string, unknown> | null; is_active: boolean;
};

export type MCPServer = {
  id: string; name: string; transport_type: 'stdio' | 'sse'; command_or_url: string;
  args_json: string[]; env_vars_json: Record<string, string>; enabled_tools_json: string[]; is_active: boolean;
};

export type Agent = {
  id: string; name: string; role: string; description: string | null; llm_model_id: string;
  prompt_id: string; allowed_mcp_ids: string[]; requires_approval: boolean;
};

export type KnowledgeResult = {
  id: string; source_name: string; content: string; metadata_json: Record<string, unknown>; score: number;
};
