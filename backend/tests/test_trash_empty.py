import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db
from app.identity.models import IdentityGroup, IdentityUser, ResourceGrant
from app.identity.tokens import create_token
from app.identity.trash import router
from app.models import AgentConfig, AgentSkill, AgentVersion, Project, ProjectAgent, PromptTemplate, PromptVersion, SkillPackage
from app.models.publication import PublicationState, PublishedSnapshot
from tests.test_identity_accounts import identity_session
from tests.test_identity_configuration import config_sessions

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Disposable application and identity databases required",
)


def resource(kind, name, deleted_at):
    if kind == "agents":
        return AgentConfig(name=name, role="router", deleted_at=deleted_at)
    if kind == "prompts":
        return PromptTemplate(slug=name, name=name, system_prompt="", user_prompt_template="", deleted_at=deleted_at)
    return SkillPackage(name=name, format="agent_skill", entrypoint="SKILL.md", files={}, deleted_at=deleted_at)


async def trash_client(identity_session, config_sessions):
    now = datetime.now(timezone.utc)
    admin = IdentityUser(email=f"{uuid4()}@example.test", role="administrator",
                         password_hash="synthetic", password_changed_at=now)
    manager = IdentityUser(email=f"{uuid4()}@example.test", role="manager",
                           password_hash="synthetic", password_changed_at=now)
    group = IdentityGroup(name=f"group-{uuid4()}")
    identity_session.add_all([admin, manager, group])
    await identity_session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)

    async def database():
        async with config_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = database
    app.include_router(router, prefix="/api/v1")
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                         headers={"Authorization": f"Bearer {create_token(admin, 'access', 'configuration')}"})
    return client, manager, group


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills"])
async def test_empty_trash_preserves_references_and_other_sections(kind, identity_session, config_sessions):
    client, manager, group = await trash_client(identity_session, config_sessions)
    now = datetime.now(timezone.utc)
    async with config_sessions() as session:
        free = resource(kind, "free", now - timedelta(days=16))
        blocked = resource(kind, "blocked", now)
        active = resource(kind, "active", None)
        other = resource("skills" if kind != "skills" else "agents", "other", now)
        project = Project(name="Project", owner_id=uuid4())
        session.add_all([free, blocked, active, other, project])
        await session.flush()
        if kind == "agents":
            session.add(ProjectAgent(project_id=project.id, agent_id=blocked.id))
            session.add(AgentVersion(agent_id=free.id, version=1, snapshot={}))
        elif kind == "prompts":
            session.add(AgentConfig(name="Consumer", role="router", prompt_id=blocked.id))
            session.add(PromptVersion(prompt_id=free.id, slug="free", version=1, snapshot={}))
        else:
            consumer = AgentConfig(name="Consumer", role="router")
            session.add(consumer)
            await session.flush()
            session.add(AgentSkill(agent_id=consumer.id, skill_id=blocked.id))
        session.add_all([
            PublicationState(kind=kind, resource_id=free.id, published_version=1),
            PublishedSnapshot(kind=kind, resource_id=free.id, version=1, published_at=now, snapshot={}),
        ])
        free_id, blocked_id, active_id, other_id = free.id, blocked.id, active.id, other.id
        await session.commit()

    grant_kind = {"agents": "agent", "prompts": "prompt", "skills": "skill"}[kind]
    identity_session.add(ResourceGrant(group_id=group.id, resource_type=grant_kind, resource_id=free_id))
    await identity_session.commit()

    async with client:
        listed = (await client.get("/api/v1/trash")).json()
        assert next(item for item in listed if item["id"] == str(free_id))["restorable"] is False
        denied = await client.post(f"/api/v1/trash/{kind}/empty", headers={
            "Authorization": f"Bearer {create_token(manager, 'access', 'configuration')}",
        })
        assert denied.status_code == 403
        result = await client.post(f"/api/v1/trash/{kind}/empty")
        assert result.status_code == 200, result.text
        assert result.json()["deleted"] == 1
        assert result.json()["blocked"] == [{
            "id": str(blocked_id), "name": "blocked",
            "reason": "Está asignado a un proyecto." if kind == "agents" else "Está asignado a un agente.",
        }]

    async with config_sessions() as session:
        model = type(free)
        assert await session.get(model, free_id) is None
        assert await session.get(model, blocked_id) is not None
        assert await session.get(model, active_id) is not None
        assert await session.get(type(other), other_id) is not None
        assert await session.scalar(select(PublicationState.id).where(PublicationState.resource_id == free_id)) is None
        assert await session.scalar(select(PublishedSnapshot.id).where(PublishedSnapshot.resource_id == free_id)) is None
        if kind in ("agents", "prompts"):
            version = AgentVersion if kind == "agents" else PromptVersion
            column = version.agent_id if kind == "agents" else version.prompt_id
            assert await session.scalar(select(version.id).where(column == free_id)) is None
    assert await identity_session.scalar(select(ResourceGrant.id).where(ResourceGrant.resource_id == free_id)) is None


@pytest.mark.asyncio
async def test_empty_trash_preserves_resources_referenced_only_by_project_drafts(identity_session, config_sessions):
    client, _, _ = await trash_client(identity_session, config_sessions)
    async with config_sessions() as session:
        now = datetime.now(timezone.utc)
        agent = resource("agents", "draft-agent", now)
        prompt = resource("prompts", "draft-prompt", now)
        skill = resource("skills", "draft-skill", now)
        project = Project(name="Draft project", owner_id=uuid4(), is_draft=True)
        session.add_all([agent, prompt, skill, project])
        await session.flush()
        session.add(PublicationState(kind="projects", resource_id=project.id, draft_version=1, draft_revision=1,
                                     draft_snapshot={"agents": [{"agent_id": str(agent.id), "prompt_id": str(prompt.id),
                                                                  "skill_ids": [str(skill.id)]}]}))
        await session.commit()
    async with client:
        for kind in ("agents", "prompts", "skills"):
            result = await client.post(f"/api/v1/trash/{kind}/empty")
            assert result.status_code == 200, result.text
            assert result.json()["deleted"] == 0
            assert result.json()["blocked"][0]["reason"] == "Está referenciado en un borrador."
        async with config_sessions() as session:
            state = await session.scalar(select(PublicationState).where(PublicationState.resource_id == project.id))
            state.draft_snapshot = None
            await session.commit()
        for kind in ("agents", "prompts", "skills"):
            result = await client.post(f"/api/v1/trash/{kind}/empty")
            assert result.status_code == 200, result.text
            assert result.json() == {"deleted": 1, "blocked": []}
