import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents.graph import AgentWorkflow, WorkflowError
from app.agents.state import AgentWorkflowState
from app.api.deps import get_current_user, get_db, require_execution_access
from app.db.session import AsyncSessionLocal
from app.domain.authorization import ResourceType, UserRole
from app.identity.workflow_access import (
    IdentityWorkflowAccess, StrictAccess, WorkflowAccessError, check_access,
    reject_identity_mode,
)
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, MCPServerConfig, User
from app.schemas.execution import ApprovalRequest, ExecutionCreate, ExecutionRead
from app.services.skill_packages import assigned_skill_instructions

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/executions", tags=["executions"],
    dependencies=[Depends(reject_identity_mode), Depends(require_execution_access)],
)
# Debe sustituir al router legacy, nunca montarse junto a él en el mismo prefijo.
identity_router = APIRouter(prefix="/executions", tags=["executions"])
DB = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
EventSink = Callable[[dict[str, Any], AgentWorkflowState], Awaitable[None]]
worker_sessions = AsyncSessionLocal
workers: set[asyncio.Task[None]] = set()


def create_workflow(session: AsyncSession, on_event: EventSink) -> AgentWorkflow:
    return AgentWorkflow(session, on_event=on_event)


async def _owned_execution(
    session: AsyncSession, execution_id: UUID, user_id: UUID, *, lock: bool = False
) -> ExecutionRun:
    query = select(ExecutionRun).where(
        ExecutionRun.id == execution_id, ExecutionRun.user_id == user_id
    )
    if lock:
        query = query.with_for_update()
    execution = await session.scalar(query.execution_options(populate_existing=True))
    if execution is None:
        # The calling endpoints document this shared 404 response.
        raise HTTPException(status_code=404, detail="Execution not found")  # NOSONAR
    return execution


async def _mark_failed(session: AsyncSession, execution_id: UUID, reason: str) -> None:
    await session.rollback()
    execution = await session.scalar(
        select(ExecutionRun).where(ExecutionRun.id == execution_id).with_for_update()
        .execution_options(populate_existing=True)
    )
    if execution is not None and execution.status == "running":
        event = {"event": "workflow_failed", "reason": reason}
        execution.status = "failed"
        execution.trace_json = [*execution.trace_json, event]
        if execution.final_output_json and "workflow_state" in execution.final_output_json:
            snapshot = dict(execution.final_output_json["workflow_state"])
            snapshot["events_log"] = execution.trace_json
            execution.final_output_json = {"workflow_state": snapshot}
        await session.commit()


async def _ignore_event(event: dict[str, Any], state: AgentWorkflowState) -> None:
    # Events are persisted by the workflow and consumed separately by the SSE reader.
    pass


async def _run_worker(
    execution_id: UUID, operation: Callable[[AgentWorkflow], Awaitable[None]],
    access: IdentityWorkflowAccess | None = None,
) -> None:
    async with worker_sessions() as session:
        try:
            workflow = create_workflow(session, _ignore_event)
            if access is not None:
                execution = await _owned_execution(session, execution_id, access.owner_id)
                access = access.for_trace(execution.trace_json)
                await access.require_trace(execution.trace_json)
                await session.rollback()
                workflow.access = access

                async def authorized_skill(skill_id: UUID) -> bool:
                    await access.require([(ResourceType.SKILL, skill_id)])
                    return True

                async def skills(agent_id: UUID) -> list[tuple[UUID, str]]:
                    await access.require([(ResourceType.AGENT, agent_id)])
                    return await assigned_skill_instructions(session, agent_id, authorized_skill)

                workflow.skill_provider = skills
            await operation(workflow)
        except asyncio.CancelledError:
            await _mark_failed(session, execution_id, "worker_shutdown")
            raise
        except Exception as exc:
            # Exception messages and tracebacks may contain provider secrets.
            logger.error("Execution stream failed (%s)", type(exc).__name__)  # NOSONAR
            try:
                await _mark_failed(session, execution_id, "execution_error")
            except Exception as persistence_error:
                logger.error("Could not persist execution failure (%s)", type(persistence_error).__name__)  # NOSONAR


def _start_worker(
    execution_id: UUID, operation: Callable[[AgentWorkflow], Awaitable[None]],
    access: IdentityWorkflowAccess | None = None,
) -> None:
    task = asyncio.create_task(_run_worker(execution_id, operation, access))
    workers.add(task)
    task.add_done_callback(_worker_done)


def _worker_done(task: asyncio.Task[None]) -> None:
    workers.discard(task)
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("Execution worker terminated unexpectedly (%s)", type(error).__name__)


