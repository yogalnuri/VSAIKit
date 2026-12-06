"""SQL lookup adapter for identity-scoped configuration."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.authorization import ResourceType
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate, SkillPackage

_MODELS = {
    ResourceType.AGENT: AgentConfig, ResourceType.MODEL: LLMModelConfig,
    ResourceType.MCP: MCPServerConfig, ResourceType.PROMPT: PromptTemplate, ResourceType.SKILL: SkillPackage,
}


class SqlAlchemyConfigurationResourceRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def ids(self, kind: ResourceType) -> list[UUID]:
        model = _MODELS[kind]
        return list((await self._session.scalars(select(model.id))).all())

    async def exists(self, kind: ResourceType, item_id: UUID, *, include_deleted: bool = False) -> bool:
        item = await self._session.get(_MODELS[kind], item_id)
        return item is not None and (include_deleted or getattr(item, "deleted_at", None) is None)
