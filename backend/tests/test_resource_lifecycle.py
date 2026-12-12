from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models import AgentConfig
from app.services.resource_lifecycle import move_to_trash, restore
from app.schemas.configuration import SkillCreate, SkillUpdate
from app.services.skill_packages import create_skill, update_skill


def test_trash_preserves_original_deletion_time_and_can_be_restored():
    agent = AgentConfig(name="Draft", role="developer", is_draft=True)
    move_to_trash(agent)
    original = agent.deleted_at
    move_to_trash(agent)
    assert agent.deleted_at == original
    restore(agent)
    assert agent.deleted_at is None
    assert agent.is_draft


def test_expired_trash_cannot_be_restored():
    agent = AgentConfig(
        name="Expired", role="developer",
        deleted_at=datetime.now(timezone.utc) - timedelta(days=15),
    )
    with pytest.raises(ValueError):
        restore(agent)


def test_skill_draft_can_be_empty_but_cannot_be_published():
    skill = create_skill(SkillCreate(
        name="incomplete", format="agent_skill", entrypoint="SKILL.md",
        files={"SKILL.md": ""}, is_draft=True,
    ))
    with pytest.raises(ValidationError):
        update_skill(skill, SkillUpdate(is_draft=False))
    assert skill.is_draft


def test_skill_template_updates_its_entrypoint_and_preserves_auxiliary_files():
    skill = create_skill(SkillCreate(
        name="procedure", format="agent_skill", entrypoint="SKILL.md",
        files={"SKILL.md": "Original", "references/help.md": "Reference"},
    ))
    update_skill(skill, SkillUpdate(template_content="Updated"))
    assert "Updated" in skill.files["SKILL.md"]
    assert skill.files["references/help.md"] == "Reference"
    assert "Updated" in skill.template_content
