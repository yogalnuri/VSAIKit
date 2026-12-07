import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.seed import DEMO_EMAIL
from app.domain.authorization import UserRole
from app.identity.accounts import (
    AccountError,
    PasswordExpired,
    activate,
    authenticate,
    change_password,
    create_account,
    issue_activation,
    verify_credentials,
)
from app.identity.models import Activation, GroupMembership, IdentityBase, IdentityGroup, IdentityUser
from app.identity import bootstrap as bootstrap_module
from app.identity.api import router as identity_router, token_user
from app.identity.invitation_delivery import InvitationDeliveryError
from app.identity.grants import (
    ResourceAccessError, ResourceType, authorize_resource, grant_resource,
)
from app.identity.tokens import create_token
from app.core.config import settings
from types import SimpleNamespace
import jwt

pytestmark = pytest.mark.skipif(
    not os.environ.get("IDENTITY_TEST_DATABASE_URL"), reason="Isolated identity database required"
)


class RecordingDelivery:
    def __init__(self):
        self.messages = []
        self.fail = False
        self.configured = True

    def validate_configuration(self):
        if not self.configured:
            raise InvitationDeliveryError("Not configured")

    async def send(self, email, token):
        if self.fail:
            raise InvitationDeliveryError("Unavailable")
        self.messages.append((email, token))


def test_session_minutes_controls_access_token_lifetime():
    user = SimpleNamespace(id=uuid.uuid4(), token_version=1, session_minutes=30)
    payload = jwt.decode(create_token(user, "access"), settings.JWT_SECRET_KEY,
                         algorithms=[settings.JWT_ALGORITHM], audience="ai-delivery-api",
                         issuer="ai-delivery-identity")
    assert payload["exp"] - payload["iat"] == 30 * 60
    default_user = SimpleNamespace(id=uuid.uuid4(), token_version=1, session_minutes=None)
    default_payload = jwt.decode(create_token(default_user, "access"), settings.JWT_SECRET_KEY,
                                 algorithms=[settings.JWT_ALGORITHM], audience="ai-delivery-api",
                                 issuer="ai-delivery-identity")
    assert default_payload["exp"] - default_payload["iat"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


@pytest_asyncio.fixture
async def identity_session():
    url = os.environ["IDENTITY_TEST_DATABASE_URL"]
    schema = f"identity_test_{uuid.uuid4().hex}"
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": f'"{schema}",public'}}
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: IdentityBase.metadata.create_all(conn, checkfirst=False))
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            yield session
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("role,active", [(UserRole.DEVELOPER, False), (UserRole.ADMINISTRATOR, True)])
async def test_demo_account_does_not_prevent_first_administrator(identity_session, role, active):
    session = identity_session
    demo = IdentityUser(email=DEMO_EMAIL, role=role, is_active=active)
    session.add(demo)
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.state.allow_initial_administrator = True
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "FIRST@example.test",
        })).json() == {"next": "initial_administrator"}
        assert (await client.post("/api/v1/auth/identify", json={
            "email": DEMO_EMAIL.upper(),
        })).json() == {"next": "password"}
        assert (await client.post("/api/v1/auth/initial-administrator", json={
            "email": DEMO_EMAIL.upper(), "password": "Abc1!x",
        })).status_code == 422
        attempts = await asyncio.gather(*(
            client.post("/api/v1/auth/initial-administrator", json={
                "email": email, "password": "Abc1!x",
            })
            for email in ("first@example.test", "second@example.test")
        ))
        assert sorted(result.status_code for result in attempts) == [204, 409]
        winner = ("first@example.test", "second@example.test")[
            next(index for index, result in enumerate(attempts) if result.status_code == 204)
        ]
        login = await client.post("/api/v1/auth/login", json={
            "email": winner, "password": "Abc1!x",
        })
        assert login.status_code == 200
        assert login.json()["access_token"]
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "third@example.test",
        })).json() == {"next": "password"}
    await session.refresh(demo)
    assert demo.role == role
    assert demo.is_active == active
    assert demo.password_hash is None
    administrator = await session.scalar(select(IdentityUser).where(IdentityUser.email == winner))
    assert administrator is not None
    assert administrator.role == UserRole.ADMINISTRATOR


