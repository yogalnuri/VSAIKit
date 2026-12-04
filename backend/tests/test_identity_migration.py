import os
import uuid

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import get_password_hash
from app.api.deps import get_db
from app.api.v1.auth import router as legacy_auth_router
from app.db.seed import DEMO_EMAIL
from app.domain.authorization import UserRole
from app.identity.accounts import PasswordExpired, authenticate
from app.identity.migration import UserMigrationConflict, copy_legacy_users
from app.identity.cutover import cutover, require_matching_cutover
from app.identity.api import router as identity_router
from app.identity.models import IdentityBase, IdentityUser
from app.models.execution import ExecutionRun
from app.models.user import User
from app.main import require_legacy_database


pytestmark = pytest.mark.skipif(
    not os.environ.get("LEGACY_TEST_DATABASE_URL") or not os.environ.get("IDENTITY_TEST_DATABASE_URL"),
    reason="Two isolated databases are required",
)


@pytest_asyncio.fixture
async def databases():
    schema = f"copy_test_{uuid.uuid4().hex}"
    urls = [os.environ["LEGACY_TEST_DATABASE_URL"], os.environ["IDENTITY_TEST_DATABASE_URL"]]
    admins = [create_async_engine(url) for url in urls]
    engines = []
    try:
        for admin, url in zip(admins, urls):
            async with admin.begin() as connection:
                await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            engines.append(create_async_engine(
                url, connect_args={"server_settings": {"search_path": f'"{schema}",public'}}
            ))
        async with engines[0].begin() as connection:
            await connection.run_sync(lambda conn: User.__table__.create(conn))
            await connection.run_sync(lambda conn: ExecutionRun.__table__.create(conn))
        async with engines[1].begin() as connection:
            await connection.run_sync(IdentityBase.metadata.create_all)
        yield tuple(async_sessionmaker(engine, expire_on_commit=False) for engine in engines)
    finally:
        for engine in engines:
            await engine.dispose()
        for admin in admins:
            async with admin.begin() as connection:
                await connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            await admin.dispose()


@pytest.mark.asyncio
async def test_copy_preserves_ids_and_passwords_but_disables_demo(databases):
    source_sessions, identity_sessions = databases
    password = "legacy-password-long"
    async with source_sessions.begin() as source:
        admin = User(email="Admin@Example.Test", full_name="Admin", hashed_password=get_password_hash(password))
        demo = User(email=DEMO_EMAIL, hashed_password=get_password_hash("known-demo-password"))
        source.add_all([admin, demo])
        await source.flush()
        admin_id, demo_id = admin.id, demo.id
    async with source_sessions() as source, identity_sessions() as identity:
        assert await copy_legacy_users(source, identity, "admin@example.test") == 2
        await identity.commit()
        await source.commit()
        assert await copy_legacy_users(source, identity, "admin@example.test") == 0
        migrated = await identity.get(IdentityUser, admin_id)
        disabled_demo = await identity.get(IdentityUser, demo_id)
        assert migrated.role == UserRole.ADMINISTRATOR
        assert disabled_demo.is_active is False
        assert disabled_demo.password_hash is None
        with pytest.raises(PasswordExpired):
            await authenticate(identity, "admin@example.test", password)
        assert (await source.get(User, demo_id)).hashed_password is not None


@pytest.mark.asyncio
async def test_copy_rejects_normalized_collisions_without_partial_writes(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add_all([
            User(email="one@example.test", hashed_password="hash"),
            User(email="ONE@example.test", hashed_password="different"),
        ])
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="collide"):
            await copy_legacy_users(source, identity, "admin@example.test")
        assert (await identity.scalars(select(IdentityUser))).all() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["email", "password", "role", "active"])
async def test_copy_does_not_overwrite_existing_identity(databases, conflict):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        user = User(email="admin@example.test", hashed_password="legacy-hash")
        source.add_all([user, User(email="other@example.test", hashed_password="other-hash")])
        await source.flush()
        user_id = user.id
    async with identity_sessions.begin() as identity:
        identity.add(IdentityUser(
            id=uuid.uuid4() if conflict == "email" else user_id,
            email="admin@example.test",
            password_hash="changed-hash" if conflict == "password" else "legacy-hash",
            role=UserRole.DEVELOPER if conflict == "role" else UserRole.ADMINISTRATOR,
            is_active=conflict != "active",
        ))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict):
            await copy_legacy_users(source, identity, "admin@example.test")
        accounts = (await identity.scalars(select(IdentityUser))).all()
        assert len(accounts) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [UserRole.ADMINISTRATOR, UserRole.MANAGER])
