import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.domain.authorization import ResourceType, UserRole
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant
from app.identity.tokens import create_token
from app.identity.workflow_access import IdentityWorkflowAccess, WorkflowAccessError
from tests.test_identity_accounts import identity_session

pytestmark = pytest.mark.skipif(
    not os.environ.get("IDENTITY_TEST_DATABASE_URL"), reason="Isolated identity database required"
)


@pytest.mark.asyncio
async def test_workflow_access_rechecks_group_revocation_and_token_version(identity_session):
    session = identity_session
    user = IdentityUser(
        email="developer@example.test", role=UserRole.DEVELOPER, password_hash="synthetic",
        password_changed_at=datetime.now(timezone.utc),
    )
    group = IdentityGroup(name="Team")
    session.add_all([user, group])
    await session.flush()
    resource_id = uuid.uuid4()
    membership = GroupMembership(user_id=user.id, group_id=group.id)
    session.add_all([
        membership, ResourceGrant(
            group_id=group.id, resource_type=ResourceType.AGENT.value, resource_id=resource_id,
        ),
    ])
    await session.commit()
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    token = create_token(user, "access")
    access = IdentityWorkflowAccess(sessions, token, user.id)
    assert await access.require([(ResourceType.AGENT, resource_id)]) == UserRole.DEVELOPER
    configuration_access = IdentityWorkflowAccess(
        sessions, create_token(user, "access", "configuration"), user.id
    )
    with pytest.raises(WorkflowAccessError, match="no longer valid"):
        await configuration_access.require([])
    with pytest.raises(WorkflowAccessError, match="owner"):
        await IdentityWorkflowAccess(sessions, token, uuid.uuid4()).require([])

    await session.delete(membership)
    await session.commit()
    with pytest.raises(WorkflowAccessError, match="not authorized"):
        await access.require([(ResourceType.AGENT, resource_id)])
    user.token_version += 1
    await session.commit()
    with pytest.raises(WorkflowAccessError, match="no longer valid"):
        await access.require([])
    fresh = IdentityWorkflowAccess(sessions, create_token(user, "access"), user.id)
    user.password_changed_at = datetime.now(timezone.utc) - timedelta(days=90)
    await session.commit()
    with pytest.raises(WorkflowAccessError, match="no longer valid"):
        await fresh.require([])
