import os
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import litellm
import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_db
from app.core.config import settings
from app.db.base import Base
from app.db.seed import DEMO_EMAIL, DEMO_PASSWORD, run_seed
from app.domain.errors import LLMGatewayError
from app.main import app
from app.models import LLMModelConfig, MCPServerConfig
from app.services.llm_gateway import LLMGateway

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL is required for database tests"
)


@pytest_asyncio.fixture
async def phase_client(monkeypatch):
    from app.api.v1 import executions

    schema = f"phase1_test_{uuid.uuid4().hex}"
    admin = create_async_engine(os.environ["DATABASE_URL"])
    async with admin.begin() as connection:
        await connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    engine = create_async_engine(
        os.environ["DATABASE_URL"],
        connect_args={"server_settings": {"search_path": f'"{schema}",public'}},
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(executions, "worker_sessions", sessions)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, checkfirst=False))
        async with sessions() as session:
            await run_seed(session)
            await session.commit()

            async def override_db():
                async with sessions() as request_session:
                    yield request_session

            app.dependency_overrides[get_db] = override_db
            try:
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as client:
                    yield client, session
            finally:
                await executions.shutdown_workers()
                app.dependency_overrides.pop(get_db, None)
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.dispose()


async def login(client: AsyncClient) -> dict[str, str]:
    result = await client.post(
        "/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    )
    assert result.status_code == 200
    return {"Authorization": f"Bearer {result.json()['access_token']}"}


@pytest.mark.asyncio
async def test_health_check(phase_client):
    client, _ = phase_client
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


@pytest.mark.asyncio
async def test_health_reports_database_failure(phase_client, monkeypatch):
    client, session = phase_client
    monkeypatch.setattr(session, "execute", AsyncMock(side_effect=SQLAlchemyError("unavailable")))
    async def failing_db():
        yield session
    app.dependency_overrides[get_db] = failing_db
    response = await client.get("/api/v1/health")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database unavailable"


@pytest.mark.asyncio
async def test_auth_login_success_and_failure(phase_client):
    client, _ = phase_client
    headers = await login(client)
    assert (await client.get("/api/v1/auth/me", headers=headers)).json()["email"] == DEMO_EMAIL
    assert (await client.post(
        "/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": "incorrect"}
    )).status_code == 401
    assert (await client.post(
        "/api/v1/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD, "scope": "unknown"}
    )).status_code == 422
    user_id = (await client.get("/api/v1/auth/me", headers=headers)).json()["id"]
    legacy_token = jwt.encode(
        {"sub": user_id, "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
        settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM,
    )
    assert (await client.post(
        f"/api/v1/models/{uuid.uuid4()}/test",
        headers={"Authorization": f"Bearer {legacy_token}"},
    )).status_code == 404
    invalid_scope_token = jwt.encode(
        {"sub": user_id, "exp": datetime.now(timezone.utc) + timedelta(minutes=5), "scope": "invalid"},
        settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM,
    )
    assert (await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {invalid_scope_token}"},
    )).status_code == 401
    for path in ("/models", "/prompts", "/mcp-servers", "/agents"):
        assert (await client.get(f"/api/v1{path}")).status_code == 401
        assert (await client.post(f"/api/v1{path}", json={})).status_code == 401
        assert (await client.delete(f"/api/v1{path}/{uuid.uuid4()}")).status_code == 401
    for path in (f"/models/{uuid.uuid4()}/test", f"/prompts/{uuid.uuid4()}/clone"):
        assert (await client.post(f"/api/v1{path}")).status_code == 401


