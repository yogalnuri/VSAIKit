import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.skill_template import adapt_skill_document, render_skill_document
from app.schemas.configuration import SkillCreate, SkillSections


def test_legacy_skill_text_is_adapted_without_legacy_fields():
    _, sections = adapt_skill_document(
        "## Cuándo activar esta Skill\n"
        "Utiliza este procedimiento cuando el usuario solicite:\n- Create API\n"
        "## Contenido anterior conservado\nInspect the existing code\n"
        "## Metadatos anteriores conservados\nOld metadata\n"
        "## Descripción anterior conservada\nOld description\n"
    )
    assert sections["use_case_1"] == "Create API"
    assert sections["inspection"] == "Inspect the existing code"
    assert not any(key.startswith("legacy_") for key in sections)
    document = render_skill_document("api", None, "API", "MIT", "", "", [], sections)
    assert "Inspect the existing code" in document
    assert "Old metadata" not in document
    assert "Old description" not in document
    assert "Contenido anterior conservado" not in document

    with pytest.raises(ValidationError):
        SkillSections.model_validate({"legacy_instructions": "obsolete"})


def test_cleanup_migrates_skills_without_overwriting_existing_sections():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "i03_remove_legacy_skill_content.py"
    spec = importlib.util.spec_from_file_location("skill_cleanup_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data = {
        "name": "api", "description": "Current description", "title": "API", "license": "MIT",
        "compatibility": "", "tools": [], "entrypoint": "SKILL.md",
        "skill_sections": {
            "inspection": "Current inspection",
            "legacy_instructions": "## Cuándo activar esta Skill\n"
                "Utiliza este procedimiento cuando el usuario solicite:\n- Create API",
            "legacy_metadata": "Old metadata", "legacy_description": "Old description",
        },
        "template_content": "## Contenido anterior conservado\nOld content",
        "files": {"SKILL.md": "Old content", "references/guide.md": "Keep reference"},
    }
    cleaned = module.clean_skill(data)
    assert cleaned["skill_sections"]["inspection"] == "Current inspection"
    assert cleaned["skill_sections"]["use_case_1"] == "Create API"
    assert not any(key.startswith("legacy_") for key in cleaned["skill_sections"])
    assert cleaned["files"]["references/guide.md"] == "Keep reference"
    assert cleaned["files"]["SKILL.md"] == cleaned["template_content"]
    assert "Old metadata" not in str(cleaned)
    assert "Old description" not in str(cleaned)
    assert "Contenido anterior conservado" not in str(cleaned)
    assert module.clean_skill(cleaned) == cleaned
    SkillCreate.model_validate({**cleaned, "format": "agent_skill", "is_draft": False})


def test_cleanup_recovers_unstructured_legacy_instructions():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "i03_remove_legacy_skill_content.py"
    spec = importlib.util.spec_from_file_location("skill_cleanup_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cleaned = module.clean_skill({
        "name": "example", "entrypoint": "SKILL.md",
        "skill_sections": {"legacy_instructions": "Follow this workflow."},
        "files": {"SKILL.md": "old"}, "template_content": "old",
    })
    assert cleaned["skill_sections"]["inspection"] == "Follow this workflow."
