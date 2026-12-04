import asyncio
import json
import socket
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import uvicorn
from sqlalchemy import select

from app.agents.graph import AgentWorkflow
from app.api.v1 import executions
from app.core.security import create_access_token
from app.db.seed import DEMO_EMAIL, DEMO_PASSWORD
from app.main import app
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, MCPServerConfig, User
from tests.test_agent_graph import ARCHITECT, DEVELOPER, ROUTER, answer, dependencies
from tests.test_phase1 import login, phase_client

pytestmark = pytest.mark.asyncio


def parse_events(body):
    events = []
    for frame in body.replace("\r\n", "\n").split("\n\n"):
        data = [line[5:].strip() for line in frame.split("\n") if line.startswith("data:")]
        if data:
            events.append(json.loads("\n".join(data)))
    return events


def install_workflow(monkeypatch, responses):
    gateway, rag = dependencies(responses)
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda session, on_event: AgentWorkflow(
            session, gateway=gateway, rag=rag, on_event=on_event
        ),
    )
    return gateway, rag


async def test_execution_error_responses_are_documented():
    paths = app.openapi()["paths"]
    assert "422" in paths["/api/v1/executions/stream"]["post"]["responses"]
    assert {"404", "409"} <= paths["/api/v1/executions/{execution_id}/approve"]["post"]["responses"].keys()
    assert {"404", "422"} <= paths["/api/v1/executions/{execution_id}/events"]["get"]["responses"].keys()
    assert "404" in paths["/api/v1/executions/{execution_id}"]["get"]["responses"]


async def test_stream_approvals_history_and_ownership(phase_client, monkeypatch):
    client, session = phase_client
    gateway, _ = install_workflow(monkeypatch, [
        answer(json.dumps(ROUTER)), answer("Knowledge"),
        answer(json.dumps(ARCHITECT)), answer(json.dumps(ARCHITECT)),
        answer(json.dumps(DEVELOPER)),
    ])
    headers = await login(client)
    response = await client.post(
        "/api/v1/executions/stream", headers=headers,
        json={"ticket_text": "Implement feature", "workflow_type": "auto",
              "workspace_context": {"active_file": "src/main.py", "git_diff": "diff"}},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response.text)
    execution_id = events[0]["execution_id"]
    assert events[0]["event"] == "execution_started"
    assert [event["node"] for event in events if event["event"] == "node_started"] == [
        "router", "knowledge", "architect"
    ]
    assert events[-1]["event"] == "approval_required"
    assert events[-1]["role"] == "architect"
    assert events[-1]["architect_proposal"] == ARCHITECT
    assert events[-1]["total_tokens"] == 30

    configuration_login = await client.post("/api/v1/auth/login", json={
        "email": DEMO_EMAIL, "password": DEMO_PASSWORD, "scope": "configuration",
    })
    assert configuration_login.status_code == 200
    assert configuration_login.json()["scope"] == "configuration"
    configuration_headers = {"Authorization": f"Bearer {configuration_login.json()['access_token']}"}
    assert (await client.get("/api/v1/models", headers=configuration_headers)).status_code == 200
    assert (await client.post(
        "/api/v1/executions/stream", headers=configuration_headers, json={"ticket_text": "blocked"},
    )).status_code == 403
    assert (await client.post(
        f"/api/v1/executions/{execution_id}/approve", headers=configuration_headers, json={"approved": True},
    )).status_code == 403
    for path in (
        "/api/v1/executions", f"/api/v1/executions/{execution_id}",
        f"/api/v1/executions/{execution_id}/events",
    ):
        assert (await client.get(path, headers=configuration_headers)).status_code == 403
    assert (await client.post(
        f"/api/v1/models/{uuid4()}/test", headers=configuration_headers,
    )).status_code == 403
    assert gateway.generate.await_count == 3

    other = User(email="other@example.test", hashed_password="unused", is_active=True)
    session.add(other)
    await session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(str(other.id))}"}
    for method, path in [
        ("GET", f"/api/v1/executions/{execution_id}"),
        ("GET", f"/api/v1/executions/{execution_id}/events"),
        ("POST", f"/api/v1/executions/{execution_id}/approve"),
    ]:
        result = await client.request(method, path, headers=other_headers, json={"approved": True})
        assert result.status_code == 404
    assert (await client.get("/api/v1/executions", headers=other_headers)).json() == []
    assert (await client.post(
        f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": "false"}
    )).status_code == 422

    rejected = await client.post(
        f"/api/v1/executions/{execution_id}/approve",
        headers=headers, json={"approved": False, "feedback": "Simplify"},
    )
    reject_events = parse_events(rejected.text)
    assert reject_events[0]["event"] == "approval_rejected"
    assert reject_events[-1]["event"] == "approval_required"
    assert "Simplify" in json.dumps(gateway.generate.await_args.args[1])
    architect_approval = await client.post(
        f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True}
    )
    assert parse_events(architect_approval.text)[-1]["role"] == "developer"
    final = await client.post(
        f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True}
    )
    final_events = parse_events(final.text)
    assert final_events[-1]["event"] == "workflow_completed"
    assert final_events[-1]["output"]["developer_proposal"] == DEVELOPER
    assert final_events[-1]["total_tokens"] == 50
    assert (await client.post(
        f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True}
    )).status_code == 409
    history = await client.get("/api/v1/executions", headers=headers)
    assert len(history.json()) == 1
    assert history.json()[0]["id"] == execution_id
    detail = await client.get(f"/api/v1/executions/{execution_id}", headers=headers)
    assert detail.json()["status"] == "completed"
    assert detail.json()["total_tokens"] == 50
    assert detail.json()["final_output_json"]["workflow_state"]["workspace_context"]["git_diff"] == "diff"