async def test_copy_rejects_elevated_existing_non_administrator(databases, role):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        user = User(email="developer@example.test", hashed_password="legacy-hash")
        source.add(user)
        await source.flush()
        user_id = user.id
    async with identity_sessions.begin() as identity:
        identity.add(IdentityUser(
            id=user_id,
            email="developer@example.test",
            password_hash="legacy-hash",
            role=role,
            is_active=True,
        ))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="differs"):
            await copy_legacy_users(source, identity, "admin@example.test")
        assert (await identity.get(IdentityUser, user_id)).role == role


@pytest.mark.asyncio
async def test_copy_rejects_an_inactive_designated_administrator(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add_all([
            User(email="developer@example.test", hashed_password="hash"),
            User(email="admin@example.test", hashed_password="hash", is_active=False),
        ])
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="administrator is inactive"):
            await copy_legacy_users(source, identity, "admin@example.test")
        assert (await identity.scalars(select(IdentityUser))).all() == []


@pytest.mark.asyncio
async def test_copy_rejects_missing_administrator_when_real_users_exist(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email="developer@example.test", hashed_password="hash"))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="administrator does not exist"):
            await copy_legacy_users(source, identity, "missing@example.test")
        assert (await identity.scalars(select(IdentityUser))).all() == []


@pytest.mark.asyncio
async def test_copy_of_demo_only_allows_future_first_administrator(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email=DEMO_EMAIL, hashed_password="hash"))
    async with source_sessions() as source, identity_sessions() as identity:
        assert await copy_legacy_users(source, identity, "first@example.test") == 1
        demo = await identity.scalar(select(IdentityUser).where(IdentityUser.email == DEMO_EMAIL))
        assert demo is not None
        assert demo.password_hash is None
        assert demo.is_active is False


@pytest.mark.asyncio
async def test_cutover_preserves_history_and_removes_legacy_credentials(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        user = User(email="admin@example.test", hashed_password="legacy-hash")
        source.add(user)
        await source.flush()
        execution = ExecutionRun(user_id=user.id, input_ticket="historical ticket")
        source.add(execution)
        await source.flush()
        user_id, execution_id = user.id, execution.id
    async with source_sessions() as source, identity_sessions() as identity:
        await require_legacy_database(await source.connection())
        assert await cutover(source, identity, "admin@example.test") == 1
        migrated = await identity.get(IdentityUser, user_id)
        assert migrated is not None
        assert migrated.password_hash == "legacy-hash"
        assert migrated.role == UserRole.ADMINISTRATOR
        legacy = await source.get(User, user_id)
        assert legacy is not None
        assert legacy.hashed_password is None
        assert legacy.is_active is False
        assert (await source.get(ExecutionRun, execution_id)).user_id == user_id
        source.add(ExecutionRun(user_id=uuid.uuid4(), input_ticket="new identity"))
        await source.commit()
        app_id = await source.scalar(text("SELECT migration_id FROM identity_cutover_state"))
        identity_id = await identity.scalar(text("SELECT migration_id FROM identity_cutover_state"))
        assert app_id == identity_id
        await require_matching_cutover(source, identity)
        await identity.execute(text(
            "UPDATE identity_cutover_state SET migration_id = :migration_id"
        ), {"migration_id": uuid.uuid4()})
        with pytest.raises(UserMigrationConflict, match="markers do not match"):
            await require_matching_cutover(source, identity)
        await identity.rollback()
        with pytest.raises(RuntimeError, match="legacy authentication cannot start"):
            await require_legacy_database(await source.connection())
        with pytest.raises(UserMigrationConflict, match="already been migrated"):
            await cutover(source, identity, "admin@example.test")
    app = FastAPI()

    async def app_db():
        async with source_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = app_db
    app.include_router(legacy_auth_router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/auth/login", json={
            "email": "admin@example.test", "password": "legacy-password",
        })
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_cutover_of_demo_only_allows_first_user_to_become_administrator(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email=DEMO_EMAIL, hashed_password="legacy-demo-hash"))
    async with source_sessions() as source, identity_sessions() as identity:
        assert await cutover(source, identity, "first@example.test") == 1
        await require_matching_cutover(source, identity)
    app = FastAPI()
    app.state.identity_sessions = identity_sessions
    app.state.allow_initial_administrator = True
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        identify = await client.post("/api/v1/auth/identify", json={"email": "first@example.test"})
        assert identify.json() == {"next": "initial_administrator"}
        created = await client.post("/api/v1/auth/initial-administrator", json={
            "email": "first@example.test", "password": "Abc1!x",
        })
        assert created.status_code == 204
        login = await client.post("/api/v1/auth/login", json={
            "email": "first@example.test", "password": "Abc1!x",
        })
        assert login.status_code == 200
        me = await client.get("/api/v1/auth/me", headers={
            "Authorization": f"Bearer {login.json()['access_token']}",
        })
        assert me.json()["role"] == "administrator"
    async with identity_sessions() as identity:
        demo = await identity.scalar(select(IdentityUser).where(IdentityUser.email == DEMO_EMAIL))
        assert demo is not None
        assert demo.is_active is False
        assert demo.password_hash is None


