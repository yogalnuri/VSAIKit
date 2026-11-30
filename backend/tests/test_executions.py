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
from app.main import app
from app.models import AgentConfig, ExecutionRun, MCPServerConfig, User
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
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response.text)
    execution_id = events[0]["execution_id"]
    assert events[0]["event"] == "execution_started"
    assert [event["node"] for event in events if event["event"] == "node_started"] == [
        "router", "knowledge", "architect"
    ]
    assert events[-1]["event"] == "approval_required"
    assert events[-1]["role"] == "architect" and events[-1]["architect_proposal"] == ARCHITECT
    assert events[-1]["total_tokens"] == 30

    other = User(email="other@example.test", hashed_password="unused", is_active=True)
    session.add(other)
    await session.commit()
    other_headers = {"Authorization": f"Bearer {create_access_token(str(other.id))}"}
    for method, path in [
        ("GET", f"/api/v1/executions/{execution_id}"),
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
    assert len(history.json()) == 1 and history.json()[0]["id"] == execution_id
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


async def test_stream_disconnect_marks_execution_failed(phase_client):
    _, session = phase_client
    user = await session.scalar(select(User))
    execution = ExecutionRun(user_id=user.id, input_ticket="disconnect test")
    session.add(execution)
    await session.commit()
    stream = executions.ExecutionStream(session, execution.id)
    entered = asyncio.Event()

    async def blocked():
        entered.set()
        await asyncio.Event().wait()

    await stream.queue.put({"event": "execution_started", "execution_id": str(execution.id)})
    iterator = stream.events(blocked)
    await anext(iterator)
    await asyncio.wait_for(entered.wait(), 2)
    await iterator.aclose()
    await session.refresh(execution)
    assert execution.status == "failed"
    assert execution.trace_json[-1]["reason"] == "client_disconnected"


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
    assert events[-1]["event"] == "approval_required" and events[-1]["role"] == "router"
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
    route = dict(ROUTER, ticket_type="CONSULTA")
    call = {"id": "call-1", "type": "function",
            "function": {"name": "mcp_0", "arguments": "{}"}}
    gateway, rag = dependencies([
        answer(json.dumps(route)), answer(None, [call]), answer("Knowledge"),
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
        "/api/v1/executions/stream", headers=headers, json={"ticket_text": "Find documentation"}
    )
    events = parse_events(response.text)
    tool_events = [event for event in events if event["event"] == "tool_called"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"] == "read_file" and tool_events[0]["server_id"] == str(server.id)
    assert events[-1]["event"] == "workflow_completed"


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

                cancelled = asyncio.Event()
                marked = asyncio.Event()
                original_mark_failed = executions._mark_failed

                async def mark_failed(*args, **kwargs):
                    await original_mark_failed(*args, **kwargs)
                    marked.set()

                async def slow_generate(*args, **kwargs):
                    try:
                        await asyncio.Event().wait()
                    finally:
                        cancelled.set()

                monkeypatch.setattr(executions, "_mark_failed", mark_failed)
                gateway.generate.side_effect = slow_generate
                async with network.stream(
                    "POST", f"http://127.0.0.1:{port}/api/v1/executions/stream",
                    headers=headers, json={"ticket_text": "Disconnect test"},
                ) as response:
                    execution_id = None
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            event = json.loads(line[5:].strip())
                            execution_id = event["execution_id"]
                            if event["event"] == "node_started":
                                break
                await asyncio.wait_for(marked.wait(), 5)
                assert cancelled.is_set()
                execution = await session.get(ExecutionRun, execution_id, populate_existing=True)
                assert execution.status == "failed"
                assert execution.trace_json[-1]["reason"] == "client_disconnected"
    finally:
        release.set()
        server.should_exit = True
        await asyncio.wait_for(task, 10)
        sock.close()
