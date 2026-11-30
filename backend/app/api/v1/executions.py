import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any
from uuid import UUID

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.agents.graph import AgentWorkflow, WorkflowError
from app.agents.state import AgentWorkflowState
from app.api.deps import get_current_user, get_db
from app.models import ExecutionRun, User
from app.schemas.execution import ApprovalRequest, ExecutionCreate, ExecutionRead

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/executions", tags=["executions"])
DB = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(get_current_user)]
EventSink = Callable[[dict[str, Any], AgentWorkflowState], Awaitable[None]]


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
        raise HTTPException(status_code=404, detail="Execution not found")
    return execution


def _event_payload(
    execution_id: UUID, event: dict[str, Any], state: AgentWorkflowState
) -> dict[str, Any]:
    payload = {"execution_id": str(execution_id), **event}
    if event["event"] == "node_completed":
        output_keys = {
            "router": "route_decision", "knowledge": "knowledge_summary",
            "architect": "architect_proposal", "developer": "developer_proposal",
        }
        payload["output"] = state[output_keys[event["node"]]]
    elif event["event"] == "approval_required":
        payload["architect_proposal"] = state["architect_proposal"]
    elif event["event"] == "workflow_completed":
        payload["output"] = {
            key: state[key] for key in
            ("route_decision", "knowledge_summary", "architect_proposal", "developer_proposal")
        }
    payload["total_tokens"] = state["total_tokens"]
    payload["total_cost"] = state["total_cost"]
    return payload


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


class ExecutionStream:
    def __init__(self, session: AsyncSession, execution_id: UUID):
        self.session = session
        self.execution_id = execution_id
        self.queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self.workflow = create_workflow(session, self.on_event)

    async def on_event(self, event: dict[str, Any], state: AgentWorkflowState) -> None:
        await self.queue.put(_event_payload(self.execution_id, event, state))

    async def _produce(self, operation: Callable[[], Awaitable[None]]) -> None:
        try:
            await operation()
        except asyncio.CancelledError:
            await _mark_failed(self.session, self.execution_id, "client_disconnected")
            raise
        except Exception as exc:
            logger.error("Execution stream failed (%s)", type(exc).__name__)
            try:
                await _mark_failed(self.session, self.execution_id, "execution_error")
            except Exception as persistence_error:
                logger.error("Could not persist execution failure (%s)", type(persistence_error).__name__)
            await self.queue.put({
                "event": "error", "execution_id": str(self.execution_id),
                "message": "Workflow execution failed",
            })
        finally:
            await self.queue.put(None)

    async def events(self, operation: Callable[[], Awaitable[None]]) -> AsyncIterator[dict[str, str]]:
        task = asyncio.create_task(self._produce(operation))
        try:
            while True:
                event = await self.queue.get()
                if event is None:
                    break
                yield {
                    "event": event["event"],
                    "data": json.dumps(event, ensure_ascii=False),
                }
        finally:
            if not task.done():
                task.cancel()
            with anyio.CancelScope(shield=True):
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    def response(self, operation: Callable[[], Awaitable[None]]) -> EventSourceResponse:
        return EventSourceResponse(
            self.events(operation), headers={"Cache-Control": "no-cache, no-transform"}
        )


@router.post(
    "/stream",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def stream_execution(payload: ExecutionCreate, user: CurrentUser, session: DB):
    execution = ExecutionRun(
        user_id=user.id, input_ticket=payload.ticket_text, workflow_type=payload.workflow_type
    )
    session.add(execution)
    await session.commit()
    execution_id = execution.id
    stream = ExecutionStream(session, execution_id)
    await stream.queue.put({"event": "execution_started", "execution_id": str(execution_id)})

    async def run() -> None:
        await stream.workflow.start(execution_id, payload.workspace_context)

    return stream.response(run)


@router.post(
    "/{execution_id}/approve",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def approve_execution(
    execution_id: UUID, payload: ApprovalRequest, user: CurrentUser, session: DB
):
    execution = await _owned_execution(session, execution_id, user.id, lock=True)
    if execution.status != "waiting_approval":
        raise HTTPException(status_code=409, detail="Execution is not awaiting approval")
    stream = ExecutionStream(session, execution_id)
    try:
        state, should_run = await stream.workflow.prepare_resume(
            execution_id, payload.approved, payload.feedback
        )
    except WorkflowError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    async def run() -> None:
        if should_run:
            await stream.workflow.run_prepared(state)
        else:
            await stream.queue.put({
                "event": "error", "execution_id": str(execution_id),
                "message": "Workflow stopped after approval was rejected",
            })

    return stream.response(run)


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


@router.get("/{execution_id}", response_model=ExecutionRead)
async def read_execution(execution_id: UUID, user: CurrentUser, session: DB):
    return await _owned_execution(session, execution_id, user.id)
