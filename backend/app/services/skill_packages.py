from collections.abc import Awaitable, Callable
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.skill import AgentSkill, SkillPackage
from app.schemas.configuration import SkillCreate, SkillUpdate


def create_skill(payload: SkillCreate) -> SkillPackage:
    return SkillPackage(**payload.model_dump(mode="json"))


def update_skill(skill: SkillPackage, payload: SkillUpdate) -> None:
    current = {
        "name": skill.name,
        "description": skill.description,
        "format": skill.format,
        "entrypoint": skill.entrypoint,
        "files": skill.files,
        "is_active": skill.is_active,
    }
    validated = SkillCreate.model_validate({**current, **payload.model_dump(exclude_unset=True)})
    for key, value in validated.model_dump(mode="json").items():
        setattr(skill, key, value)


def skill_file(skill: SkillPackage, path: str | None = None) -> str:
    if not skill.is_active:
        raise ValueError("Skill package is inactive")
    try:
        validated = SkillCreate.model_validate(skill)
    except ValidationError as exc:
        raise ValueError("Stored skill package is invalid") from exc
    key = validated.entrypoint if path is None else path
    if key not in validated.files:
        raise ValueError("Skill package file does not exist")
    return validated.files[key]


async def assigned_skill_instructions(
    session: AsyncSession, agent_id: UUID, authorize: Callable[[UUID], Awaitable[bool]]
) -> list[tuple[UUID, str]]:
    skills = (await session.scalars(
        select(SkillPackage).join(AgentSkill, AgentSkill.skill_id == SkillPackage.id)
        .where(AgentSkill.agent_id == agent_id).order_by(SkillPackage.name)
        .execution_options(populate_existing=True)
    )).all()
    result = []
    for skill in skills:
        if not await authorize(skill.id):
            raise PermissionError("Skill package is not authorized")
        result.append((skill.id, skill_file(skill)))
    return result
