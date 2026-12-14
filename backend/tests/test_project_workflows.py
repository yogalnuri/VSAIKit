from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.identity.projects import require_workflow_agents_preserved, update_project_workflow, validate_workflow_agents
from app.schemas.project import ProjectWrite
from app.schemas.project_workflow import ProjectWorkflowDefinition, ProjectWorkflowUpdate


def definition():
    router, first, second, agent = (uuid4() for _ in range(4))
    return {
        "name": "Desarrollo",
        "router_agent_id": router,
        "initial_step_id": first,
        "steps": [
            {"id": first, "name": "Dudas", "agent_ids": [router, agent],
             "transitions": [{"target_step_id": second, "condition": "Dudas resueltas"}]},
            {"id": second, "name": "Desarrollo", "agent_ids": [agent]},
        ],
    }


def test_workflow_accepts_parallel_agents_and_conditional_transition():
    value = definition()
    parsed = ProjectWorkflowDefinition.model_validate(value)
    assert parsed.agent_ids() == {value["router_agent_id"], value["steps"][0]["agent_ids"][1]}
    assert parsed.steps[0].transitions[0].target_step_id == value["steps"][1]["id"]


@pytest.mark.parametrize("invalid", ["missing_initial", "missing_target", "duplicate_step", "duplicate_agent", "blank_condition"])
def test_workflow_rejects_invalid_graph(invalid):
    value = definition()
    if invalid == "missing_initial":
        value["initial_step_id"] = uuid4()
    elif invalid == "missing_target":
        value["steps"][0]["transitions"][0]["target_step_id"] = uuid4()
    elif invalid == "duplicate_step":
        value["steps"][1]["id"] = value["steps"][0]["id"]
    elif invalid == "duplicate_agent":
        value["steps"][0]["agent_ids"].append(value["router_agent_id"])
    else:
        value["steps"][0]["transitions"][0]["condition"] = " "
    with pytest.raises(ValidationError):
        ProjectWorkflowDefinition.model_validate(value)


@pytest.mark.asyncio
async def test_workflow_rejects_agents_not_assigned_to_project(monkeypatch):
    monkeypatch.setattr("app.identity.projects.PublicationStore.find", AsyncMock(return_value=None))
    value = ProjectWorkflowDefinition.model_validate(definition())
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = [value.router_agent_id]
    session.scalars.return_value = result
    with pytest.raises(HTTPException) as exc:
        await validate_workflow_agents(session, AsyncMock(), MagicMock(), uuid4(), value)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_workflow_update_rejects_outdated_version(monkeypatch):
    monkeypatch.setattr("app.identity.projects.permitted_project", AsyncMock())
    workflow_id = uuid4()
    monkeypatch.setattr("app.identity.projects.working_project_snapshot", AsyncMock(return_value={
        "workflows": [{"id": str(workflow_id), "version": 2}],
    }))
    session = AsyncMock()
    session.scalar.return_value = MagicMock(version=2)
    payload = ProjectWorkflowUpdate.model_validate({**definition(), "expected_version": 1})

    with pytest.raises(HTTPException) as exc:
        await update_project_workflow(uuid4(), workflow_id, payload, session, AsyncMock(), MagicMock())
    assert exc.value.status_code == 409
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_project_update_cannot_remove_an_agent_used_by_a_workflow(monkeypatch):
    monkeypatch.setattr("app.identity.projects.PublicationStore.find", AsyncMock(return_value=None))
    value = definition()
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = [MagicMock(definition_json=value)]
    session.scalars.return_value = result
    with pytest.raises(HTTPException) as exc:
        await require_workflow_agents_preserved(
            session, uuid4(), ProjectWrite(name="Project", agents=[{"agent_id": value["router_agent_id"], "llm_model_id": uuid4()}]),
        )
    assert exc.value.status_code == 409
