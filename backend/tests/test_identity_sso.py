import json
import base64
import hashlib
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from alembic import command
from alembic.config import Config

from app.composition import account_service
from app.core.config import settings
from app.identity.api import router as identity_router
from app.identity.models import IdentityUser
from app.identity.sso_api import router as sso_router
from app.identity.tokens import create_token
from app.infrastructure import oidc
from tests.test_identity_accounts import identity_session

pytestmark = pytest.mark.skipif(
    not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Isolated identity database required",
)


@pytest.mark.asyncio
async def test_identity_migration_preserves_users_and_blocks_lossy_downgrade():
    schema = f"sso_migration_{uuid.uuid4().hex}"
    engine = create_async_engine(os.environ["IDENTITY_TEST_DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            await conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            await conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
            await conn.exec_driver_sql("CREATE TABLE alembic_version (version_num varchar(32) PRIMARY KEY)")

            def migrate(connection, revision, downgrade=False):
                config = Config(str(Path(__file__).resolve().parents[1] / "identity-alembic.ini"))
                config.attributes["connection"] = connection
                (command.downgrade if downgrade else command.upgrade)(config, revision)

            await conn.run_sync(migrate, "a03_resource_grants")
            user_id = uuid.uuid4()
            await conn.execute(text(
                "INSERT INTO users (id, email, role, is_active, token_version, failed_attempts) "
                "VALUES (:id, 'migration@example.test', 'developer', true, 0, 0)"
            ), {"id": user_id})
            await conn.run_sync(migrate, "head")
            await conn.execute(text(
                "INSERT INTO external_identity_bindings (id, user_id, issuer, subject) "
                "VALUES (:id, :user, 'https://idp.example', 'subject')"
            ), {"id": uuid.uuid4(), "user": user_id})
            with pytest.raises(RuntimeError, match="external identity bindings"):
                await conn.run_sync(migrate, "a03_resource_grants", True)
            await conn.execute(text("DELETE FROM external_identity_bindings"))
            await conn.run_sync(migrate, "a03_resource_grants", True)
            await conn.run_sync(migrate, "head")
            assert await conn.scalar(text("SELECT count(*) FROM users WHERE id = :id"), {"id": user_id}) == 1
    finally:
        async with engine.begin() as conn:
            await conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await engine.dispose()


@pytest.mark.asyncio
async def test_oidc_link_login_revoke_and_security(identity_session, monkeypatch):
    session = identity_session
    user = IdentityUser(email="sso@example.test", role="developer", is_active=True,
                        password_hash="existing-hash", password_changed_at=datetime.now(timezone.utc))
    other = IdentityUser(email="other@example.test", role="developer", is_active=True,
                         password_hash="existing-hash", password_changed_at=datetime.now(timezone.utc))
    session.add_all([user, other])
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.include_router(identity_router, prefix="/api/v1")
    app.include_router(sso_router, prefix="/api/v1")
    monkeypatch.setattr(settings, "SSO_PROVIDERS_JSON", SecretStr(json.dumps([{
        "id": "test", "name": "Test IdP", "issuer": "https://idp.example",
        "client_id": "test-client", "client_secret": "test-secret", "pkce_s256_supported": True,
    }])))
    monkeypatch.setattr(settings, "SSO_REDIRECT_URI", "http://localhost:3000/api/auth/sso/callback")
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
    public.update(kid="key1", use="sig", alg="RS256")
    grants = {}

    def idp(request):
        if request.url.path.endswith("openid-configuration"):
            return httpx.Response(200, json={
                "issuer": "https://idp.example",
                "authorization_endpoint": "https://idp.example/authorize",
                "token_endpoint": "https://idp.example/token",
                "jwks_uri": "https://idp.example/keys",
            })
        if request.url.path == "/keys":
            return httpx.Response(200, json={"keys": [public]})
        if request.url.path == "/token":
            assert request.headers["authorization"] == "Basic dGVzdC1jbGllbnQ6dGVzdC1zZWNyZXQ="
            form = parse_qs(request.content.decode())
            grant = grants.pop(form.get("code", [""])[0], None)
            if not grant:
                return httpx.Response(400)
            verifier = form.get("code_verifier", [""])[0]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            if challenge != grant["challenge"]:
                return httpx.Response(400)
            now = datetime.now(timezone.utc)
            claims = {"iss": grant["issuer"], "sub": grant["subject"], "aud": grant["audience"],
                      "iat": now, "exp": now + timedelta(minutes=5), "nonce": grant["nonce"]}
            if grant["email"] is not None:
                claims.update(email=grant["email"], email_verified=grant["email_verified"])
            return httpx.Response(200, json={"id_token": jwt.encode(
                claims, private, algorithm="RS256", headers={"kid": "key1"}
            )})
        return httpx.Response(404)

    monkeypatch.setattr(oidc, "_client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(idp), timeout=10, follow_redirects=False,
    ))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async def begin(mode, actor=None, token=None):
            headers = {"Authorization": f"Bearer {actor}"} if actor else {}
            body = {"provider": "test", "mode": mode}
            if token is not None:
                body["token"] = token
            result = await client.post("/api/v1/auth/sso/start", json=body, headers=headers)
            assert result.status_code == 200
            data = result.json()
            query = parse_qs(urlsplit(data["authorization_url"]).query)
            assert query["code_challenge_method"] == ["S256"]
            return data["transaction"], query["state"][0], query["nonce"][0], query["code_challenge"][0]

        async def complete(transaction, state, nonce, challenge, subject="subject-1", audience="test-client",
                           issuer="https://idp.example", email=None, email_verified=True):
            code = f"code-{secrets.token_urlsafe(8)}"
            grants[code] = {"subject": subject, "audience": audience, "nonce": nonce,
                            "challenge": challenge, "issuer": issuer, "email": email,
                            "email_verified": email_verified}
            return await client.post("/api/v1/auth/sso/callback", json={
                "transaction": transaction, "state": state, "code": code,
            })

        assert (await client.get("/api/v1/auth/sso/providers")).json() == [{"id": "test", "name": "Test IdP"}]
        assert (await client.post("/api/v1/auth/sso/start", json={"provider": "test", "mode": "link"})).status_code == 401
        tx, state, nonce, challenge = await begin("login")
        assert (await complete(tx, state, nonce, challenge)).status_code == 403
        tx, state, nonce, challenge = await begin("link", create_token(user, "access", "configuration"))
        assert (await complete(tx, state + "bad", nonce, challenge)).status_code == 401
        assert (await complete(tx, state, "wrong-nonce", challenge)).status_code == 401
        assert (await complete(tx, state, nonce, challenge, audience="other-client")).status_code == 401
        assert (await complete(tx, state, nonce, challenge, issuer="https://attacker.example")).status_code == 401
        assert (await complete(tx, state, nonce, challenge)).json() == {"mode": "link"}
        tx, state, nonce, challenge = await begin("link", create_token(other, "access", "configuration"))
        assert (await complete(tx, state, nonce, challenge)).status_code == 409
        tx, state, nonce, challenge = await begin("login")
        login = await complete(tx, state, nonce, challenge)
        assert login.status_code == 200
        token = login.json()["access_token"]
        assert login.json()["scope"] == "configuration"
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 200
        # A local password expiry does not invalidate an externally authenticated session.
        await session.refresh(user)
        user.password_changed_at = datetime.now(timezone.utc) - timedelta(days=366)
        await session.commit()
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 200
        password_token = create_token(user, "access", "configuration")
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {password_token}"})).status_code == 403
        assert (await client.delete("/api/v1/auth/sso/bindings/test", headers={
            "Authorization": f"Bearer {token}",
        })).status_code == 204
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401
        tx, state, nonce, challenge = await begin("login")
        unverified = await complete(tx, state, nonce, challenge, email="sso@example.test", email_verified=False)
        assert unverified.status_code == 403
        tx, state, nonce, challenge = await begin("login")
        auto = await complete(tx, state, nonce, challenge, subject="subject-2",
                              email="SSO@example.test", email_verified=True)
        assert auto.status_code == 200
        auto_token = auto.json()["access_token"]
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auto_token}"})).status_code == 200
        tx, state, nonce, challenge = await begin("login")
        assert (await complete(tx, state, nonce, challenge, subject="subject-2")).status_code == 200

        invitee = IdentityUser(email="invitee@example.test", role="developer", is_active=True,
                               password_hash=None, password_changed_at=None, failed_attempts=0)
        session.add(invitee)
        await session.commit()
        accounts, _ = account_service(session)
        activation = await accounts.issue_activation(invitee.id)
        await session.commit()
        tx, state, nonce, challenge = await begin("activate", token=activation)
        unverified_activation = await complete(tx, state, nonce, challenge, subject="subject-3",
                                               email="invitee@example.test", email_verified=False)
        assert unverified_activation.status_code == 403
        tx, state, nonce, challenge = await begin("activate", token=activation)
        mismatch = await complete(tx, state, nonce, challenge, subject="subject-3", email="other@example.test")
        assert mismatch.status_code == 409
        tx, state, nonce, challenge = await begin("activate", token=activation)
        activated = await complete(tx, state, nonce, challenge, subject="subject-3",
                                   email="invitee@example.test")
        assert activated.json() == {"mode": "activate"}
        tx, state, nonce, challenge = await begin("login")
        assert (await complete(tx, state, nonce, challenge, subject="subject-3")).status_code == 200
        tx, state, nonce, challenge = await begin("activate", token=activation)
        assert (await complete(tx, state, nonce, challenge, subject="subject-4",
                               email="invitee@example.test")).status_code == 409

        admin = IdentityUser(email="admin@example.test", role="administrator", is_active=True,
                             password_hash="existing-hash", password_changed_at=datetime.now(timezone.utc))
        session.add(admin)
        await session.commit()
        listed = await client.get("/api/v1/users", headers={
            "Authorization": f"Bearer {create_token(admin, 'access', 'configuration')}",
        })
        assert listed.status_code == 200
        providers = {item["email"]: item["external_providers"] for item in listed.json()}
        assert providers["sso@example.test"] == [{"id": "test", "name": "Test IdP"}]
        assert providers["invitee@example.test"] == [{"id": "test", "name": "Test IdP"}]
        assert providers["other@example.test"] == []

        native_verifier = secrets.token_urlsafe(32)
        native_challenge = oidc.pkce_challenge(native_verifier)
        native_body = {"provider": "test", "mode": "login", "client": "native",
                       "code_challenge": native_challenge, "return_uri": "http://127.0.0.1:53682/callback"}
        assert (await client.post("/api/v1/auth/sso/start", json={**native_body, "mode": "link"},
                                  headers={"Authorization": f"Bearer {token}"})).status_code == 400
        remote = {**native_body, "return_uri": "https://evil.example/callback"}
        assert (await client.post("/api/v1/auth/sso/start", json=remote)).status_code == 400
        started = await client.post("/api/v1/auth/sso/start", json=native_body)
        assert started.status_code == 200
        native_tx = started.json()["transaction"]
        native_query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
        assert native_query["state"] == [native_tx]
        native_code = await complete(native_tx, native_tx, native_query["nonce"][0],
                                     native_query["code_challenge"][0], subject="subject-2")
        assert native_code.json()["mode"] == "native"
        assert native_code.json()["return_uri"] == "http://127.0.0.1:53682/callback"
        assert (await client.post("/api/v1/auth/sso/native/exchange", json={
            "code": native_code.json()["code"], "code_verifier": secrets.token_urlsafe(32),
        })).status_code == 401
        exchanged = await client.post("/api/v1/auth/sso/native/exchange", json={
            "code": native_code.json()["code"], "code_verifier": native_verifier,
        })
        assert exchanged.status_code == 200
        assert (await client.get("/api/v1/auth/me", headers={
            "Authorization": f"Bearer {exchanged.json()['access_token']}",
        })).status_code == 200
