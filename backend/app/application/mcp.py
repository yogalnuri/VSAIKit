"""MCP activation and tool authorization policies."""

from typing import Protocol

from app.domain.errors import MCPConfigurationError


class MCPToolConfig(Protocol):
    is_active: bool
    enabled_tools_json: list[str]


def require_active(config: MCPToolConfig) -> None:
    if not config.is_active:
        raise MCPConfigurationError("MCP server is inactive")


def require_tool(config: MCPToolConfig, tool_name: str) -> None:
    require_active(config)
    if tool_name not in config.enabled_tools_json:
        raise MCPConfigurationError("MCP tool is not enabled")
