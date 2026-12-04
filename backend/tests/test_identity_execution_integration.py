import asyncio
import json
import os
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.agents.graph import AgentWorkflow
from app.api.deps import get_db
from app.api.v1 import executions, knowledge
from app.core.security import create_access_token
from app.domain.authorization import ResourceType, UserRole
from app.identity.models import GroupMembership, IdentityGroup, IdentityUser, ResourceGrant
from app.identity.api import IDENTITY_AUTH_LOCK
from app.identity.tokens import create_token
from app.identity.workflow_access import WorkflowAccessError, execution_trace_policy
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, PromptTemplate, User
from tests.test_agent_graph import ARCHITECT, DEVELOPER, ROUTER, answer, dependencies
from tests.test_identity_accounts import identity_session
from tests.test_phase1 import phase_client

pytestmark = pytest.mark.asyncio


async def test_history_policy_defaults_to_global_and_rejects_invalid_records():
    assert execution_trace_policy([{"event": "workflow_started"}])[0] == "global"
    assert execution_trace_policy([])[0] == "global"
    with pytest.raises(WorkflowAccessError):
        execution_trace_policy([{"event": "identity_access_policy", "version": 1, "knowledge": "other"}])
    with pytest.raises(WorkflowAccessError):
        execution_trace_policy([
            {"event": "identity_access_policy", "version": 1, "knowledge": "none"},
            {"event": "identity_resource_access", "resources": [{"type": "model", "id": "invalid"}]},
        ])


async def test_sse_stops_before_disclosing_events_after_revocation(monkeypatch):
    access = AsyncMock()
    access.require_trace.side_effect = [None, None, WorkflowAccessError("revoked")]
    execution = SimpleNamespace(trace_json=[{"event": "secret", "output": "private"}], status="completed")
    monkeypatch.setattr(executions, "_owned_execution", AsyncMock(return_value=execution))
    session = AsyncMock()
    result = [
        item async for item in executions._events(session, uuid4(), uuid4(), 0, True, access)
    ]
    assert [item["event"] for item in result] == ["execution_started"]


async def test_worker_does_not_run_after_revocation(monkeypatch):
    access = AsyncMock()
    access.for_trace = MagicMock(return_value=access)
    access.require_trace.side_effect = WorkflowAccessError("revoked")
    operation = AsyncMock()
    session = AsyncMock()
    session.scalar.return_value = None
    context = AsyncMock()
    context.__aenter__.return_value = session
    monkeypatch.setattr(executions, "worker_sessions", lambda: context)
    monkeypatch.setattr(
        executions, "_owned_execution", AsyncMock(return_value=SimpleNamespace(trace_json=[]))
    )
    await executions._run_worker(uuid4(), operation, access)
    operation.assert_not_awaited()
    session.rollback.assert_awaited_once()


async def test_worker_injects_identity_and_checks_each_skill(monkeypatch):
    session = AsyncMock()
    context = AsyncMock()
    context.__aenter__.return_value = session
    monkeypatch.setattr(executions, "worker_sessions", lambda: context)
    access = AsyncMock()
    access.for_trace = MagicMock(return_value=access)
    monkeypatch.setattr(
        executions, "_owned_execution", AsyncMock(return_value=SimpleNamespace(trace_json=[]))
    )
    workflow = SimpleNamespace(access=None, skill_provider=None)
    monkeypatch.setattr(executions, "create_workflow", lambda *_: workflow)
    agent_id, skill_id = uuid4(), uuid4()

    async def assigned(db, agent, authorize):
        assert db is session and agent == agent_id
        assert await authorize(skill_id)
        return [(skill_id, "instructions")]

    monkeypatch.setattr(executions, "assigned_skill_instructions", assigned)

    async def operation(actual):
        assert actual.access is access
        assert await actual.skill_provider(agent_id) == [(skill_id, "instructions")]

    await executions._run_worker(uuid4(), operation, access)
    assert access.require.await_args_list[0].args[0] == [(ResourceType.AGENT, agent_id)]
    assert access.require.await_args_list[1].args[0] == [(ResourceType.SKILL, skill_id)]


