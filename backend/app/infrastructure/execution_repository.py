"""SQL-backed execution persistence and selection."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.executions import Execution, ExecutionInput, ExecutableAgent, failure_update
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, MCPServerConfig
from app.models.project import Project


def _snapshot(item: ExecutionRun) -> Execution:
    return Execution(
        item.id, item.user_id, item.input_ticket, item.workflow_type, item.status, list(item.trace_json),
        item.final_output_json, item.total_tokens, item.estimated_cost_usd, item.created_at, item.updated_at,
    )


class SqlAlchemyExecutionRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def owned(self, execution_id: UUID, owner_id: UUID, *, lock: bool = False) -> Execution | None:
        query = select(ExecutionRun).where(ExecutionRun.id == execution_id, ExecutionRun.user_id == owner_id)
        if lock:
            query = query.with_for_update()
        execution = await self._session.scalar(query.execution_options(populate_existing=True))
        return None if execution is None else _snapshot(execution)

    async def list_owned(self, owner_id: UUID, limit: int, offset: int) -> list[Execution]:
        executions = (await self._session.scalars(
            select(ExecutionRun).where(ExecutionRun.user_id == owner_id)
            .order_by(ExecutionRun.created_at.desc(), ExecutionRun.id.desc()).limit(limit).offset(offset)
        )).all()
        return [_snapshot(item) for item in executions]

    async def model_exists(self, model_id: UUID) -> bool:
        return await self._session.get(LLMModelConfig, model_id) is not None

    async def project_execution_target(self, project_id: UUID) -> str | None:
        return await self._session.scalar(select(Project.execution_target).where(
            Project.id == project_id, Project.is_draft.is_(False)))

    async def executable_agents(self) -> list[ExecutableAgent]:
        agents = (await self._session.scalars(
            select(AgentConfig).where(AgentConfig.is_draft.is_(False), AgentConfig.deleted_at.is_(None))
        )).all()
        return [ExecutableAgent(agent.id, list(agent.allowed_mcp_ids)) for agent in agents]

    async def mcp_active(self, server_id: UUID) -> bool:
        server = await self._session.get(MCPServerConfig, server_id)
        return server is not None and server.is_active and not server.is_draft

    async def create(self, owner_id: UUID, data: ExecutionInput, trace: list[dict]) -> UUID:
        execution = ExecutionRun(
            user_id=owner_id, project_id=data.project_id, input_ticket=data.ticket_text,
            workflow_type=data.workflow_type, trace_json=trace,
        )
        self._session.add(execution)
        await self._session.commit()
        return execution.id

    async def rollback(self) -> None:
        await self._session.rollback()

    async def mark_failed(self, execution_id: UUID, reason: str) -> None:
        await self._session.rollback()
        execution = await self._session.scalar(
            select(ExecutionRun).where(ExecutionRun.id == execution_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        if execution is not None:
            update = failure_update(_snapshot(execution), reason)
            if update is not None:
                execution.trace_json, execution.final_output_json = update
                execution.status = "failed"
                await self._session.commit()