@pytest.mark.asyncio
async def test_other_pending_user_prevents_initial_administrator(identity_session):
    identity_session.add(IdentityUser(
        email="pending@example.test", role=UserRole.DEVELOPER, is_active=True,
    ))
    await identity_session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    app.state.allow_initial_administrator = True
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "pending@example.test",
        })).json() == {"next": "activation"}
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "other@example.test",
        })).json() == {"next": "password"}
        assert (await client.post("/api/v1/auth/initial-administrator", json={
            "email": "other@example.test", "password": "Abc1!x",
        })).status_code == 409


@pytest.mark.asyncio
async def test_first_login_and_code_activation(identity_session):
    session = identity_session
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.state.invitation_delivery = RecordingDelivery()
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        identity = {"email": "first@example.test"}
        assert (await client.post("/api/v1/auth/identify", json=identity)).status_code == 503
        assert (await client.post("/api/v1/auth/initial-administrator", json={
            **identity, "password": "Abc1!x",
        })).status_code == 403
        app.state.allow_initial_administrator = True
        assert (await client.post("/api/v1/auth/identify", json=identity)).json() == {
            "next": "initial_administrator",
        }
        assert (await client.post("/api/v1/auth/initial-administrator", json={
            **identity, "password": "weak",
        })).status_code == 422
        attempts = await asyncio.gather(*(
            client.post("/api/v1/auth/initial-administrator", json={
                "email": email, "password": "Abc1!x",
            })
            for email in ("first@example.test", "second@example.test")
        ))
        assert sorted(result.status_code for result in attempts) == [204, 409]
        admin = await session.scalar(select(IdentityUser))
        assert admin.role == UserRole.ADMINISTRATOR
        assert (await client.post("/api/v1/auth/identify", json={"email": admin.email})).json() == {
            "next": "password",
        }
        login = await client.post("/api/v1/auth/login", json={"email": admin.email, "password": "Abc1!x"})
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        created = await client.post("/api/v1/users", headers=headers, json={
            "email": "invited@example.test", "role": "developer",
        })
        assert created.status_code == 201
        assert "activation_token" not in created.json()
        token = app.state.invitation_delivery.messages[-1][1]
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "invited@example.test",
        })).json() == {"next": "activation"}
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "wrong@example.test", "token": token, "password": "Abc1!x",
        })).status_code == 400
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "invited@example.test", "token": token, "password": "Abc1!x",
        })).status_code == 204
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "invited@example.test", "token": token, "password": "Abc1!x",
        })).status_code == 400
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "invited@example.test",
        })).json() == {"next": "password"}
        assert (await client.post("/api/v1/auth/identify", json={
            "email": "missing@example.test",
        })).json() == {"next": "password"}


@pytest.mark.asyncio
async def test_activation_is_single_use_and_never_stores_the_token(identity_session):
    session = identity_session
    user, token = await create_account(session, " Person@Example.Test ", "Person", UserRole.DEVELOPER)
    invitation = await session.scalar(select(Activation))
    assert token != invitation.token_hash
    assert user.email == "person@example.test"
    with pytest.raises(AccountError):
        await authenticate(session, user.email, "Test-pass1!")
    await activate(session, token, "Test-pass1!")
    assert (await authenticate(session, "PERSON@example.test", "Test-pass1!")).id == user.id
    with pytest.raises(AccountError):
        await activate(session, token, "Another-pass2!")
    with pytest.raises(AccountError):
        await authenticate(session, user.email, "wrong-password")


