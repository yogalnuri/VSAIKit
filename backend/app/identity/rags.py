from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.domain.rag import RagDefinitionError
from app.identity.api import CurrentUser, IdentityRoute
from app.identity.projects import permitted_project, require_project_manager
from app.schemas.rag import ProjectRagAssign, RagDefinitionRead, RagDefinitionWrite
from app.services.rag_definitions import (
    RagDefinitionConflict, RagDefinitionNotFound, assign_project_rag, create_rag_definition,
    list_rag_definitions, update_rag_definition,
)

router = APIRouter(prefix="/rags", tags=["rags"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[RagDefinitionRead])
async def list_definitions(session: DB, actor: CurrentUser):
    return await list_rag_definitions(session)


@router.post("", response_model=RagDefinitionRead, status_code=status.HTTP_201_CREATED)
async def create_definition(payload: RagDefinitionWrite, session: DB, actor: CurrentUser):
    require_project_manager(actor)
    try:
        result = await create_rag_definition(session, payload, actor.id)
    except (RagDefinitionError, RagDefinitionConflict) as exc:
        await session.rollback()
        raise HTTPException(status_code=409 if isinstance(exc, RagDefinitionConflict) else 422, detail=str(exc)) from exc
    await session.commit()
    return result


@router.put("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_definition(project_id: UUID, payload: ProjectRagAssign, session: DB, actor: CurrentUser):
    require_project_manager(actor)
    project = await permitted_project(session, actor, project_id, lock=True)
    try:
        await assign_project_rag(session, project, payload.rag_definition_id)
    except RagDefinitionNotFound as exc:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RagDefinitionConflict as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await session.commit()


@router.put("/{rag_id}", response_model=RagDefinitionRead)
async def update_definition(rag_id: UUID, payload: RagDefinitionWrite, session: DB, actor: CurrentUser):
    require_project_manager(actor)
    try:
        result = await update_rag_definition(session, rag_id, payload)
    except RagDefinitionNotFound as exc:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RagDefinitionError, RagDefinitionConflict) as exc:
        await session.rollback()
        raise HTTPException(status_code=409 if isinstance(exc, RagDefinitionConflict) else 422, detail=str(exc)) from exc
    await session.commit()
    return result
