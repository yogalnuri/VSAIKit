from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.agents import AgentInvalid, AgentService
from app.infrastructure.agent_templates import PydanticAgentSectionsValidator
from app.infrastructure.agent_versions import snapshot_version
from app.schemas.configuration import AgentCreate, AgentVersionRead
from app.schemas.project import ProjectWrite


def test_agent_snapshot_preserves_template_and_old_versions_remain_readable():
    template = AgentCreate(
        name="Analista", role="subagente_tipo_1", response_template="# Resultado",
        response_template_name="resultado.md",
    )
    agent = SimpleNamespace(**template.model_dump(), id=uuid4(), version=1)
    session = MagicMock()
    snapshot_version(session, agent)
    stored = session.add.call_args.args[0].snapshot
    assert stored["response_template"] == "# Resultado"
    assert stored["response_template_name"] == "resultado.md"
    stored.pop("response_template")
    stored.pop("response_template_name")
    now = datetime.now(timezone.utc)
    old = AgentVersionRead(
        **stored, id=agent.id, version=1, current_version=1, source_version=None,
        created_at=now, updated_at=now,
    )
    assert old.response_template == ""
    assert old.response_template_name == ""


@pytest.mark.parametrize(
    ("role", "content", "name"),
    [
        ("router", "# Resultado", "resultado.md"),
        ("subagente_tipo_1", "   ", "resultado.md"),
        ("subagente_tipo_1", "texto\0", "resultado.md"),
        ("subagente_tipo_1", "texto", "../resultado.md"),
        ("subagente_tipo_1", "texto", "resultado.txt"),
        ("subagente_tipo_1", "", "resultado.md"),
    ],
)
def test_invalid_response_templates_are_rejected(role, content, name):
    with pytest.raises(AgentInvalid):
        AgentService._validate_response_template(role, content, name)


@pytest.mark.asyncio
async def test_role_change_cannot_leave_a_template_on_another_agent_type():
    repository = AsyncMock()
    repository.get.return_value = SimpleNamespace(
        role="subagente_tipo_1", response_template="# Resultado",
        response_template_name="resultado.md", deleted_at=None,
    )
    service = AgentService(repository, AsyncMock(), MagicMock())
    with pytest.raises(AgentInvalid):
        await service.update(uuid4(), {"role": "router", "is_draft": False})
    repository.update.assert_not_awaited()


@pytest.mark.asyncio
async def test_invalid_response_template_can_be_kept_in_an_agent_draft():
    repository = AsyncMock()
    service = AgentService(repository, AsyncMock(), PydanticAgentSectionsValidator())
    payload = AgentCreate(
        name="Draft", role="router", is_draft=True,
        response_template="# Resultado", response_template_name="resultado.md",
    )
    await service.create(payload.model_dump(), payload.model_fields_set)
    values = repository.create.call_args.args[0]
    assert values["is_draft"]
    assert values["response_template"] == "# Resultado"
    repository.create.reset_mock()
    with pytest.raises(AgentInvalid):
        await service.create({**payload.model_dump(), "is_draft": False}, payload.model_fields_set)
    repository.create.assert_not_awaited()


@pytest.mark.parametrize("value", ["../fuera", "/absolute", "C:\\fuera", "docs//x", "docs/./x", ".argos/output"])
def test_project_rejects_output_directory_outside_workspace(value):
    with pytest.raises(ValidationError):
        ProjectWrite(name="Proyecto", response_output_dir=value)


def test_project_normalizes_windows_directory_and_keeps_old_clients_compatible():
    assert ProjectWrite(name="Proyecto", response_output_dir="docs\\salidas").response_output_dir == "docs/salidas"
    assert ProjectWrite(name="Proyecto").response_output_dir is None