@pytest.mark.asyncio
async def test_migrated_administrator_changes_expired_password_and_keeps_identity(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        user = User(email="admin@example.test", hashed_password=get_password_hash("OldPass1!"))
        source.add(user)
        await source.flush()
        user_id = str(user.id)
    async with source_sessions() as source, identity_sessions() as identity:
        await cutover(source, identity, "admin@example.test")
    app = FastAPI()
    app.state.identity_sessions = identity_sessions
    app.include_router(identity_router, prefix="/api/v1")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post("/api/v1/auth/login", json={
            "email": "admin@example.test", "password": "OldPass1!",
        })
        assert login.status_code == 200
        assert login.json()["password_change_required"] is True
        changed = await client.post("/api/v1/auth/password", headers={
            "Authorization": f"Bearer {login.json()['change_token']}",
        }, json={"current_password": "OldPass1!", "new_password": "NewPass2!"})
        assert changed.status_code == 204
        login = await client.post("/api/v1/auth/login", json={
            "email": "admin@example.test", "password": "NewPass2!",
        })
        assert login.status_code == 200
        me = await client.get("/api/v1/auth/me", headers={
            "Authorization": f"Bearer {login.json()['access_token']}",
        })
        assert me.json()["id"] == user_id
        assert me.json()["role"] == "administrator"
        form_login = await client.post("/api/v1/auth/login", data={
            "username": "admin@example.test", "password": "NewPass2!",
        })
        assert form_login.status_code == 200
        assert form_login.json()["access_token"]


@pytest.mark.asyncio
async def test_cutover_rejects_missing_administrator_without_changing_source(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email="developer@example.test", hashed_password="legacy-hash"))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="administrator does not exist"):
            await cutover(source, identity, "missing@example.test")
    async with source_sessions() as source, identity_sessions() as identity:
        user = await source.scalar(select(User))
        assert user.hashed_password == "legacy-hash"
        assert user.is_active is True
        assert await source.scalar(text("SELECT to_regclass('identity_cutover_state')")) is None
        assert (await identity.scalars(select(IdentityUser))).all() == []


@pytest.mark.asyncio
async def test_cutover_refuses_unexpected_legacy_user_references(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email="admin@example.test", hashed_password="legacy-hash"))
        await source.flush()
        await source.execute(text(
            "CREATE TABLE another_reference (user_id uuid REFERENCES users(id))"
        ))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="Unexpected foreign keys"):
            await cutover(source, identity, "admin@example.test")
    async with source_sessions() as source, identity_sessions() as identity:
        assert (await source.scalar(select(User))).hashed_password == "legacy-hash"
        assert (await identity.scalars(select(IdentityUser))).all() == []


@pytest.mark.asyncio
async def test_cutover_can_retry_after_identity_commit_and_source_failure(databases):
    source_sessions, identity_sessions = databases
    async with source_sessions.begin() as source:
        source.add(User(email="admin@example.test", hashed_password="legacy-hash"))
        await source.flush()
        await source.execute(text("ALTER TABLE users ADD CONSTRAINT test_active CHECK (is_active)"))
    async with source_sessions() as source, identity_sessions() as identity:
        with pytest.raises(IntegrityError):
            await cutover(source, identity, "admin@example.test")
    async with source_sessions.begin() as source:
        legacy = await source.scalar(select(User))
        assert legacy.hashed_password == "legacy-hash"
        assert legacy.is_active is True
        assert await source.scalar(text("SELECT to_regclass('identity_cutover_state')")) is None
        await source.execute(text("ALTER TABLE users DROP CONSTRAINT test_active"))
    async with source_sessions() as source, identity_sessions() as identity:
        assert len((await identity.scalars(select(IdentityUser))).all()) == 1
        assert await cutover(source, identity, "admin@example.test") == 0
        assert (await source.scalar(select(User))).hashed_password is None


@pytest.mark.asyncio
async def test_copy_rejects_a_shared_database(databases):
    _, identity_sessions = databases
    async with identity_sessions() as identity:
        with pytest.raises(UserMigrationConflict, match="distinct"):
            await copy_legacy_users(identity, identity, "admin@example.test")