@pytest.mark.asyncio
async def test_invalid_unicode_credentials_are_rejected(identity_session):
    session = identity_session
    user, invitation = await create_account(session, "person@example.test", None, UserRole.DEVELOPER)
    await activate(session, invitation, "Test-pass1!")
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/login",
            content=b'{"email":"person@example.test","password":"\\ud800"}',
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 422
        assert response.json() == {"detail": "Invalid request data"}
        await session.refresh(user)
        assert user.failed_attempts == 0
        response = await client.post(
            "/api/v1/auth/login",
            content=b'{"email":"\\ud800@example.test","password":"Test-pass1!"}',
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 422


@pytest.mark.asyncio
async def test_reissued_and_expired_invitations_cannot_activate(identity_session):
    session = identity_session
    user, first = await create_account(session, "new@example.test", None, UserRole.DEVELOPER)
    second = await issue_activation(session, user)
    with pytest.raises(AccountError):
        await activate(session, first, "Test-pass1!")
    invitation = await session.scalar(select(Activation))
    invitation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    with pytest.raises(AccountError):
        await activate(session, second, "Test-pass1!")


@pytest.mark.asyncio
async def test_expired_password_can_be_changed_with_current_password(identity_session):
    session = identity_session
    user, token = await create_account(session, "new@example.test", None, UserRole.MANAGER)
    await activate(session, token, "Test-pass1!")
    user.password_changed_at = datetime.now(timezone.utc) - timedelta(days=90)
    with pytest.raises(PasswordExpired):
        await authenticate(session, user.email, "Test-pass1!")
    assert (await verify_credentials(session, user.email, "Test-pass1!")).id == user.id
    version = user.token_version
    with pytest.raises(AccountError):
        await change_password(session, user.id, "incorrect", "Another-pass2!")
    with pytest.raises(ValueError):
        await change_password(session, user.id, "Test-pass1!", "Test-pass1!")
    await change_password(session, user.id, "Test-pass1!", "Another-pass2!")
    assert user.token_version == version + 1
    with pytest.raises(AccountError):
        await authenticate(session, user.email, "Test-pass1!")
    assert (await authenticate(session, user.email, "Another-pass2!")).id == user.id


@pytest.mark.asyncio
async def test_concurrent_activation_has_only_one_winner(identity_session):
    session = identity_session
    _, token = await create_account(session, "race@example.test", None, UserRole.DEVELOPER)
    await session.commit()
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)

    async def attempt():
        try:
            async with sessions.begin() as worker:
                await activate(worker, token, "Test-pass1!")
            return True
        except AccountError:
            return False

    assert sorted(await asyncio.gather(attempt(), attempt())) == [False, True]


@pytest.mark.asyncio
async def test_authorized_request_holds_user_against_concurrent_revocation(identity_session):
    user, token = await create_account(identity_session, "admin@example.test", None, UserRole.ADMINISTRATOR)
    await activate(identity_session, token, "Test-pass1!")
    await identity_session.commit()
    access_token = create_token(user, "access")
    sessions = async_sessionmaker(identity_session.bind, expire_on_commit=False)
    started = asyncio.Event()
    completed = asyncio.Event()

    async def revoke():
        async with sessions.begin() as other:
            started.set()
            current = await other.scalar(
                select(IdentityUser).where(IdentityUser.id == user.id).with_for_update()
            )
            current.is_active = False
            current.token_version += 1
        completed.set()

    async with sessions() as request:
        await token_user(request, access_token, "access")
        task = asyncio.create_task(revoke())
        try:
            await started.wait()
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(completed.wait(), timeout=0.2)
        finally:
            await request.rollback()
            await task
    async with sessions() as later:
        with pytest.raises(HTTPException) as exc:
            await token_user(later, access_token, "access")
        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_initial_administrator_bootstrap_and_reissue(identity_session, monkeypatch):
    engine = identity_session.bind
    monkeypatch.setattr(bootstrap_module, "create_identity_engine", lambda: engine)
    identity_session.add(IdentityUser(
        email=DEMO_EMAIL, role=UserRole.ADMINISTRATOR, is_active=False,
    ))
    await identity_session.commit()
    with pytest.raises(ValueError, match="demo"):
        await bootstrap_module.bootstrap(DEMO_EMAIL, None, False)
    first = await bootstrap_module.bootstrap("admin@example.test", "Admin", False)
    with pytest.raises(RuntimeError, match="already exists"):
        await bootstrap_module.bootstrap("another@example.test", None, False)
    replacement = await bootstrap_module.bootstrap("admin@example.test", None, True)
    with pytest.raises(AccountError):
        await activate(identity_session, first, "Test-pass1!")
    admin = await activate(identity_session, replacement, "Test-pass1!")
    assert admin.role == UserRole.ADMINISTRATOR.value


