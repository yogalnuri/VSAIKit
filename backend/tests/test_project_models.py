from dataclasses import replace
from unittest.mock import AsyncMock
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.mcp_bindings import MCPBindingRepository
from app.application.projects import (
    AgentAssignment, ProjectAssignmentRepository, ProjectAssignmentService, ProjectAssignments, ProjectRepository,
    ProjectService, ProjectWrite,
)
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.projects import ProjectAssignmentError
from app.schemas.project import ProjectWrite as ProjectWriteSchema


@pytest.mark.asyncio
async def test_developers_list_only_granted_projects_while_admins_list_all():
    granted = uuid4()
    repository = AsyncMock(spec=ProjectRepository)
    service = ProjectService(repository, AsyncMock())
    developer = AccessContext(uuid4(), UserRole.DEVELOPER)

    await service.list_accessible(developer, [granted])
    repository.list_projects_by_ids.assert_awaited_once_with([granted])
    repository.list_projects.assert_not_awaited()

    await service.list_accessible(AccessContext(uuid4(), UserRole.ADMINISTRATOR), [])
    repository.list_projects.assert_awaited_once_with(None)


@pytest.mark.asyncio
async def test_project_providers_must_be_enabled_in_the_catalog():
    repository = AsyncMock(spec=ProjectAssignmentRepository)
    repository.enabled_provider_kinds.return_value = {"anthropic"}
    service = ProjectAssignmentService(repository, AsyncMock(), AsyncMock(spec=MCPBindingRepository))

    with pytest.raises(ProjectAssignmentError):
        await service.validate(uuid4(), ProjectAssignments([], [], [], {}, [], provider_kinds=["ollama"]))
    repository.resource.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("existing", [False, True])
async def test_invalid_project_assignments_can_be_saved_as_drafts_but_not_published(existing):
    actor = AccessContext(uuid4(), UserRole.ADMINISTRATOR)
    project_id, agent_id = uuid4(), uuid4()
    repository = AsyncMock(spec=ProjectRepository)
    repository.create_project.return_value = project_id
    repository.get_project.return_value = SimpleNamespace(owner_id=actor.user_id)
    resource_repository = AsyncMock(spec=ProjectAssignmentRepository)
    resource_repository.enabled_provider_kinds.return_value = set()
    authorize = AsyncMock()
    assignments = ProjectAssignmentService(resource_repository, authorize, AsyncMock(spec=MCPBindingRepository))
    service = ProjectService(repository, assignments)
    data = ProjectWrite("Incomplete", "", ProjectAssignments(
        [], [], [], {}, [AgentAssignment(agent_id, None, [], {}, [])], provider_kinds=["disabled"],
    ), is_draft=True)

    if existing:
        await service.update(actor, project_id, data)
    else:
        await service.create(actor, data)
    repository.replace_assignments.assert_awaited_once_with(project_id, data)
    repository.commit.assert_awaited_once()
    authorize.assert_awaited_once_with(ResourceType.AGENT, agent_id)

    repository.replace_assignments.reset_mock()
    repository.commit.reset_mock()
    with pytest.raises(ProjectAssignmentError):
        await service.validate(actor, project_id, replace(data, is_draft=False))
    repository.replace_assignments.assert_not_awaited()
    repository.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_project_drafts_still_require_permission_for_every_reference():
    agent_id, prompt_id, parent_id, skill_id, mcp_id = (uuid4() for _ in range(5))
    authorize = AsyncMock()
    service = ProjectAssignmentService(
        AsyncMock(spec=ProjectAssignmentRepository), authorize, AsyncMock(spec=MCPBindingRepository),
    )
    assignments = ProjectAssignments([], [], [], {}, [
        AgentAssignment(agent_id, prompt_id, [skill_id], {}, [mcp_id], [parent_id]),
    ])
    await service.validate_draft(assignments)
    assert {(call.args[0], call.args[1]) for call in authorize.await_args_list} == {
        (ResourceType.AGENT, agent_id), (ResourceType.AGENT, parent_id), (ResourceType.PROMPT, prompt_id),
        (ResourceType.SKILL, skill_id), (ResourceType.MCP, mcp_id),
    }
    authorize.side_effect = PermissionError("Not allowed")
    with pytest.raises(PermissionError):
        await service.validate_draft(assignments)


def test_incomplete_project_references_are_storable_only_in_a_draft():
    payload = {
        "name": "Incomplete", "system_prompt_id": uuid4(),
        "agents": [{"agent_id": uuid4(), "parent_agent_ids": [uuid4()], "skill_ids": [uuid4()]}],
    }
    draft = ProjectWriteSchema.model_validate({**payload, "is_draft": True})
    assert draft.agents[0].parent_agent_ids == payload["agents"][0]["parent_agent_ids"]
    with pytest.raises(ValidationError):
        ProjectWriteSchema.model_validate({**payload, "is_draft": False})
