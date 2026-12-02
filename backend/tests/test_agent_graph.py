import json
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.graph import AgentWorkflow, WorkflowError
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, MCPServerConfig, PromptTemplate, User
from app.schemas.agent_outputs import ArchitectOutput
from tests.test_phase1 import phase_client

pytestmark = pytest.mark.asyncio

ROUTER = {
    "ticket_type": "REQUERIMIENTO", "priority": "ALTA",
    "next_agents": ["knowledge", "architect", "developer"], "reasoning": "Required",
}
ARCHITECT = {
    "summary": "Design", "affected_components": ["api"],
    "mermaid_diagram": "graph TD; A-->B",
    "tasks": [{"title": "Implement", "hours_min": 1, "hours_max": 2, "risk": "low"}],
}
DEVELOPER = {
    "explanation": "Patch", "file_patches": [
        {"file_path": "app.py", "search_block": "old", "replace_block": "new", "is_new_file": False}
    ], "unit_tests_code": "assert True",
}


def answer(content=None, tool_calls=None):
    return {"content": content, "total_tokens": 10, "cost_usd": 0.01,
            "tool_calls": tool_calls or []}


async def new_execution(session):
    user = await session.scalar(select(User))
    execution = ExecutionRun(user_id=user.id, input_ticket="Build a feature")
    session.add(execution)
    await session.commit()
    return execution


def dependencies(responses):
    gateway = AsyncMock()
    gateway.generate.side_effect = responses
    rag = AsyncMock()
    rag.search_similar.return_value = [{"content": "Relevant documentation"}]
    return gateway, rag


async def test_workflow_approval_rejection_and_resume_persist(phase_client, monkeypatch):
    ticks = iter([0.0, 0.1, 1.0, 1.2, 2.0, 2.3, 3.0, 3.4, 4.0, 4.5])
    monkeypatch.setattr("app.agents.graph.perf_counter", lambda: next(ticks))
    _, session = phase_client
    execution = await new_execution(session)
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)), answer("Knowledge summary"),
        answer(json.dumps(ARCHITECT)), answer(json.dumps(ARCHITECT)),
        answer(json.dumps(DEVELOPER)),
    ])
    workflow = AgentWorkflow(session, gateway=gateway, rag=rag)
    state = await workflow.start(execution.id, {"file": "example.py"})
    await session.refresh(execution)
    assert execution.status == "waiting_approval" and state["pending_role"] == "architect"
    assert execution.total_tokens == 30 and execution.estimated_cost_usd == pytest.approx(0.03)
    assert [event.get("node") for event in execution.trace_json if event["event"] == "node_completed"] == [
        "router", "knowledge", "architect"
    ]
    assert execution.final_output_json["workflow_state"]["workspace_context"] == {"file": "example.py"}

    connection = await session.connection()
    async with AsyncSession(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    ) as resumed_session:
        state = await AgentWorkflow(resumed_session, gateway=gateway, rag=rag).resume(
            execution.id, approved=False, feedback="Reduce complexity"
        )
    assert state["pending_role"] == "architect"
    assert "Reduce complexity" in json.dumps(gateway.generate.await_args.args[1])
    state = await workflow.resume(execution.id, approved=True)
    assert state["pending_role"] == "developer"
    assert gateway.generate.await_count == 4
    developer = await session.scalar(select(AgentConfig).where(AgentConfig.role == "developer"))
    other_model = await session.scalar(select(LLMModelConfig).where(LLMModelConfig.provider == "gemini"))
    prompt = await session.get(PromptTemplate, developer.prompt_id)
    developer.llm_model_id = other_model.id
    prompt.system_prompt = "Updated dynamic developer prompt"
    await session.commit()
    state = await workflow.resume(execution.id, approved=True)
    await session.refresh(execution)
    assert execution.status == "completed"
    assert execution.total_tokens == 50 and execution.estimated_cost_usd == pytest.approx(0.05)
    assert state["developer_proposal"] == DEVELOPER
    assert gateway.generate.await_args.args[0].id == other_model.id
    assert gateway.generate.await_args.args[1][0]["content"] == "Updated dynamic developer prompt"
    assert [call.kwargs["role"] for call in gateway.generate.await_args_list] == [
        "router", "knowledge", "architect", "architect", "developer"
    ]
    assert all(call.kwargs["execution_id"] == execution.id for call in gateway.generate.await_args_list)
    measurements = [event for event in execution.trace_json if event["event"] == "llm_completed"]
    assert [event["duration_ms"] for event in measurements] == pytest.approx([100, 200, 300, 400, 500])
    assert measurements[-1]["model_id"] == str(other_model.id)
    assert measurements[-1]["model_name"] == other_model.name
    assert execution.trace_json[-1]["event"] == "workflow_completed"
    with pytest.raises(WorkflowError):
        await workflow.resume(execution.id, approved=True)