@pytest.mark.asyncio
async def test_crud_models_prompts_and_agents(phase_client):
    client, _ = phase_client
    headers = await login(client)
    model_response = await client.post(
        "/api/v1/models", headers=headers,
        json={"name": "Test Model", "provider": "groq", "model_identifier": "groq/example"},
    )
    assert model_response.status_code == 201, model_response.text
    model = model_response.json()
    assert model["temperature"] == 0.2
    assert model["created_at"]
    assert model["updated_at"]
    prompt_response = await client.post(
        "/api/v1/prompts", headers=headers,
        json={"slug": "test-prompt", "system_prompt": "System", "user_prompt_template": "{ticket}"},
    )
    assert prompt_response.status_code == 201
    prompt = prompt_response.json()
    assert (await client.get(f"/api/v1/models/{model['id']}", headers=headers)).json()["id"] == model["id"]
    assert (await client.get(f"/api/v1/prompts/{prompt['id']}", headers=headers)).json()["id"] == prompt["id"]
    updated_prompt = await client.put(
        f"/api/v1/prompts/{prompt['id']}", headers=headers, json={"system_prompt": "New system"}
    )
    assert updated_prompt.status_code == 200
    assert updated_prompt.json()["system_prompt"] == "New system"
    invalid = await client.post(
        "/api/v1/agents", headers=headers,
        json={"name": "Invalid", "role": "router", "llm_model_id": str(uuid.uuid4()),
              "prompt_id": prompt["id"]},
    )
    assert invalid.status_code == 422
    invalid_prompt = await client.post(
        "/api/v1/agents", headers=headers,
        json={"name": "Invalid", "role": "router", "llm_model_id": model["id"],
              "prompt_id": str(uuid.uuid4())},
    )
    assert invalid_prompt.status_code == 422
    mcp_id = str(uuid.uuid4())
    agent_response = await client.post(
        "/api/v1/agents", headers=headers,
        json={"name": "Test Agent", "role": "router", "llm_model_id": model["id"],
              "prompt_id": prompt["id"], "allowed_mcp_ids": [mcp_id]},
    )
    assert agent_response.status_code == 201, agent_response.text
    agent = agent_response.json()
    assert agent["allowed_mcp_ids"] == [mcp_id]
    assert (await client.get(f"/api/v1/agents/{agent['id']}", headers=headers)).json()["name"] == "Test Agent"
    updated = await client.patch(
        f"/api/v1/models/{model['id']}", headers=headers, json={"temperature": 0.8}
    )
    assert updated.status_code == 200
    assert updated.json()["temperature"] == 0.8
    updated = await client.patch(
        f"/api/v1/agents/{agent['id']}", headers=headers, json={"description": "changed"}
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "changed"
    assert (await client.patch(
        f"/api/v1/agents/{agent['id']}", headers=headers, json={"prompt_id": str(uuid.uuid4())}
    )).status_code == 422
    assert (await client.patch(
        f"/api/v1/models/{model['id']}", headers=headers, json={"name": None}
    )).status_code == 422
    assert any(item["id"] == agent["id"] for item in (await client.get(
        "/api/v1/agents", headers=headers
    )).json())
    assert (await client.delete(f"/api/v1/models/{model['id']}", headers=headers)).status_code == 409
    assert (await client.delete(f"/api/v1/prompts/{prompt['id']}", headers=headers)).status_code == 409
    assert (await client.delete(f"/api/v1/agents/{agent['id']}", headers=headers)).status_code == 204
    assert (await client.get(f"/api/v1/agents/{agent['id']}", headers=headers)).status_code == 404
    assert (await client.delete(f"/api/v1/models/{model['id']}", headers=headers)).status_code == 204
    assert (await client.delete(f"/api/v1/prompts/{prompt['id']}", headers=headers)).status_code == 204


@pytest.mark.asyncio
async def test_prompt_clone_versions_and_conflicts(phase_client):
    client, _ = phase_client
    headers = await login(client)
    payload = {"slug": "clone-test", "system_prompt": "System", "user_prompt_template": "Input"}
    original = await client.post("/api/v1/prompts", headers=headers, json=payload)
    assert original.status_code == 201
    prompt_id = original.json()["id"]
    first = await client.post(f"/api/v1/prompts/{prompt_id}/clone", headers=headers)
    second = await client.post(f"/api/v1/prompts/{prompt_id}/clone", headers=headers)
    assert (first.status_code, first.json()["version"]) == (201, 2)
    assert (second.status_code, second.json()["version"]) == (201, 3)
    assert first.json()["system_prompt"] == payload["system_prompt"]
    assert (await client.post("/api/v1/prompts", headers=headers, json=payload)).status_code == 409


@pytest.mark.asyncio
async def test_mcp_secret_masking_and_round_trip(phase_client):
    client, session = phase_client
    headers = await login(client)
    response = await client.post(
        "/api/v1/mcp-servers", headers=headers,
        json={"name": "Example", "transport_type": "stdio", "command_or_url": "command",
              "env_vars_json": {"SECRET": "private-value", "OTHER": "other-value"}},
    )
    assert response.status_code == 201
    server = response.json()
    assert server["env_vars_json"] == {"SECRET": "********", "OTHER": "********"}
    item_id = server["id"]
    for path in ("/api/v1/mcp-servers", f"/api/v1/mcp-servers/{item_id}"):
        body = (await client.get(path, headers=headers)).text
        assert "private-value" not in body
        assert "other-value" not in body
    update = await client.patch(
        f"/api/v1/mcp-servers/{item_id}", headers=headers,
        json={"env_vars_json": {"SECRET": "********", "OTHER": "new-value"}},
    )
    assert update.status_code == 200
    update = await client.put(
        f"/api/v1/mcp-servers/{item_id}", headers=headers, json={"command_or_url": "new-command"}
    )
    assert update.status_code == 200
    assert update.json()["command_or_url"] == "new-command"
    stored = await session.get(MCPServerConfig, uuid.UUID(item_id))
    assert stored.env_vars_json == {"SECRET": "private-value", "OTHER": "new-value"}
    assert (await client.patch(
        f"/api/v1/mcp-servers/{item_id}", headers=headers,
        json={"env_vars_json": {"NEW": "********"}},
    )).status_code == 422
    assert (await client.delete(f"/api/v1/mcp-servers/{item_id}", headers=headers)).status_code == 204
    assert (await client.get(f"/api/v1/mcp-servers/{item_id}", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_model_test_endpoint_uses_gateway(phase_client, monkeypatch):
    client, _ = phase_client
    headers = await login(client)
    model = (await client.get("/api/v1/models", headers=headers)).json()[0]
    generate = AsyncMock(return_value={
        "content": "OK", "prompt_tokens": 2, "completion_tokens": 1,
        "total_tokens": 3, "cost_usd": 0.0,
    })
    monkeypatch.setattr(LLMGateway, "generate", generate)
    result = await client.post(f"/api/v1/models/{model['id']}/test", headers=headers)
    assert result.status_code == 200
    assert result.json()["content"] == "OK"
    assert generate.await_args.args[1] == [{"role": "user", "content": "Responde OK"}]
    generate.side_effect = LLMGatewayError("Provider unavailable")
    assert (await client.post(f"/api/v1/models/{model['id']}/test", headers=headers)).status_code == 502


@pytest.mark.asyncio
async def test_llm_gateway_mocked(monkeypatch):
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))],
        usage=SimpleNamespace(prompt_tokens=2, completion_tokens=1, total_tokens=3),
    )
    monkeypatch.setattr(litellm, "acompletion", AsyncMock(return_value=response))
    monkeypatch.setattr(litellm, "completion_cost", lambda **kwargs: 0.01)
    model = LLMModelConfig(
        name="test", provider="groq", model_identifier="groq/test",
        temperature=0.1, max_tokens=50,
    )
    result = await LLMGateway().generate(model, [{"role": "user", "content": "Responde OK"}])
    assert (result["content"], result["total_tokens"], result["cost"]) == ("OK", 3, 0.01)


@pytest.mark.asyncio
async def test_cors_allows_specified_origins_only(phase_client):
    client, _ = phase_client
    for origin in ("http://localhost:3000", "vscode-webview://test-webview"):
        response = await client.options(
            "/api/v1/agents", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
    response = await client.options(
        "/api/v1/agents",
        headers={"Origin": "https://example.test", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers
