from unittest.mock import AsyncMock, call
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.mcp_bindings import MCPBindingRepository
from app.application.projects import (
    AgentAssignment, ModelResource, ProjectAssignmentRepository, ProjectAssignmentService,
    ProjectForbidden, ProjectRepository, ProjectService, Resource,
)
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.projects import ProjectAssignmentError
from app.schemas.project import ProjectWrite


@pytest.mark.asyncio
async def test_developers_list_only_granted_projects_while_admins_list_all():
    granted = uuid4()
    repository = AsyncMock(spec=ProjectRepository)
    service = ProjectService(repository, AsyncMock(spec=ProjectAssignmentService))
    developer = AccessContext(uuid4(), UserRole.DEVELOPER)

    await service.list_accessible(developer, [granted])
    repository.list_projects_by_ids.assert_awaited_once_with([granted])
    repository.list_projects.assert_not_awaited()

    await service.list_accessible(AccessContext(uuid4(), UserRole.ADMINISTRATOR), [])
    repository.list_projects.assert_awaited_once_with(None)


@pytest.mark.asyncio
async def test_agent_model_must_belong_to_an_allowed_provider():
    model_id = uuid4()
    repository = AsyncMock(spec=ProjectAssignmentRepository)
    repository.resource.return_value = ModelResource(Resource(model_id, None, False, True), "anthropic")
    service = ProjectAssignmentService(repository, AsyncMock(), AsyncMock(spec=MCPBindingRepository))
    assignment = AgentAssignment(uuid4(), uuid4(), [], {}, [], llm_model_id=model_id)

    with pytest.raises(ProjectAssignmentError):
        await service.require_agent_model(assignment, {"copilot"})
    await service.require_agent_model(assignment, {"anthropic"})


@pytest.mark.asyncio
async def test_agent_without_model_is_rejected():
    service = ProjectAssignmentService(AsyncMock(spec=ProjectAssignmentRepository), AsyncMock(),
                                       AsyncMock(spec=MCPBindingRepository))
    assignment = AgentAssignment(uuid4(), uuid4(), [], {}, [])

    with pytest.raises(ProjectAssignmentError):
        await service.require_agent_model(assignment, {"copilot"})


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", [True, False])
async def test_project_models_reject_missing_or_unavailable_models(missing):
    item_id = uuid4()
    repository = AsyncMock(spec=ProjectAssignmentRepository)
    repository.resource.return_value = None if missing else Resource(item_id, None, False, False)
    service = ProjectAssignmentService(repository, AsyncMock(), AsyncMock(spec=MCPBindingRepository))

    with pytest.raises(ProjectAssignmentError):
        await service.require_published(ResourceType.MODEL, item_id)


@pytest.mark.asyncio
async def test_project_models_authorize_before_reading_the_model():
    repository = AsyncMock(spec=ProjectAssignmentRepository)
    authorize = AsyncMock(side_effect=ProjectForbidden("Not authorized"))
    service = ProjectAssignmentService(repository, authorize, AsyncMock(spec=MCPBindingRepository))

    with pytest.raises(ProjectForbidden):
        await service.require_published(ResourceType.MODEL, uuid4())
    repository.resource.assert_not_awaited()


def test_project_write_requires_a_model_for_every_agent():
    with pytest.raises(ValidationError):
        ProjectWrite(name="Project", agents=[{"agent_id": uuid4()}])