async def test_consulta_terminates_without_approval_or_developer(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    route = dict(ROUTER, ticket_type="CONSULTA")
    gateway, rag = dependencies([answer(json.dumps(route)), answer("Answer")])
    state = await AgentWorkflow(session, gateway=gateway, rag=rag).start(execution.id)
    await session.refresh(execution)
    assert execution.status == "completed"
    assert state["knowledge_summary"] == "Answer"
    assert state["architect_proposal"] is None
    assert gateway.generate.await_count == 2


async def test_architect_uses_model_reconfigured_before_execution(phase_client):
    _, session = phase_client
    architect = await session.scalar(select(AgentConfig).where(AgentConfig.role == "architect"))
    selected = await session.scalar(select(LLMModelConfig).where(LLMModelConfig.provider == "gemini"))
    architect.llm_model_id = selected.id
    await session.commit()
    execution = await new_execution(session)
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)), answer("Knowledge summary"), answer(json.dumps(ARCHITECT)),
    ])
    state = await AgentWorkflow(session, gateway=gateway, rag=rag).start(execution.id)
    assert state["pending_role"] == "architect"
    assert gateway.generate.await_args_list[2].args[0].id == selected.id
    await session.refresh(execution)
    measurement = next(
        event for event in execution.trace_json
        if event["event"] == "llm_completed" and event["role"] == "architect"
    )
    assert measurement["model_id"] == str(selected.id)


async def test_workflow_without_approval_completes(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    agents = (await session.scalars(select(AgentConfig))).all()
    for agent in agents:
        agent.requires_approval = False
    await session.commit()
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)), answer("Knowledge summary"),
        answer(json.dumps(ARCHITECT)), answer(json.dumps(DEVELOPER)),
    ])
    state = await AgentWorkflow(session, gateway=gateway, rag=rag).start(execution.id)
    await session.refresh(execution)
    assert execution.status == "completed"
    assert state["developer_proposal"] == DEVELOPER
    assert execution.total_tokens == 40