async def test_execution_auth_validation_and_errors(phase_client, monkeypatch):
    client, session = phase_client
    for method, path in [
        ("GET", "/api/v1/executions"), ("GET", f"/api/v1/executions/{uuid4()}"),
        ("POST", "/api/v1/executions/stream"), ("POST", f"/api/v1/executions/{uuid4()}/approve"),
    ]:
        assert (await client.request(method, path, json={})).status_code == 401
    headers = await login(client)
    for payload in [
        {"ticket_text": " "}, {"ticket_text": "ticket", "workflow_type": "unknown"},
        {"ticket_text": "ticket", "unexpected": True},
    ]:
        assert (await client.post("/api/v1/executions/stream", headers=headers, json=payload)).status_code == 422
    assert (await client.get("/api/v1/executions", headers=headers, params={"limit": 101})).status_code == 422
    gateway, _ = install_workflow(monkeypatch, [])
    gateway.generate.side_effect = RuntimeError("sensitive provider information")
    response = await client.post("/api/v1/executions/stream", headers=headers, json={"ticket_text": "ticket"})
    events = parse_events(response.text)
    assert events[-1]["event"] == "error"
    assert "sensitive provider information" not in response.text
    execution = await session.get(ExecutionRun, events[0]["execution_id"])
    assert execution.status == "failed"
    assert execution.trace_json[-1]["event"] == "workflow_failed"


async def test_run_options_persist_through_rejection_and_approvals(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    agents = (await session.scalars(select(AgentConfig))).all()
    original_models = {agent.id: agent.llm_model_id for agent in agents}
    knowledge = next(agent for agent in agents if agent.role == "knowledge")
    server = await session.scalar(select(MCPServerConfig))
    knowledge.allowed_mcp_ids = [str(server.id)]
    selected = await session.scalar(select(LLMModelConfig).where(LLMModelConfig.provider == "gemini"))
    await session.commit()
    gateway, rag = dependencies([
        answer(json.dumps(dict(ROUTER, ticket_type="CONSULTA"))), answer("Knowledge"),
        answer(json.dumps(ARCHITECT)), answer(json.dumps(ARCHITECT)), answer(json.dumps(DEVELOPER)),
    ])
    mcp = AsyncMock()
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda db, on_event: AgentWorkflow(db, gateway=gateway, rag=rag, mcp=mcp, on_event=on_event),
    )
    response = await client.post("/api/v1/executions/stream", headers=headers, json={
        "ticket_text": "Implement feature", "workflow_type": "incidencia",
        "model_id": str(selected.id), "mcp_server_ids": [],
    })
    assert response.status_code == 200
    events = parse_events(response.text)
    execution_id = events[0]["execution_id"]
    route = next(event["output"] for event in events if event.get("node") == "router" and event["event"] == "node_completed")
    assert route["ticket_type"] == "INCIDENCIA"
    assert route["router_classification"] == "CONSULTA"
    assert route["classification_source"] == "user"
    assert route["next_agents"] == ["knowledge", "architect", "developer"]
    assert events[-1]["role"] == "architect"
    mcp.list_tools.assert_not_awaited()
    for payload in [
        {"approved": False, "feedback": "Simplify"},
        {"approved": True},
        {"approved": True},
    ]:
        response = await client.post(
            f"/api/v1/executions/{execution_id}/approve", headers=headers, json=payload
        )
        assert response.status_code == 200
    assert parse_events(response.text)[-1]["event"] == "workflow_completed"
    detail = (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).json()
    assert detail["workflow_type"] == "incidencia"
    assert detail["final_output_json"]["workflow_state"]["run_options"] == {
        "model_id": str(selected.id), "mcp_server_ids": [], "workflow_type": "incidencia"
    }
    assert all(call.args[0].id == selected.id for call in gateway.generate.await_args_list)
    assert {agent.id: agent.llm_model_id for agent in agents} == original_models
    assert knowledge.allowed_mcp_ids == [str(server.id)]


async def test_run_options_reject_invalid_model_and_mcp_before_creating_run(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    gateway, _ = install_workflow(monkeypatch, [])
    knowledge = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    for options in [
        {"model_id": str(uuid4())},
        {"mcp_server_ids": [str(uuid4())]},
        {"mcp_server_ids": [str(server.id)]},
    ]:
        result = await client.post("/api/v1/executions/stream", headers=headers, json={
            "ticket_text": "test", **options,
        })
        assert result.status_code == 422
    knowledge.allowed_mcp_ids = [str(server.id)]
    server.is_active = False
    await session.commit()
    result = await client.post("/api/v1/executions/stream", headers=headers, json={
        "ticket_text": "test", "mcp_server_ids": [str(server.id)],
    })
    assert result.status_code == 422
    assert (await client.get("/api/v1/executions", headers=headers)).json() == []
    gateway.generate.assert_not_awaited()


async def test_forced_consulta_and_selected_mcp_revocation(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    knowledge = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    knowledge.allowed_mcp_ids = [str(server.id)]
    knowledge.requires_approval = True
    await session.commit()
    gateway, rag = dependencies([answer(json.dumps(ROUTER))])
    mcp = AsyncMock()
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda db, on_event: AgentWorkflow(db, gateway=gateway, rag=rag, mcp=mcp, on_event=on_event),
    )
    response = await client.post("/api/v1/executions/stream", headers=headers, json={
        "ticket_text": "question", "workflow_type": "consulta", "mcp_server_ids": [str(server.id)],
    })
    events = parse_events(response.text)
    execution_id = events[0]["execution_id"]
    route = next(event["output"] for event in events if event.get("node") == "router" and event["event"] == "node_completed")
    assert route["ticket_type"] == "CONSULTA"
    assert route["next_agents"] == ["knowledge"]
    assert events[-1]["role"] == "knowledge"
    knowledge.allowed_mcp_ids = []
    await session.commit()
    response = await client.post(f"/api/v1/executions/{execution_id}/approve", headers=headers, json={"approved": True})
    assert parse_events(response.text)[-1]["event"] == "error"
    mcp.list_tools.assert_not_awaited()
    detail = (await client.get(f"/api/v1/executions/{execution_id}", headers=headers)).json()
    assert detail["status"] == "failed"


async def test_worker_shutdown_marks_execution_failed(phase_client):
    _, session = phase_client
    user = await session.scalar(select(User))
    execution = ExecutionRun(user_id=user.id, input_ticket="disconnect test")
    session.add(execution)
    await session.commit()
    entered = asyncio.Event()

    async def blocked(workflow):
        entered.set()
        await asyncio.Event().wait()

    executions._start_worker(execution.id, blocked)
    await asyncio.wait_for(entered.wait(), 2)
    await executions.shutdown_workers()
    await session.refresh(execution)
    assert execution.status == "failed"
    assert execution.trace_json[-1]["reason"] == "worker_shutdown"


async def test_rejecting_router_approval_stops_workflow(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    router = await session.scalar(select(AgentConfig).where(AgentConfig.role == "router"))
    router.requires_approval = True
    await session.commit()
    gateway, _ = install_workflow(monkeypatch, [])
    response = await client.post(
        "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Approval test"}
    )
    events = parse_events(response.text)
    execution_id = events[0]["execution_id"]
    assert events[-1]["event"] == "approval_required"
    assert events[-1]["role"] == "router"
    response = await client.post(
        f"/api/v1/executions/{execution_id}/approve",
        headers=headers, json={"approved": False, "feedback": "Do not proceed"},
    )
    events = parse_events(response.text)
    assert [event["event"] for event in events] == ["approval_rejected", "error"]
    gateway.generate.assert_not_awaited()
    detail = await client.get(f"/api/v1/executions/{execution_id}", headers=headers)
    assert detail.json()["status"] == "failed"
    assert detail.json()["trace_json"][-1]["feedback"] == "Do not proceed"


async def test_mcp_tool_event_in_stream(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    agent = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    server.enabled_tools_json = ["read_file"]
    agent.allowed_mcp_ids = [str(server.id)]
    await session.commit()
    call = {"id": "call-1", "type": "function",
            "function": {"name": "mcp_0", "arguments": "{}"}}
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)), answer(None, [call]), answer("Knowledge"),
    ])
    mcp = AsyncMock()
    mcp.list_tools.return_value = [
        {"name": "read_file", "description": "Read", "inputSchema": {"type": "object"}}
    ]
    mcp.execute_tool.return_value = {"isError": False, "content": [{"text": "data"}]}
    monkeypatch.setattr(
        executions, "create_workflow",
        lambda db, on_event: AgentWorkflow(db, gateway=gateway, rag=rag, mcp=mcp, on_event=on_event),
    )
    response = await client.post(
        "/api/v1/executions/stream", headers=headers, json={
            "ticket_text": "Find documentation", "workflow_type": "consulta",
            "mcp_server_ids": [str(server.id), str(server.id)],
        }
    )
    events = parse_events(response.text)
    tool_events = [event for event in events if event["event"] == "tool_called"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"] == "read_file"
    assert tool_events[0]["server_id"] == str(server.id)
    assert events[-1]["event"] == "workflow_completed"
    assert events[-1]["output"]["route_decision"]["ticket_type"] == "CONSULTA"
    mcp.list_tools.assert_awaited_once()


async def test_real_http_sse_events_are_progressive(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    route = dict(ROUTER, ticket_type="CONSULTA")
    gateway, _ = install_workflow(monkeypatch, [])
    release = asyncio.Event()
    started = asyncio.Event()
    calls = 0

    async def generate(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            await release.wait()
            return answer(json.dumps(route))
        return answer("Knowledge answer")

    gateway.generate.side_effect = generate
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    sock.setblocking(False)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="error"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        async with asyncio.timeout(10):
            while not server.started:
                await asyncio.sleep(0.01)
            async with httpx.AsyncClient(timeout=10) as network:
                async with network.stream(
                    "POST", f"http://127.0.0.1:{port}/api/v1/executions/stream",
                    headers=headers, json={"ticket_text": "A test consultation"},
                ) as response:
                    assert response.status_code == 200
                    lines = response.aiter_lines()
                    observed = []
                    while not any(event["event"] == "node_started" for event in observed):
                        line = await anext(lines)
                        if line.startswith("data:"):
                            observed.append(json.loads(line[5:].strip()))
                    await started.wait()
                    assert not release.is_set()
                    release.set()
                    async for line in lines:
                        if line.startswith("data:"):
                            observed.append(json.loads(line[5:].strip()))
                    assert observed[-1]["event"] == "workflow_completed"
                    assert observed[-1]["output"]["knowledge_summary"] == "Knowledge answer"

                release.clear()
                started.clear()
                calls = 0
                gateway.generate.side_effect = generate
                async with network.stream(
                    "POST", f"http://127.0.0.1:{port}/api/v1/executions/stream",
                    headers=headers, json={"ticket_text": "Disconnect test"},
                ) as response:
                    execution_id = None
                    cursor = 0
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            event = json.loads(line[5:].strip())
                            execution_id = event["execution_id"]
                            cursor = event["cursor"]
                            if event["event"] == "node_started":
                                break
                await asyncio.wait_for(started.wait(), 5)
                release.set()
                replay = await network.get(
                    f"http://127.0.0.1:{port}/api/v1/executions/{execution_id}/events",
                    headers=headers, params={"after": cursor},
                )
                resumed = parse_events(replay.text)
                assert resumed[-1]["event"] == "workflow_completed"
                assert all(event["cursor"] > cursor for event in resumed)
                assert calls == 2
                execution = await session.get(ExecutionRun, execution_id, populate_existing=True)
                assert execution.status == "completed"
                assert (await network.get(
                    f"http://127.0.0.1:{port}/api/v1/executions/{execution_id}/events",
                    headers=headers, params={"after": 9999},
                )).status_code == 422
    finally:
        release.set()
        server.should_exit = True
        await asyncio.wait_for(task, 10)
        sock.close()
