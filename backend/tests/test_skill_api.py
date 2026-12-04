import os
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db
from app.domain.authorization import UserRole
from app.identity.api import router as identity_router
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant
from app.identity.resource_lookup import resource_lookup
from app.identity.skills import router as skills_router
from app.identity.tokens import create_token
from tests.test_identity_accounts import identity_session
from tests.test_skill_storage import skill_sessions

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Two isolated databases are required",
)


@pytest.mark.asyncio
async def test_skill_access_assignment_update_and_deletion(identity_session, skill_sessions):
    session = identity_session
    now = datetime.now(timezone.utc)
    admin = IdentityUser(
        email="admin@example.test", role=UserRole.ADMINISTRATOR, password_hash="synthetic",
        password_changed_at=now,
    )
    manager = IdentityUser(
        email="manager@example.test", role=UserRole.MANAGER, password_hash="synthetic",
        password_changed_at=now,
    )
    developer = IdentityUser(
        email="developer@example.test", role=UserRole.DEVELOPER, password_hash="synthetic",
        password_changed_at=now,
    )
    group = IdentityGroup(name="Managed")
    other_group = IdentityGroup(name="Other")
    session.add_all([admin, manager, developer, group, other_group])
    await session.flush()
    session.add_all([
        GroupMembership(user_id=manager.id, group_id=group.id, is_manager=True),
        GroupMembership(user_id=developer.id, group_id=group.id, is_manager=False),
    ])
    await session.commit()

    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)

    async def app_db():
        async with skill_sessions() as app_session:
            yield app_session

    app.dependency_overrides[get_db] = app_db
    app.state.resource_exists = resource_lookup(skill_sessions)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(skills_router, prefix="/api/v1")
    headers = {
        role: {"Authorization": f"Bearer {create_token(user, 'access')}"}
        for role, user in (("admin", admin), ("manager", manager), ("developer", developer))
    }
    package = {
        "name": "Example", "format": "agent_skill", "entrypoint": "SKILL.md",
        "files": {"SKILL.md": "# Workflow", "scripts/example.py": "raise RuntimeError()"},
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/v1/skills")).status_code == 401
        assert (await client.post("/api/v1/skills", json=package, headers=headers["manager"])).status_code == 403
        created = await client.post("/api/v1/skills", json=package, headers=headers["admin"])
        assert created.status_code == 201
        skill_id = created.json()["id"]
        path = f"/api/v1/skills/{skill_id}"
        assert (await client.get(path, headers=headers["developer"])).status_code == 404
        assert (await client.get("/api/v1/skills", headers=headers["developer"])).json() == []
        assignment = f"/api/v1/groups/{group.id}/resources/skill/{skill_id}"
        assert (await client.put(assignment, headers=headers["admin"])).status_code == 204
        assert (await client.get(path, headers=headers["developer"])).json()["files"] == package["files"]
        assert (await client.get("/api/v1/skills", headers=headers["developer"])).json()[0]["can_modify"] is False
        assert (await client.get("/api/v1/skills", headers=headers["manager"])).json()[0]["can_modify"] is True
        assert (await client.patch(path, json={"name": "No"}, headers=headers["developer"])).status_code == 404
        assert (await client.patch(path, json={"files": {"other.md": "x"}}, headers=headers["manager"])).status_code == 422
        assert (await client.patch(path, json={"name": "Changed"}, headers=headers["manager"])).status_code == 200
        other_assignment = f"/api/v1/groups/{other_group.id}/resources/skill/{skill_id}"
        assert (await client.put(other_assignment, headers=headers["admin"])).status_code == 204
        assert (await client.get("/api/v1/skills", headers=headers["manager"])).json()[0]["can_modify"] is False
        assert (await client.patch(path, json={"name": "No"}, headers=headers["manager"])).status_code == 404
        assert (await client.delete(other_assignment, headers=headers["admin"])).status_code == 204
        assert (await client.delete(path, headers=headers["manager"])).status_code == 403
        assert (await client.delete(path, headers=headers["admin"])).status_code == 204
        assert (await client.delete(path, headers=headers["admin"])).status_code == 204
        assert (await client.get(path, headers=headers["admin"])).status_code == 404
    assert (await session.scalars(select(ResourceGrant))).all() == []
