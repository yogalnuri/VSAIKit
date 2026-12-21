from typing import Annotated, Literal
from uuid import UUID
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.application.trash import TrashConflict, TrashForbidden, TrashNotFound
from app.composition import trash_service
from app.domain.authorization import UserRole
from app.identity.api import CurrentUser, IdentityRoute, Session
from app.identity.grants import ResourceType
from app.infrastructure.grant_repository import SqlAlchemyGrantRepository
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
        "restorable": item.deleted_at + RETENTION > datetime.now(timezone.utc),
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


@router.post("/{kind}/empty")
async def empty_trash(kind: Kind, session: DB, identity: Session, actor: CurrentUser):
    try:
        result = await trash_service(session).empty(UserRole(actor.role), kind)
    except TrashForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except TrashConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Las referencias han cambiado; recarga y vuelve a intentarlo.") from exc
    if result.deleted:
        grants = SqlAlchemyGrantRepository(identity)
        try:
            resource_type = {"agents": ResourceType.AGENT, "prompts": ResourceType.PROMPT, "skills": ResourceType.SKILL}[kind]
            for item_id in result.deleted:
                await grants.remove_grants(resource_type, item_id)
            await grants.commit()
        except SQLAlchemyError as exc:
            await identity.rollback()
            ids = ", ".join(str(item_id) for item_id in result.deleted)
            raise HTTPException(status_code=500, detail=(
                f"Los elementos {ids} se eliminaron, pero no se pudieron limpiar sus permisos."
            )) from exc
    return {
        "deleted": len(result.deleted),
        "blocked": [{"id": str(item.id), "name": item.name, "reason": item.reason} for item in result.blocked],
    }
