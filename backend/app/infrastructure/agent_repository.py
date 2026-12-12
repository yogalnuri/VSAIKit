"""SQL-backed agent configuration and version repository."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.agents import Agent, AgentConflict, AgentVersion as AgentVersionData, ModelReference, PromptReference
from app.infrastructure.agent_versions import snapshot_version
from app.models import AgentConfig, AgentVersion, LLMModelConfig, PromptTemplate


def _snapshot(agent: AgentConfig) -> Agent:
    return Agent(
        agent.id, agent.name, agent.role, agent.description, agent.llm_model_id, agent.prompt_id,
        list(agent.allowed_mcp_ids), dict(agent.mcp_tools_json), agent.requires_approval,
        agent.routing_instructions, list(agent.tools),
        dict(agent.agent_sections), agent.version, agent.is_draft, agent.template_content,
        agent.deleted_at, agent.created_at, agent.updated_at,
        agent.response_template,
        agent.response_template_name,
    )


def _version(item: AgentVersion) -> AgentVersionData:
    return AgentVersionData(item.version, item.source_version, item.snapshot, item.created_at, item.updated_at)


class SqlAlchemyAgentRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AgentConflict("Resource conflicts with existing data or is still referenced") from exc

    async def list(self) -> list[Agent]:
        agents = (await self._session.scalars(select(AgentConfig).where(
            AgentConfig.deleted_at.is_(None)
        ).order_by(AgentConfig.name))).all()
        return [_snapshot(agent) for agent in agents]

    async def get(self, item_id: UUID, *, lock: bool = False) -> Agent | None:
        if lock:
            agent = await self._session.scalar(
                select(AgentConfig).where(AgentConfig.id == item_id, AgentConfig.deleted_at.is_(None))
                .with_for_update().execution_options(populate_existing=True)
            )
        else:
            agent = await self._session.get(AgentConfig, item_id)
        return None if agent is None else _snapshot(agent)

    async def model_reference(self, item_id: UUID) -> ModelReference | None:
        model = await self._session.get(LLMModelConfig, item_id)
        return None if model is None else ModelReference(model.is_available, model.model_identifier)

    async def prompt_reference(self, item_id: UUID) -> PromptReference | None:
        prompt = await self._session.get(PromptTemplate, item_id)
        return None if prompt is None else PromptReference(
            prompt.deleted_at is not None, prompt.is_draft, prompt.is_active
        )

    async def version_exists(self, agent_id: UUID, version: int) -> bool:
        return await self._session.scalar(select(AgentVersion.id).where(
            AgentVersion.agent_id == agent_id, AgentVersion.version == version,
        )) is not None

    async def versions(self, agent_id: UUID) -> list[AgentVersionData]:
        items = (await self._session.scalars(select(AgentVersion).where(
            AgentVersion.agent_id == agent_id
        ).order_by(AgentVersion.version.desc()))).all()
        return [_version(item) for item in items]

    async def version(self, agent_id: UUID, version: int) -> AgentVersionData | None:
        item = await self._session.scalar(select(AgentVersion).where(
            AgentVersion.agent_id == agent_id, AgentVersion.version == version,
        ))
        return None if item is None else _version(item)

    async def create(self, values: dict[str, Any]) -> Agent:
        agent = AgentConfig(**values)
        self._session.add(agent)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise AgentConflict("Resource conflicts with existing data or is still referenced") from exc
        snapshot_version(self._session, agent)
        await self._commit()
        await self._session.refresh(agent)
        return _snapshot(agent)

    async def update(self, item_id: UUID, values: dict[str, Any], version: int, source: int) -> Agent:
        agent = await self._session.get(AgentConfig, item_id)
        if agent is None:
            raise RuntimeError("Agent disappeared during update")
        for key, value in values.items():
            setattr(agent, key, value)
        agent.version = version
        snapshot_version(self._session, agent, source)
        await self._commit()
        await self._session.refresh(agent)
        return _snapshot(agent)

    async def trash(self, item_id: UUID, deleted_at: datetime) -> None:
        agent = await self._session.get(AgentConfig, item_id)
        if agent is None:
            raise RuntimeError("Agent disappeared during deletion")
        agent.deleted_at = deleted_at
        await self._commit()
