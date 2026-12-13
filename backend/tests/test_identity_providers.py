import json
import os
from datetime import datetime, timezone

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.identity.api import router as identity_router
from app.identity.models import IdentityProvider, IdentityUser
from app.identity.sso_api import ProviderWrite, router
from app.identity.tokens import create_token
from app.infrastructure.identity_providers import encrypt_secret, stored_provider, validate_provider
from app.infrastructure import oidc
from tests.test_identity_accounts import identity_session


@pytest.mark.parametrize("issuer", ["http://idp.example", "https://idp.example/", "https://user:pass@idp.example", "https://idp.example?q=x"])
def test_provider_rejects_unsafe_issuer(issuer, monkeypatch):
    monkeypatch.setattr(settings, "SSO_REDIRECT_URI", "http://localhost:3000/api/auth/sso/callback")
    provider = oidc.Provider(id="entra", name="Entra", issuer=issuer, client_id="client", client_secret="secret")
    with pytest.raises(oidc.OidcError):
        validate_provider(provider)


def test_provider_secret_is_encrypted_and_key_rotation_fails_explicitly(monkeypatch):
    encrypted = encrypt_secret("synthetic-secret")
    row = IdentityProvider(
        id="entra", name="Entra", issuer="https://idp.example", client_id="client",
        encrypted_secret=encrypted, token_auth_method="client_secret_basic",
        pkce_s256_supported=True, trust_email_claim=False, is_enabled=True,
    )
    assert "synthetic-secret" not in encrypted
    assert stored_provider(row).client_secret.get_secret_value() == "synthetic-secret"
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "different-test-key")
    with pytest.raises(oidc.OidcError, match="descifrar"):
        stored_provider(row)


@pytest.mark.asyncio
@pytest.mark.skipif(not os.environ.get("IDENTITY_TEST_DATABASE_URL"), reason="Isolated identity database required")
async def test_admin_manages_persisted_providers_and_login_resolves_them(identity_session, monkeypatch):
    session = identity_session
    now = datetime.now(timezone.utc)
    users = [IdentityUser(
        email=f"{role}@example.test", role=role, is_active=True,
        password_hash="existing", password_changed_at=now,
    ) for role in ("administrator", "manager", "developer")]
    session.add_all(users)
    await session.commit()
    headers = [{"Authorization": f"Bearer {create_token(user, 'access', 'configuration')}"} for user in users]
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    monkeypatch.setattr(settings, "SSO_REDIRECT_URI", "http://localhost:3000/api/auth/sso/callback")
    monkeypatch.setattr(settings, "SSO_PROVIDERS_JSON", SecretStr(json.dumps([{
        "id": "google", "name": "Google", "issuer": "https://accounts.google.com",
        "client_id": "google-client", "client_secret": "environment-secret",
    }])))
    monkeypatch.setattr(oidc, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={
            "issuer": "https://idp.example", "authorization_endpoint": "https://idp.example/authorize",
            "token_endpoint": "https://idp.example/token", "jwks_uri": "https://idp.example/keys",
            "code_challenge_methods_supported": ["S256"],
        })
    )))
    payload = ProviderWrite(
        id="entra", name="Entra", issuer="https://idp.example", client_id="entra-client",
        client_secret="synthetic-secret",
    ).model_dump(mode="json")
    # SecretStr JSON deliberately masks secrets; requests supply the actual synthetic value.
    payload["client_secret"] = "synthetic-secret"
    endpoint = "/api/v1/auth/sso/admin/providers"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get(endpoint)).status_code == 401
        for unauthorized in headers[1:]:
            assert (await client.get(endpoint, headers=unauthorized)).status_code == 403
            assert (await client.post(endpoint, headers=unauthorized, json=payload)).status_code == 403
            assert (await client.put(endpoint + "/entra", headers=unauthorized, json=payload)).status_code == 403
        created = await client.post(endpoint, headers=headers[0], json=payload)
        assert created.status_code == 201, created.text
        assert "client_secret" not in created.json()
        assert "synthetic-secret" not in created.text
        assert (await client.post(endpoint, headers=headers[0], json=payload)).status_code == 409
        assert (await client.post(endpoint, headers=headers[0], json={**payload, "id": "duplicate"})).status_code == 409
        assert (await client.post(endpoint, headers=headers[0], json={**payload, "id": "google"})).status_code == 409
        listing = await client.get(endpoint, headers=headers[0])
        assert listing.status_code == 200
        assert all("client_secret" not in item for item in listing.json()["providers"])
        assert "synthetic-secret" not in listing.text and "environment-secret" not in listing.text
        assert listing.json()["redirect_uri"] == settings.SSO_REDIRECT_URI
        assert {item["source"] for item in listing.json()["providers"]} == {"environment", "database"}
        assert {item["id"] for item in (await client.get("/api/v1/auth/sso/providers")).json()} == {"google", "entra"}
        started = await client.post("/api/v1/auth/sso/start", json={"provider": "entra", "mode": "login"})
        assert started.status_code == 200
        assert "client_id=entra-client" in started.json()["authorization_url"]
        edited = {key: value for key, value in payload.items() if key != "client_secret"}
        assert (await client.put(endpoint + "/entra", headers=headers[0], json={
            **edited, "issuer": "https://different.example",
        })).status_code == 409
        updated = await client.put(endpoint + "/entra", headers=headers[0], json={**edited, "is_enabled": False})
        assert updated.status_code == 200
        assert (await client.get("/api/v1/auth/sso/providers")).json() == [{"id": "google", "name": "Google"}]
        assert (await client.post("/api/v1/auth/sso/start", json={"provider": "entra", "mode": "login"})).status_code == 404
        invalid = await client.post(endpoint, headers=headers[0], json={**payload, "token_auth_method": "synthetic-secret"})
        assert invalid.status_code == 422 and "synthetic-secret" not in invalid.text
    session.expire_all()
    row = await session.scalar(select(IdentityProvider).where(IdentityProvider.id == "entra"))
    assert row is not None and not row.is_enabled
    assert row.encrypted_secret != "synthetic-secret"
    assert stored_provider(row).client_secret.get_secret_value() == "synthetic-secret"
