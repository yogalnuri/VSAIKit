import type { AgentSections } from './agent-template';
import type { PromptSections, PromptType } from './prompt-template';
import type { SkillFormat, SkillSections } from './skill-template';

export type Resource = {
  id: string; name?: string; slug?: string; description?: string | null; role?: string;
  version?: number; prompt_type?: PromptType; system_prompt?: string; user_prompt_template?: string;
  output_schema_json?: Record<string, unknown> | null; is_active?: boolean;
  prompt_id?: string | null; allowed_mcp_ids?: string[];
  requires_approval?: boolean; temperature?: number; max_tokens?: number; routing_instructions?: string; format?: SkillFormat; entrypoint?: string; files?: Record<string, string>;
  install_command?: string;
  response_template?: string; response_template_name?: string;
  is_draft: boolean; template_content: string; can_modify?: boolean;
  tools?: string[]; agent_sections?: AgentSections;
  current_version?: number;
  variables?: string[]; prompt_sections?: PromptSections;
  title?: string; license?: string; compatibility?: string; skill_sections?: SkillSections;
  mcp_tools_json?: Record<string, string[]>;
};
