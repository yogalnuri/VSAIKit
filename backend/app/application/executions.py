"""Execution lifecycle, access checks and event replay use cases."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from app.application.llm import LLMRoute
from app.application.workflow import WorkflowError
from app.application.workflow_state import AgentWorkflowState
from app.domain.authorization import ResourceType, UserRole
from app.domain.execution_policy import WorkflowAccessError


@dataclass(frozen=True)
class Execution:
    id: UUID
    user_id: UUID
    input_ticket: str
    workflow_type: str
    status: str
    trace_json: list[dict[str, Any]]
    final_output_json: dict[str, Any] | None
    total_tokens: int
    estimated_cost_usd: float
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class ExecutionInput:
    ticket_text: str
    workflow_type: str
    workspace_context: dict[str, Any]
    model: LLMRoute | None
    mcp_server_ids: list[UUID] | None
    project_id: UUID | None = None


@dataclass(frozen=True)
class ExecutableAgent:
    id: UUID
    allowed_mcp_ids: list[str]


class ExecutionNotFound(Exception):
    pass


class ExecutionInvalid(Exception):
    pass


class ExecutionConflict(Exception):
    pass


class ExecutionRepository(Protocol):
    async def owned(self, execution_id: UUID, owner_id: UUID, *, lock: bool = False) -> Execution | None: ...
    async def list_owned(self, owner_id: UUID, limit: int, offset: int) -> list[Execution]: ...
    async def project_execution_target(self, project_id: UUID) -> str | None: ...
    async def executable_agents(self) -> list[ExecutableAgent]: ...
    async def mcp_active(self, server_id: UUID) -> bool: ...
    async def create(self, owner_id: UUID, data: ExecutionInput, trace: list[dict[str, Any]]) -> UUID: ...
    async def rollback(self) -> None: ...


class ExecutionAccess(Protocol):
    @property
    def owner_id(self) -> UUID: ...
    def for_trace(self, trace: list[dict[str, Any]]) -> ExecutionAccess: ...
    async def require(self, resources: Iterable[tuple[ResourceType, UUID]]) -> UserRole: ...
    async def require_trace(self, trace: list[dict[str, Any]]) -> None: ...
    async def require_project(self, project_id: UUID, agent_id: UUID | None = None) -> None: ...


class ResumableWorkflow(Protocol):
    access: Any
    async def prepare_resume(
        self, execution_id: UUID, approved: bool, feedback: str | None = None
    ) -> tuple[AgentWorkflowState, bool]: ...


@dataclass(frozen=True)
class PreparedStart:
    execution_id: UUID
    options: dict[str, Any]
    access: ExecutionAccess | None


@dataclass(frozen=True)
class PreparedApproval:
    state: AgentWorkflowState
    should_run: bool
    cursor: int
    access: ExecutionAccess | None


class ExecutionService:
    def __init__(self, repository: ExecutionRepository):
        self._repository = repository

    async def owned(self, execution_id: UUID, owner_id: UUID, *, lock: bool = False) -> Execution:
        execution = await self._repository.owned(execution_id, owner_id, lock=lock)
        if execution is None:
            raise ExecutionNotFound("Execution not found")
        return execution

    async def start(
        self, data: ExecutionInput, owner_id: UUID, access: ExecutionAccess | None = None
    ) -> PreparedStart:
        marker = None
        if data.project_id is not None and access is None:
            raise ExecutionInvalid("Project execution requires identity authorization")
        if access is not None:
            resources = []
            resources.extend((ResourceType.MCP, item) for item in data.mcp_server_ids or [])
            role = await access.require(resources)
            marker = {"event": "identity_access_policy", "version": 1,
                      "knowledge": "global" if role == UserRole.ADMINISTRATOR else "none"}
            if data.project_id is not None:
                await access.require_project(data.project_id)
                marker = {"event": "identity_access_policy", "version": 2,
                          "knowledge": "project", "project_id": str(data.project_id)}
        if data.project_id is not None:
            target = await self._repository.project_execution_target(data.project_id)
            if target != "backend":
                raise ExecutionConflict("El proyecto se ejecuta en el cliente; el backend solo orquesta")
        if data.mcp_server_ids:
            agents = await self._repository.executable_agents()
            allowed_mcp = {server for agent in agents for server in agent.allowed_mcp_ids}
            if access is not None:
                await access.require([(ResourceType.AGENT, agent.id) for agent in agents])
            for server_id in set(data.mcp_server_ids):
                active = await self._repository.mcp_active(server_id)
                if str(server_id) not in allowed_mcp or not active:
                    raise ExecutionInvalid("MCP server is not active and authorized")
        trace = [marker] if marker is not None else []
        if access is not None and marker is not None:
            access = access.for_trace(trace)
        execution_id = await self._repository.create(owner_id, data, trace)
        options = {
            "project_id": str(data.project_id) if data.project_id else None,
            "model": (
                {
                    "provider": data.model.provider,
                    "model_identifier": data.model.model_identifier,
                    "temperature": data.model.temperature,
                    "max_tokens": data.model.max_tokens,
                }
                if data.model is not None else None
            ),
            "mcp_server_ids": (
                list(dict.fromkeys(str(item) for item in data.mcp_server_ids))
                if data.mcp_server_ids is not None else None
            ),
        }
        return PreparedStart(execution_id, options, access)

    async def approve(
        self, execution_id: UUID, owner_id: UUID, approved: bool, feedback: str | None,
        workflow_factory: Callable[[], ResumableWorkflow], access: ExecutionAccess | None = None,
    ) -> PreparedApproval:
        execution = await self.owned(execution_id, owner_id, lock=True)
        if access is not None:
            try:
                access = access.for_trace(execution.trace_json)
                await access.require_trace(execution.trace_json)
            except WorkflowAccessError:
                await self._repository.rollback()
                raise
        if execution.status != "waiting_approval":
            raise ExecutionConflict("Execution is not awaiting approval")
        before = len(execution.trace_json)
        try:
            workflow = workflow_factory()
            workflow.access = access
            state, should_run = await workflow.prepare_resume(execution_id, approved, feedback)
        except (WorkflowAccessError, WorkflowError):
            await self._repository.rollback()
            raise
        return PreparedApproval(state, should_run, before, access)

    async def list(self, owner_id: UUID, limit: int, offset: int) -> list[Execution]:
        return await self._repository.list_owned(owner_id, limit, offset)

    async def visible(self, access: ExecutionAccess, limit: int, offset: int) -> list[Execution]:
        visible: list[Execution] = []
        scanned = 0
        while len(visible) < offset + limit:
            batch = await self._repository.list_owned(access.owner_id, 100, scanned)
            if not batch:
                break
            scanned += len(batch)
            for execution in batch:
                try:
                    scoped = access.for_trace(execution.trace_json)
                    await scoped.require_trace(execution.trace_json)
                except WorkflowAccessError:
                    continue
                visible.append(execution)
                if len(visible) == offset + limit:
                    break
        await access.require([])
        result = []
        for execution in visible[offset:offset + limit]:
            try:
                await access.for_trace(execution.trace_json).require_trace(execution.trace_json)
            except WorkflowAccessError:
                continue
            result.append(execution)
        await access.require([])
        return result


def validate_cursor(execution: Execution, after: int) -> None:
    if after > len(execution.trace_json):
        raise ExecutionInvalid("Event cursor is out of range")


def failure_update(
    execution: Execution, reason: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None] | None:
    if execution.status != "running":
        return None
    trace = [*execution.trace_json, {"event": "workflow_failed", "reason": reason}]
    output = execution.final_output_json
    if output and "workflow_state" in output:
        snapshot = dict(output["workflow_state"])
        snapshot["events_log"] = trace
        output = {"workflow_state": snapshot}
    return trace, output


@dataclass(frozen=True)
class StreamEvent:
    event: str
    data: dict[str, Any]
    id: str | None = None


async def prepare_worker_access(
    access: ExecutionAccess,
    read: Callable[[], Awaitable[Execution]],
    release: Callable[[], Awaitable[None]],
    assigned_skills: Callable[
        [UUID, Callable[[UUID], Awaitable[bool]]], Awaitable[list[tuple[UUID, str]]]
    ],
) -> tuple[ExecutionAccess, Callable[[UUID], Awaitable[list[tuple[UUID, str]]]]]:
    execution = await read()
    scoped = access.for_trace(execution.trace_json)
    await scoped.require_trace(execution.trace_json)
    await release()

    async def authorized_skill(skill_id: UUID) -> bool:
        await scoped.require([(ResourceType.SKILL, skill_id)])
        return True

    async def skills(agent_id: UUID) -> list[tuple[UUID, str]]:
        await scoped.require([(ResourceType.AGENT, agent_id)])
        return await assigned_skills(agent_id, authorized_skill)

    return scoped, skills


async def stream_events(
    read: Callable[[], Awaitable[Execution]], release: Callable[[], Awaitable[None]],
    execution_id: UUID, after: int, started: bool, access: ExecutionAccess | None,
) -> AsyncIterator[StreamEvent]:
    if started:
        if access is not None:
            try:
                execution = await read()
                await access.require_trace(execution.trace_json)
                await release()
            except WorkflowAccessError:
                return
        yield StreamEvent("execution_started", {
            "event": "execution_started", "execution_id": str(execution_id), "cursor": 0,
        }, "0")
    cursor = after
    while True:
        execution = await read()
        trace, status = list(execution.trace_json), execution.status
        await release()
        if access is not None:
            try:
                await access.require_trace(trace)
            except WorkflowAccessError:
                return
        for index, event in enumerate(trace[cursor:], start=cursor + 1):
            if access is not None:
                try:
                    await access.require_trace(trace)
                except WorkflowAccessError:
                    return
            payload = {"execution_id": str(execution_id), **event, "cursor": index}
            yield StreamEvent(event["event"], payload, str(index))
            cursor = index
        if status != "running":
            if status == "failed":
                if access is not None:
                    try:
                        await access.require_trace(trace)
                    except WorkflowAccessError:
                        return
                yield StreamEvent("error", {
                    "event": "error", "execution_id": str(execution_id),
                    "cursor": cursor, "message": "Workflow execution failed",
                })
            return
        await asyncio.sleep(0.25)
