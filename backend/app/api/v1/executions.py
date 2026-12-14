import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents.graph import AgentWorkflow, WorkflowError
from app.agents.state import AgentWorkflowState
from app.api.deps import get_current_user, get_db, require_execution_access
from app.application.executions import (
    Execution, ExecutionAccess, ExecutionConflict, ExecutionInput, ExecutionInvalid, ExecutionNotFound,
    prepare_worker_access, stream_events, validate_cursor,
)
from app.application.llm import LLMRoute
from app.composition import execution_repository, execution_service
from app.db.session import AsyncSessionLocal
from app.identity.workflow_access import (
    IdentityWorkflowAccess, StrictAccess, WorkflowAccessError,
    reject_identity_mode,
)
from app.models import User
from app.schemas.execution import ApprovalRequest, ExecutionCreate, ExecutionModel, ExecutionRead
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


def _route(model: ExecutionModel | None) -> LLMRoute | None:
    if model is None:
        return None
    return LLMRoute(model.provider, model.model_identifier, model.temperature, model.max_tokens)


def create_workflow(session: AsyncSession, on_event: EventSink) -> AgentWorkflow:
    return AgentWorkflow(session, on_event=on_event)


async def _owned_execution(
    session: AsyncSession, execution_id: UUID, user_id: UUID, *, lock: bool = False
) -> Execution:
    try:
        return await execution_service(session).owned(execution_id, user_id, lock=lock)
    except ExecutionNotFound as exc:
        # The calling endpoints document this shared 404 response.
        raise HTTPException(status_code=404, detail=str(exc)) from exc  # NOSONAR


async def _mark_failed(session: AsyncSession, execution_id: UUID, reason: str) -> None:
    await execution_repository(session).mark_failed(execution_id, reason)


async def _ignore_event(event: dict[str, Any], state: AgentWorkflowState) -> None:
    # Events are persisted by the workflow and consumed separately by the SSE reader.
    pass


async def _run_worker(
    execution_id: UUID, operation: Callable[[AgentWorkflow], Awaitable[None]],
    access: ExecutionAccess | None = None,
) -> None:
    async with worker_sessions() as session:
        try:
            workflow = create_workflow(session, _ignore_event)
            if access is not None:
                async def read() -> Execution:
                    return await _owned_execution(session, execution_id, access.owner_id)

                async def assigned_skills(
                    agent_id: UUID, authorize: Callable[[UUID], Awaitable[bool]]
                ) -> list[tuple[UUID, str]]:
                    return await assigned_skill_instructions(session, agent_id, authorize)

                scoped, skills = await prepare_worker_access(access, read, session.rollback, assigned_skills)
                workflow.access = scoped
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
    access: ExecutionAccess | None = None,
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
    access: ExecutionAccess | None = None,
) -> AsyncIterator[dict[str, str]]:
    async def read() -> Execution:
        return await _owned_execution(session, execution_id, user_id)

    async for event in stream_events(read, session.rollback, execution_id, after, started, access):
        response = {"event": event.event, "data": json.dumps(event.data, ensure_ascii=False)}
        if event.id is not None:
            response["id"] = event.id
        yield response


def _response(
    session: AsyncSession, execution_id: UUID, user_id: UUID, after: int, started: bool = False,
    access: ExecutionAccess | None = None,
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
        409: {"description": "Project agents run on the client, not on the backend"},
    },
)
async def stream_execution(payload: ExecutionCreate, user: CurrentUser, session: DB):
    return await _stream_execution(payload, user.id, session)


async def _stream_execution(
    payload: ExecutionCreate, user_id: UUID, session: AsyncSession,
    access: ExecutionAccess | None = None,
):
    data = ExecutionInput(
        payload.ticket_text, payload.workflow_type, payload.workspace_context,
        _route(payload.model), payload.mcp_server_ids, payload.project_id,
    )
    try:
        prepared = await execution_service(session).start(data, user_id, access)
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
    except ExecutionInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ExecutionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    execution_id = prepared.execution_id
    access = prepared.access

    async def run(workflow: AgentWorkflow) -> None:
        await workflow.start(execution_id, data.workspace_context, prepared.options)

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
    access: ExecutionAccess | None = None,
):
    try:
        prepared = await execution_service(session).approve(
            execution_id, user_id, payload.approved, payload.feedback,
            lambda: create_workflow(session, _ignore_event), access,
        )
    except ExecutionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
    except (WorkflowError, ExecutionConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    async def run(workflow: AgentWorkflow) -> None:
        await workflow.run_prepared(prepared.state)

    if prepared.should_run:
        _start_worker(execution_id, run, prepared.access)
    return _response(session, execution_id, user_id, prepared.cursor, access=prepared.access)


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
    try:
        validate_cursor(execution, after)
    except ExecutionInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _response(session, execution_id, user.id, after)


@router.get("", response_model=list[ExecutionRead])
async def list_executions(
    user: CurrentUser, session: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return await execution_service(session).list(user.id, limit, offset)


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
    try:
        validate_cursor(execution, after)
    except ExecutionInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _response(session, execution_id, access.owner_id, after, access=access)


@identity_router.get("", response_model=list[ExecutionRead])
async def identity_list_executions(
    access: StrictAccess, session: DB,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    try:
        return await execution_service(session).visible(access, limit, offset)
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc


@identity_router.get("/{execution_id}", response_model=ExecutionRead)
async def identity_read_execution(execution_id: UUID, access: StrictAccess, session: DB):
    execution = await _owned_execution(session, execution_id, access.owner_id)
    await _trace_access(access, execution)
    return execution


async def _trace_access(
    access: IdentityWorkflowAccess, execution: Execution,
) -> IdentityWorkflowAccess:
    try:
        scoped = access.for_trace(execution.trace_json)
        await scoped.require_trace(execution.trace_json)
        return scoped
    except WorkflowAccessError as exc:
        raise HTTPException(status_code=403, detail="Operation not authorized") from exc
