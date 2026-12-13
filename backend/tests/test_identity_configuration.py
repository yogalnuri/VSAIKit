import os
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_db
from app.db.base import Base
from app.domain.authorization import UserRole
from app.identity.api import router as identity_router
from app.identity.configuration import router as configuration_router
from app.identity.grants import ResourceType, authorize_resource
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant
from app.identity.resource_lookup import resource_lookup
from app.identity.skills import router as skills_router
from app.identity.publications import router as publications_router
from app.identity.tokens import create_token
from app.services.skill_packages import assigned_skill_instructions
from tests.test_identity_accounts import identity_session

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Two isolated databases are required",
)


@pytest_asyncio.fixture
async def config_sessions():
    url = os.environ["DATABASE_URL"]
    schema = f"config_test_{uuid.uuid4().hex}"
    admin = create_async_engine(url)
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f'"{schema}",public'}}
    )
    try:
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, checkfirst=False))
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.dispose()


@pytest.mark.asyncio
async def test_configuration_permissions_and_agent_references(identity_session, config_sessions):
    session = identity_session
    now = datetime.now(timezone.utc)
    users = {
        role: IdentityUser(
            email=f"{role}@example.test", role=role, password_hash="synthetic", password_changed_at=now,
        )
        for role in UserRole
    }
    group = IdentityGroup(name="Managed")
    other = IdentityGroup(name="Other")
    session.add_all([*users.values(), group, other])
    await session.flush()
    session.add_all([
        GroupMembership(user_id=users[UserRole.MANAGER].id, group_id=group.id, is_manager=True),
        GroupMembership(user_id=users[UserRole.DEVELOPER].id, group_id=group.id, is_manager=False),
    ])
    await session.commit()

    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)

    async def app_db():
        async with config_sessions() as app_session:
            yield app_session

    app.state.resource_exists = resource_lookup(config_sessions)
    app.dependency_overrides[get_db] = app_db
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(configuration_router, prefix="/api/v1")
    app.include_router(skills_router, prefix="/api/v1")
    app.include_router(publications_router, prefix="/api/v1")
    headers = {
        role: {"Authorization": f"Bearer {create_token(user, 'access')}"}
        for role, user in users.items()
    }
    admin_headers = headers[UserRole.ADMINISTRATOR]
    manager_headers = headers[UserRole.MANAGER]
    developer_headers = headers[UserRole.DEVELOPER]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        model_data = {"name": "First", "provider": "synthetic", "model_identifier": "synthetic/model"}
        assert (await client.get("/api/v1/models")).status_code == 401
        assert (await client.post("/api/v1/models", json=model_data, headers=manager_headers)).status_code == 403
        model = (await client.post("/api/v1/models", json=model_data, headers=admin_headers)).json()
        configuration_headers = {
            "Authorization": f"Bearer {create_token(users[UserRole.ADMINISTRATOR], 'access', 'configuration')}"
        }
        assert (await client.get("/api/v1/models", headers=configuration_headers)).status_code == 200
        assert (await client.post(
            f"/api/v1/models/{model['id']}/test", headers=configuration_headers,
        )).status_code == 403
        second = (await client.post(
            "/api/v1/models", json={**model_data, "name": "Second"}, headers=admin_headers
        )).json()
        prompt = (await client.post("/api/v1/prompts", json={
            "slug": "example", "system_prompt": "System", "user_prompt_template": "{ticket}",
        }, headers=admin_headers)).json()
        mcp = (await client.post("/api/v1/mcp-servers", json={
            "name": "Example", "transport_type": "stdio", "command_or_url": "synthetic",
            "env_vars_json": {"SECRET": "synthetic-secret"},
        }, headers=admin_headers)).json()
        agent = (await client.post("/api/v1/agents", json={
            "name": "Example", "role": "router", "llm_model_id": model["id"],
            "prompt_id": prompt["id"], "allowed_mcp_ids": [mcp["id"]],
        }, headers=admin_headers)).json()
        assert (await client.get("/api/v1/models", headers=developer_headers)).json() == []
        assert (await client.get(f"/api/v1/agents/{agent['id']}", headers=developer_headers)).status_code == 404
        for kind, resource in (("model", model), ("prompt", prompt), ("mcp", mcp), ("agent", agent)):
            path = f"/api/v1/groups/{group.id}/resources/{kind}/{resource['id']}"
            assert (await client.put(path, headers=admin_headers)).status_code == 204
        listed = (await client.get("/api/v1/models", headers=developer_headers)).json()
        assert [item["id"] for item in listed] == [model["id"]]
        assert (await client.get(f"/api/v1/mcp-servers/{mcp['id']}", headers=developer_headers)).json()[
            "env_vars_json"
        ] == {"SECRET": "********"}
        for resource, item, changes in (
            ("models", model, {"name": "Denied"}),
            ("prompts", prompt, {"system_prompt": "Denied"}),
            ("mcp-servers", mcp, {"name": "Denied"}),
            ("agents", agent, {"name": "Denied"}),
        ):
            path = f"/api/v1/{resource}/{item['id']}"
            assert (await client.patch(path, json=changes, headers=developer_headers)).status_code == 404
            assert (await client.delete(path, headers=developer_headers)).status_code == 403
        assert (await client.patch(
            f"/api/v1/agents/{agent['id']}", json={"llm_model_id": second["id"]}, headers=manager_headers,
        )).status_code == 404
        grant = f"/api/v1/groups/{group.id}/resources/model/{second['id']}"
        assert (await client.put(grant, headers=admin_headers)).status_code == 204
        assert (await client.patch(
            f"/api/v1/agents/{agent['id']}", json={"llm_model_id": second["id"]}, headers=manager_headers,
        )).status_code == 200
        skill = (await client.post("/api/v1/skills", json={
            "name": "workflow", "format": "agent_skill", "entrypoint": "SKILL.md",
            "files": {"SKILL.md": "Follow this workflow", "scripts/run.py": "raise RuntimeError()"},
        }, headers=admin_headers)).json()
        skill_grant = f"/api/v1/groups/{group.id}/resources/skill/{skill['id']}"
        assert (await client.put(skill_grant, headers=admin_headers)).status_code == 204
        assignment = f"/api/v1/skills/{skill['id']}/agents/{agent['id']}"
        assert (await client.put(assignment, headers=developer_headers)).status_code == 404
        assert (await client.put(assignment, headers=manager_headers)).status_code == 204
        assert (await client.put(assignment, headers=manager_headers)).status_code == 204
        publication_path = f"/api/v1/publications/agents/{agent['id']}"
        publication = (await client.get(publication_path, headers=manager_headers)).json()
        async with config_sessions() as skill_session:
            async def allowed(skill_id):
                return await authorize_resource(
                    session, users[UserRole.DEVELOPER], ResourceType.SKILL, skill_id
                )
            assert await assigned_skill_instructions(
                skill_session, uuid.UUID(agent["id"]), allowed
            ) == []
        other_grant = f"/api/v1/groups/{other.id}/resources/model/{model['id']}"
        assert (await client.put(other_grant, headers=admin_headers)).status_code == 204
        assert (await client.patch(
            f"/api/v1/models/{model['id']}", json={"name": "Denied"}, headers=manager_headers,
        )).status_code == 404
        assert (await client.delete(f"/api/v1/models/{model['id']}", headers=manager_headers)).status_code == 403
        # La edición del agente todavía es draft: el modelo activo conserva su FK.
        assert (await client.delete(f"/api/v1/models/{model['id']}", headers=admin_headers)).status_code == 409
        assert (await client.post(
            publication_path + "/publish",
            json={"expected_draft_revision": publication["draft_revision"]}, headers=manager_headers,
        )).status_code == 200
        async with config_sessions() as skill_session:
            assert await assigned_skill_instructions(
                skill_session, uuid.UUID(agent["id"]), allowed
            ) == [(uuid.UUID(skill["id"]), skill["files"]["SKILL.md"])]
            assert (await client.delete(skill_grant, headers=admin_headers)).status_code == 204
            with pytest.raises(PermissionError):
                await assigned_skill_instructions(skill_session, uuid.UUID(agent["id"]), allowed)
        assert (await client.delete(f"/api/v1/models/{model['id']}", headers=admin_headers)).status_code == 204
        assert (await client.delete(f"/api/v1/models/{model['id']}", headers=admin_headers)).status_code == 204
        assert (await client.get(f"/api/v1/models/{model['id']}", headers=admin_headers)).status_code == 404
    grants = (await session.scalars(select(ResourceGrant).where(
        ResourceGrant.resource_type == ResourceType.MODEL.value,
        ResourceGrant.resource_id == uuid.UUID(model["id"]),
    ))).all()
    assert grants == []
