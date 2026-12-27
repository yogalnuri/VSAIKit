import type { SessionOptionsBase } from '@microsoft/copilot-sdk';
import type { AgentRuntime } from '../domain/projects';

/**
 * Session options for one agent. Built-in tools stay off; with MCP servers only their tools are enabled.
 * Skills are read from the installed folders.
 */
export function copilotSessionOptions(
  runtime: AgentRuntime | undefined
): Pick<SessionOptionsBase, 'tools' | 'mcp' | 'skills'> {
  const entries = Object.entries(runtime?.mcpServers ?? {});
  const servers = Object.fromEntries(
    entries.map(([id, server]) => [
      id,
      server.type === 'stdio'
        ? { type: 'stdio' as const, command: server.command, args: server.args, env: server.env, tools: server.tools }
        : { type: 'http' as const, url: server.url, headers: server.headers, tools: server.tools },
    ])
  );
  const hasDirectories = (runtime?.skillDirectories.length ?? 0) > 0;
  return {
    tools: { availableTools: entries.length > 0 ? ['mcp:*'] : [] },
    mcp: entries.length > 0 ? { servers } : undefined,
    skills: hasDirectories ? { directories: runtime?.skillDirectories } : undefined,
  };
}
