from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1.common import commit, get_or_404
from app.domain.authorization import UserRole
from app.identity.api import CurrentUser, IdentityRoute, Session, require_admin
from app.identity.grants import ResourceType, authorize_resource, remove_resource_grants
from app.models import AgentConfig
from app.models.skill import AgentSkill, SkillPackage
from app.schemas.configuration import SkillCreate, SkillRead, SkillUpdate
from app.services.skill_packages import create_skill, update_skill

router = APIRouter(prefix="/skills", tags=["skills"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


class SkillAccessRead(SkillRead):
    can_modify: bool


async def permitted_skill(
    app_session: AsyncSession, identity_session: AsyncSession, actor: CurrentUser,
    item_id: UUID, *, modify: bool = False,
) -> SkillPackage:
    skill = await get_or_404(app_session, SkillPackage, item_id)
    if not await authorize_resource(identity_session, actor, ResourceType.SKILL, item_id, modify=modify):
        raise HTTPException(status_code=404, detail="Resource not found")
    return skill


@router.get("", response_model=list[SkillAccessRead])
async def list_skills(session: DB, identity: Session, actor: CurrentUser):
    skills = (await session.scalars(select(SkillPackage).order_by(SkillPackage.name))).all()
    result = []
    for skill in skills:
        if actor.role == UserRole.ADMINISTRATOR:
            can_modify = True
        else:
            if not await authorize_resource(identity, actor, ResourceType.SKILL, skill.id):
                continue
            can_modify = await authorize_resource(
                identity, actor, ResourceType.SKILL, skill.id, modify=True
            )
        result.append(SkillAccessRead(**SkillRead.model_validate(skill).model_dump(), can_modify=can_modify))
    return result


@router.post("", response_model=SkillRead, status_code=status.HTTP_201_CREATED)
async def create_package(payload: SkillCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    skill = create_skill(payload)
    session.add(skill)
    await commit(session)
    await session.refresh(skill)
    return skill


@router.get("/{item_id}", response_model=SkillRead)
async def read_package(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    return await permitted_skill(session, identity, actor, item_id)


@router.patch("/{item_id}", response_model=SkillRead)
async def update_package(
    item_id: UUID, payload: SkillUpdate, session: DB, identity: Session, actor: CurrentUser
):
    skill = await permitted_skill(session, identity, actor, item_id, modify=True)
    try:
        update_skill(skill, payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid skill package") from exc
    await commit(session)
    await session.refresh(skill)
    return skill


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_package(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    skill = await session.get(SkillPackage, item_id)
    if skill is not None:
        await session.delete(skill)
        await commit(session)
    await remove_resource_grants(identity, ResourceType.SKILL, item_id)
    return Response(status_code=204)


@router.put("/{item_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def assign_to_agent(
    item_id: UUID, agent_id: UUID, session: DB, identity: Session, actor: CurrentUser
):
    skill = await permitted_skill(session, identity, actor, item_id)
    if not await authorize_resource(identity, actor, ResourceType.AGENT, agent_id, modify=True):
        raise HTTPException(status_code=404, detail="Resource not found")
    await get_or_404(session, AgentConfig, agent_id)
    if not skill.is_active:
        raise HTTPException(status_code=409, detail="Skill package is inactive")
    existing = await session.scalar(select(AgentSkill).where(
        AgentSkill.agent_id == agent_id, AgentSkill.skill_id == item_id
    ))
    if existing is None:
        session.add(AgentSkill(agent_id=agent_id, skill_id=item_id))
        await commit(session)
    return Response(status_code=204)


@router.delete("/{item_id}/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_agent(
    item_id: UUID, agent_id: UUID, session: DB, identity: Session, actor: CurrentUser
):
    await permitted_skill(session, identity, actor, item_id)
    if not await authorize_resource(identity, actor, ResourceType.AGENT, agent_id, modify=True):
        raise HTTPException(status_code=404, detail="Resource not found")
    await get_or_404(session, AgentConfig, agent_id)
    existing = await session.scalar(select(AgentSkill).where(
        AgentSkill.agent_id == agent_id, AgentSkill.skill_id == item_id
    ))
    if existing is not None:
        await session.delete(existing)
        await commit(session)
    return Response(status_code=204)
