from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.application.mcp_bindings import MCPBindingRepository
from app.application.projects import (
    ProjectAssignmentRepository, ProjectAssignmentService, ProjectAssignments, ProjectRepository, ProjectService,
)
from app.domain.authorization import AccessContext, UserRole
from app.domain.projects import ProjectAssignmentError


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
