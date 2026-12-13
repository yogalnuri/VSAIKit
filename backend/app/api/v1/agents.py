from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.application.agents import Agent, AgentConflict, AgentInvalid, AgentNotFound
from app.composition import agent_service
from app.schemas.configuration import (
    AgentCreate, AgentRead, AgentUpdate, AgentVersionRead, AgentVersionSummary,
)
from app.domain.errors import MCPBindingError
from app.domain.publication import PublicationConflict

router = APIRouter(prefix="/agents", tags=["agents"], dependencies=[Depends(get_current_user)])
DB = Annotated[AsyncSession, Depends(get_db)]


async def locked_agent(session: AsyncSession, item_id: UUID) -> Agent:
    try:
        return await agent_service(session).get(item_id, lock=True)
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def validate_references(session: AsyncSession, model_id: UUID | None, prompt_id: UUID | None, draft: bool = False) -> None:
    try:
        await agent_service(session).validate_references(model_id, prompt_id, draft)
    except AgentInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def serialize_mcp_ids(values: dict[str, Any]) -> dict[str, Any]:
    if "allowed_mcp_ids" in values:
        values["allowed_mcp_ids"] = [str(item) for item in values["allowed_mcp_ids"]]
    return values


@router.get("", response_model=list[AgentRead])
async def list_agents(session: DB):
    return await agent_service(session).list()


@router.post("", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(payload: AgentCreate, session: DB):
    try:
        return await agent_service(session).create(payload.model_dump(), payload.model_fields_set)
    except (MCPBindingError, AgentInvalid) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (AgentConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}", response_model=AgentRead)
async def read_agent(item_id: UUID, session: DB):
    try:
        return await agent_service(session).get(item_id)
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.patch("/{item_id}", response_model=AgentRead)
@router.put("/{item_id}", response_model=AgentRead)
async def update_agent(item_id: UUID, payload: AgentUpdate, session: DB):
    try:
        return await agent_service(session).update(item_id, payload.model_dump(exclude_unset=True))
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (MCPBindingError, AgentInvalid) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (AgentConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}/versions", response_model=list[AgentVersionSummary])
async def list_versions(item_id: UUID, session: DB):
    try:
        versions = await agent_service(session).versions(item_id)
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [AgentVersionSummary(
        version=item.version, source_version=item.source_version, created_at=item.created_at,
        is_draft=item.snapshot["is_draft"],
    ) for item in versions]


@router.get("/{item_id}/versions/{version}", response_model=AgentVersionRead)
async def read_version(item_id: UUID, version: int, session: DB):
    try:
        agent, stored = await agent_service(session).version(item_id, version)
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return AgentVersionRead(
        **stored.snapshot, id=agent.id, version=stored.version, current_version=agent.version,
        source_version=stored.source_version, created_at=stored.created_at, updated_at=stored.updated_at,
    )


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(item_id: UUID, session: DB):
    try:
        await agent_service(session).trash(item_id, datetime.now(timezone.utc))
    except AgentNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AgentConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
