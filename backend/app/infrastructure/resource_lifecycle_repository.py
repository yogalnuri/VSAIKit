"""SQL persistence for expired resources and associated agent snapshots."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.resource_lifecycle import AffectedAgent
from app.application.agent_templates import AgentTemplate
from app.infrastructure.agent_versions import snapshot_version
from app.infrastructure.project_repository import SqlAlchemyProjectRepository
from app.models import AgentConfig, LLMModelConfig, PromptTemplate, SkillPackage


class SqlAlchemyExpiredResourceRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._agents: dict[UUID, AgentConfig] = {}

    async def detach_projects(self, cutoff: datetime) -> None:
        await SqlAlchemyProjectRepository(self._session).detach_expired_resources(cutoff)

    async def delete_agents(self, cutoff: datetime) -> None:
        await self._session.execute(delete(AgentConfig).where(AgentConfig.deleted_at <= cutoff))

    async def agents_with_expired_prompts(self, cutoff: datetime) -> list[AffectedAgent]:
        expired_prompts = select(PromptTemplate.id).where(PromptTemplate.deleted_at <= cutoff)
        agents = (await self._session.scalars(
            select(AgentConfig).where(AgentConfig.prompt_id.in_(expired_prompts))
            .order_by(AgentConfig.id).with_for_update().execution_options(populate_existing=True)
        )).all()
        self._agents = {item.id: item for item in agents}
        result = []
        for item in agents:
            model = await self._session.get(LLMModelConfig, item.llm_model_id) if item.llm_model_id else None
            result.append(AffectedAgent(item.id, item.version, AgentTemplate(
                item.name, item.role, item.description, model.model_identifier if model else "",
                item.tools or [], item.agent_sections or {}, item.template_content,
            )))
        return result

    async def invalidate_agent(
        self, agent_id: UUID, source_version: int, next_version: int,
        sections: dict[str, str], content: str, *, is_draft: bool, prompt_id: UUID | None,
    ) -> None:
        agent = self._agents[agent_id]
        agent.prompt_id = prompt_id
        agent.is_draft = is_draft
        agent.agent_sections = sections
        agent.template_content = content
        agent.version = next_version
        snapshot_version(self._session, agent, source_version)

    async def delete_prompts(self, cutoff: datetime) -> None:
        await self._session.execute(delete(PromptTemplate).where(PromptTemplate.deleted_at <= cutoff))

    async def delete_skills(self, cutoff: datetime) -> None:
        await self._session.execute(delete(SkillPackage).where(SkillPackage.deleted_at <= cutoff))
