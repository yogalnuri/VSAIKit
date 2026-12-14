from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.domain.authorization import UserRole
from app.identity.llm_providers import update_llm_provider
from app.models import LLMProvider
from app.schemas.llm_provider import LLMProviderUpdate


def _session(provider: LLMProvider | None = None) -> MagicMock:
    session = MagicMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.get = AsyncMock(return_value=provider)
    return session


def _actor(role: UserRole) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), role=role.value)


def _provider(kind: str = "ollama", enabled: bool = True) -> LLMProvider:
    return LLMProvider(
        id=uuid4(), kind=kind, display_name="Ollama", base_url="http://localhost:11434",
        enabled=enabled, is_local=True, auth_type="none", notes="",
    )


@pytest.mark.asyncio
async def test_developer_cannot_toggle_provider():
    provider = _provider()
    session = _session(provider)

    with pytest.raises(HTTPException) as exc:
        await update_llm_provider(provider.id, LLMProviderUpdate(enabled=False), session, _actor(UserRole.DEVELOPER))

    assert exc.value.status_code == 403
    assert provider.enabled is True


@pytest.mark.asyncio
async def test_manager_can_disable_fixed_provider():
    provider = _provider()
    session = _session(provider)

    result = await update_llm_provider(provider.id, LLMProviderUpdate(enabled=False), session, _actor(UserRole.MANAGER))

    assert provider.enabled is False
    assert result.kind == "ollama"
    assert result.is_local is True


def test_update_schema_only_accepts_enabled_flag():
    assert set(LLMProviderUpdate.model_fields) == {"enabled"}