async def test_identity_routes_require_explicit_service_and_legacy_routes_fail_closed():
    app = FastAPI()
    app.include_router(executions.identity_router, prefix="/new")
    app.include_router(knowledge.identity_router, prefix="/new")
    app.include_router(executions.router, prefix="/legacy")
    app.include_router(knowledge.router, prefix="/legacy")
    token = create_access_token(str(uuid4()))
    headers = {"Authorization": f"Bearer {token}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/new/executions", headers=headers)).status_code == 503
        app.state.identity_sessions = None
        assert (await client.get("/legacy/executions", headers=headers)).status_code == 503
        assert (await client.get("/legacy/knowledge/search?q=x", headers=headers)).status_code == 503
        assert (await client.get("/new/executions", headers=headers)).status_code == 503


@pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Application and isolated identity test databases required",
)
async def test_explicit_identity_routers_and_revocation(phase_client, identity_session, monkeypatch):
    _, app_session = phase_client
    owner_id = uuid4()
    identity = IdentityUser(
        id=owner_id, email="execution-owner@example.test", role=UserRole.ADMINISTRATOR,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc), is_active=True,
    )
    identity_session.add(identity)
    app_session.add(User(
        id=owner_id, email=identity.email, hashed_password="not-a-valid-password", is_active=True,
    ))
    await identity_session.commit()
    await app_session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    app_sessions = async_sessionmaker(app_session.bind, expire_on_commit=False)

    async def override_db():
        async with app_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.include_router(executions.identity_router, prefix="/api/v1")
    app.include_router(knowledge.identity_router, prefix="/api/v1")
    gateway, rag = dependencies([
        answer(json.dumps(dict(ROUTER, ticket_type="CONSULTA"))), answer("Answer"),
    ])
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda session, on_event: AgentWorkflow(session, gateway=gateway, rag=rag, on_event=on_event),
    )
    monkeypatch.setattr(knowledge.RAGService, "search_similar", AsyncMock(return_value=[]))
    headers = {"Authorization": f"Bearer {create_token(identity, 'access')}"}
    config_headers = {"Authorization": f"Bearer {create_token(identity, 'access', 'configuration')}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/v1/executions")).status_code == 401
        assert (await client.get("/api/v1/executions", headers=config_headers)).status_code == 401
        assert (await client.get("/api/v1/knowledge/search", headers=headers, params={"q": "x"})).status_code == 200
        model_id = await app_session.scalar(select(LLMModelConfig.id).limit(1))
        with monkeypatch.context() as denied:
            denied.setattr(
                "app.identity.workflow_access.authorize_resource", AsyncMock(return_value=False)
            )
            blocked = await client.post(
                "/api/v1/executions/stream", headers=headers,
                json={"ticket_text": "blocked", "model_id": str(model_id)},
            )
            assert blocked.status_code == 403
            assert await app_session.scalar(select(func.count()).select_from(ExecutionRun)) == 0
            gateway.generate.assert_not_awaited()
        response = await client.post(
            "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Question"},
        )
        assert response.status_code == 200
        events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
        execution_id = events[0]["execution_id"]
        assert events[-1]["event"] == "workflow_completed"
        assert gateway.generate.await_count == 2
        assert (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).status_code == 200
        other = IdentityUser(
            email="another@example.test", role=UserRole.ADMINISTRATOR, password_hash="synthetic",
            password_changed_at=datetime.now(timezone.utc), is_active=True,
        )
        identity_session.add(other)
        await identity_session.commit()
        other_headers = {"Authorization": f"Bearer {create_token(other, 'access')}"}
        assert (await client.get(f"/api/v1/executions/{execution_id}", headers=other_headers)).status_code == 404
        assert (await client.get(f"/api/v1/executions/{execution_id}/events", headers=other_headers)).status_code == 404
        assert (await client.post(
            f"/api/v1/executions/{execution_id}/approve",
            headers=other_headers, json={"approved": True},
        )).status_code == 404

        identity.role = UserRole.DEVELOPER
        await identity_session.commit()
        for path in (
            f"/api/v1/executions/{execution_id}",
            f"/api/v1/executions/{execution_id}/events", "/api/v1/knowledge/search?q=x",
        ):
            assert (await client.get(path, headers=headers)).status_code == 403
        assert (await client.get("/api/v1/executions", headers=headers)).json() == []
        assert (await client.post(
            "/api/v1/knowledge/ingest", headers=headers,
            json={"source_name": "secret", "content": "blocked"},
        )).status_code == 403
        assert (await client.delete("/api/v1/knowledge/secret", headers=headers)).status_code == 403
        identity.token_version += 1
        await identity_session.commit()
        assert (await client.get("/api/v1/executions", headers=headers)).status_code == 401


@pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Application and isolated identity test databases required",
)
@pytest.mark.parametrize("role", [UserRole.DEVELOPER, UserRole.MANAGER])
async def test_authorized_execution_without_legacy_owner_or_global_rag(
    phase_client, identity_session, monkeypatch, role,
):
    _, app_session = phase_client
    await app_session.execute(text("ALTER TABLE execution_runs DROP CONSTRAINT execution_runs_user_id_fkey"))
    await app_session.commit()
    identity = IdentityUser(
        email="not-provisioned@example.test", role=role,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc), is_active=True,
    )
    group = IdentityGroup(name="Execution team")
    identity_session.add_all([identity, group])
    await identity_session.flush()
    membership = GroupMembership(user_id=identity.id, group_id=group.id)
    identity_session.add(membership)
    for kind, model in (
        (ResourceType.AGENT, AgentConfig),
        (ResourceType.MODEL, LLMModelConfig),
        (ResourceType.PROMPT, PromptTemplate),
    ):
        for item_id in (await app_session.scalars(select(model.id))).all():
            identity_session.add(ResourceGrant(
                group_id=group.id, resource_type=kind.value, resource_id=item_id,
            ))
    await identity_session.commit()
    assert await app_session.get(User, identity.id) is None
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    app_sessions = async_sessionmaker(app_session.bind, expire_on_commit=False)

    async def override_db():
        async with app_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.include_router(executions.identity_router, prefix="/api/v1")
    app.include_router(knowledge.identity_router, prefix="/api/v1")
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)), answer("Knowledge"), answer(json.dumps(ARCHITECT)),
        answer(json.dumps(DEVELOPER)),
    ])
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda session, on_event: AgentWorkflow(session, gateway=gateway, rag=rag, on_event=on_event),
    )
    headers = {"Authorization": f"Bearer {create_token(identity, 'access')}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        selected_model = await app_session.scalar(select(LLMModelConfig.id).limit(1))
        grant = await identity_session.scalar(select(ResourceGrant).where(
            ResourceGrant.group_id == group.id,
            ResourceGrant.resource_type == ResourceType.MODEL.value,
            ResourceGrant.resource_id == selected_model,
        ))
        await identity_session.delete(grant)
        await identity_session.commit()
        blocked = await client.post("/api/v1/executions/stream", headers=headers, json={
            "ticket_text": "blocked", "model_id": str(selected_model),
        })
        assert blocked.status_code == 403
        assert await app_session.scalar(select(func.count()).select_from(ExecutionRun)) == 0
        gateway.generate.assert_not_awaited()
        identity_session.add(ResourceGrant(
            group_id=group.id, resource_type=ResourceType.MODEL.value, resource_id=selected_model,
        ))
        await identity_session.commit()
        result = await client.post(
            "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Implement"},
        )
        assert result.status_code == 200
        events = [json.loads(line[5:]) for line in result.text.splitlines() if line.startswith("data:")]
        execution_id = events[0]["execution_id"]
        assert events[-1]["event"] == "approval_required"
        assert events[-1]["role"] == "architect"
        rag.search_similar.assert_not_awaited()
        assert (await client.get("/api/v1/knowledge/search?q=x", headers=headers)).status_code == 403
        assert (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).status_code == 200

        await identity_session.delete(membership)
        await identity_session.commit()
        assert (await client.post(
            f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True},
        )).status_code == 403
        assert (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).status_code == 403
        assert (await client.get(f"/api/v1/executions/{execution_id}/events", headers=headers)).status_code == 403
        assert (await client.get("/api/v1/executions", headers=headers)).json() == []
        identity_session.add(GroupMembership(user_id=identity.id, group_id=group.id))
        await identity_session.commit()
        for _ in range(2):
            approval = await client.post(
                f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True},
            )
            assert approval.status_code == 200
        assert "workflow_completed" in approval.text
        rag.search_similar.assert_not_awaited()
        assert gateway.generate.await_count == 4
        assert (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).status_code == 200
        legacy = ExecutionRun(
            user_id=identity.id, input_ticket="old", status="completed",
            trace_json=[{"event": "workflow_completed", "output": "global corpus secret"}],
        )
        app_session.add(legacy)
        await app_session.commit()
        assert (await client.get(f"/api/v1/executions/{legacy.id}", headers=headers)).status_code == 403
        history = (await client.get("/api/v1/executions", headers=headers)).json()
        assert [item["id"] for item in history] == [execution_id]
        assert "global corpus secret" not in json.dumps(history)
        first_page = (await client.get("/api/v1/executions?limit=1", headers=headers)).json()
        assert [item["id"] for item in first_page] == [execution_id]


@pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Application and isolated identity test databases required",
)
async def test_worker_stops_before_rag_after_role_revocation(phase_client, identity_session, monkeypatch):
    _, app_session = phase_client
    identity = IdentityUser(
        id=uuid4(), email="revoked@example.test", role=UserRole.ADMINISTRATOR,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc), is_active=True,
    )
    identity_session.add(identity)
    app_session.add(User(
        id=identity.id, email=identity.email, hashed_password="invalid", is_active=True,
    ))
    await identity_session.commit()
    await app_session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    app_sessions = async_sessionmaker(app_session.bind, expire_on_commit=False)

    async def override_db():
        async with app_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.include_router(executions.identity_router, prefix="/api/v1")
    gateway, rag = dependencies([])

    async def revoke(*args, **kwargs):
        identity.role = UserRole.DEVELOPER
        await identity_session.commit()
        return answer(json.dumps(dict(ROUTER, ticket_type="CONSULTA")))

    gateway.generate.side_effect = revoke
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda session, on_event: AgentWorkflow(session, gateway=gateway, rag=rag, on_event=on_event),
    )
    headers = {"Authorization": f"Bearer {create_token(identity, 'access')}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Question"},
        )
        assert response.status_code == 200
        await executions.shutdown_workers()
        assert gateway.generate.await_count == 1
        rag.search_similar.assert_not_awaited()
        assert "Answer" not in response.text


@pytest.mark.skipif(
    not os.environ.get("DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Application and isolated identity test databases required",
)
async def test_sse_and_worker_release_identity_advisory_lock(phase_client, identity_session, monkeypatch):
    _, app_session = phase_client
    identity = IdentityUser(
        id=uuid4(), email="concurrent@example.test", role=UserRole.ADMINISTRATOR,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc), is_active=True,
    )
    identity_session.add(identity)
    app_session.add(User(id=identity.id, email=identity.email, hashed_password="invalid", is_active=True))
    await identity_session.commit()
    await app_session.commit()
    identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    app_sessions = async_sessionmaker(app_session.bind, expire_on_commit=False)
    app = FastAPI()
    app.state.identity_sessions = identity_sessions

    async def override_db():
        async with app_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.include_router(executions.identity_router, prefix="/api/v1")
    gateway, rag = dependencies([])
    entered, release = asyncio.Event(), asyncio.Event()

    async def generate(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            await release.wait()
            return answer(json.dumps(dict(ROUTER, ticket_type="CONSULTA")))
        return answer("Answer")

    gateway.generate.side_effect = generate
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda session, on_event: AgentWorkflow(session, gateway=gateway, rag=rag, on_event=on_event),
    )
    headers = {"Authorization": f"Bearer {create_token(identity, 'access')}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        task = asyncio.create_task(client.post(
            "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Question"},
        ))
        try:
            await asyncio.wait_for(entered.wait(), 10)
            await asyncio.sleep(0.4)
            async with identity_sessions() as contender:
                await asyncio.wait_for(
                    contender.execute(
                        text("SELECT pg_advisory_xact_lock(:key)"), {"key": IDENTITY_AUTH_LOCK},
                    ),
                    3,
                )
                await contender.rollback()
        finally:
            release.set()
        response = await asyncio.wait_for(task, 10)
        assert response.status_code == 200
        assert "workflow_completed" in response.text
