"""Publication API for the existing single-user legacy configuration surface."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.api.v1 import agents, prompts, mcp_servers
from app.api.v1.agents import DB
from app.domain.publication import NoPublicationDraft, PublicationConflict
from app.infrastructure.publications import PublicationStore
from app.models import AgentConfig, PromptTemplate, MCPServerConfig
from app.schemas.configuration import AgentUpdate, PromptUpdate, MCPServerUpdate

Kind = Literal["agents", "prompts", "mcp-servers"]
router = APIRouter(prefix="/publications", tags=["publications"],
                   dependencies=[Depends(get_current_user)])
MODELS = {"agents": AgentConfig, "prompts": PromptTemplate, "mcp-servers": MCPServerConfig}


class PublishRequest(BaseModel):
    expected_draft_revision: int = Field(ge=1)


async def resource(kind: Kind, item_id: UUID, session: AsyncSession, *, lock: bool = False) -> PublicationStore:
    store = PublicationStore(session)
    row = await (store.lock_resource(MODELS[kind], item_id) if lock else session.get(MODELS[kind], item_id))
    if row is None or getattr(row, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail="Resource not found")
    await store.baseline(kind, row)
    return store


@router.get("/{kind}/{resource_id}")
async def publication_status(kind: Kind, resource_id: UUID, session: DB):
    store = await resource(kind, resource_id, session)
    await session.commit()
    return await store.status(kind, resource_id)


@router.get("/{kind}/{resource_id}/versions")
async def publication_versions(kind: Kind, resource_id: UUID, session: DB):
    store = await resource(kind, resource_id, session)
    await session.commit()
    return await store.versions(kind, resource_id)


@router.post("/{kind}/{resource_id}/publish")
async def publish_resource(kind: Kind, resource_id: UUID, payload: PublishRequest, session: DB):
    store = await resource(kind, resource_id, session, lock=True)
    try:
        state = await store.require_draft(kind, resource_id, payload.expected_draft_revision)
        schema, handler = {
            "agents": (AgentUpdate, agents.update_agent),
            "prompts": (PromptUpdate, prompts.update_prompt),
            "mcp-servers": (MCPServerUpdate, mcp_servers.update_server),
        }[kind]
        values = {key: value for key, value in state.draft_snapshot.items() if key in schema.model_fields}
        values.update(is_draft=False, expected_draft_revision=payload.expected_draft_revision)
        await handler(resource_id, schema.model_validate(values), session)
        return await store.status(kind, resource_id)
    except (NoPublicationDraft, PublicationConflict) as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
