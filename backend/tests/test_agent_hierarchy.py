import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.application.workflow import AgentWorkflow, WorkflowError
from app.application.workflow_ports import WorkflowAgent, WorkflowPrompt

pytestmark = pytest.mark.asyncio
SYSTEM_ID = uuid4()


def make_agent(role: str, routing: str = "") -> WorkflowAgent:
    return WorkflowAgent(
        id=uuid4(), name=f"{role}-agent", description=None, prompt_id=uuid4(),
        tools=[], agent_sections={}, template_content="Agent instructions", requires_approval=False,
        allowed_mcp_ids=[], mcp_tools_json={}, role=role, routing_instructions=routing,
        system_prompt_id=SYSTEM_ID,
    )


class FakeRepository:
    def __init__(self, agents: list[WorkflowAgent], children: dict | None = None):
        self.agents = agents
        self.children = children or {}
        self.prompt_row = WorkflowPrompt(
            id=uuid4(), is_active=True, is_draft=False, is_deleted=False,
            system_prompt="", user_prompt_template="Ticket: {ticket}", prompt_type="user",
        )
        self.system_row = WorkflowPrompt(
            id=SYSTEM_ID, is_active=True, is_draft=False, is_deleted=False,
            system_prompt="System prompt", user_prompt_template="", prompt_type="system",
        )

    async def agents_for_role(self, role: str, project_id) -> list[WorkflowAgent]:
        return [agent for agent in self.agents if agent.role == role]

    async def child_agents(self, parent_id, project_id) -> list[WorkflowAgent]:
        return [agent for agent in self.agents if agent.id in self.children.get(parent_id, [])]

    async def save(self, state, status: str) -> bool:
        return True

    async def prompt(self, item_id):
        return self.system_row if item_id == SYSTEM_ID else self.prompt_row


def state(**overrides):
    base = {
        "ticket_text": "Build a feature", "knowledge_summary": "", "human_feedback": None,
        "workspace_context": {}, "run_options": {}, "agent_outputs": [],
        "execution_id": str(uuid4()), "total_tokens": 0, "total_cost": 0.0, "events_log": [],
    }
    return {**base, **overrides}


def workflow_with(agents, answer_text="{}", children=None):
    gateway = AsyncMock()
    gateway.generate.return_value = {"content": answer_text, "total_tokens": 1, "cost_usd": 0.0, "tool_calls": []}
    repository = FakeRepository(agents, children)
    return AgentWorkflow(
        repository, gateway=gateway, rag=AsyncMock(), mcp=AsyncMock(),
        runner_factory=lambda _: SimpleNamespace(), clock=lambda: 0.0,
    ), gateway


PROJECT_OPTIONS = {
    "project_id": str(uuid4()),
    "model": {"provider": "groq", "model_identifier": "m", "temperature": 0.0, "max_tokens": 100},
}


async def test_child_agents_follow_project_parent_relation():
    router = make_agent("router")
    type_1 = make_agent("subagente_tipo_1")
    type_2 = make_agent("subagente_tipo_2")
    workflow, _ = workflow_with(
        [router, type_1, type_2],
        children={router.id: [type_1.id], type_1.id: [type_2.id]},
    )
    project_state = state(run_options=PROJECT_OPTIONS)

    assert await workflow._child_agents(router, project_state) == {str(type_1.id): type_1}
    assert await workflow._child_agents(type_1, project_state) == {str(type_2.id): type_2}
    assert await workflow._child_agents(type_2, project_state) == {}


async def test_execution_without_project_is_rejected():
    router = make_agent("router")
    workflow, _ = workflow_with([router])

    with pytest.raises(Exception, match="belong to a project"):
        await workflow._router_agent(state())


async def test_routing_instructions_are_added_only_when_agent_has_children():
    router = make_agent("router", routing="Elige el subagente tipo 1 adecuado")
    type_1 = make_agent("subagente_tipo_1")
    workflow, gateway = workflow_with([router, type_1], children={router.id: [type_1.id]})

    await workflow._generate(state(run_options=PROJECT_OPTIONS), router)
    system = gateway.generate.await_args.args[1][0]["content"]
    assert "System prompt" in system
    assert gateway.generate.await_args.args[1][1]["content"] == "Ticket: Build a feature"
    assert "## Agent Routing\nElige el subagente tipo 1 adecuado" in system
    assert "Agentes hijos permitidos: subagente_tipo_1-agent" in system

    # subagente_tipo_1 has no children, so routing text is not injected even if set
    leaf = make_agent("subagente_tipo_2", routing="Should not appear")
    workflow, gateway = workflow_with([leaf])
    await workflow._generate(state(run_options=PROJECT_OPTIONS), leaf)
    assert "Agent Routing" not in gateway.generate.await_args.args[1][0]["content"]


async def test_missing_project_system_prompt_is_rejected():
    from dataclasses import replace

    router = replace(make_agent("router"), system_prompt_id=None)
    workflow, _ = workflow_with([router])
    with pytest.raises(WorkflowError, match="prompt de sistema"):
        await workflow._generate(state(run_options=PROJECT_OPTIONS), router)
