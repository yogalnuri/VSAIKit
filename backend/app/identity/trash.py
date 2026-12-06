from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.application.trash import TrashConflict, TrashForbidden, TrashNotFound
from app.composition import trash_service
from app.domain.authorization import UserRole
from app.identity.api import CurrentUser, IdentityRoute
from app.services.resource_lifecycle import RETENTION

router = APIRouter(prefix="/trash", route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]
Kind = Literal["agents", "prompts", "skills"]


@router.get("")
async def list_trash(session: DB, actor: CurrentUser):
    try:
        items = await trash_service(session).list(UserRole(actor.role))
    except TrashForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return [{
        "id": str(item.id), "kind": item.kind, "name": item.name,
        "deleted_at": item.deleted_at, "expires_at": item.deleted_at + RETENTION,
    } for item in items]


@router.post("/{kind}/{item_id}/restore")
async def restore_resource(kind: Kind, item_id: UUID, session: DB, actor: CurrentUser):
    try:
        await trash_service(session).restore(UserRole(actor.role), kind, item_id)
    except TrashForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except TrashNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TrashConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"restored": True}
