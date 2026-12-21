"""Publication integration tests run exclusively in disposable PostgreSQL schemas."""

import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db
from app.identity.configuration import router as configuration_router
from app.identity.projects import router as projects_router
from app.identity.publications import router as publications_router
from app.identity.skills import router as skills_router
from app.identity.models import IdentityUser
from app.identity.tokens import create_token
from app.models import AgentConfig, KnowledgeChunk
from app.infrastructure.knowledge import SqlAlchemyKnowledgeRepository
from app.infrastructure.knowledge_publications import KnowledgePublicationStore, scope_id
from app.infrastructure.publications import PublicationStore
from app.domain.knowledge import KnowledgeScope, EMBEDDING_DIMENSIONS, EMBEDDING_MODEL
from app.domain.publication import PublicationConflict, sanitize_snapshot
from tests.test_identity_configuration import config_sessions
from tests.test_identity_accounts import identity_session

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Disposable application and identity schemas required",
)


async def client_for(identity_session, config_sessions):
    actor = IdentityUser(email=f"{uuid4()}@example.test", role="administrator",
                         password_hash="synthetic", password_changed_at=datetime.now(timezone.utc))
    identity_session.add(actor)
    await identity_session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)

    async def database():
        async with config_sessions() as session:
            yield session
    app.dependency_overrides[get_db] = database
    for router in (configuration_router, skills_router, projects_router, publications_router):
        app.include_router(router, prefix="/api/v1")
    from app.api.v1.knowledge import identity_router as knowledge_router
    app.include_router(knowledge_router, prefix="/api/v1")
    from app.domain.publication import PublicationConflict
    from fastapi.responses import JSONResponse
    @app.exception_handler(PublicationConflict)
    async def conflict(request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                       headers={"Authorization": f"Bearer {create_token(actor, 'access', 'configuration')}"})


async def resource_payload(kind, sessions, draft=False):
    if kind == "agents":
        return {"name": "Original", "role": "router", "is_draft": draft}
    return {
        "prompts": {"slug": "original", "name": "Original", "system_prompt": "System",
                    "user_prompt_template": "User", "is_draft": draft},
        "skills": {"name": "original", "format": "agent_skill", "entrypoint": "SKILL.md",
                   "files": {"SKILL.md": "Original"}, "is_draft": draft},
        "mcp-servers": {"name": "Original", "transport_type": "stdio", "command_or_url": "synthetic",
                        "env_vars_json": {"TOKEN": "test-secret"}, "is_draft": draft},
        "projects": {"name": "Original", "is_draft": draft},
    }[kind]


