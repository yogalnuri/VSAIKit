from typing import Annotated
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1.common import commit
from app.application.skill_management import SkillConflict, SkillForbidden, SkillNotFound
from app.application.skills import InvalidStoredSkill
from app.composition import skill_management_service
from app.identity.api import CurrentUser, IdentityRoute, Session, require_admin
from app.identity.grants import ResourceType, authorize_resource
from app.models.skill import SkillPackage
from app.schemas.configuration import SkillCreate, SkillRead, SkillUpdate
from app.domain.errors import MCPBindingError

router = APIRouter(prefix="/skills", tags=["skills"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


class SkillAccessRead(SkillRead):
    can_modify: bool


def _service(session: AsyncSession, identity: AsyncSession, actor: CurrentUser):
    async def authorize(kind: ResourceType, item_id: UUID, modify: bool) -> bool:
        return await authorize_resource(identity, actor, kind, item_id, modify=modify)
    return skill_management_service(session, authorize)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, SkillNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, SkillConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, SkillForbidden):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, InvalidStoredSkill):
        return HTTPException(status_code=422, detail="Invalid skill package")
    return HTTPException(status_code=422, detail=str(exc))


async def permitted_skill(
    app_session: AsyncSession, identity_session: AsyncSession, actor: CurrentUser,
    item_id: UUID, *, modify: bool = False,
) -> SkillPackage:
    service, repository = _service(app_session, identity_session, actor)
    try:
        await service.get(item_id, modify=modify)
    except SkillNotFound as exc:
        raise _error(exc) from exc
    return repository.loaded(item_id)


@router.get("", response_model=list[SkillAccessRead])
async def list_skills(session: DB, identity: Session, actor: CurrentUser):
    service, repository = _service(session, identity, actor)
    items = await service.list(actor.role)
    return [SkillAccessRead(**SkillRead.model_validate(repository.loaded(skill.id)).model_dump(),
                            can_modify=can_modify) for skill, can_modify in items]


@router.post("", response_model=SkillRead, status_code=status.HTTP_201_CREATED)
async def create_package(payload: SkillCreate, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    service, repository = _service(session, identity, actor)
    try:
        item_id = await service.create(payload.model_dump(mode="json"), actor.role)
    except (SkillNotFound, SkillForbidden, MCPBindingError) as exc:
        raise _error(exc) from exc
    await commit(session)
    skill = repository.loaded(item_id)
    await session.refresh(skill)
    return skill


@router.get("/{item_id}", response_model=SkillRead)
async def read_package(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    return await permitted_skill(session, identity, actor, item_id)


@router.patch("/{item_id}", response_model=SkillRead)
async def update_package(
    item_id: UUID, payload: SkillUpdate, session: DB, identity: Session, actor: CurrentUser
):
    service, repository = _service(session, identity, actor)
    try:
        await service.update(item_id, payload.model_dump(exclude_unset=True))
    except (SkillNotFound, MCPBindingError, InvalidStoredSkill) as exc:
        raise _error(exc) from exc
    await commit(session)
    skill = repository.loaded(item_id)
    await session.refresh(skill)
    return skill


async def validate_skill_mcp(
    session: AsyncSession, identity: AsyncSession, actor: CurrentUser, ids: list[UUID] | list[str],
    tools: dict[str, list[str]] | None, draft: bool, current: dict[str, list[str]] | None = None,
) -> dict[str, list[str]]:
    try:
        return await _service(session, identity, actor)[0].validate_bindings(ids, tools, draft, current)
    except (SkillNotFound, MCPBindingError) as exc:
        raise _error(exc) from exc


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_package(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    service, _ = _service(session, identity, actor)
    if await service.trash(item_id, datetime.now(timezone.utc), actor.role):
        await commit(session)
    return Response(status_code=204)


@router.put("/{item_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_to_agent(
    item_id: UUID, agent_id: UUID, session: DB, identity: Session, actor: CurrentUser
):
    try:
        changed = await _service(session, identity, actor)[0].assign(item_id, agent_id)
    except (SkillNotFound, SkillConflict) as exc:
        raise _error(exc) from exc
    if changed:
        await commit(session)
    return Response(status_code=204)


@router.delete("/{item_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_agent(
    item_id: UUID, agent_id: UUID, session: DB, identity: Session, actor: CurrentUser
):
    try:
        changed = await _service(session, identity, actor)[0].unassign(item_id, agent_id)
    except SkillNotFound as exc:
        raise _error(exc) from exc
    if changed:
        await commit(session)
    return Response(status_code=204)