async def shutdown_workers() -> None:
    pending = tuple(workers)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)


async def _events(
    session: AsyncSession, execution_id: UUID, user_id: UUID, after: int, started: bool = False,
    access: IdentityWorkflowAccess | None = None,
) -> AsyncIterator[dict[str, str]]:
    if started:
        if access is not None:
            try:
                execution = await _owned_execution(session, execution_id, user_id)
                await access.require_trace(execution.trace_json)
                await session.rollback()
            except WorkflowAccessError:
                return
        yield {
            "id": "0", "event": "execution_started",
            "data": json.dumps({"event": "execution_started", "execution_id": str(execution_id), "cursor": 0}),
        }
    cursor = after
    while True:
        execution = await _owned_execution(session, execution_id, user_id)
        trace = list(execution.trace_json)
        status = execution.status
        await session.rollback()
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
            yield {"id": str(index), "event": event["event"], "data": json.dumps(payload, ensure_ascii=False)}
            cursor = index
        if status != "running":
            if status == "failed":
                if access is not None:
                    try:
                        await access.require_trace(trace)
                    except WorkflowAccessError:
                        return
                payload = {
                    "event": "error", "execution_id": str(execution_id),
                    "cursor": cursor, "message": "Workflow execution failed",
                }
                yield {"event": "error", "data": json.dumps(payload)}
            return
        await asyncio.sleep(0.25)


def _response(
    session: AsyncSession, execution_id: UUID, user_id: UUID, after: int, started: bool = False,
    access: IdentityWorkflowAccess | None = None,
) -> EventSourceResponse:
    return EventSourceResponse(
        _events(session, execution_id, user_id, after, started, access),
        headers={"Cache-Control": "no-cache, no-transform"},
    )


@router.post(
    "/stream",
    response_class=EventSourceResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        422: {"description": "Invalid model or MCP server configuration"},
    },
)
async def stream_execution(payload: ExecutionCreate, user: CurrentUser, session: DB):
    return await _stream_execution(payload, user.id, session)


async def _stream_execution(
    payload: ExecutionCreate, user_id: UUID, session: AsyncSession,
    access: IdentityWorkflowAccess | None = None,
):
    marker = None
    if access is not None:
        resources = []
        if payload.model_id:
            resources.append((ResourceType.MODEL, payload.model_id))
        resources.extend((ResourceType.MCP, item) for item in payload.mcp_server_ids or [])
        role = await check_access(access, resources)
        marker = {"event": "identity_access_policy", "version": 1,
                  "knowledge": "global" if role == UserRole.ADMINISTRATOR else "none"}
    if payload.model_id is not None and await session.get(LLMModelConfig, payload.model_id) is None:
        raise HTTPException(status_code=422, detail="LLM model does not exist")
    if payload.mcp_server_ids:
        agents = (await session.scalars(
            select(AgentConfig).where(AgentConfig.role == "knowledge")
        )).all()
        if len(agents) != 1:
            raise HTTPException(status_code=422, detail="Knowledge agent configuration is invalid")
        if access is not None:
            await check_access(access, [(ResourceType.AGENT, agents[0].id)])
        for server_id in set(payload.mcp_server_ids):
            server = await session.get(MCPServerConfig, server_id)
            if str(server_id) not in agents[0].allowed_mcp_ids or server is None or not server.is_active:
                raise HTTPException(status_code=422, detail="MCP server is not active and authorized")
    execution = ExecutionRun(
        user_id=user_id, input_ticket=payload.ticket_text, workflow_type=payload.workflow_type
    )
    if marker is not None:
        execution.trace_json = [marker]
        access = access.for_trace(execution.trace_json)
    session.add(execution)
    await session.commit()
    execution_id = execution.id
    async def run(workflow: AgentWorkflow) -> None:
        await workflow.start(execution_id, payload.workspace_context, {
            "model_id": str(payload.model_id) if payload.model_id else None,
            "mcp_server_ids": (
                list(dict.fromkeys(str(item) for item in payload.mcp_server_ids))
                if payload.mcp_server_ids is not None else None
            ),
        })

    _start_worker(execution_id, run, access)
    return _response(session, execution_id, user_id, 0, started=True, access=access)


@router.post(
    "/{execution_id}/approve",
    response_class=EventSourceResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        404: {"description": "Execution not found"},
        409: {"description": "Execution cannot be resumed"},
    },
)
async def approve_execution(
    execution_id: UUID, payload: ApprovalRequest, user: CurrentUser, session: DB
):
    return await _approve_execution(execution_id, payload, user.id, session)


