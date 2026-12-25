from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db
from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.identity.api import identity_session
from app.identity.models import IdentityUser
from app.identity.tokens import AUDIENCE, ISSUER
from app.main import app


@pytest_asyncio.fixture
async def auth_client():
    user = IdentityUser(
        id=uuid4(), email="demo@example.test", full_name="Test User", role="developer",
        is_active=True, password_hash=get_password_hash("test-password"),
        password_changed_at=datetime.now(timezone.utc), token_version=0, failed_attempts=0,
    )
    session = AsyncMock()
    session.scalar.return_value = user
    session.get.return_value = user

    async def override_db():
        yield session

    async def override_identity_session():
        yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[identity_session] = override_identity_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, user, session
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(identity_session, None)


@pytest.mark.asyncio
async def test_login_json_form_and_authenticated_user(auth_client):
    client, user, _ = auth_client
    for kwargs in (
        {"json": {"email": user.email, "password": "test-password"}},
        {"data": {"username": user.email, "password": "test-password"}},
    ):
        response = await client.post(f"{settings.API_V1_STR}/auth/login", **kwargs)
        assert response.status_code == 200
        token = response.json()["access_token"]
        assert response.json()["token_type"] == "bearer"
        claims = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
            audience=AUDIENCE, issuer=ISSUER,
        )
        assert claims["sub"] == str(user.id)
        assert claims["exp"] > datetime.now(timezone.utc).timestamp()
        me = await client.get(
            f"{settings.API_V1_STR}/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert me.status_code == 200
        assert me.json() == {
            "id": str(user.id), "email": user.email, "full_name": "Test User", "is_active": True,
            "role": "developer", "session_minutes": None,
        }


@pytest.mark.asyncio
async def test_rejects_bad_credentials_and_unusable_tokens(auth_client):
    client, user, session = auth_client
    login_url = f"{settings.API_V1_STR}/auth/login"
    me_url = f"{settings.API_V1_STR}/auth/me"
    assert (await client.post(login_url, json={"email": user.email, "password": "wrong"})).status_code == 401
    assert (await client.post(login_url, json={"email": user.email})).status_code == 422
    session.scalar.return_value = None
    assert (await client.post(login_url, json={"email": "missing", "password": "wrong"})).status_code == 401
    assert (await client.get(me_url)).status_code == 401
    expired = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    no_exp = jwt.encode({"sub": str(user.id)}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    bad_subject = jwt.encode(
        {"sub": "not-a-uuid", "exp": datetime.now(timezone.utc) + timedelta(minutes=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    for token in ("bad-token", expired, no_exp, bad_subject):
        assert (await client.get(me_url, headers={"Authorization": f"Bearer {token}"})).status_code == 401
    valid = jwt.encode(
        {"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=1)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    user.is_active = False
    assert (await client.get(me_url, headers={"Authorization": f"Bearer {valid}"})).status_code == 401
    session.scalar.return_value = user
    assert (await client.post(login_url, json={"email": user.email, "password": "test-password"})).status_code == 401
    session.get.return_value = None
    assert (await client.get(me_url, headers={"Authorization": f"Bearer {valid}"})).status_code == 401


def test_bcrypt_rejects_passwords_over_72_bytes():
    hashed = get_password_hash("a" * 72)
    assert not verify_password("a" * 73, hashed)
    with pytest.raises(ValueError):
        get_password_hash("a" * 73)
