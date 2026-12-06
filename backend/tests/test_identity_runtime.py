import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.seed import run_seed


@pytest.mark.asyncio
@pytest.mark.skipif(
    os.environ.get("IDENTITY_RUNTIME_TEST") != "1",
    reason="Requires two empty, dedicated identity_runtime_test databases",
)
async def test_migrated_application_starts_with_identity_and_rejects_legacy_tokens():
    app_url = os.environ["DATABASE_URL"]
    identity_url = os.environ["IDENTITY_DATABASE_URL"]
    for url in (app_url, identity_url):
        if not (make_url(url).database or "").startswith("identity_runtime_test_"):
            pytest.fail("Runtime tests require explicitly named disposable databases")
    if make_url(app_url).database == make_url(identity_url).database:
        pytest.fail("Runtime test databases must be distinct")
    environment = {
        **os.environ,
        "IDENTITY_ENABLED": "true",
        "IDENTITY_ALLOW_INITIAL_ADMINISTRATOR": "true",
    }
    app_engine = create_async_engine(app_url)
    identity_engine = create_async_engine(identity_url)
    try:
        for engine in (app_engine, identity_engine):
            async with engine.connect() as connection:
                assert await connection.scalar(text("SELECT to_regclass('users')")) is None
        async with app_engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        for args in (["upgrade", "head"], ["-c", "identity-alembic.ini", "upgrade", "head"]):
            result = subprocess.run(
                [sys.executable, "-m", "alembic", *args],
                env=environment, capture_output=True, text=True, check=False,
            )
            assert result.returncode == 0, result.stderr
        app_sessions = async_sessionmaker(app_engine, expire_on_commit=False)
        async with app_sessions.begin() as session:
            await run_seed(session)
        result = subprocess.run(
            [
                sys.executable, "-m", "app.identity.cutover", "--offline", "--backup-confirmed",
                "--administrator-email", "first@example.test",
            ],
            env={**environment, "IDENTITY_ENABLED": "false"},
            capture_output=True, text=True, check=False, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        assert "Migrated 1 legacy accounts" in result.stdout

        script = """
from fastapi.testclient import TestClient
from app.core.security import create_access_token
from app.main import app
from uuid import uuid4

class RecordingDelivery:
    def __init__(self):
        self.token = None
    def validate_configuration(self):
        pass
    async def send(self, email, token):
        self.token = token

with TestClient(app) as client:
    delivery = RecordingDelivery()
    app.state.invitation_delivery = delivery
    assert client.get('/api/v1/health').json()['identity_database'] == 'ok'
    assert client.post('/api/v1/auth/identify', json={'email': 'first@example.test'}).json() == {
        'next': 'initial_administrator'
    }
    assert client.post('/api/v1/auth/initial-administrator', json={
        'email': 'first@example.test', 'password': 'Abc1!x'
    }).status_code == 204
    login = client.post('/api/v1/auth/login', json={
        'email': 'first@example.test', 'password': 'Abc1!x', 'scope': 'configuration'
    })
    assert login.status_code == 200
    headers = {'Authorization': 'Bearer ' + login.json()['access_token']}
    assert client.get('/api/v1/auth/me', headers=headers).json()['role'] == 'administrator'
    assert client.get('/api/v1/executions', headers=headers).status_code in (401, 403)
    assert client.delete('/api/v1/knowledge/not-found', headers=headers).status_code == 404
    user = client.post('/api/v1/users', headers=headers, json={
        'email': 'developer@example.test', 'role': 'developer'
    })
    assert user.status_code == 201
    assert client.post('/api/v1/auth/activate', json={
        'email': 'developer@example.test', 'token': delivery.token,
        'password': 'Dev1!x'
    }).status_code == 204
    developer = client.post('/api/v1/auth/login', json={
        'email': 'developer@example.test', 'password': 'Dev1!x'
    }).json()['access_token']
    dev_headers = {'Authorization': 'Bearer ' + developer}
    assert client.get('/api/v1/executions', headers=dev_headers).status_code == 200
    assert client.post('/api/v1/groups', headers=dev_headers, json={'name': 'Forbidden'}).status_code == 403
    legacy = {'Authorization': 'Bearer ' + create_access_token(str(uuid4()))}
    assert client.get('/api/v1/models', headers=legacy).status_code == 401
"""
        result = subprocess.run(
            [sys.executable, "-c", script], env=environment,
            capture_output=True, text=True, check=False, timeout=60,
        )
        assert result.returncode == 0, result.stderr
        for args in (["check"], ["-c", "identity-alembic.ini", "check"]):
            result = subprocess.run(
                [sys.executable, "-m", "alembic", *args],
                env=environment, capture_output=True, text=True, check=False, timeout=60,
            )
            assert result.returncode == 0, result.stderr + result.stdout
        startup = "from fastapi.testclient import TestClient; from app.main import app\nwith TestClient(app): pass"
        result = subprocess.run(
            [sys.executable, "-c", startup],
            env={**environment, "IDENTITY_ENABLED": "false"},
            capture_output=True, text=True, check=False, timeout=60,
        )
        assert result.returncode != 0
        assert "legacy authentication cannot start" in result.stderr
        async with identity_engine.begin() as connection:
            await connection.execute(text(
                "UPDATE identity_cutover_state SET migration_id = :migration_id"
            ), {"migration_id": uuid.uuid4()})
        result = subprocess.run(
            [sys.executable, "-c", startup], env=environment,
            capture_output=True, text=True, check=False, timeout=60,
        )
        assert result.returncode != 0
        assert "markers do not match" in result.stderr
    finally:
        await app_engine.dispose()
        await identity_engine.dispose()