async def test_knowledge_mcp_permissions_and_approval(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    knowledge = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    server.enabled_tools_json = ["read_file"]
    knowledge.allowed_mcp_ids = [str(server.id)]
    knowledge.requires_approval = True
    await session.commit()
    route = dict(ROUTER, ticket_type="CONSULTA")
    tool_call = {"id": "call-1", "type": "function",
                 "function": {"name": "mcp_0", "arguments": '{"path": "/workspace/a"}'}}
    gateway, rag = dependencies([
        answer(json.dumps(route)), answer(None, [tool_call]), answer("Summary with tool"),
    ])
    mcp = AsyncMock()
    mcp.list_tools.return_value = [
        {"name": "read_file", "description": "Read", "inputSchema": {"type": "object"}},
        {"name": "write_file", "description": "Write", "inputSchema": {"type": "object"}},
    ]
    mcp.execute_tool.return_value = {"isError": False, "content": [{"text": "source"}]}
    workflow = AgentWorkflow(session, gateway=gateway, rag=rag, mcp=mcp)
    state = await workflow.start(execution.id)
    assert state["pending_role"] == "knowledge"
    mcp.list_tools.assert_not_awaited()
    state = await workflow.resume(execution.id, approved=True)
    assert state["knowledge_summary"] == "Summary with tool"
    assert gateway.generate.await_args_list[1].kwargs["tools"][0]["function"]["name"] == "mcp_0"
    assert len(gateway.generate.await_args_list[1].kwargs["tools"]) == 1
    mcp.execute_tool.assert_awaited_once_with(server, "read_file", {"path": "/workspace/a"})
    await session.refresh(execution)
    assert execution.status == "completed" and execution.total_tokens == 30
    assert any(event["event"] == "tool_called" for event in execution.trace_json)


async def test_invalid_structured_output_fails_and_keeps_usage(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    gateway, rag = dependencies([answer('{"ticket_type":"invalid"}')])
    with pytest.raises(WorkflowError, match="Invalid structured output"):
        await AgentWorkflow(session, gateway=gateway, rag=rag).start(execution.id)
    await session.refresh(execution)
    assert execution.status == "failed"
    assert execution.total_tokens == 10
    assert execution.trace_json[-1]["event"] == "workflow_failed"


async def test_router_approval_and_rejection(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    router = await session.scalar(select(AgentConfig).where(AgentConfig.role == "router"))
    router.requires_approval = True
    await session.commit()
    gateway, rag = dependencies([])
    workflow = AgentWorkflow(session, gateway=gateway, rag=rag)
    state = await workflow.start(execution.id)
    assert state["pending_role"] == "router"
    gateway.generate.assert_not_awaited()
    state = await workflow.resume(execution.id, approved=False)
    await session.refresh(execution)
    assert execution.status == "failed"
    assert state["approval_status"] == "rejected"


async def test_unknown_mcp_tool_is_not_executed(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    knowledge = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    server.enabled_tools_json = ["read_file"]
    knowledge.allowed_mcp_ids = [str(server.id)]
    await session.commit()
    gateway, rag = dependencies([
        answer(json.dumps(ROUTER)),
        answer(None, [{"id": "1", "type": "function",
                       "function": {"name": "not_allowed", "arguments": "{}"}}]),
    ])
    mcp = AsyncMock()
    mcp.list_tools.return_value = [
        {"name": "read_file", "description": "Read", "inputSchema": {"type": "object"}}
    ]
    with pytest.raises(WorkflowError, match="unauthorized"):
        await AgentWorkflow(session, gateway=gateway, rag=rag, mcp=mcp).start(execution.id)
    mcp.execute_tool.assert_not_awaited()
    await session.refresh(execution)
    assert execution.status == "failed" and execution.total_tokens == 20


async def test_mcp_authorization_revoked_during_llm_call(phase_client):
    _, session = phase_client
    execution = await new_execution(session)
    knowledge = await session.scalar(select(AgentConfig).where(AgentConfig.role == "knowledge"))
    server = await session.scalar(select(MCPServerConfig))
    server.enabled_tools_json = ["read_file"]
    knowledge.allowed_mcp_ids = [str(server.id)]
    await session.commit()
    gateway, rag = dependencies([])
    count = 0

    async def generate(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            return answer(json.dumps(ROUTER))
        knowledge.allowed_mcp_ids = []
        await session.commit()
        return answer(None, [{"id": "1", "type": "function",
                              "function": {"name": "mcp_0", "arguments": "{}"}}])

    gateway.generate.side_effect = generate
    mcp = AsyncMock()
    mcp.list_tools.return_value = [
        {"name": "read_file", "description": "Read", "inputSchema": {"type": "object"}}
    ]
    with pytest.raises(WorkflowError, match="authorization changed"):
        await AgentWorkflow(session, gateway=gateway, rag=rag, mcp=mcp).start(execution.id)
    mcp.execute_tool.assert_not_awaited()


async def test_architect_schema_rejects_reversed_estimate():
    with pytest.raises(ValueError):
        ArchitectOutput.model_validate(dict(ARCHITECT, tasks=[
            {"title": "bad", "hours_min": 4, "hours_max": 1, "risk": "high"}
        ]))
