from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.core.config import settings
from app.domain.authorization import UserRole
from app.identity import projects as projects_api
from app.models.project import Project
from app.models.rag import RagDefinition


class FakeSession:
    def __init__(self, project=None, rag=None):
        self._project = project
        self._rag = rag

    async def get(self, model, _key):
        if model is Project:
            return self._project
        if model is RagDefinition:
            return self._rag
        return None


def _project(rag_id=None, draft=False):
    return SimpleNamespace(is_draft=draft, rag_definition_id=rag_id)


def _rag():
    return SimpleNamespace(id=uuid4(), base_url="https://rags.example.test/rag/demo")


def _actor(role=UserRole.DEVELOPER):
    return SimpleNamespace(id=uuid4(), role=role.value)


@pytest.fixture(autouse=True)
def signing_key(monkeypatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pem = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    monkeypatch.setattr(settings, "RAG_TOKEN_PRIVATE_KEY", SecretStr(pem))


def _grant(monkeypatch, level):
    async def fake(_identity, _user_id, _kind, _item_id):
        return level

    monkeypatch.setattr(projects_api, "effective_access_level", fake)


@pytest.mark.asyncio
async def test_admin_gets_write_token_for_project_rag(monkeypatch) -> None:
    rag = _rag()
    session = FakeSession(_project(rag_id=rag.id), rag)
    result = await projects_api.issue_project_rag_token(uuid4(), session, None, _actor(UserRole.ADMINISTRATOR))
    assert result.access_level == "write"
    assert result.rag_url == rag.base_url


@pytest.mark.asyncio
async def test_member_with_read_grant_gets_read_token(monkeypatch) -> None:
    _grant(monkeypatch, "read")
    rag = _rag()
    result = await projects_api.issue_project_rag_token(
        uuid4(), FakeSession(_project(rag.id), rag), None, _actor(),
    )
    assert result.access_level == "read"


@pytest.mark.asyncio
async def test_member_without_grant_gets_404(monkeypatch) -> None:
    _grant(monkeypatch, None)
    with pytest.raises(HTTPException) as exc:
        await projects_api.issue_project_rag_token(uuid4(), FakeSession(_project(uuid4())), None, _actor())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_project_without_rag_gets_404(monkeypatch) -> None:
    _grant(monkeypatch, "write")
    with pytest.raises(HTTPException) as exc:
        await projects_api.issue_project_rag_token(uuid4(), FakeSession(_project(None)), None, _actor())
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_missing_signing_key_returns_503(monkeypatch) -> None:
    monkeypatch.setattr(settings, "RAG_TOKEN_PRIVATE_KEY", SecretStr(""))
    _grant(monkeypatch, "write")
    rag = _rag()
    with pytest.raises(HTTPException) as exc:
        await projects_api.issue_project_rag_token(uuid4(), FakeSession(_project(rag.id), rag), None, _actor())
    assert exc.value.status_code == 503