async def _approve_execution(
    execution_id: UUID, payload: ApprovalRequest, user_id: UUID, session: AsyncSession,
    access: IdentityWorkflowAccess | None = None,
):
    execution = await _owned_execution(session, execution_id, user_id, lock=True)
    if access is not None:
        try:
            access = access.for_trace(execution.trace_json)
            await access.require_trace(execution.trace_json)
        except WorkflowAccessError as exc:
            await session.rollback()
            raise HTTPException(status_code=403, detail="Operation not authorized") from exc
    if execution.status != "waiting_approval":
        raise HTTPException(status_code=409, detail="Execution is not awaiting approval")
    before = len(execution.trace_json)
    try:
        workflow = create_workflow(session, _ignore_event)
        workflow.access = access
        state, should_run = await workflow.prepare_resume(
            execution_id, payload.approved, payload.feedback
        )
    except WorkflowAccessError as exc:
        await session.rollback()
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
    except WorkflowError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    async def run(workflow: AgentWorkflow) -> None:
        await workflow.run_prepared(state)

    if should_run:
        _start_worker(execution_id, run, access)
    return _response(session, execution_id, user_id, before, access=access)


@router.get(
    "/{execution_id}/events",
    response_class=EventSourceResponse,
    responses={
        200: {"content": {"text/event-stream": {}}},
        404: {"description": "Execution not found"},
        422: {"description": "Event cursor is out of range"},
    },
)
async def observe_execution(
    execution_id: UUID, user: CurrentUser, session: DB,
    after: Annotated[int, Query(ge=0)] = 0,
):
    execution = await _owned_execution(session, execution_id, user.id)
    if after > len(execution.trace_json):
        raise HTTPException(status_code=422, detail="Event cursor is out of range")
    return _response(session, execution_id, user.id, after)


@router.get("", response_model=list[ExecutionRead])
async def list_executions(
    user: CurrentUser, session: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return (await session.scalars(
        select(ExecutionRun).where(ExecutionRun.user_id == user.id)
        .order_by(ExecutionRun.created_at.desc(), ExecutionRun.id.desc())
        .limit(limit).offset(offset)
    )).all()


@router.get(
    "/{execution_id}", response_model=ExecutionRead,
    responses={404: {"description": "Execution not found"}},
)
async def read_execution(execution_id: UUID, user: CurrentUser, session: DB):
    return await _owned_execution(session, execution_id, user.id)


@identity_router.post("/stream", response_class=EventSourceResponse)
async def identity_stream_execution(payload: ExecutionCreate, access: StrictAccess, session: DB):
    return await _stream_execution(payload, access.owner_id, session, access)


@identity_router.post("/{execution_id}/approve", response_class=EventSourceResponse)
async def identity_approve_execution(
    execution_id: UUID, payload: ApprovalRequest, access: StrictAccess, session: DB,
):
    return await _approve_execution(execution_id, payload, access.owner_id, session, access)


@identity_router.get("/{execution_id}/events", response_class=EventSourceResponse)
async def identity_observe_execution(
    execution_id: UUID, access: StrictAccess, session: DB,
    after: Annotated[int, Query(ge=0)] = 0,
):
    execution = await _owned_execution(session, execution_id, access.owner_id)
    access = await _trace_access(access, execution)
    if after > len(execution.trace_json):
        raise HTTPException(status_code=422, detail="Event cursor is out of range")
    return _response(session, execution_id, access.owner_id, after, access=access)


@identity_router.get("", response_model=list[ExecutionRead])
async def identity_list_executions(
    access: StrictAccess, session: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    visible: list[ExecutionRun] = []
    scanned = 0
    while len(visible) < offset + limit:
        batch = (await session.scalars(
            select(ExecutionRun).where(ExecutionRun.user_id == access.owner_id)
            .order_by(ExecutionRun.created_at.desc(), ExecutionRun.id.desc())
            .limit(100).offset(scanned)
        )).all()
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
    await check_access(access)
    result = []
    for execution in visible[offset:offset + limit]:
        try:
            await access.for_trace(execution.trace_json).require_trace(execution.trace_json)
        except WorkflowAccessError:
            continue
        result.append(execution)
    await check_access(access)
    return result


@identity_router.get("/{execution_id}", response_model=ExecutionRead)
async def identity_read_execution(execution_id: UUID, access: StrictAccess, session: DB):
    execution = await _owned_execution(session, execution_id, access.owner_id)
    await _trace_access(access, execution)
    return execution


async def _trace_access(
    access: IdentityWorkflowAccess, execution: ExecutionRun,
) -> IdentityWorkflowAccess:
    try:
        scoped = access.for_trace(execution.trace_json)
        await scoped.require_trace(execution.trace_json)
        return scoped
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
