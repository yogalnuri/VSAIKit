import json
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.application.workflow import AgentWorkflow
from app.application.workflow_ports import WorkflowAgent, WorkflowModel, WorkflowPrompt

pytestmark = pytest.mark.asyncio


def make_agent(role: str, routing: str = "") -> WorkflowAgent:
    return WorkflowAgent(
        id=uuid4(), name=f"{role}-agent", description=None, llm_model_id=uuid4(), prompt_id=uuid4(),
        tools=[], agent_sections={}, template_content="Agent instructions", requires_approval=False,
        allowed_mcp_ids=[], mcp_tools_json={}, role=role, routing_instructions=routing,
    )


class FakeRepository:
    def __init__(self, agents: list[WorkflowAgent]):
        self.agents = agents
        self.model_row = WorkflowModel(
            id=uuid4(), name="model", provider="groq", model_identifier="m",
            temperature=0.0, max_tokens=100, is_available=True,
        )
        self.prompt_row = WorkflowPrompt(
            id=uuid4(), is_active=True, is_draft=False, is_deleted=False,
            system_prompt="System prompt", user_prompt_template="Ticket: {ticket}",
        )

    async def agents_for_role(self, role: str) -> list[WorkflowAgent]:
        return [agent for agent in self.agents if agent.role == role]

    async def save(self, state, status: str) -> bool:
        return True

    async def model(self, item_id):
        return self.model_row

    async def prompt(self, item_id):
        return self.prompt_row


def state(**overrides):
    base = {
        "ticket_text": "Build a feature", "knowledge_summary": "", "human_feedback": None,
        "workspace_context": {}, "run_options": {}, "agent_outputs": [],
        "execution_id": str(uuid4()), "total_tokens": 0, "total_cost": 0.0, "events_log": [],
    }
    return {**base, **overrides}


def workflow_with(agents, answer_text="{}"):
    gateway = AsyncMock()
    gateway.generate.return_value = {"content": answer_text, "total_tokens": 1, "cost_usd": 0.0, "tool_calls": []}
    repository = FakeRepository(agents)
    return AgentWorkflow(
        repository, gateway=gateway, rag=AsyncMock(), mcp=AsyncMock(),
        runner_factory=lambda _: SimpleNamespace(), clock=lambda: 0.0,
    ), gateway


async def test_child_agents_are_listed_by_hierarchy_level():
    router = make_agent("router")
    type_1 = make_agent("subagente_tipo_1")
    type_2 = make_agent("subagente_tipo_2")
    workflow, _ = workflow_with([router, type_1, type_2])

    assert await workflow._child_agents("router") == {str(type_1.id): type_1}
    assert await workflow._child_agents("subagente_tipo_1") == {str(type_2.id): type_2}
    assert await workflow._child_agents("subagente_tipo_2") == {}


async def test_routing_instructions_are_added_only_when_agent_has_children():
    router = make_agent("router", routing="Elige el subagente tipo 1 adecuado")
    type_1 = make_agent("subagente_tipo_1")
    workflow, gateway = workflow_with([router, type_1])

    await workflow._generate(state(), router)
    system = gateway.generate.await_args.args[1][0]["content"]
    assert "## Agent Routing\nElige el subagente tipo 1 adecuado" in system
    assert "Agentes hijos permitidos: subagente_tipo_1-agent" in system

    # subagente_tipo_1 has no children, so routing text is not injected even if set
    leaf = make_agent("subagente_tipo_2", routing="Should not appear")
    workflow, gateway = workflow_with([leaf])
    await workflow._generate(state(), leaf)
    assert "Agent Routing" not in gateway.generate.await_args.args[1][0]["content"]
