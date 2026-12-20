"""ORM and Pydantic adapters for skill packages."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, cast
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.skills import (
    InvalidStoredSkill, SkillData, SkillSnapshot, assigned_skill_instructions as get_instructions,
    merge_update, skill_file as read_skill_file,
)
from app.models.skill import AgentSkill, SkillPackage
from app.models import AgentConfig
from datetime import datetime
from app.schemas.configuration import SkillCreate, SkillUpdate
from app.infrastructure.publications import PublicationStore

_FIELDS = (
    "name", "description", "format", "entrypoint", "files", "is_active", "is_draft", "template_content",
    "title", "license", "compatibility", "tools", "skill_sections", "allowed_mcp_ids", "mcp_tools_json",
)


def _data(skill: SkillPackage) -> SkillData:
    return cast(SkillData, {key: getattr(skill, key) for key in _FIELDS})


def _snapshot(skill: SkillPackage) -> SkillSnapshot:
    return SkillSnapshot(skill.id, skill.is_active, skill.is_draft, skill.deleted_at is not None, _data(skill), skill.deleted_at)


class PydanticStoredSkillValidator:
    def validate(self, data: SkillData) -> SkillData:
        try:
            return cast(SkillData, SkillCreate.model_validate(data).model_dump(mode="json"))
        except ValidationError as exc:
            raise InvalidStoredSkill("Stored skill package is invalid") from exc


class SqlAlchemySkillRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def assigned(self, agent_id: UUID) -> list[SkillSnapshot]:
        skills = (await self._session.scalars(
            select(SkillPackage).join(AgentSkill, AgentSkill.skill_id == SkillPackage.id)
            .where(AgentSkill.agent_id == agent_id, SkillPackage.deleted_at.is_(None),
                   SkillPackage.is_draft.is_(False)).order_by(SkillPackage.name)
            .execution_options(populate_existing=True)
        )).all()
        return [_snapshot(skill) for skill in skills]


class SqlAlchemySkillManagementRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._loaded: dict[UUID, SkillPackage] = {}

    def loaded(self, item_id: UUID) -> SkillPackage:
        return self._loaded[item_id]

    async def list(self) -> list[SkillSnapshot]:
        items = (await self._session.scalars(
            select(SkillPackage).where(SkillPackage.deleted_at.is_(None)).order_by(SkillPackage.name)
        )).all()
        self._loaded.update({item.id: item for item in items})
        return [_snapshot(item) for item in items]

    async def get(self, item_id: UUID) -> SkillSnapshot | None:
        item = await self._session.get(SkillPackage, item_id)
        if item is None:
            return None
        self._loaded[item.id] = item
        return _snapshot(item)

    async def working(self, item_id: UUID) -> SkillSnapshot | None:
        item = await self._session.scalar(select(SkillPackage).where(SkillPackage.id == item_id)
                                          .with_for_update().execution_options(populate_existing=True))
        if item is None:
            return None
        item = await PublicationStore(self._session).working("skills", item)
        self._loaded[item.id] = item
        return _snapshot(item)

    async def agent_bindings(self, agent_id: UUID) -> tuple[list[str], dict[str, list[str]]] | None:
        store = PublicationStore(self._session)
        agent = await store.lock_resource(AgentConfig, agent_id)
        if agent is None or agent.deleted_at is not None:
            return None
        agent = await store.working("agents", agent)
        return list(agent.allowed_mcp_ids), dict(agent.mcp_tools_json)

    async def create(self, data: dict[str, Any]) -> UUID:
        item = SkillPackage(id=uuid4(), **data)
        self._session.add(item)
        await self._session.flush()
        await self._session.refresh(item)
        await PublicationStore(self._session).baseline("skills", item)
        self._loaded[item.id] = item
        return item.id

    async def update(self, item_id: UUID, data: SkillData, expected: int | None = None,
                     expected_published: int | None = None) -> None:
        item = await self._session.get(SkillPackage, item_id)
        await PublicationStore(self._session).save(
            "skills", item, dict(data), draft=data["is_draft"], expected=expected,
            expected_published=expected_published,
        )
        await self._session.refresh(item)
        self._loaded[item_id] = await PublicationStore(self._session).working("skills", item)

    def trash(self, item_id: UUID, deleted_at: datetime) -> None:
        self._loaded[item_id].deleted_at = deleted_at

    async def assign(self, item_id: UUID, agent_id: UUID) -> bool:
        return await self._stage_assignment(item_id, agent_id, assign=True)

    async def unassign(self, item_id: UUID, agent_id: UUID) -> bool:
        return await self._stage_assignment(item_id, agent_id, assign=False)

    async def _stage_assignment(self, item_id: UUID, agent_id: UUID, *, assign: bool) -> bool:
        store = PublicationStore(self._session)
        agent = await store.lock_resource(AgentConfig, agent_id)
        if agent is None:
            raise RuntimeError("Agent disappeared during assignment")
        state = await store.baseline("agents", agent)
        snapshot = state.draft_snapshot or {}
        skills = snapshot.get("skill_ids")
        if skills is None:
            skills = await store.agent_skill_ids(agent_id)
        skills = list(skills)
        skill_id = str(item_id)
        if (skill_id in skills) == assign:
            return False
        if assign:
            skills.append(skill_id)
        else:
            skills.remove(skill_id)
        await store.save("agents", agent, {"skill_ids": skills}, draft=True)
        return True


def create_skill(payload: SkillCreate) -> SkillPackage:
    return SkillPackage(**payload.model_dump(mode="json"))


def update_skill(skill: SkillPackage, payload: SkillUpdate) -> None:
    merged = merge_update(_data(skill), payload.model_dump(exclude_unset=True))
    validated = SkillCreate.model_validate(merged)
    for key, value in validated.model_dump(mode="json").items():
        setattr(skill, key, value)


def skill_file(skill: SkillPackage, path: str | None = None) -> str:
    return read_skill_file(_snapshot(skill), PydanticStoredSkillValidator(), path)


async def assigned_skill_instructions(
    session: AsyncSession, agent_id: UUID, authorize: Callable[[UUID], Awaitable[bool]]
) -> list[tuple[UUID, str]]:
    return await get_instructions(
        SqlAlchemySkillRepository(session), PydanticStoredSkillValidator(), agent_id, authorize,
    )
