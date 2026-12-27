export type ProjectAgentAssignment = {
  agent_id: string; prompt_id: string | null; skill_ids: string[];
  allowed_mcp_ids: string[]; mcp_tools_json: Record<string, string[]>; parent_agent_ids: string[];
  temperature?: number; max_tokens?: number;
};

export type ProjectChanges = {
  name: string; description: string; agents: ProjectAgentAssignment[];
  system_prompt_id: string | null;
  response_output_dir: string;
  prompt_ids: string[]; skill_ids: string[]; provider_kinds: string[];
  allowed_mcp_ids: string[]; mcp_tools_json: Record<string, string[]>;
  is_draft?: boolean; expected_draft_revision?: number; expected_published_version?: number;
};

export type Project = ProjectChanges & {
  id: string; owner_id: string; created_at: string; updated_at: string;
};

export type ProjectAgentEffective = {
  project_id: string; agent_id: string; prompt_id: string | null; skill_ids: string[];
  allowed_mcp_ids: string[]; mcp_tools_json: Record<string, string[]>;
};

export type WorkflowTransition = { target_step_id: string; condition: string };
export type WorkflowStep = {
  id: string; name: string; instructions: string; agent_ids: string[]; transitions: WorkflowTransition[];
};
export type WorkflowDefinition = {
  name: string; router_agent_id: string; initial_step_id: string; steps: WorkflowStep[];
};
export type ProjectWorkflow = WorkflowDefinition & { id: string; project_id: string; version: number };
