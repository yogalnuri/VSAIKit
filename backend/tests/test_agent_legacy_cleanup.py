import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.agent_template import adapt_legacy_template, render_agent_template
from app.schemas.configuration import AgentSections


def test_legacy_agent_content_is_not_adapted_or_rendered():
    sections = adapt_legacy_template(
        "## 1. Rol y Especialidad\n**Rol técnico:** Architect\n"
        "## 5. Formato de Respuesta\n**Siguientes pasos:** Current\n"
        "## Contenido anterior conservado\nOld instructions\n",
        "router", None,
    )
    assert sections["technical_role"] == "Architect"
    assert sections["next_steps"] == "Current"
    assert "legacy_instructions" not in sections
    assert "Old instructions" not in str(sections)
    assert "Old instructions" not in render_agent_template(
        "Agent", None, "", [], {**sections, "legacy_instructions": "Old instructions"}
    )
    with pytest.raises(ValidationError):
        AgentSections.model_validate({"legacy_instructions": "Old instructions"})


def test_cleanup_discards_legacy_without_changing_current_sections():
    path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "k05_remove_legacy_agent_content.py"
    spec = importlib.util.spec_from_file_location("agent_cleanup_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cleaned = module.clean_agent({
        "name": "Agent", "role": "router", "description": "Current", "tools": ["tool"],
        "agent_sections": {"objective": "Keep", "legacy_instructions": "Old instructions"},
        "template_content": "## Contenido anterior conservado\nOld instructions",
    })
    assert cleaned["agent_sections"] == {"objective": "Keep"}
    assert "Keep" in cleaned["template_content"]
    assert "Old instructions" not in str(cleaned)
    assert module.clean_agent(cleaned) == cleaned