@pytest.mark.asyncio
async def test_identity_api_activation_permissions_and_password_rotation(identity_session):
    session = identity_session
    admin, token = await create_account(session, "admin@example.test", "Admin", UserRole.ADMINISTRATOR)
    await activate(session, token, "Admin-pass1!")
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.state.invitation_delivery = RecordingDelivery()
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": admin.email, "password": "Admin-pass1!",
        })
        assert login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        scoped_login = await client.post("/api/v1/auth/login", json={
            "email": admin.email, "password": "Admin-pass1!", "scope": "configuration",
        })
        assert scoped_login.status_code == 200
        assert scoped_login.json()["scope"] == "configuration"
        assert (await client.get("/api/v1/auth/me", headers={
            "Authorization": f"Bearer {scoped_login.json()['access_token']}",
        })).status_code == 200
        created = await client.post("/api/v1/users", headers=admin_headers, json={
            "email": "developer@example.test", "role": "developer",
        })
        assert created.status_code == 201
        assert created.headers["cache-control"] == "no-store"
        body = created.json()
        assert "password_hash" not in body["user"]
        assert "activation_token" not in body
        invitation = app.state.invitation_delivery.messages[-1][1]
        activation = await client.post("/api/v1/auth/activate", json={
            "email": "developer@example.test", "token": invitation, "password": "Developer-pass1!",
        })
        assert activation.status_code == 204
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "developer@example.test", "token": invitation, "password": "Another-pass2!",
        })).status_code == 400
        login = await client.post("/api/v1/auth/login", json={
            "email": "developer@example.test", "password": "Developer-pass1!",
        })
        assert login.status_code == 200
        developer_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert (await client.post("/api/v1/users", headers=developer_headers, json={
            "email": "other@example.test", "role": "administrator",
        })).status_code == 403
        changed = await client.post("/api/v1/auth/password", headers=developer_headers, json={
            "current_password": "Developer-pass1!", "new_password": "New-pass2!",
        })
        assert changed.status_code == 204
        assert (await client.get("/api/v1/auth/me", headers=developer_headers)).status_code == 401
        assert (await client.post("/api/v1/auth/login", json={
            "email": "developer@example.test", "password": "New-pass2!",
        })).status_code == 200
        account = await session.get(IdentityUser, uuid.UUID(body["user"]["id"]))
        account.password_changed_at = datetime.now(timezone.utc) - timedelta(days=90)
        await session.commit()
        expired = await client.post("/api/v1/auth/login", json={
            "email": "developer@example.test", "password": "New-pass2!", "scope": "configuration",
        })
        assert expired.json()["password_change_required"] is True
        assert expired.json()["scope"] == "configuration"
        assert expired.json()["access_token"] is None
        expired_headers = {"Authorization": f"Bearer {expired.json()['change_token']}"}
        assert (await client.get("/api/v1/auth/me", headers=expired_headers)).status_code == 401
        assert (await client.post("/api/v1/auth/password", headers=expired_headers, json={
            "current_password": "New-pass2!", "new_password": "Third-pass3!",
        })).status_code == 204
        assert (await client.post("/api/v1/auth/password", headers=expired_headers, json={
            "current_password": "Third-pass3!", "new_password": "Fourth-pass4!",
        })).status_code == 401


