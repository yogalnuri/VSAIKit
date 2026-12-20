"""Persistence adapter for workflow snapshots and dynamic configuration."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.workflow_ports import (
    WorkflowAgent, WorkflowExecution, WorkflowMCPServer, WorkflowPrompt, WorkflowSkill,
)
from app.application.workflow_state import AgentWorkflowState
from app.models import AgentConfig, ExecutionRun, MCPServerConfig, PromptTemplate, SkillPackage
from app.models.project import Project, ProjectAgent, ProjectAgentMCP, ProjectAgentParent, ProjectMCP


class SqlAlchemyWorkflowRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def agents_for_role(self, role: str, project_id: UUID) -> list[WorkflowAgent]:
        return await self._agents(
            select(AgentConfig).join(
                ProjectAgent, ProjectAgent.agent_id == AgentConfig.id,
            ).where(ProjectAgent.project_id == project_id, AgentConfig.role == role),
            project_id,
        )

    async def child_agents(self, parent_id: UUID, project_id: UUID) -> list[WorkflowAgent]:
        return await self._agents(
            select(AgentConfig).join(
                ProjectAgentParent,
                (ProjectAgentParent.agent_id == AgentConfig.id)
                & (ProjectAgentParent.project_id == project_id),
            ).where(ProjectAgentParent.parent_agent_id == parent_id),
            project_id,
        )

    async def _agents(self, query, project_id: UUID) -> list[WorkflowAgent]:
        rows = (await self._session.scalars(
            query.where(AgentConfig.is_draft.is_(False), AgentConfig.deleted_at.is_(None))
            .order_by(AgentConfig.name)
            .execution_options(populate_existing=True)
        )).all()
        project_rows = (await self._session.scalars(
            select(ProjectMCP).where(ProjectMCP.project_id == project_id)
        )).all()
        project_tools = {
            str(item.server_id): list(item.tools_json or [])
            for item in project_rows
        }
        project = await self._session.get(Project, project_id, populate_existing=True)
        if project is None or project.is_draft:
            return []
        project_agents = (await self._session.scalars(
            select(ProjectAgent).where(ProjectAgent.project_id == project_id)
        )).all()
        overrides = {item.agent_id: item.prompt_id for item in project_agents}
        result = []
        for agent in rows:
            assignment_rows = (await self._session.scalars(
                select(ProjectAgentMCP).where(
                    ProjectAgentMCP.project_id == project_id,
                    ProjectAgentMCP.agent_id == agent.id,
                )
            )).all()
            additions = {
                str(item.server_id): list(item.tools_json or [])
                for item in assignment_rows
            }
            mcp_tools = {
                key: list(dict.fromkeys([*project_tools.get(key, []), *additions.get(key, [])]))
                for key in dict.fromkeys([*project_tools, *additions])
            }
            result.append(WorkflowAgent(
                agent.id, agent.name, agent.description, overrides.get(agent.id) or agent.prompt_id, list(agent.tools or []),
                dict(agent.agent_sections or {}), agent.template_content, agent.requires_approval,
                list(mcp_tools), mcp_tools, agent.routing_instructions, agent.role, project.system_prompt_id,
            ))
        return result

    async def prompt(self, item_id: UUID) -> WorkflowPrompt | None:
        prompt = await self._session.get(PromptTemplate, item_id, populate_existing=True)
        if prompt is None:
            return None
        return WorkflowPrompt(
            prompt.id, prompt.is_active, prompt.is_draft, prompt.deleted_at is not None,
            prompt.system_prompt, prompt.user_prompt_template, prompt.prompt_type,
        )

    async def skill(self, item_id: UUID) -> WorkflowSkill | None:
        skill = await self._session.get(SkillPackage, item_id, populate_existing=True)
        return None if skill is None or skill.is_draft or skill.deleted_at or not skill.is_active else WorkflowSkill(dict(skill.mcp_tools_json))

    async def mcp_server(self, item_id: UUID) -> WorkflowMCPServer | None:
        server = await self._session.get(MCPServerConfig, item_id, populate_existing=True)
        if server is None:
            return None
        return WorkflowMCPServer(
            server.id, server.name, server.transport_type, server.command_or_url,
            list(server.args_json), dict(server.env_vars_json), list(server.enabled_tools_json),
            server.is_active and not server.is_draft, dict(server.headers_json), server.deployment_type,
        )

    async def execution(self, item_id: UUID, *, lock: bool = False) -> WorkflowExecution | None:
        query = select(ExecutionRun).where(ExecutionRun.id == item_id)
        if lock:
            query = query.with_for_update()
        execution = await self._session.scalar(query.execution_options(populate_existing=True))
        if execution is None:
            return None
        return WorkflowExecution(
            execution.user_id, execution.project_id, execution.input_ticket, execution.workflow_type, execution.status,
            execution.trace_json, execution.final_output_json,
        )

    async def save(self, state: AgentWorkflowState, status: str) -> bool:
        execution = await self._session.get(ExecutionRun, UUID(state["execution_id"]))
        if execution is None:
            return False
        execution.status = status
        execution.trace_json = state["events_log"]
        execution.total_tokens = state["total_tokens"]
        execution.estimated_cost_usd = state["total_cost"]
        execution.final_output_json = {"workflow_state": state}
        await self._session.commit()
        return True

    async def fail(self, item_id: UUID) -> None:
        await self._session.rollback()
        execution = await self._session.get(ExecutionRun, item_id)
        if execution is not None:
            execution.status = "failed"
            execution.trace_json = [*execution.trace_json, {"event": "workflow_failed"}]
            if execution.final_output_json and "workflow_state" in execution.final_output_json:
                snapshot = dict(execution.final_output_json["workflow_state"])
                snapshot["events_log"] = execution.trace_json
                execution.final_output_json = {"workflow_state": snapshot}
            await self._session.commit()
