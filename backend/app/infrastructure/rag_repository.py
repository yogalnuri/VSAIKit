from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.rag import RagDefinition


class RagNameConflict(Exception):
    pass


async def project_ids_by_rag(session: AsyncSession, rag_ids: list[UUID]) -> dict[UUID, list[UUID]]:
    if not rag_ids:
        return {}
    rows = await session.execute(
        select(Project.rag_definition_id, Project.id).where(Project.rag_definition_id.in_(rag_ids))
    )
    grouped: dict[UUID, list[UUID]] = {}
    for rag_id, project_id in rows.all():
        grouped.setdefault(rag_id, []).append(project_id)
    return grouped


async def all_rag_definitions(session: AsyncSession) -> list[RagDefinition]:
    return list((await session.scalars(select(RagDefinition).order_by(RagDefinition.name))).all())


async def rag_name_taken(session: AsyncSession, name: str, current_id: UUID | None) -> bool:
    query = select(RagDefinition.id).where(func.lower(RagDefinition.name) == name.lower())
    if current_id is not None:
        query = query.where(RagDefinition.id != current_id)
    return (await session.execute(query)).first() is not None


async def insert_rag_definition(session: AsyncSession, definition: RagDefinition) -> None:
    """Persist a new RAG; a unique-name race surfaces as RagNameConflict."""
    session.add(definition)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise RagNameConflict from exc


async def rag_exists(session: AsyncSession, rag_id: UUID) -> bool:
    return await session.get(RagDefinition, rag_id) is not None