@pytest.mark.asyncio
async def test_group_manager_scope_and_last_administrator(identity_session):
    session = identity_session
    accounts = []
    for role in (UserRole.ADMINISTRATOR, UserRole.MANAGER, UserRole.DEVELOPER):
        user, token = await create_account(session, f"{role.value}@example.test", None, role)
        await activate(session, token, "Test-pass1!")
        accounts.append(user)
    await session.commit()
    admin, manager, developer = accounts
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.state.invitation_delivery = RecordingDelivery()
    resource_id = uuid.uuid4()

    async def resource_exists(kind, item_id):
        return kind == ResourceType.AGENT and item_id == resource_id

    app.state.resource_exists = resource_exists
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async def headers_for(user):
            login = await client.post("/api/v1/auth/login", json={
                "email": user.email, "password": "Test-pass1!",
            })
            assert login.status_code == 200
            return {"Authorization": f"Bearer {login.json()['access_token']}"}

        admin_headers = await headers_for(admin)
        manager_headers = await headers_for(manager)
        developer_headers = await headers_for(developer)
        groups = []
        for name in ("managed", "other"):
            result = await client.post("/api/v1/groups", headers=admin_headers, json={"name": name})
            assert result.status_code == 201
            groups.append(result.json()["id"])
        group_id, other_id = groups
        assert (await client.put(
            f"/api/v1/groups/{group_id}/members/{manager.id}",
            headers=admin_headers, json={"is_manager": True},
        )).status_code == 204
        visible = await client.get("/api/v1/users", headers=manager_headers)
        assert visible.status_code == 200
        assert [user["id"] for user in visible.json()] == [str(developer.id)]
        assert (await client.put(
            f"/api/v1/groups/{group_id}/members/{developer.id}", headers=manager_headers, json={},
        )).status_code == 204
        member_response = await client.get(f"/api/v1/groups/{group_id}/members", headers=manager_headers)
        assert any(item["id"] == str(manager.id) and item["is_manager"] for item in member_response.json())
        grant_path = f"/api/v1/groups/{group_id}/resources/agent/{resource_id}"
        assert (await client.put(grant_path, headers=admin_headers)).status_code == 204
        assert (await client.put(grant_path, headers=developer_headers)).status_code == 403
        resources = await client.get(f"/api/v1/groups/{group_id}/resources", headers=developer_headers)
        assert resources.json() == [{"resource_type": "agent", "resource_id": str(resource_id)}]
        assert (await client.delete(grant_path, headers=manager_headers)).status_code == 204
        assert (await client.put(
            f"/api/v1/groups/{other_id}/members/{developer.id}", headers=manager_headers, json={},
        )).status_code == 403
        assert (await client.delete(
            f"/api/v1/groups/{group_id}/members/{admin.id}", headers=manager_headers,
        )).status_code == 403
        assert (await client.get(
            f"/api/v1/groups/{group_id}/members", headers=developer_headers,
        )).status_code == 403
        developer_groups = (await client.get("/api/v1/groups", headers=developer_headers)).json()
        manager_groups = (await client.get("/api/v1/groups", headers=manager_headers)).json()
        administrator_groups = (await client.get("/api/v1/groups", headers=admin_headers)).json()
        assert len(developer_groups) == 1 and developer_groups[0]["can_manage"] is False
        assert len(manager_groups) == 1 and manager_groups[0]["can_manage"] is True
        assert len(administrator_groups) == 2 and all(group["can_manage"] for group in administrator_groups)
        pending_admin = await client.post("/api/v1/users", headers=admin_headers, json={
            "email": "pending@example.test", "role": "administrator",
        })
        assert pending_admin.status_code == 201
        assert (await client.delete(f"/api/v1/users/{admin.id}", headers=admin_headers)).status_code == 409
        assert (await client.patch(f"/api/v1/users/{admin.id}", headers=admin_headers, json={
            "role": "developer",
        })).status_code == 409


@pytest.mark.asyncio
async def test_login_lockout_is_persisted_and_expires(identity_session):
    session = identity_session
    user, token = await create_account(session, "lock@example.test", None, UserRole.DEVELOPER)
    await activate(session, token, "Test-pass1!")
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for _ in range(5):
            assert (await client.post("/api/v1/auth/login", json={
                "email": user.email, "password": "incorrect",
            })).status_code == 401
        assert (await client.post("/api/v1/auth/login", json={
            "email": user.email, "password": "Test-pass1!",
        })).status_code == 401
        await session.refresh(user)
        assert user.locked_until is not None
        user.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        await session.commit()
        assert (await client.post("/api/v1/auth/login", json={
            "email": user.email, "password": "Test-pass1!",
        })).status_code == 200


@pytest.mark.asyncio
async def test_resource_grants_enforce_group_scope(identity_session):
    session = identity_session
    admin, _ = await create_account(session, "admin@example.test", None, UserRole.ADMINISTRATOR)
    manager, _ = await create_account(session, "manager@example.test", None, UserRole.MANAGER)
    developer, _ = await create_account(session, "developer@example.test", None, UserRole.DEVELOPER)
    first = IdentityGroup(name="First")
    second = IdentityGroup(name="Second")
    session.add_all([first, second])
    await session.flush()
    session.add_all([
        GroupMembership(user_id=manager.id, group_id=first.id, is_manager=True),
        GroupMembership(user_id=developer.id, group_id=first.id, is_manager=False),
    ])
    await session.flush()
    resource_id = uuid.uuid4()

    async def exists(kind, item_id):
        return kind == ResourceType.SKILL and item_id == resource_id

    await grant_resource(session, admin, first.id, ResourceType.SKILL, resource_id, exists)
    assert await authorize_resource(session, developer, ResourceType.SKILL, resource_id)
    assert not await authorize_resource(session, developer, ResourceType.SKILL, resource_id, modify=True)
    assert await authorize_resource(session, manager, ResourceType.SKILL, resource_id, modify=True)
    with pytest.raises(ResourceAccessError):
        await grant_resource(session, manager, second.id, ResourceType.SKILL, resource_id, exists)
    await grant_resource(session, admin, second.id, ResourceType.SKILL, resource_id, exists)
    assert not await authorize_resource(session, manager, ResourceType.SKILL, resource_id, modify=True)
    with pytest.raises(ResourceAccessError):
        await grant_resource(session, admin, first.id, ResourceType.MODEL, uuid.uuid4(), exists)


