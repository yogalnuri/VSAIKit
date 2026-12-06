"""Use cases for skill updates and authorized instruction retrieval."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, TypedDict
from uuid import UUID


class SkillData(TypedDict):
    name: str
    description: str | None
    format: str
    entrypoint: str
    files: dict[str, str]
    is_active: bool
    is_draft: bool
    template_content: str
    title: str
    license: str
    compatibility: str
    tools: list[str]
    skill_sections: dict[str, str]
    allowed_mcp_ids: list[str]
    mcp_tools_json: dict[str, list[str]]


@dataclass(frozen=True)
class SkillSnapshot:
    id: UUID
    is_active: bool
    is_draft: bool
    is_deleted: bool
    data: SkillData
    deleted_at: datetime | None = None


class InvalidStoredSkill(ValueError):
    pass


class StoredSkillValidator(Protocol):
    def validate(self, data: SkillData) -> SkillData: ...


class SkillRepository(Protocol):
    async def assigned(self, agent_id: UUID) -> list[SkillSnapshot]: ...


def merge_update(current: SkillData, changes: dict[str, Any]) -> dict[str, Any]:
    merged = {**current, **changes}
    if "skill_sections" in changes:
        merged["skill_sections"] = {**current["skill_sections"], **changes["skill_sections"]}
    if "template_content" in changes and "files" not in changes:
        merged["files"] = {**merged["files"], merged["entrypoint"]: changes["template_content"]}
    if "skill_sections" not in changes and (
        "template_content" in changes or (
            "files" in changes and merged["entrypoint"] in changes["files"] and
            changes["files"][merged["entrypoint"]] != current["files"].get(current["entrypoint"])
        )
    ):
        merged.pop("skill_sections", None)
    return merged


def skill_file(skill: SkillSnapshot, validator: StoredSkillValidator, path: str | None = None) -> str:
    if not skill.is_active or skill.is_draft or skill.is_deleted:
        raise ValueError("Skill package is inactive")
    validated = validator.validate(skill.data)
    key = validated["entrypoint"] if path is None else path
    if key not in validated["files"]:
        raise ValueError("Skill package file does not exist")
    return validated["files"][key]


async def assigned_skill_instructions(
    repository: SkillRepository, validator: StoredSkillValidator, agent_id: UUID,
    authorize: Callable[[UUID], Awaitable[bool]],
) -> list[tuple[UUID, str]]:
    result = []
    for skill in await repository.assigned(agent_id):
        if not await authorize(skill.id):
            raise PermissionError("Skill package is not authorized")
        result.append((skill.id, skill_file(skill, validator)))
    return result
