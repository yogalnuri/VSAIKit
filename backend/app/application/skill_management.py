"""Skill configuration, authorization, MCP binding and agent assignment."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.application.mcp_bindings import MCPBindingRepository, normalize_bindings
from app.application.skills import SkillData, SkillSnapshot, StoredSkillValidator, merge_update
from app.domain.authorization import ResourceType, UserRole
from app.domain.resource_lifecycle import trash_timestamp

Authorize = Callable[[ResourceType, UUID, bool], Awaitable[bool]]


class SkillNotFound(Exception):
    pass


class SkillConflict(Exception):
    pass


class SkillForbidden(Exception):
    pass


def validate_agent_skill_bindings(
    required: dict[str, list[str]], allowed: list[str], tools: dict[str, list[str]],
) -> None:
    for server_id, names in required.items():
        if server_id not in allowed or not set(names).issubset(tools.get(server_id, [])):
            raise SkillConflict("Habilita en el agente los MCP y tools requeridos por la skill.")


class SkillManagementRepository(Protocol):
    async def working(self, item_id: UUID) -> SkillSnapshot | None: ...
    async def list(self) -> list[SkillSnapshot]: ...
    async def get(self, item_id: UUID) -> SkillSnapshot | None: ...
    async def agent_bindings(self, agent_id: UUID) -> tuple[list[str], dict[str, list[str]]] | None: ...
    async def create(self, data: dict[str, Any]) -> UUID: ...
    async def update(self, item_id: UUID, data: SkillData, expected: int | None = None,
                     expected_published: int | None = None) -> None: ...
    def trash(self, item_id: UUID, deleted_at: datetime) -> None: ...
    async def assign(self, item_id: UUID, agent_id: UUID) -> bool: ...
    async def unassign(self, item_id: UUID, agent_id: UUID) -> bool: ...


class SkillManagementService:
    def __init__(
        self, repository: SkillManagementRepository, bindings: MCPBindingRepository,
        validator: StoredSkillValidator, authorize: Authorize,
    ):
        self._repository, self._bindings, self._validator, self._authorize = repository, bindings, validator, authorize

    async def _require(self, kind: ResourceType, item_id: UUID, modify: bool = False) -> None:
        if not await self._authorize(kind, item_id, modify):
            raise SkillNotFound("Resource not found")

    async def get(self, item_id: UUID, *, modify: bool = False) -> SkillSnapshot:
        skill = await (self._repository.working(item_id) if modify else self._repository.get(item_id))
        if skill is None or skill.is_deleted:
            raise SkillNotFound("Resource not found")
        await self._require(ResourceType.SKILL, item_id, modify)
        return skill

    async def list(self, role: UserRole) -> list[tuple[SkillSnapshot, bool]]:
        result = []
        for skill in await self._repository.list():
            if role == UserRole.ADMINISTRATOR:
                result.append((skill, True))
            elif await self._authorize(ResourceType.SKILL, skill.id, False):
                result.append((skill, await self._authorize(ResourceType.SKILL, skill.id, True)))
        return result

    async def validate_bindings(
        self, ids: list[UUID] | list[str], tools: dict[str, list[str]] | None,
        draft: bool, current: dict[str, list[str]] | None = None,
    ) -> dict[str, list[str]]:
        for item in ids:
            await self._require(ResourceType.MCP, UUID(str(item)))
        return await normalize_bindings(self._bindings, ids, tools, current, draft=draft)

    async def create(self, data: dict[str, Any], role: UserRole) -> UUID:
        if role != UserRole.ADMINISTRATOR:
            raise SkillForbidden("Administrator required")
        await self.validate_bindings(data["allowed_mcp_ids"], data["mcp_tools_json"], data["is_draft"])
        return await self._repository.create(data)

    async def update(self, item_id: UUID, changes: dict[str, Any]) -> None:
        skill = await self.get(item_id, modify=True)
        changes = dict(changes)
        expected = changes.pop("expected_draft_revision", None)
        expected_published = changes.pop("expected_published_version", None)
        changes.setdefault("is_draft", True)
        data = skill.data
        bindings = await self.validate_bindings(
            changes.get("allowed_mcp_ids", data["allowed_mcp_ids"]), changes.get("mcp_tools_json"),
            changes.get("is_draft", skill.is_draft), data["mcp_tools_json"],
        )
        values = self._validator.validate(merge_update(data, {**changes, "mcp_tools_json": bindings}))
        await self._repository.update(item_id, values, expected, expected_published)

    async def trash(self, item_id: UUID, now: datetime, role: UserRole) -> bool:
        if role != UserRole.ADMINISTRATOR:
            raise SkillForbidden("Administrator required")
        item = await self._repository.get(item_id)
        if item is None:
            return False
        self._repository.trash(item_id, trash_timestamp(item.deleted_at, now))
        return True

    async def assign(self, item_id: UUID, agent_id: UUID) -> bool:
        skill = await self.get(item_id)
        await self._require(ResourceType.AGENT, agent_id, True)
        agent = await self._repository.agent_bindings(agent_id)
        if agent is None:
            raise SkillNotFound("Resource not found")
        if not skill.is_active or skill.is_draft:
            raise SkillConflict("Skill package is inactive")
        allowed, tools = agent
        for server_id in skill.data["mcp_tools_json"]:
            await self._require(ResourceType.MCP, UUID(server_id))
        validate_agent_skill_bindings(skill.data["mcp_tools_json"], allowed, tools)
        return await self._repository.assign(item_id, agent_id)

    async def unassign(self, item_id: UUID, agent_id: UUID) -> bool:
        await self.get(item_id)
        await self._require(ResourceType.AGENT, agent_id, True)
        if await self._repository.agent_bindings(agent_id) is None:
            raise SkillNotFound("Resource not found")
        return await self._repository.unassign(item_id, agent_id)
