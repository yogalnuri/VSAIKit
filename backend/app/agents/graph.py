"""Compatibility constructor for the framework-independent workflow use case."""

from collections.abc import Awaitable, Callable
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.workflow import AgentWorkflow as WorkflowUseCase
from app.application.workflow import WorkflowError as WorkflowError
from app.application.workflow import _render_template as _render_template
from app.application.workflow_ports import WorkflowGateway, WorkflowKnowledge, WorkflowMCP
from app.application.workflow_state import AgentWorkflowState
from app.composition import workflow_components
from app.domain.authorization import WorkflowAccess


class AgentWorkflow(WorkflowUseCase):
    def __init__(
        self, session: AsyncSession, gateway: WorkflowGateway | None = None,
        rag: WorkflowKnowledge | None = None, mcp: WorkflowMCP | None = None,
        on_event: Callable[[dict[str, Any], AgentWorkflowState], Awaitable[None]] | None = None,
        skill_provider: Callable[[UUID], Awaitable[list[tuple[UUID, str]]]] | None = None,
        access: WorkflowAccess | None = None,
    ):
        repository, gateway, rag, mcp, outputs, runner = workflow_components(session, gateway, rag, mcp)
        super().__init__(
            repository, gateway, rag, mcp, outputs, runner, on_event, skill_provider, access,
            clock=lambda: perf_counter(),
        )
