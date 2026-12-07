from unittest.mock import AsyncMock, call
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.application.mcp_bindings import MCPBindingRepository
from app.application.projects import (
    ProjectAssignmentRepository, ProjectAssignmentService, ProjectAssignments,
    ProjectForbidden, Resource,
)
from app.domain.authorization import ResourceType
from app.domain.projects import ProjectAssignmentError
from app.schemas.project import ProjectWrite


@pytest.mark.asyncio
async def test_project_models_validate_every_selected_model_and_permission():
    ids = [uuid4(), uuid4()]
    repository = AsyncMock(spec=ProjectAssignmentRepository)
    repository.resource.side_effect = [Resource(item, None, False, True) for item in ids]
    authorize = AsyncMock()
    service = ProjectAssignmentService(repository, authorize, AsyncMock(spec=MCPBindingRepository))

    await service.validate(uuid4(), ProjectAssignments([], [], [], {}, [], model_ids=ids))

    assert authorize.await_args_list == [call(ResourceType.MODEL, item) for item in ids]
    assert repository.resource.await_args_list == [call(ResourceType.MODEL, item) for item in ids]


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


def test_project_models_reject_duplicate_selections():
    item_id = uuid4()
    with pytest.raises(ValidationError):
        ProjectWrite(name="Project", model_ids=[item_id, item_id])
