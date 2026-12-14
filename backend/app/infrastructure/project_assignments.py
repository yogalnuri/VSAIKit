"""SQLAlchemy adapter for project assignment reads."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.projects import AgentResource, ModelResource, ProjectResource, Resource, SkillResource
from app.domain.authorization import ResourceType
from app.models import AgentConfig, AgentSkill, LLMModelConfig, LLMProvider, PromptTemplate, SkillPackage


class SqlAlchemyProjectAssignmentRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def enabled_provider_kinds(self) -> set[str]:
        kinds = await self._session.scalars(select(LLMProvider.kind).where(LLMProvider.enabled.is_(True)))
        return set(kinds.all())

    async def resource(self, kind: ResourceType, item_id: UUID) -> ProjectResource | None:
        model = {
            ResourceType.AGENT: AgentConfig, ResourceType.PROMPT: PromptTemplate,
            ResourceType.SKILL: SkillPackage, ResourceType.MODEL: LLMModelConfig,
        }[kind]
        item = await self._session.get(model, item_id, populate_existing=True)
        if item is None:
            return None
        if isinstance(item, LLMModelConfig):
            return ModelResource(Resource(item.id, None, False, item.is_available), item.provider)
        resource = Resource(item.id, item.deleted_at, item.is_draft, getattr(item, "is_active", True))
        if isinstance(item, AgentConfig):
            return AgentResource(
                resource, item.prompt_id, list(item.allowed_mcp_ids), dict(item.mcp_tools_json), item.role,
            )
        if isinstance(item, SkillPackage):
            return SkillResource(resource, dict(item.mcp_tools_json))
        return resource

    async def standard_skills(self, agent_id: UUID) -> list[Resource]:
        items = (await self._session.scalars(
            select(SkillPackage).join(AgentSkill, AgentSkill.skill_id == SkillPackage.id)
            .where(AgentSkill.agent_id == agent_id).order_by(SkillPackage.name)
        )).all()
        return [Resource(item.id, item.deleted_at, item.is_draft, item.is_active) for item in items]