@pytest.mark.asyncio
async def test_concurrent_administrator_demotions_keep_one_active_admin(identity_session):
    session = identity_session
    administrators = []
    for email in ("one@example.test", "two@example.test"):
        user, invitation = await create_account(session, email, None, UserRole.ADMINISTRATOR)
        await activate(session, invitation, "Test-pass1!")
        administrators.append(user)
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        headers = []
        for user in administrators:
            response = await client.post("/api/v1/auth/login", json={
                "email": user.email, "password": "Test-pass1!",
            })
            headers.append({"Authorization": f"Bearer {response.json()['access_token']}"})
        results = await asyncio.gather(*(
            client.patch(f"/api/v1/users/{user.id}", headers=header, json={"role": "developer"})
            for user, header in zip(administrators, headers)
        ))
        assert sorted(result.status_code for result in results) == [200, 409]


@pytest.mark.asyncio
async def test_email_change_revokes_old_invitation_and_active_session(identity_session):
    session = identity_session
    _, invitation = await create_account(session, "admin@example.test", None, UserRole.ADMINISTRATOR)
    await activate(session, invitation, "Admin-pass1!")
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    app.state.invitation_delivery = RecordingDelivery()
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": "admin@example.test", "password": "Admin-pass1!",
        })
        admin_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        created = await client.post("/api/v1/users", headers=admin_headers, json={
            "email": "old@example.test", "role": "developer",
        })
        user_id = created.json()["user"]["id"]
        old_invitation = app.state.invitation_delivery.messages[-1][1]
        assert (await client.patch(f"/api/v1/users/{user_id}", headers=admin_headers, json={
            "email": "new@example.test",
        })).status_code == 200
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "old@example.test", "token": old_invitation, "password": "Developer-pass1!",
        })).status_code == 400
        replacement = await client.post(f"/api/v1/users/{user_id}/activation", headers=admin_headers)
        assert replacement.status_code == 200
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "new@example.test", "token": app.state.invitation_delivery.messages[-1][1],
            "password": "Developer-pass1!",
        })).status_code == 204
        login = await client.post("/api/v1/auth/login", json={
            "email": "new@example.test", "password": "Developer-pass1!",
        })
        user_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert (await client.patch(f"/api/v1/users/{user_id}", headers=admin_headers, json={
            "email": "third@example.test",
        })).status_code == 200
        assert (await client.get("/api/v1/auth/me", headers=user_headers)).status_code == 401


@pytest.mark.asyncio
async def test_invitation_delivery_failure_and_revocation(identity_session):
    session = identity_session
    _, token = await create_account(session, "admin@example.test", None, UserRole.ADMINISTRATOR)
    await activate(session, token, "Admin-pass1!")
    await session.commit()
    app = FastAPI()
    app.state.identity_sessions = async_sessionmaker(session.bind, expire_on_commit=False)
    delivery = RecordingDelivery()
    app.state.invitation_delivery = delivery
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": "admin@example.test", "password": "Admin-pass1!",
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        delivery.configured = False
        not_configured = await client.post("/api/v1/users", headers=headers, json={
            "email": "not-created@example.test", "role": "developer",
        })
        assert not_configured.status_code == 503
        users = (await client.get("/api/v1/users", headers=headers)).json()
        assert all(user["email"] != "not-created@example.test" for user in users)
        delivery.configured = True
        delivery.fail = True
        failed = await client.post("/api/v1/users", headers=headers, json={
            "email": "pending@example.test", "role": "developer",
        })
        assert failed.status_code == 503
        users = (await client.get("/api/v1/users", headers=headers)).json()
        user_id = next(user["id"] for user in users if user["email"] == "pending@example.test")
        delivery.fail = False
        sent = await client.post(f"/api/v1/users/{user_id}/activation", headers=headers)
        assert sent.json() == {"sent": True}
        invitation = delivery.messages[-1][1]
        assert (await client.delete(f"/api/v1/users/{user_id}/activation", headers=headers)).status_code == 204
        assert (await client.post("/api/v1/auth/activate", json={
            "email": "pending@example.test", "token": invitation, "password": "Test-pass1!",
        })).status_code == 400
