import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import anyio
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
from mcp.shared.exceptions import McpError
from mcp.types import PaginatedRequestParams

from app.domain.errors import MCPConfigurationError, MCPManagerError, MCPTimeoutError
from app.application.mcp import require_active, require_tool
from app.models import MCPServerConfig

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 30


class MCPManager:
    def __init__(self, timeout_seconds: float = TIMEOUT_SECONDS):
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")
        self.timeout_seconds = timeout_seconds

    @asynccontextmanager
    async def _session(self, config: MCPServerConfig) -> AsyncIterator[ClientSession]:
        require_active(config)
        if config.transport_type == "stdio":
            parameters = StdioServerParameters(
                command=config.command_or_url,
                args=config.args_json,
                env=config.env_vars_json,
            )
            # Server stderr may contain credentials supplied through its environment.
            with open(os.devnull, "w") as stderr:
                async with stdio_client(parameters, errlog=stderr) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        yield session
        elif config.transport_type == "sse":
            async with sse_client(config.command_or_url, headers=config.headers_json) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
        elif config.transport_type == "streamable-http":
            async with streamablehttp_client(config.command_or_url, headers=config.headers_json) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
        else:
            raise MCPConfigurationError("Unsupported MCP transport")

    async def list_tools(self, server_config: MCPServerConfig) -> list[dict[str, Any]]:
        try:
            async with asyncio.timeout(self.timeout_seconds):
                async with self._session(server_config) as session:
                    tools: list[dict[str, Any]] = []
                    seen_cursors: set[str] = set()
                    seen_names: set[str] = set()
                    cursor = None
                    while True:
                        page = await session.list_tools(
                            params=PaginatedRequestParams(cursor=cursor) if cursor else None
                        )
                        for tool in page.tools:
                            if tool.name in seen_names:
                                raise MCPManagerError("MCP server returned duplicate tool names")
                            seen_names.add(tool.name)
                            tools.append({
                                "name": tool.name,
                                "description": tool.description,
                                "inputSchema": tool.inputSchema,
                            })
                        cursor = page.nextCursor
                        if cursor is None:
                            return tools
                        if cursor in seen_cursors:
                            raise MCPManagerError("MCP server returned a repeated pagination cursor")
                        seen_cursors.add(cursor)
        except TimeoutError as exc:
            raise MCPTimeoutError("MCP discovery timed out") from exc
        except (McpError, httpx.HTTPError, OSError, RuntimeError, ValueError,
                anyio.BrokenResourceError, anyio.ClosedResourceError, ExceptionGroup) as exc:
            logger.warning("MCP discovery failed (%s)", type(exc).__name__)
            raise MCPManagerError("MCP discovery failed; check the server configuration") from exc

    async def execute_tool(
        self, server_config: MCPServerConfig, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        require_tool(server_config, tool_name)
        try:
            async with asyncio.timeout(self.timeout_seconds):
                async with self._session(server_config) as session:
                    result = await session.call_tool(tool_name, arguments)
                    return result.model_dump(mode="json", by_alias=True, exclude_none=True)
        except TimeoutError as exc:
            raise MCPTimeoutError("MCP tool execution timed out") from exc
        except (McpError, httpx.HTTPError, OSError, RuntimeError, ValueError,
                anyio.BrokenResourceError, anyio.ClosedResourceError, ExceptionGroup) as exc:
            logger.warning("MCP tool execution failed (%s)", type(exc).__name__)
            raise MCPManagerError("MCP tool execution failed") from exc
