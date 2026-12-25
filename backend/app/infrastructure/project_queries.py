from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeChunk, LLMProvider, MCPServerConfig, SkillPackage
from app.models.project import ProjectAgent, ProjectAgentParent, ProjectWorkflow


async def assigned_agent_ids(session: AsyncSession, project_id: UUID) -> set[UUID]:
    return set((await session.scalars(
        select(ProjectAgent.agent_id).where(ProjectAgent.project_id == project_id)
    )).all())


async def agent_parent_links(session: AsyncSession, project_id: UUID) -> dict[UUID, list[UUID]]:
    parents: dict[UUID, list[UUID]] = {}
    for child_id, parent_id in (await session.execute(
        select(ProjectAgentParent.agent_id, ProjectAgentParent.parent_agent_id)
        .where(ProjectAgentParent.project_id == project_id)
    )).all():
        parents.setdefault(child_id, []).append(parent_id)
    return parents


async def project_workflows(session: AsyncSession, project_id: UUID) -> list[ProjectWorkflow]:
    return list((await session.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == project_id).order_by(ProjectWorkflow.created_at)
    )).all())


async def provider_by_kind(session: AsyncSession, kind: str) -> LLMProvider | None:
    return await session.scalar(select(LLMProvider).where(LLMProvider.kind == kind))


async def providers_by_kinds(session: AsyncSession, kinds: list[str]) -> list[LLMProvider]:
    if not kinds:
        return []
    return list((await session.scalars(select(LLMProvider).where(LLMProvider.kind.in_(kinds)))).all())


async def mcp_servers_by_ids(session: AsyncSession, ids: list[UUID]) -> list[MCPServerConfig]:
    if not ids:
        return []
    return list((await session.scalars(select(MCPServerConfig).where(MCPServerConfig.id.in_(ids)))).all())


async def skills_by_ids(session: AsyncSession, ids: list[UUID]) -> list[SkillPackage]:
    if not ids:
        return []
    return list((await session.scalars(select(SkillPackage).where(SkillPackage.id.in_(ids)))).all())


async def project_knowledge_chunks(
    session: AsyncSession, project_id: UUID, agent_ids: list[UUID],
) -> list[KnowledgeChunk]:
    return list((await session.scalars(
        select(KnowledgeChunk).where(
            KnowledgeChunk.project_id == project_id,
            or_(KnowledgeChunk.agent_id.is_(None), KnowledgeChunk.agent_id.in_(agent_ids)),
        ).order_by(KnowledgeChunk.source_name, KnowledgeChunk.id)
    )).all())
