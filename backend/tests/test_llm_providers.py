from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.domain.authorization import UserRole
from app.identity.llm_providers import create_llm_provider
from app.schemas.llm_provider import LLMProviderCreate


def _session(commit_error: Exception | None = None) -> MagicMock:
    session = MagicMock()
    session.commit = AsyncMock(side_effect=commit_error)
    session.rollback = AsyncMock()
    session.add = MagicMock(side_effect=lambda obj: setattr(obj, "id", uuid4()))
    return session


def _actor(role: UserRole) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), role=role.value)


@pytest.mark.asyncio
async def test_developer_cannot_create_provider_in_catalog():
    session = _session()
    payload = LLMProviderCreate(kind="ollama", display_name="Ollama")

    with pytest.raises(HTTPException) as exc:
        await create_llm_provider(payload, session, _actor(UserRole.DEVELOPER))

    assert exc.value.status_code == 403
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_provider_kind_returns_conflict():
    session = _session(IntegrityError("insert", {}, Exception("duplicate kind")))
    payload = LLMProviderCreate(kind="copilot", display_name="Copilot")

    with pytest.raises(HTTPException) as exc:
        await create_llm_provider(payload, session, _actor(UserRole.MANAGER))

    assert exc.value.status_code == 409
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_manager_creates_provider_with_actor_as_creator():
    session = _session()
    actor = _actor(UserRole.MANAGER)
    payload = LLMProviderCreate(kind="lmstudio", display_name="LM Studio", base_url="http://localhost:1234")

    result = await create_llm_provider(payload, session, actor)

    created = session.add.call_args.args[0]
    assert created.kind == "lmstudio"
    assert created.created_by == actor.id
    assert result.base_url == "http://localhost:1234"


def test_provider_kind_must_be_a_slug():
    with pytest.raises(ValueError):
        LLMProviderCreate(kind="Open AI", display_name="Invalid")
