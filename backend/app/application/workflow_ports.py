"""Typed contracts between the workflow use case and its adapters."""

from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID
from app.application.knowledge import CheckAccess, KnowledgeMatch
from app.domain.knowledge import KnowledgeScope

from app.application.workflow_state import AgentWorkflowState


@dataclass(frozen=True)
class WorkflowAgent:
    id: UUID
    name: str
    description: str | None
    llm_model_id: UUID | None
    prompt_id: UUID | None
    tools: list[str]
    agent_sections: dict[str, str]
    template_content: str
    requires_approval: bool
    allowed_mcp_ids: list[str]
    mcp_tools_json: dict[str, list[str]]


@dataclass(frozen=True)
class WorkflowModel:
    id: UUID
    name: str
    provider: str
    model_identifier: str
    temperature: float
    max_tokens: int
    is_available: bool


@dataclass(frozen=True)
class WorkflowPrompt:
    id: UUID
    is_active: bool
    is_draft: bool
    is_deleted: bool
    system_prompt: str
    user_prompt_template: str


@dataclass(frozen=True)
class WorkflowSkill:
    mcp_tools_json: dict[str, list[str]]


@dataclass(frozen=True)
class WorkflowMCPServer:
    id: UUID
    name: str
    transport_type: str
    command_or_url: str = field(repr=False)
    args_json: list[str] = field(repr=False)
    env_vars_json: dict[str, Any] = field(repr=False)
    enabled_tools_json: list[str]
    is_active: bool
    headers_json: dict[str, str] = field(repr=False)
    deployment_type: str


@dataclass(frozen=True)
class WorkflowExecution:
    user_id: UUID
    input_ticket: str
    workflow_type: str
    status: str
    trace_json: list[dict[str, Any]]
    final_output_json: dict[str, Any] | None


class WorkflowRepository(Protocol):
    async def agents_for_role(self, role: str) -> list[WorkflowAgent]: ...
    async def model(self, item_id: UUID) -> WorkflowModel | None: ...
    async def prompt(self, item_id: UUID) -> WorkflowPrompt | None: ...
    async def skill(self, item_id: UUID) -> WorkflowSkill | None: ...
    async def mcp_server(self, item_id: UUID) -> WorkflowMCPServer | None: ...
    async def execution(self, item_id: UUID, *, lock: bool = False) -> WorkflowExecution | None: ...
    async def save(self, state: AgentWorkflowState, status: str) -> bool: ...
    async def fail(self, item_id: UUID) -> None: ...


class WorkflowGateway(Protocol):
    async def generate(
        self, model: WorkflowModel, messages: list[dict[str, Any]],
        response_format: dict[str, Any] | None = None, tools: list[dict[str, Any]] | None = None,
        *, execution_id: UUID | None = None, role: str | None = None,
    ) -> dict[str, Any]: ...


class WorkflowKnowledge(Protocol):
    async def search_similar(self, query: str, top_k: int = 5, *,
                             scope: KnowledgeScope = KnowledgeScope(),
                             authorize: CheckAccess | None = None) -> list[KnowledgeMatch]: ...


class WorkflowMCP(Protocol):
    async def list_tools(self, server: WorkflowMCPServer) -> list[dict[str, Any]]: ...
    async def execute_tool(
        self, server: WorkflowMCPServer, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]: ...


class OutputValidationError(Exception):
    pass


class WorkflowOutputs(Protocol):
    def schema(self, role: str) -> dict[str, Any]: ...
    def validate(self, role: str, content: str) -> dict[str, Any]: ...


class WorkflowRunner(Protocol):
    async def run(self, state: AgentWorkflowState) -> AgentWorkflowState: ...
