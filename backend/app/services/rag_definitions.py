from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.rag import normalize_rag_base_url, normalize_rag_name
from app.models.project import Project
from app.models.rag import RagDefinition
from app.schemas.rag import RagDefinitionRead, RagDefinitionWrite


class RagDefinitionNotFound(LookupError):
    pass


class RagDefinitionConflict(ValueError):
    pass


def _read(definition: RagDefinition, project_ids: list[UUID]) -> RagDefinitionRead:
    return RagDefinitionRead(
        id=definition.id,
        name=definition.name,
        description=definition.description,
        base_url=definition.base_url,
        embedding_model=definition.embedding_model,
        project_count=len(project_ids),
        project_ids=project_ids,
    )


async def _project_ids_by_rag(session: AsyncSession, rag_ids: list[UUID]) -> dict[UUID, list[UUID]]:
    if not rag_ids:
        return {}
    rows = await session.execute(
        select(Project.rag_definition_id, Project.id).where(Project.rag_definition_id.in_(rag_ids))
    )
    grouped: dict[UUID, list[UUID]] = {}
    for rag_id, project_id in rows.all():
        grouped.setdefault(rag_id, []).append(project_id)
    return grouped


async def list_rag_definitions(session: AsyncSession) -> list[RagDefinitionRead]:
    definitions = (await session.scalars(select(RagDefinition).order_by(RagDefinition.name))).all()
    grouped = await _project_ids_by_rag(session, [definition.id for definition in definitions])
    return [_read(definition, grouped.get(definition.id, [])) for definition in definitions]


async def _ensure_unique_name(session: AsyncSession, name: str, current_id: UUID | None) -> None:
    query = select(RagDefinition.id).where(func.lower(RagDefinition.name) == name.lower())
    if current_id is not None:
        query = query.where(RagDefinition.id != current_id)
    if (await session.execute(query)).first() is not None:
        raise RagDefinitionConflict("Ya existe un RAG con ese nombre.")


def _apply(definition: RagDefinition, payload: RagDefinitionWrite) -> None:
    definition.name = normalize_rag_name(payload.name)
    definition.description = payload.description.strip()
    definition.base_url = normalize_rag_base_url(payload.base_url)


async def create_rag_definition(
    session: AsyncSession, payload: RagDefinitionWrite, actor_id: UUID
) -> RagDefinitionRead:
    name = normalize_rag_name(payload.name)
    await _ensure_unique_name(session, name, None)
    definition = RagDefinition(created_by=actor_id)
    _apply(definition, payload)
    session.add(definition)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise RagDefinitionConflict("Ya existe un RAG con ese nombre.") from exc
    return _read(definition, [])


async def update_rag_definition(
    session: AsyncSession, rag_id: UUID, payload: RagDefinitionWrite
) -> RagDefinitionRead:
    definition = await session.get(RagDefinition, rag_id)
    if definition is None:
        raise RagDefinitionNotFound("RAG no encontrado.")
    await _ensure_unique_name(session, normalize_rag_name(payload.name), rag_id)
    _apply(definition, payload)
    grouped = await _project_ids_by_rag(session, [rag_id])
    return _read(definition, grouped.get(rag_id, []))


async def assign_project_rag(session: AsyncSession, project: Project, rag_definition_id: UUID | None) -> None:
    if rag_definition_id is not None and await session.get(RagDefinition, rag_definition_id) is None:
        raise RagDefinitionNotFound("RAG no encontrado.")
    project.rag_definition_id = rag_definition_id
