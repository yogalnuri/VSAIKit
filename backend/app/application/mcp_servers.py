"""MCP configuration, discovery and masking use cases."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

MASK = "********"


@dataclass(frozen=True)
class MCPServer:
    id: UUID
    name: str
    description: str
    deployment_type: str
    registry_id: UUID | None
    transport_type: str
    command_or_url: str = field(repr=False)
    args_json: list[str] = field(repr=False)
    env_vars_json: dict[str, str] = field(repr=False)
    enabled_tools_json: list[str]
    headers_json: dict[str, str] = field(repr=False)
    is_active: bool
    discovered_tools_json: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime
    is_draft: bool = False
    install_command: str = field(default="", repr=False)


@dataclass(frozen=True)
class RegistryItem:
    id: UUID
    registry_name: str
    title: str
    description: str
    version: str
    packages: list[dict[str, Any]]
    remotes: list[dict[str, Any]]
    metadata_json: dict[str, Any]
    is_available: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RegistryPage:
    items: list[RegistryItem]
    total: int


@dataclass(frozen=True)
class RegistryStatus:
    synced_at: datetime | None
    last_error: str | None


class MCPServerNotFound(Exception):
    pass


class MCPServerInvalid(Exception):
    pass


class MCPServerChanged(Exception):
    pass


class MCPServerSensitiveOutput(Exception):
    pass


class MCPServerConflict(Exception):
    pass


class MCPServerRepository(Protocol):
    async def list(self) -> list[MCPServer]: ...
    async def get(self, item_id: UUID, *, lock: bool = False) -> MCPServer | None: ...
    async def registry_exists(self, registry_id: UUID) -> bool: ...
    async def create(self, values: dict[str, Any]) -> MCPServer: ...
    async def update(self, item_id: UUID, values: dict[str, Any]) -> MCPServer: ...
    async def save_discovered(self, item_id: UUID, tools: list[dict[str, Any]]) -> None: ...
    async def delete(self, item_id: UUID) -> None: ...
    async def registry_page(
        self, kind: Literal["local", "remote", "unconfigured"], page: int, page_size: int, query: str
    ) -> RegistryPage: ...
    async def registry_status(self) -> RegistryStatus: ...


class MCPServerValidator(Protocol):
    def validate(self, values: dict[str, Any]) -> dict[str, Any]: ...


class MCPDiscovery(Protocol):
    async def list_tools(self, server: MCPServer) -> list[dict[str, Any]]: ...


def contains_secret(value: Any, secrets: list[str]) -> bool:
    if isinstance(value, str):
        return any(secret in value for secret in secrets)
    if isinstance(value, dict):
        return any(
            contains_secret(key, secrets) or contains_secret(item, secrets)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(contains_secret(item, secrets) for item in value)
    return False


def configuration(server: MCPServer) -> tuple[Any, ...]:
    return (
        server.transport_type, server.command_or_url, list(server.args_json),
        dict(server.env_vars_json), list(server.enabled_tools_json), server.is_active,
        dict(server.headers_json), server.deployment_type,
    )


class MCPServerService:
    def __init__(self, repository: MCPServerRepository, validator: MCPServerValidator):
        self._repository = repository
        self._validator = validator

    async def list(self) -> list[MCPServer]:
        return await self._repository.list()

    async def registry_page(
        self, kind: Literal["local", "remote", "unconfigured"], page: int, page_size: int, query: str
    ) -> RegistryPage:
        return await self._repository.registry_page(kind, page, page_size, query)

    async def registry_status(self) -> RegistryStatus:
        return await self._repository.registry_status()

    async def get(self, item_id: UUID, *, lock: bool = False) -> MCPServer:
        server = await self._repository.get(item_id, lock=lock)
        if server is None:
            raise MCPServerNotFound("Resource not found")
        return server

    async def validate_registry(self, registry_id: UUID | None) -> None:
        if registry_id is not None and not await self._repository.registry_exists(registry_id):
            raise MCPServerInvalid("El registro MCP seleccionado ya no existe.")

    async def create(self, values: dict[str, Any]) -> MCPServer:
        if MASK in values["env_vars_json"].values() or MASK in values["headers_json"].values():
            raise MCPServerInvalid("A masked value cannot be used for a new variable")
        await self.validate_registry(values["registry_id"])
        return await self._repository.create(values)

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> MCPServer:
        server = await self.get(item_id, lock=True)
        changes = dict(changes)
        expected_revision = changes.pop("expected_draft_revision", None)
        expected_published = changes.pop("expected_published_version", None)
        changes.setdefault("is_draft", True)
        for field_name in ("env_vars_json", "headers_json"):
            if field_name not in changes:
                continue
            values = dict(changes[field_name])
            existing = getattr(server, field_name)
            for key, value in values.items():
                if value == MASK:
                    if key not in existing:
                        raise MCPServerInvalid("Masked variable does not exist")
                    values[key] = existing[key]
            changes[field_name] = values
        fields = (
            "name", "description", "deployment_type", "registry_id", "transport_type", "command_or_url",
            "args_json", "env_vars_json", "enabled_tools_json", "headers_json", "is_active",
        )
        current = {key: getattr(server, key) for key in fields}
        validated = self._validator.validate({**current, **changes})
        await self.validate_registry(validated["registry_id"])
        if expected_revision is not None:
            validated["expected_draft_revision"] = expected_revision
        if expected_published is not None:
            validated["expected_published_version"] = expected_published
        if any(key in changes and changes[key] != getattr(server, key) for key in (
            "transport_type", "command_or_url", "args_json", "env_vars_json", "headers_json",
        )):
            validated["discovered_tools_json"] = []
        return await self._repository.update(item_id, validated)

    async def delete(self, item_id: UUID) -> None:
        await self.get(item_id)
        await self._repository.delete(item_id)

    async def discover(self, item_id: UUID, discovery: MCPDiscovery) -> list[dict[str, Any]]:
        server = await self.get(item_id, lock=True)
        original = configuration(server)
        tools = await discovery.list_tools(server)
        current = await self.get(item_id, lock=True)
        if configuration(current) != original:
            raise MCPServerChanged("MCP configuration changed during discovery")
        secrets = [value for value in [*current.env_vars_json.values(), *current.headers_json.values()] if value]
        if contains_secret(tools, secrets):
            raise MCPServerSensitiveOutput("MCP server returned sensitive configuration values")
        await self._repository.save_discovered(item_id, tools)
        return tools
