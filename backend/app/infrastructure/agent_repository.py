"""SQL-backed agent configuration and version repository."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.agents import Agent, AgentConflict, AgentInvalid, AgentVersion as AgentVersionData, ModelReference, PromptReference
from app.application.skill_management import SkillConflict, validate_agent_skill_bindings
from app.infrastructure.agent_versions import snapshot_version
from app.models import AgentConfig, AgentVersion, LLMModelConfig, PromptTemplate
from app.infrastructure.publications import PublicationStore
from app.models.skill import AgentSkill, SkillPackage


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


def _conflict(exc: IntegrityError) -> AgentConflict:
    if getattr(exc.orig.__cause__, "constraint_name", None) == "agent_configs_name_key":
        return AgentConflict(
            "Ya existe un agente con ese nombre, incluso si está en la papelera. "
            "Usa otro nombre o modifica el agente existente."
        )
    return AgentConflict("Resource conflicts with existing data or is still referenced")


class SqlAlchemyAgentRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise _conflict(exc) from exc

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
        if agent is not None and lock:
            agent = await PublicationStore(self._session).working("agents", agent)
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
        state = await PublicationStore(self._session).find("agents", agent_id)
        if state and version in (state.draft_version, state.published_version):
            return True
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
            raise _conflict(exc) from exc
        await self._session.refresh(agent)
        await PublicationStore(self._session).baseline("agents", agent)
        if not agent.is_draft:
            snapshot_version(self._session, agent)
        await self._commit()
        await self._session.refresh(agent)
        return _snapshot(agent)

    async def update(self, item_id: UUID, values: dict[str, Any], version: int, source: int) -> Agent:
        agent = await self._session.get(AgentConfig, item_id)
        if agent is None:
            raise RuntimeError("Agent disappeared during update")
        expected = values.pop("expected_draft_revision", None)
        store = PublicationStore(self._session)
        desired_skills = None
        if not values.get("is_draft", True):
            state = await store.baseline("agents", agent)
            pending = {**(state.draft_snapshot or {}), **values}
            desired_skills = pending.get("skill_ids")
            if desired_skills is None:
                desired_skills = await store.agent_skill_ids(item_id)
            for skill_id in desired_skills:
                skill = await self._session.scalar(select(SkillPackage).where(
                    SkillPackage.id == UUID(skill_id)
                ).with_for_update().execution_options(populate_existing=True))
                if skill is None or skill.deleted_at is not None or skill.is_draft or not skill.is_active:
                    raise AgentInvalid("Las skills del agente deben estar publicadas y activas.")
                try:
                    validate_agent_skill_bindings(
                        skill.mcp_tools_json, pending.get("allowed_mcp_ids", agent.allowed_mcp_ids),
                        pending.get("mcp_tools_json", agent.mcp_tools_json),
                    )
                except SkillConflict as exc:
                    raise AgentInvalid(str(exc)) from exc
        try:
            result = await store.save(
                "agents", agent, values, draft=values.get("is_draft", True), expected=expected,
            )
        except IntegrityError as exc:
            await self._session.rollback()
            raise _conflict(exc) from exc
        if desired_skills is not None:
            desired = {UUID(item) for item in desired_skills}
            current = {UUID(item) for item in await store.agent_skill_ids(item_id)}
            if current - desired:
                await self._session.execute(delete(AgentSkill).where(
                    AgentSkill.agent_id == item_id, AgentSkill.skill_id.in_(current - desired),
                ))
            self._session.add_all([AgentSkill(agent_id=item_id, skill_id=skill_id)
                                   for skill_id in desired - current])
        if not result["is_draft"] and await self._session.scalar(select(AgentVersion.id).where(
            AgentVersion.agent_id == item_id, AgentVersion.version == agent.version,
        )) is None:
            snapshot_version(self._session, agent, source if source < agent.version else None)
        await self._commit()
        await self._session.refresh(agent)
        if result["is_draft"]:
            agent = await PublicationStore(self._session).working("agents", agent)
            agent.version = result["version"]
        return _snapshot(agent)

    async def trash(self, item_id: UUID, deleted_at: datetime) -> None:
        agent = await self._session.get(AgentConfig, item_id)
        if agent is None:
            raise RuntimeError("Agent disappeared during deletion")
        agent.deleted_at = deleted_at
        await self._commit()
