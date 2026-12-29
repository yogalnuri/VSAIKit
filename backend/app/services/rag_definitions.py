from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.rag import RagDefinitionError, normalize_rag_name
from app.infrastructure.rag_repository import (
    RagNameConflict, all_rag_definitions, insert_rag_definition, project_ids_by_rag, rag_exists, rag_name_taken,
)
from app.infrastructure.rag_url import normalize_rag_base_url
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


async def list_rag_definitions(session: AsyncSession) -> list[RagDefinitionRead]:
    definitions = await all_rag_definitions(session)
    grouped = await project_ids_by_rag(session, [definition.id for definition in definitions])
    return [_read(definition, grouped.get(definition.id, [])) for definition in definitions]


async def _ensure_unique_name(session: AsyncSession, name: str, current_id: UUID | None) -> None:
    if await rag_name_taken(session, name, current_id):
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
    try:
        await insert_rag_definition(session, definition)
    except RagNameConflict as exc:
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
    grouped = await project_ids_by_rag(session, [rag_id])
    return _read(definition, grouped.get(rag_id, []))


async def assign_project_rag(session: AsyncSession, project: Project, rag_definition_id: UUID | None) -> None:
    if rag_definition_id is not None and not await rag_exists(session, rag_definition_id):
        raise RagDefinitionNotFound("RAG no encontrado.")
    if rag_definition_id is not None:
        owners = (await project_ids_by_rag(session, [rag_definition_id])).get(rag_definition_id, [])
        if any(owner != project.id for owner in owners):
            raise RagDefinitionConflict("Este RAG ya está asignado a otro proyecto.")
    project.rag_definition_id = rag_definition_id