@pytest.mark.asyncio
@pytest.mark.parametrize("trashed", [False, True])
async def test_type_2_agent_duplicate_name_has_clear_error(trashed, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        payload = await resource_payload("agents", config_sessions)
        first = await client.post("/api/v1/agents", json=payload)
        assert first.status_code == 201, first.text
        if trashed:
            assert (await client.delete(f"/api/v1/agents/{first.json()['id']}")).status_code == 204
        duplicate = await client.post("/api/v1/agents", json={**payload, "role": "subagente_tipo_2"})
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == (
            "Ya existe un agente con ese nombre, incluso si está en la papelera. "
            "Usa otro nombre o modifica el agente existente."
        )
        unique = await client.post("/api/v1/agents", json={
            **payload, "name": "Another", "role": "subagente_tipo_2",
        })
        assert unique.status_code == 201, unique.text
        assert unique.json()["role"] == "subagente_tipo_2"
        assert not unique.json()["is_draft"]


@pytest.mark.asyncio
async def test_agent_publish_duplicate_name_keeps_active_and_draft(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        payload = await resource_payload("agents", config_sessions)
        assert (await client.post("/api/v1/agents", json=payload)).status_code == 201
        second = await client.post("/api/v1/agents", json={
            **payload, "name": "Another", "role": "subagente_tipo_2",
        })
        assert second.status_code == 201, second.text
        agent_path = f"/api/v1/agents/{second.json()['id']}"
        assert (await client.patch(agent_path, json={"name": "Original", "is_draft": True})).status_code == 200
        publication = f"/api/v1/publications/agents/{second.json()['id']}"
        state = (await client.get(publication)).json()
        failed = await client.post(publication + "/publish", json={"expected_draft_revision": state["draft_revision"]})
        assert failed.status_code == 409
        assert failed.json()["detail"].startswith("Ya existe un agente con ese nombre")
        assert (await client.get(agent_path)).json()["name"] == "Another"
        pending = (await client.get(publication)).json()
        assert pending["published_version"] == 1 and pending["draft_version"] == 2
        assert pending["snapshot"]["name"] == "Original"


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills", "mcp-servers", "projects"])
async def test_staging_keeps_active_and_publishes_once(kind, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        payload = await resource_payload(kind, config_sessions)
        created = await client.post(f"/api/v1/{kind}", json=payload)
        assert created.status_code == 201, created.text
        item = created.json()
        path = f"/api/v1/{kind}/{item['id']}"
        publication = f"/api/v1/publications/{kind}/{item['id']}"
        status = (await client.get(publication)).json()
        assert status == {"published_version": 1, "draft_version": None, "draft_revision": None, "snapshot": None}
        original, draft_name, final = ("original", "draft", "final") if kind == "skills" else ("Original", "Draft", "Final")
        changes = {**payload, "name": draft_name, "is_draft": True}
        method = client.put if kind == "projects" else client.patch
        updated = await method(path, json=changes)
        assert updated.status_code == 200, updated.text
        assert (await client.get(path)).json()["name"] == original
        status = (await client.get(publication)).json()
        assert (status["published_version"], status["draft_version"], status["draft_revision"]) == (1, 2, 1)
        assert status["snapshot"]["name"] == draft_name
        changes.update(name=final, expected_draft_revision=1)
        updated = await method(path, json=changes)
        assert updated.status_code == 200, updated.text
        status = (await client.get(publication)).json()
        assert status["draft_version"] == 2 and status["draft_revision"] == 2
        assert (await method(path, json=changes)).status_code == 409
        assert (await client.post(publication + "/publish", json={"expected_draft_revision": 1})).status_code == 409
        published = await client.post(publication + "/publish", json={"expected_draft_revision": 2})
        assert published.status_code == 200, published.text
        assert published.json()["snapshot"] is None
        assert (await client.get(path)).json()["name"] == final
        history = (await client.get(publication + "/versions")).json()
        assert [item["version"] for item in history] == [2, 1]
        assert history[1]["snapshot"]["name"] == original
        assert "test-secret" not in str(history) if kind == "mcp-servers" else True
        assert (await client.post(publication + "/publish", json={"expected_draft_revision": 2})).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills", "mcp-servers", "projects"])
async def test_initial_draft_publishes_v1(kind, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        created = await client.post(f"/api/v1/{kind}", json=await resource_payload(kind, config_sessions, True))
        assert created.status_code == 201, created.text
        resource = created.json()
        publication = f"/api/v1/publications/{kind}/{resource['id']}"
        status = (await client.get(publication)).json()
        assert status["published_version"] is None
        assert status["draft_version"] == status["draft_revision"] == 1
        assert resource["is_draft"]
        published = await client.post(publication + "/publish", json={"expected_draft_revision": 1})
        assert published.status_code == 200, published.text
        assert published.json()["published_version"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills", "mcp-servers", "projects"])
@pytest.mark.parametrize("with_draft", [False, True])
async def test_edit_can_publish_directly(kind, with_draft, identity_session, config_sessions):
    payloads = {
        "agents": {"name": "Original", "role": "router"},
        "prompts": {"name": "Original", "slug": "original", "prompt_type": "user",
                    "prompt_sections": {"title": "Instrucción"}},
        "skills": {"name": "original", "format": "agent_skill", "entrypoint": "SKILL.md",
                   "files": {}, "skill_sections": {"use_case_1": "Instrucción"}},
        "mcp-servers": {"name": "Original", "transport_type": "stdio", "command_or_url": "synthetic"},
        "projects": {"name": "Original"},
    }
    async with await client_for(identity_session, config_sessions) as client:
        payload = payloads[kind]
        created = await client.post(f"/api/v1/{kind}", json={**payload, "is_draft": False})
        assert created.status_code == 201, created.text
        path = f"/api/v1/{kind}/{created.json()['id']}"
        publication = f"/api/v1/publications/{kind}/{created.json()['id']}"
        update = client.put if kind == "projects" else client.patch
        version = {"expected_version": 1, "source_version": 1} if kind in ("agents", "prompts") else {}
        if with_draft:
            staged = await update(path, json={**payload, **version, "is_draft": True})
            assert staged.status_code == 200, staged.text
            revision = (await client.get(publication)).json()["draft_revision"]
            stale = await update(path, json={
                **payload, **version, "is_draft": False, "expected_draft_revision": 0,
            })
            assert stale.status_code == 409, stale.text
        else:
            revision = 0
        name = "editado" if kind == "skills" else "Editado"
        changes = {**payload, **version, "name": name, "is_draft": False}
        changes["expected_draft_revision"] = revision
        updated = await update(path, json=changes)
        assert updated.status_code == 200, updated.text
        assert (await client.get(path)).json()["name"] == name
        state = (await client.get(publication)).json()
        assert state["published_version"] == 2 and state["draft_revision"] is None
        assert [item["version"] for item in (await client.get(publication + "/versions")).json()] == [2, 1]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills", "mcp-servers", "projects"])
@pytest.mark.parametrize("draft", [False, True])
async def test_stale_editor_cannot_overwrite_direct_publication(kind, draft, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        payload = await resource_payload(kind, config_sessions)
        if kind == "prompts":
            payload = {"name": "Original", "slug": "original", "prompt_type": "user",
                       "prompt_sections": {"title": "Instrucción"}}
        created = await client.post(f"/api/v1/{kind}", json=payload)
        assert created.status_code == 201, created.text
        path = f"/api/v1/{kind}/{created.json()['id']}"
        publication = f"/api/v1/publications/{kind}/{created.json()['id']}"
        update = client.put if kind == "projects" else client.patch
        name = "nuevo" if kind == "skills" else "Nuevo"
        published = await update(path, json={**payload, "name": name, "is_draft": False,
                                             "expected_draft_revision": 0, "expected_published_version": 1})
        assert published.status_code == 200, published.text
        stale = await update(path, json={**payload, "is_draft": draft, "expected_draft_revision": 0,
                                         "expected_published_version": 1})
        assert stale.status_code == 409, stale.text
        assert (await client.get(path)).json()["name"] == name
        state = (await client.get(publication)).json()
        assert state["published_version"] == 2 and state["draft_revision"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,payload", [
    ("agents", {"name": "Borrador", "role": "router"}),
    ("prompts", {"name": "Borrador", "slug": "borrador", "prompt_type": "user"}),
    ("skills", {"name": "borrador", "format": "agent_skill", "entrypoint": "SKILL.md", "files": {}}),
    ("mcp-servers", {"name": "Borrador", "transport_type": "stdio", "command_or_url": "synthetic"}),
    ("projects", {"name": "Borrador"}),
])
async def test_minimum_initial_draft(kind, payload, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        created = await client.post(f"/api/v1/{kind}", json={**payload, "is_draft": True})
        assert created.status_code == 201, created.text
        status = (await client.get(f"/api/v1/publications/{kind}/{created.json()['id']}")).json()
        assert status["published_version"] is None
        assert status["draft_version"] == status["draft_revision"] == 1


@pytest.mark.asyncio
async def test_project_mcps_are_optional_unless_an_assigned_skill_requires_them(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        agent = await client.post("/api/v1/agents", json={"name": "Router", "role": "router", "is_draft": False})
        assert agent.status_code == 201, agent.text
        server = await client.post("/api/v1/mcp-servers", json={
            "name": "Server", "transport_type": "stdio", "command_or_url": "synthetic",
            "enabled_tools_json": ["read"], "is_active": True, "is_draft": False,
        })
        assert server.status_code == 201, server.text
        server_id = server.json()["id"]
        common_skill = {
            "format": "agent_skill", "entrypoint": "SKILL.md", "files": {},
            "skill_sections": {"use_case_1": "Instrucción"}, "is_draft": False,
        }
        plain = await client.post("/api/v1/skills", json={**common_skill, "name": "plain"})
        required = await client.post("/api/v1/skills", json={
            **common_skill, "name": "required", "allowed_mcp_ids": [server_id],
            "mcp_tools_json": {server_id: ["read"]},
        })
        assert plain.status_code == 201, plain.text
        assert required.status_code == 201, required.text
        plain_id, required_id = plain.json()["id"], required.json()["id"]
        project = {
            "name": "Sin MCP", "skill_ids": [plain_id], "allowed_mcp_ids": [], "mcp_tools_json": {},
            "agents": [{"agent_id": agent.json()["id"], "skill_ids": [plain_id]}],
        }
        created = await client.post("/api/v1/projects", json={**project, "is_draft": False})
        assert created.status_code == 201, created.text
        assert created.json()["allowed_mcp_ids"] == []
        staged = await client.post("/api/v1/projects", json={**project, "name": "Borrador sin MCP", "is_draft": True})
        assert staged.status_code == 201, staged.text
        published = await client.post(
            f"/api/v1/publications/projects/{staged.json()['id']}/publish",
            json={"expected_draft_revision": 1},
        )
        assert published.status_code == 200, published.text
        path = f"/api/v1/projects/{created.json()['id']}"
        with_requirement = {
            **project, "skill_ids": [required_id],
            "agents": [{"agent_id": agent.json()["id"], "skill_ids": [required_id]}],
        }
        rejected = await client.put(path, json={**with_requirement, "is_draft": False})
        assert rejected.status_code == 422, rejected.text
        assert "MCP y tools requeridos" in rejected.json()["detail"]
        assert (await client.get(path)).json()["allowed_mcp_ids"] == []
        missing_tool = await client.put(path, json={
            **with_requirement, "allowed_mcp_ids": [server_id], "mcp_tools_json": {server_id: []},
            "is_draft": False,
        })
        assert missing_tool.status_code == 422, missing_tool.text
        accepted = await client.put(path, json={
            **with_requirement, "allowed_mcp_ids": [server_id], "mcp_tools_json": {server_id: ["read"]},
            "is_draft": False,
        })
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["allowed_mcp_ids"] == [server_id]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind,payload,content", [
    ("prompts", {"name": "Borrador", "slug": "borrador", "prompt_type": "user"},
     {"prompt_sections": {"title": "Instrucción"}}),
    ("skills", {"name": "borrador", "format": "agent_skill", "entrypoint": "SKILL.md", "files": {}},
     {"skill_sections": {"use_case_1": "Instrucción"}}),
])
async def test_incomplete_draft_requires_content_to_publish(kind, payload, content, identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        created = await client.post(f"/api/v1/{kind}", json={**payload, "is_draft": True})
        assert created.status_code == 201, created.text
        path = f"/api/v1/{kind}/{created.json()['id']}"
        publication = f"/api/v1/publications/{kind}/{created.json()['id']}"
        rejected = await client.post(publication + "/publish", json={"expected_draft_revision": 1})
        assert rejected.status_code == 422, rejected.text
        assert (await client.get(publication)).json()["draft_revision"] == 1
        published = await client.patch(path, json={
            **content, "is_draft": False, "expected_draft_revision": 1,
        })
        assert published.status_code == 200, published.text
        assert (await client.get(publication)).json()["published_version"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "skills", "projects"])
async def test_rejected_publication_can_be_saved_without_replacing_active_version(kind, identity_session, config_sessions):
    payloads = {
        "agents": {"name": "Original", "role": "router"},
        "prompts": {"name": "Original", "slug": "original", "prompt_type": "user",
                    "prompt_sections": {"title": "Instrucción"}},
        "skills": {"name": "original", "format": "agent_skill", "entrypoint": "SKILL.md",
                   "files": {}, "skill_sections": {"use_case_1": "Instrucción"}},
        "projects": {"name": "Original"},
    }
    async with await client_for(identity_session, config_sessions) as client:
        original = await client.post(f"/api/v1/{kind}", json={**payloads[kind], "is_draft": False})
        assert original.status_code == 201, original.text
        path = f"/api/v1/{kind}/{original.json()['id']}"
        publication = f"/api/v1/publications/{kind}/{original.json()['id']}"
        invalid = {
            "agents": {"response_template": "# Resultado", "response_template_name": "resultado.md"},
            "prompts": {"prompt_sections": {"title": ""}, "user_prompt_template": ""},
            "skills": {"skill_sections": {"use_case_1": ""}, "files": {}},
            "projects": {"provider_kinds": ["unavailable-provider"]},
        }[kind]
        changes = {**payloads[kind], **invalid, "is_draft": False,
                   "expected_draft_revision": 0, "expected_published_version": 1}
        update = client.put if kind == "projects" else client.patch
        rejected = await update(path, json=changes)
        assert rejected.status_code == 422, rejected.text
        saved = await update(path, json={**changes, "is_draft": True})
        assert saved.status_code == 200, saved.text
        state = (await client.get(publication)).json()
        assert (state["published_version"], state["draft_version"], state["draft_revision"]) == (1, 2, 1)
        for key, value in invalid.items():
            if key not in ("files", "skill_sections", "prompt_sections"):
                assert state["snapshot"][key] == value
        blocked = await client.post(publication + "/publish", json={"expected_draft_revision": 1})
        assert blocked.status_code == 422, blocked.text
        assert (await client.get(publication)).json()["draft_revision"] == 1
        active = (await client.get(path)).json()
        assert not active["is_draft"]
        if kind == "agents":
            assert active["response_template"] == ""
        elif kind == "prompts":
            assert active["prompt_sections"]["title"] == "Instrucción"
        elif kind == "skills":
            assert active["skill_sections"]["use_case_1"] == "Instrucción"
        else:
            assert active["provider_kinds"] == []


@pytest.mark.asyncio
async def test_standard_skill_assignments_wait_for_agent_publication(identity_session, config_sessions):
    from app.models.skill import AgentSkill

    async with await client_for(identity_session, config_sessions) as client:
        agent = (await client.post("/api/v1/agents", json=await resource_payload("agents", config_sessions))).json()
        skill = (await client.post("/api/v1/skills", json=await resource_payload("skills", config_sessions))).json()
        path = f"/api/v1/skills/{skill['id']}/agents/{agent['id']}"
        publication = f"/api/v1/publications/agents/{agent['id']}"

        assert (await client.put(path)).status_code == 204
        async with config_sessions() as session:
            assert await session.scalar(select(AgentSkill.id).where(AgentSkill.agent_id == UUID(agent["id"]))) is None
        status = (await client.get(publication)).json()
        assert status["snapshot"]["skill_ids"] == [skill["id"]]
        assert status["published_version"] == 1 and status["draft_version"] == 2
        assert (await client.put(path)).status_code == 204
        assert (await client.get(publication)).json()["draft_revision"] == status["draft_revision"]
        assert (await client.post(publication + "/publish", json={
            "expected_draft_revision": status["draft_revision"],
        })).status_code == 200
        async with config_sessions() as session:
            assert await session.scalar(select(AgentSkill.skill_id).where(AgentSkill.agent_id == UUID(agent["id"]))) == UUID(skill["id"])

        assert (await client.delete(path)).status_code == 204
        status = (await client.get(publication)).json()
        assert status["draft_version"] == 3 and status["snapshot"]["skill_ids"] == []
        async with config_sessions() as session:
            assert await session.scalar(select(AgentSkill.id).where(AgentSkill.agent_id == UUID(agent["id"]))) is not None
        assert (await client.post(publication + "/publish", json={
            "expected_draft_revision": status["draft_revision"],
        })).status_code == 200
        async with config_sessions() as session:
            assert await session.scalar(select(AgentSkill.id).where(AgentSkill.agent_id == UUID(agent["id"]))) is None
        history = (await client.get(publication + "/versions")).json()
        assert history[1]["snapshot"]["skill_ids"] == [skill["id"]]


@pytest.mark.asyncio
async def test_agent_publish_revalidates_staged_skill(identity_session, config_sessions):
    from app.models.skill import SkillPackage

    async with await client_for(identity_session, config_sessions) as client:
        agent = (await client.post("/api/v1/agents", json=await resource_payload("agents", config_sessions))).json()
        skill = (await client.post("/api/v1/skills", json=await resource_payload("skills", config_sessions))).json()
        assert (await client.put(f"/api/v1/skills/{skill['id']}/agents/{agent['id']}")).status_code == 204
        async with config_sessions() as session:
            stored = await session.get(SkillPackage, UUID(skill["id"]))
            stored.is_active = False
            await session.commit()
        publication = f"/api/v1/publications/agents/{agent['id']}"
        status = (await client.get(publication)).json()
        assert status["draft_version"] == 2 and status["snapshot"]["skill_ids"] == [skill["id"]]
        assert (await client.post(publication + "/publish", json={
            "expected_draft_revision": status["draft_revision"],
        })).status_code == 422
        assert (await client.get(publication)).json()["published_version"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("scope_kind", ["global", "project", "agent"])
async def test_rag_collection_multiple_edits_do_not_change_active(scope_kind, config_sessions):
    async with config_sessions() as session:
        from app.models.project import Project
        project = Project(owner_id=uuid4(), name="Scope")
        agent = AgentConfig(name="Scope", role="router", is_draft=False)
        session.add_all([project, agent])
        await session.commit()
        scope = KnowledgeScope(project.id if scope_kind != "global" else None,
                               agent.id if scope_kind == "agent" else None)
        repository = SqlAlchemyKnowledgeRepository(session)
        vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
        session.add(KnowledgeChunk(source_name="old", content="Original", embedding=vector,
                                   embedding_model=EMBEDDING_MODEL, project_id=scope.project_id, agent_id=scope.agent_id))
        await session.commit()
        await repository.add_chunks("new", ["New"], [vector], scope)
        await repository.commit()
        assert [item["content"] for item in await repository.search(vector, 10, scope)] == ["Original"]
        assert await repository.delete_source("old", scope) == 1
        await repository.add_chunks("second", ["Second"], [vector], scope)
        await repository.commit()
        status = await PublicationStore(session).status("knowledge", scope_id(scope))
        assert status["published_version"] == 1 and status["draft_version"] == 2
        assert status["draft_revision"] == 3
        assert {item["source_name"] for item in await repository.sources(scope)} == {"new", "second"}
        assert all("embedding" not in item for item in status["snapshot"]["documents"])
        await repository.pending_chunks("new", scope)
        await repository.commit()
        assert len(await repository.search(vector, 10, scope)) == 1
        with pytest.raises(PublicationConflict):
            await KnowledgePublicationStore(session).publish(scope, 1)
        await session.rollback()
        await KnowledgePublicationStore(session).publish(scope, 3)
        assert {item["content"] for item in await repository.search(vector, 10, scope)} == {"New", "Second"}
        assert [item["version"] for item in await PublicationStore(session).versions("knowledge", scope_id(scope))] == [2, 1]


def test_mcp_snapshot_redacts_nested_secrets_without_mutating_storage():
    snapshot = {"env_vars_json": {"TOKEN": "sensitive"}, "headers_json": {"Authorization": "Bearer secret"},
                "args_json": ["sensitive"], "discovered_tools_json": [{"description": "Bearer secret"}]}
    sanitized = sanitize_snapshot("mcp-servers", snapshot)
    assert "sensitive" not in str(sanitized) and "Bearer secret" not in str(sanitized)
    assert snapshot["env_vars_json"]["TOKEN"] == "sensitive"


@pytest.mark.asyncio
async def test_project_assignments_and_workflows_publish_together(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        agent = (await client.post("/api/v1/agents", json=await resource_payload("agents", config_sessions))).json()
        project = (await client.post("/api/v1/projects", json={"name": "Project"})).json()
        path = f"/api/v1/projects/{project['id']}"
        publication = f"/api/v1/publications/projects/{project['id']}"
        update = await client.put(path, json={
            "name": "Edited", "is_draft": True, "agents": [{"agent_id": agent["id"]}],
        })
        assert update.status_code == 200, update.text
        assert (await client.get(path)).json()["agents"] == []
        step = str(uuid4())
        definition = {"name": "Workflow", "router_agent_id": agent["id"], "initial_step_id": step,
                      "steps": [{"id": step, "name": "Step", "agent_ids": [agent["id"]]}]}
        created = await client.post(path + "/workflows", json=definition)
        assert created.status_code == 201, created.text
        assert (await client.get(path + "/workflows")).json() == []
        status = (await client.get(publication)).json()
        assert status["draft_version"] == 2 and status["draft_revision"] == 2
        assert len(status["snapshot"]["workflows"]) == 1
        published = await client.post(publication + "/publish", json={"expected_draft_revision": 2})
        assert published.status_code == 200, published.text
        assert len((await client.get(path)).json()["agents"]) == 1
        from app.models.project import ProjectAgent
        async with config_sessions() as session:
            assignment_id = await session.scalar(select(ProjectAgent.id).where(
                ProjectAgent.project_id == UUID(project["id"])))
        assert (await client.get(path + "/workflows")).json()[0]["id"] == created.json()["id"]
        changed = await client.put(path + "/workflows/" + created.json()["id"], json={
            **definition, "name": "Changed", "expected_version": 1,
        })
        assert changed.status_code == 200, changed.text
        assert (await client.get(path + "/workflows")).json()[0]["name"] == "Workflow"
        deleted = await client.delete(path + "/workflows/" + created.json()["id"])
        assert deleted.status_code == 204
        status = (await client.get(publication)).json()
        assert status["draft_version"] == 3 and status["snapshot"]["workflows"] == []
        assert (await client.post(publication + "/publish", json={
            "expected_draft_revision": status["draft_revision"],
        })).status_code == 200
        assert (await client.get(path + "/workflows")).json() == []
        history = (await client.get(publication + "/versions")).json()
        assert len(history[1]["snapshot"]["workflows"]) == 1
        async with config_sessions() as session:
            assert await session.scalar(select(ProjectAgent.id).where(
                ProjectAgent.project_id == UUID(project["id"]))) == assignment_id


@pytest.mark.asyncio
async def test_mcp_discovery_stages_and_omitted_secrets_survive(identity_session, config_sessions):
    from app.composition import mcp_server_service
    from unittest.mock import AsyncMock
    async with await client_for(identity_session, config_sessions) as client:
        server = (await client.post("/api/v1/mcp-servers",
                                    json=await resource_payload("mcp-servers", config_sessions))).json()
        async with config_sessions() as session:
            await mcp_server_service(session).discover(UUID(server["id"]), AsyncMock(
                list_tools=AsyncMock(return_value=[{"name": "new_tool", "description": "Safe"}]),
            ))
        path = f"/api/v1/mcp-servers/{server['id']}"
        publication = f"/api/v1/publications/mcp-servers/{server['id']}"
        assert (await client.get(path)).json()["enabled_tools_json"] == []
        status = (await client.get(publication)).json()
        assert status["snapshot"]["enabled_tools_json"] == ["new_tool"]
        assert (await client.patch(path, json={
            "name": "Edited", "is_draft": True, "expected_draft_revision": 1,
        })).status_code == 200
        assert (await client.post(publication + "/publish", json={"expected_draft_revision": 2})).status_code == 200
        from app.models import MCPServerConfig
        async with config_sessions() as session:
            active = await session.get(MCPServerConfig, UUID(server["id"]))
            assert active.env_vars_json == {"TOKEN": "test-secret"}
            assert active.enabled_tools_json == ["new_tool"]


@pytest.mark.asyncio
async def test_publish_revalidates_removed_reference(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        prompt = (await client.post("/api/v1/prompts", json=await resource_payload("prompts", config_sessions))).json()
        payload = await resource_payload("agents", config_sessions)
        agent = (await client.post("/api/v1/agents", json={**payload, "prompt_id": prompt["id"]})).json()
        path = f"/api/v1/agents/{agent['id']}"
        publication = f"/api/v1/publications/agents/{agent['id']}"
        assert (await client.patch(path, json={"name": "Draft", "is_draft": True})).status_code == 200
        assert (await client.delete(f"/api/v1/prompts/{prompt['id']}")).status_code == 204
        failed = await client.post(publication + "/publish", json={"expected_draft_revision": 1})
        assert failed.status_code in (404, 422)
        assert (await client.get(path)).json()["name"] == "Original"
        assert (await client.get(publication)).json()["draft_revision"] == 1


@pytest.mark.asyncio
async def test_purge_stages_invalidation_without_publishing(config_sessions):
    from datetime import timedelta
    from app.models import PromptTemplate
    from app.services.resource_lifecycle import purge_expired
    async with config_sessions() as session:
        prompt = PromptTemplate(slug="expired", version=1, system_prompt="System", user_prompt_template="User",
                                deleted_at=datetime.now(timezone.utc) - timedelta(days=16))
        session.add(prompt)
        await session.flush()
        agent = AgentConfig(name="Original", role="router", prompt_id=prompt.id)
        session.add(agent)
        await session.commit()
        await purge_expired(session)
        await session.commit()
        await session.refresh(agent)
        assert agent.version == 1 and not agent.is_draft and agent.prompt_id == prompt.id
        status = await PublicationStore(session).status("agents", agent.id)
        assert status["published_version"] == 1 and status["draft_version"] == 2
        assert status["snapshot"]["prompt_id"] is None
        assert await session.get(PromptTemplate, prompt.id) is not None


@pytest.mark.asyncio
async def test_migration_preserves_published_history_excludes_historical_drafts():
    from pathlib import Path
    from sqlalchemy.ext.asyncio import create_async_engine
    from alembic import command
    from alembic.config import Config
    from app.models import AgentVersion
    from app.infrastructure.agent_versions import snapshot_version
    schema = f"publication_migration_{uuid4().hex}"
    url = os.environ["DATABASE_URL"]
    admin = create_async_engine(url)
    engine = create_async_engine(url, connect_args={"server_settings": {"search_path": f'"{schema}",public'}})
    def migrate(connection, target, downgrade=False):
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        config.attributes.update(connection=connection, configure_logger=False, version_table_schema=schema)
        assert connection.scalar(text("SELECT current_schema()")) == schema
        (command.downgrade if downgrade else command.upgrade)(config, target)
    try:
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: migrate(conn, "w03_response_template_name"))
            assert await connection.scalar(text(
                "SELECT n.nspname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE c.oid='agent_configs'::regclass"
            )) == schema
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            agent = AgentConfig(name="Published", role="router", version=5)
            session.add(agent)
            await session.flush()
            snapshot_version(session, agent)
            agent.version = 6
            agent.is_draft = True
            agent.name = "Old draft"
            snapshot_version(session, agent, 5)
            await session.commit()
            item_id = agent.id
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: migrate(conn, "head"))
        async with sessions() as session:
            status = await PublicationStore(session).status("agents", item_id)
            assert status["published_version"] == 5 and status["draft_version"] == 6
            active = await session.get(AgentConfig, item_id)
            assert active.version == 5 and active.name == "Published" and not active.is_draft
            assert [item["version"] for item in await PublicationStore(session).versions("agents", item_id)] == [5]
            assert list((await session.scalars(select(AgentVersion.version).where(
                AgentVersion.agent_id == item_id).order_by(AgentVersion.version))).all()) == [5, 6]
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: migrate(conn, "w03_response_template_name", True))
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.dispose()


@pytest.mark.asyncio
async def test_concurrent_edits_allow_only_one_revision(identity_session, config_sessions):
    import asyncio
    async with await client_for(identity_session, config_sessions) as client:
        agent = (await client.post("/api/v1/agents", json=await resource_payload("agents", config_sessions))).json()
        path = f"/api/v1/agents/{agent['id']}"
        publication = f"/api/v1/publications/agents/{agent['id']}"
        assert (await client.patch(path, json={"name": "Draft", "is_draft": True})).status_code == 200
        responses = await asyncio.gather(*[
            client.patch(path, json={"name": name, "is_draft": True, "expected_draft_revision": 1})
            for name in ("First", "Second")
        ])
        assert sorted(item.status_code for item in responses) == [200, 409]
        assert (await client.get(publication)).json()["draft_revision"] == 2
        assert (await client.get(path)).json()["name"] == "Original"


@pytest.mark.asyncio
async def test_rag_api_status_sources_search_and_reindex(identity_session, config_sessions, monkeypatch):
    monkeypatch.setattr("app.services.rag_service._embed_texts", lambda texts, **kwargs: [
        [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1) for _ in texts
    ])
    async with await client_for(identity_session, config_sessions) as client:
        path = "/api/v1/knowledge"
        assert (await client.get(path + "/publication")).json()["snapshot"] is None
        for name in ("first", "second"):
            assert (await client.post(path + "/ingest", json={"source_name": name, "content": name})).status_code == 201
        status = (await client.get(path + "/publication")).json()
        assert status["published_version"] is None and status["draft_version"] == 1 and status["draft_revision"] == 2
        assert len((await client.get(path + "/sources")).json()) == 2
        assert (await client.get(path + "/search", params={"q": "query"})).json() == []
        published = await client.post(path + "/publication/publish", json={"expected_draft_revision": 2})
        assert published.status_code == 200, published.text
        assert len((await client.get(path + "/search", params={"q": "query"})).json()) == 2
        assert (await client.delete(path + "/first")).status_code == 204
        assert (await client.post(path + "/ingest", json={"source_name": "third", "content": "Third"})).status_code == 201
        assert (await client.post(path + "/reindex", params={"source_name": "third"})).status_code == 200
        assert len((await client.get(path + "/search", params={"q": "query"})).json()) == 2
        status = (await client.get(path + "/publication")).json()
        assert status["draft_version"] == 2 and status["draft_revision"] == 2


@pytest.mark.asyncio
async def test_draft_only_agents_rejected_by_execution_reads(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        agent = (await client.post("/api/v1/agents", json=await resource_payload("agents", config_sessions, True))).json()
        assert any(item["id"] == agent["id"] for item in (await client.get("/api/v1/agents")).json())
        actor = await identity_session.scalar(select(IdentityUser))
        headers = {"Authorization": f"Bearer {create_token(actor, 'access', 'execution')}"}
        assert (await client.get(f"/api/v1/agents/{agent['id']}", headers=headers)).status_code == 404
        assert (await client.get("/api/v1/agents", headers=headers)).json() == []


@pytest.mark.asyncio
async def test_publication_rejects_users_without_modify_permission(identity_session, config_sessions):
    async with await client_for(identity_session, config_sessions) as client:
        prompt = (await client.post("/api/v1/prompts", json=await resource_payload("prompts", config_sessions))).json()
        path = f"/api/v1/prompts/{prompt['id']}"
        publication = f"/api/v1/publications/prompts/{prompt['id']}"
        assert (await client.patch(path, json={"name": "Draft", "is_draft": True})).status_code == 200
        for role in ("developer", "manager"):
            actor = IdentityUser(email=f"{role}@example.test", role=role, password_hash="synthetic",
                                 password_changed_at=datetime.now(timezone.utc))
            identity_session.add(actor)
            await identity_session.commit()
            headers = {"Authorization": f"Bearer {create_token(actor, 'access', 'configuration')}"}
            assert (await client.get(publication, headers=headers)).status_code == 404
            assert (await client.post(publication + "/publish", headers=headers,
                                      json={"expected_draft_revision": 1})).status_code == 404
        assert (await client.get(publication)).json()["draft_revision"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["agents", "prompts", "mcp-servers"])
async def test_legacy_publication_contract(kind, config_sessions):
    from app.api.deps import get_current_user
    from app.api.v1 import agents, prompts, mcp_servers, publications
    app = FastAPI()
    async def database():
        async with config_sessions() as session:
            yield session
    async def actor():
        return object()
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_current_user] = actor
    for router in (agents.router, prompts.router, mcp_servers.router, publications.router):
        app.include_router(router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(f"/api/v1/{kind}", json=await resource_payload(kind, config_sessions))
        assert created.status_code == 201, created.text
        path = f"/api/v1/{kind}/{created.json()['id']}"
        publication = f"/api/v1/publications/{kind}/{created.json()['id']}"
        assert (await client.patch(path, json={"name": "Draft", "is_draft": True})).status_code == 200
        assert (await client.get(path)).json()["name"] == "Original"
        status = (await client.get(publication)).json()
        assert status["published_version"] == 1 and status["draft_version"] == 2
        assert (await client.patch(path, json={
            "name": "Stale", "is_draft": True, "expected_draft_revision": 2,
        })).status_code == 409
        published = await client.post(publication + "/publish", json={"expected_draft_revision": 1})
        assert published.status_code == 200, published.text
        assert (await client.get(path)).json()["name"] == "Draft"


@pytest.mark.asyncio
async def test_rag_assignment_stages_both_collections(config_sessions):
    from app.models.project import Project
    async with config_sessions() as session:
        project = Project(owner_id=uuid4(), name="Scope")
        session.add(project)
        await session.commit()
        target = KnowledgeScope(project.id)
        repository = SqlAlchemyKnowledgeRepository(session)
        vector = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)
        session.add(KnowledgeChunk(source_name="move", content="Content", embedding=vector,
                                   embedding_model=EMBEDDING_MODEL))
        await session.commit()
        assert await repository.assign_source("move", target) == 1
        await repository.commit()
        assert len(await repository.search(vector, 10, KnowledgeScope())) == 1
        assert await repository.search(vector, 10, target) == []
        assert await repository.sources(KnowledgeScope()) == []
        assert len(await repository.sources(target)) == 1
        await KnowledgePublicationStore(session).publish(target, 1)
        assert len(await repository.search(vector, 10, target)) == 1
        assert len(await repository.search(vector, 10, KnowledgeScope())) == 1
        await KnowledgePublicationStore(session).publish(KnowledgeScope(), 1)
        assert await repository.search(vector, 10, KnowledgeScope()) == []
