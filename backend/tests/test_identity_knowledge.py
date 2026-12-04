import os
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.deps import get_db
from app.api.v1 import executions, knowledge
from app.domain.authorization import UserRole
from app.identity.models import IdentityUser
from app.identity.tokens import create_token
from tests.test_identity_accounts import identity_session

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
        reason="Isolated identity test database required",
    ),
]


def setup_app(identity_session, monkeypatch):
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)

    async def override_db():
        yield AsyncMock()

    app.dependency_overrides[get_db] = override_db
    app.include_router(knowledge.identity_router, prefix="/api/v1")
    app.include_router(executions.identity_router, prefix="/api/v1")
    ingest = AsyncMock(return_value=1)
    search = AsyncMock(return_value=[])
    delete = AsyncMock(return_value=1)
    monkeypatch.setattr(knowledge.RAGService, "ingest_document", ingest)
    monkeypatch.setattr(knowledge.RAGService, "search_similar", search)
    monkeypatch.setattr(knowledge.RAGService, "delete_source", delete)
    return app, ingest, search, delete


async def test_admin_scopes_knowledge_and_execution_separation(identity_session, monkeypatch):
    user = IdentityUser(
        email="knowledge-admin@example.test", role=UserRole.ADMINISTRATOR, is_active=True,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc),
    )
    identity_session.add(user)
    await identity_session.commit()
    app, ingest, search, delete = setup_app(identity_session, monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for scope in ("configuration", "execution"):
            headers = {"Authorization": f"Bearer {create_token(user, 'access', scope)}"}
            assert (await client.post(
                "/api/v1/knowledge/ingest", headers=headers,
                json={"source_name": "one.txt", "content": "content"},
            )).status_code == 201
            assert (await client.post(
                "/api/v1/knowledge/ingest", headers=headers,
                files={"file": ("two.txt", b"content", "text/plain")},
            )).status_code == 201
            assert (await client.get(
                "/api/v1/knowledge/search", headers=headers, params={"q": "query"},
            )).status_code == 200
            assert (await client.delete("/api/v1/knowledge/one.txt", headers=headers)).status_code == 204
            if scope == "configuration":
                assert (await client.get("/api/v1/executions", headers=headers)).status_code == 401
                assert (await client.post(
                    "/api/v1/executions/stream", headers=headers, json={"ticket_text": "blocked"},
                )).status_code == 401
        assert ingest.await_count == 4
        assert search.await_count == 2
        assert delete.await_count == 2

        for role in (UserRole.DEVELOPER, UserRole.MANAGER):
            user.role = role
            await identity_session.commit()
            for scope in ("configuration", "execution"):
                headers = {"Authorization": f"Bearer {create_token(user, 'access', scope)}"}
                assert (await client.post(
                    "/api/v1/knowledge/ingest", headers=headers,
                    json={"source_name": "one.txt", "content": "content"},
                )).status_code == 403
                assert (await client.get(
                    "/api/v1/knowledge/search", headers=headers, params={"q": "query"},
                )).status_code == 403
                assert (await client.delete("/api/v1/knowledge/one.txt", headers=headers)).status_code == 403
        assert ingest.await_count == 4
        assert search.await_count == 2
        assert delete.await_count == 2

        user.role = UserRole.ADMINISTRATOR
        await identity_session.commit()
        token = create_token(user, "access", "configuration")
        headers = {"Authorization": f"Bearer {token}"}
        user.password_changed_at = datetime.now(timezone.utc) - timedelta(days=100)
        await identity_session.commit()
        assert (await client.get("/api/v1/knowledge/search?q=query", headers=headers)).status_code == 403
        user.password_changed_at = datetime.now(timezone.utc)
        user.is_active = False
        await identity_session.commit()
        assert (await client.get("/api/v1/knowledge/search?q=query", headers=headers)).status_code == 401
        user.is_active = True
        user.token_version += 1
        await identity_session.commit()
        assert (await client.get("/api/v1/knowledge/search?q=query", headers=headers)).status_code == 401
        change_headers = {"Authorization": f"Bearer {create_token(user, 'password_change')}"}
        assert (await client.get("/api/v1/knowledge/search?q=query", headers=change_headers)).status_code == 401
        assert (await client.get("/api/v1/knowledge/search?q=query")).status_code == 401


@pytest.mark.parametrize("multipart", [False, True])
@pytest.mark.parametrize("revocation", ["role", "token"])
async def test_ingest_rechecks_before_write(identity_session, monkeypatch, multipart, revocation):
    user = IdentityUser(
        email="revoked-knowledge@example.test", role=UserRole.ADMINISTRATOR, is_active=True,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc),
    )
    identity_session.add(user)
    await identity_session.commit()
    app, ingest, _, _ = setup_app(identity_session, monkeypatch)
    original = knowledge.IdentityKnowledgeAccess.require
    calls = 0

    async def revoke_after_auth(access):
        nonlocal calls
        calls += 1
        if calls == 2:
            if revocation == "role":
                user.role = UserRole.DEVELOPER
            else:
                user.token_version += 1
            await identity_session.commit()
        await original(access)

    monkeypatch.setattr(knowledge.IdentityKnowledgeAccess, "require", revoke_after_auth)
    headers = {"Authorization": f"Bearer {create_token(user, 'access', 'configuration')}"}
    payload = (
        {"files": {"file": ("file.txt", b"content", "text/plain")}}
        if multipart else {"json": {"source_name": "file.txt", "content": "content"}}
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        result = await client.post("/api/v1/knowledge/ingest", headers=headers, **payload)
        assert result.status_code == (403 if revocation == "role" else 401)
        assert calls == 2
        ingest.assert_not_awaited()


@pytest.mark.parametrize("operation", ["search", "delete"])
async def test_read_and_delete_recheck_before_rag(identity_session, monkeypatch, operation):
    user = IdentityUser(
        email="revoked-read@example.test", role=UserRole.ADMINISTRATOR, is_active=True,
        password_hash="synthetic", password_changed_at=datetime.now(timezone.utc),
    )
    identity_session.add(user)
    await identity_session.commit()
    app, _, search, delete = setup_app(identity_session, monkeypatch)
    original = knowledge.IdentityKnowledgeAccess.require
    calls = 0

    async def revoke_after_auth(access):
        nonlocal calls
        calls += 1
        if calls == 2:
            user.role = UserRole.MANAGER
            await identity_session.commit()
        await original(access)

    monkeypatch.setattr(knowledge.IdentityKnowledgeAccess, "require", revoke_after_auth)
    headers = {"Authorization": f"Bearer {create_token(user, 'access', 'configuration')}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        if operation == "search":
            result = await client.get("/api/v1/knowledge/search?q=query", headers=headers)
        else:
            result = await client.delete("/api/v1/knowledge/file.txt", headers=headers)
        assert result.status_code == 403
        assert calls == 2
        search.assert_not_awaited()
        delete.assert_not_awaited()
