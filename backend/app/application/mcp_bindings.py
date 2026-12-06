"""Use case for selecting enabled tools from configured MCP servers."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.domain.errors import MCPBindingError


@dataclass(frozen=True)
class MCPBindingServer:
    name: str
    active: bool
    enabled_tools: list[str]


class MCPBindingRepository(Protocol):
    async def get_server(self, server_id: UUID) -> MCPBindingServer | None: ...


async def normalize_bindings(
    repository: MCPBindingRepository,
    ids: list[UUID] | list[str],
    tools: dict[str, list[str]] | None,
    current: dict[str, list[str]] | None = None,
    *,
    draft: bool = False,
) -> dict[str, list[str]]:
    keys = [str(UUID(str(item))) for item in ids]
    if len(set(keys)) != len(keys):
        raise MCPBindingError("Selecciona cada servidor MCP una sola vez.")
    if tools is not None and set(tools) != set(keys):
        raise MCPBindingError("Las herramientas deben corresponder exactamente a los MCP seleccionados.")
    bindings = {}
    for key in keys:
        server = await repository.get_server(UUID(key))
        if server is None:
            raise MCPBindingError("El servidor MCP seleccionado ya no existe.")
        if not draft and not server.active:
            raise MCPBindingError("Activa el servidor MCP antes de publicar.")
        selected = tools[key] if tools is not None else (current or {}).get(key, server.enabled_tools)
        if len(selected) != len(set(selected)) or any(tool not in server.enabled_tools for tool in selected):
            raise MCPBindingError(f"Revisa las herramientas habilitadas de {server.name}.")
        bindings[key] = list(selected)
    return bindings
