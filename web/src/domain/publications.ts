import type { MCPServer } from './configuration';
import type { Project, ProjectWorkflow } from './projects';
import type { Resource } from './resources';

export type PublicationResources = {
  agents: Resource; prompts: Resource; skills: Resource;
  'mcp-servers': MCPServer; projects: Project & { workflows?: ProjectWorkflow[] };
};
export type PublicationKind = keyof PublicationResources;
export type Publication<T = unknown> = {
  published_version: number | null;
  draft_version: number | null;
  draft_revision: number | null;
  snapshot: T | null;
};
export type PublishedVersion = { version: number; published_at: string; snapshot: unknown };
export type InstallationPreview = {
  version: string; prompt: string;
  requirements: { kind: string; id: string; name: string; action: string; command: string }[];
};
