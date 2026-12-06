"""Identity-scoped visibility and reference checks for configuration resources."""

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from typing import Any, Protocol, TypeVar
from uuid import UUID

from app.domain.authorization import ResourceType, UserRole


class Identified(Protocol):
    @property
    def id(self) -> UUID: ...


class AgentReferences(Protocol):
    @property
    def allowed_mcp_ids(self) -> list[str]: ...
    @property
    def llm_model_id(self) -> UUID | None: ...
    @property
    def prompt_id(self) -> UUID | None: ...


Item = TypeVar("Item", bound=Identified)
Authorize = Callable[[ResourceType, UUID, bool], Awaitable[bool]]


class ConfigurationNotFound(Exception):
    pass


class ConfigurationInvalid(Exception):
    pass


class ConfigurationResourceRepository(Protocol):
    async def ids(self, kind: ResourceType) -> list[UUID]: ...
    async def exists(self, kind: ResourceType, item_id: UUID, *, include_deleted: bool = False) -> bool: ...


class ConfigurationAccess:
    def __init__(self, repository: ConfigurationResourceRepository, authorize: Authorize):
        self._repository, self._authorize = repository, authorize

    async def require(self, kind: ResourceType, item_id: UUID, modify: bool = False) -> None:
        if not await self._authorize(kind, item_id, modify):
            raise ConfigurationNotFound("Resource not found")

    async def visible(self, items: Sequence[Item], role: UserRole, kind: ResourceType) -> list[Item]:
        if role == UserRole.ADMINISTRATOR:
            return list(items)
        return [item for item in items if await self._authorize(kind, item.id, False)]

    async def visible_ids(self, role: UserRole, kind: ResourceType) -> list[UUID] | None:
        if role == UserRole.ADMINISTRATOR:
            return None
        return [item for item in await self._repository.ids(kind) if await self._authorize(kind, item, False)]

    async def editable(
        self, items: Sequence[Item], role: UserRole, kind: ResourceType,
        *, execution_scope: Callable[[], bool] | None = None,
    ) -> list[tuple[Item, bool]]:
        visible = await self.visible(items, role, kind)
        if execution_scope is not None and execution_scope():
            visible = execution_visible_agents(visible, True)
        return [(item, await self._authorize(kind, item.id, True)) for item in visible]

    async def validate_agent_references(
        self, model_id: UUID | None, prompt_id: UUID | None, mcp_ids: list[UUID]
    ) -> None:
        for kind, ids in (
            (ResourceType.MODEL, [model_id]), (ResourceType.PROMPT, [prompt_id]), (ResourceType.MCP, mcp_ids)
        ):
            for item_id in set(ids):
                if item_id is not None:
                    await self.require(kind, item_id)
                    if not await self._repository.exists(kind, item_id):
                        raise ConfigurationNotFound("Resource not found")

    async def validate_agent_update(self, agent: AgentReferences, changes: dict[str, Any]) -> None:
        try:
            mcp_ids = [UUID(str(value)) for value in changes.get("allowed_mcp_ids", agent.allowed_mcp_ids)]
        except ValueError as exc:
            raise ConfigurationInvalid("Invalid MCP server configuration") from exc
        await self.validate_agent_references(
            changes.get("llm_model_id", agent.llm_model_id), changes.get("prompt_id", agent.prompt_id), mcp_ids
        )

def execution_visible_agents(items: Sequence[Item], execution_scope: bool) -> list[Item]:
    if not execution_scope:
        return list(items)
    return [item for item in items if not getattr(item, "is_draft")]


class PhysicalDeletion(Protocol):
    async def delete(self, item_id: UUID) -> None: ...


class SoftDeletion(Protocol):
    async def trash(self, item_id: UUID, now: datetime) -> None: ...


class GrantDeletion(Protocol):
    async def remove_resource_grants(self, kind: ResourceType, item_id: UUID) -> None: ...


class ConfigurationDeletion:
    def __init__(
        self, repository: ConfigurationResourceRepository, models: PhysicalDeletion, mcp: PhysicalDeletion,
        agents: SoftDeletion, prompts: SoftDeletion, grants: GrantDeletion, now: Callable[[], datetime],
    ):
        self._repository, self._models, self._mcp = repository, models, mcp
        self._agents, self._prompts, self._grants, self._now = agents, prompts, grants, now

    async def delete(self, role: UserRole, kind: ResourceType, item_id: UUID) -> None:
        if role != UserRole.ADMINISTRATOR:
            raise PermissionError("Administrator required")
        exists = await self._repository.exists(kind, item_id, include_deleted=True)
        if kind == ResourceType.MODEL:
            if exists:
                await self._models.delete(item_id)
            await self._grants.remove_resource_grants(kind, item_id)
        elif kind == ResourceType.MCP:
            if exists:
                await self._mcp.delete(item_id)
            await self._grants.remove_resource_grants(kind, item_id)
        elif kind == ResourceType.AGENT:
            if exists:
                await self._agents.trash(item_id, self._now())
        elif kind == ResourceType.PROMPT:
            if exists:
                await self._prompts.trash(item_id, self._now())
        else:
            raise ValueError("Unsupported configuration resource")
