from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.identity.grants import ResourceType
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate, SkillPackage
from app.models.project import Project

RESOURCE_MODELS = {
    ResourceType.AGENT: AgentConfig,
    ResourceType.PROMPT: PromptTemplate,
    ResourceType.MODEL: LLMModelConfig,
    ResourceType.SKILL: SkillPackage,
    ResourceType.MCP: MCPServerConfig,
    ResourceType.PROJECT: Project,
}


def resource_lookup(
    sessions: async_sessionmaker[AsyncSession],
) -> Callable[[ResourceType, UUID], Awaitable[bool]]:
    async def exists(kind: ResourceType, resource_id: UUID) -> bool:
        async with sessions() as session:
            resource = await session.get(RESOURCE_MODELS[kind], resource_id)
            return resource is not None and getattr(resource, "deleted_at", None) is None

    return exists
