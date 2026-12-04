import json
import logging
from collections.abc import Awaitable, Callable
from string import Formatter
from time import perf_counter
from typing import Any, Literal
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.state import AgentWorkflowState
from app.domain.authorization import ResourceType, WorkflowAccess
from app.models import AgentConfig, ExecutionRun, LLMModelConfig, MCPServerConfig, PromptTemplate
from app.schemas.agent_outputs import ArchitectOutput, DeveloperOutput, RouterOutput
from app.services.llm_gateway import LLMGateway
from app.services.mcp_manager import MCPManager
from app.services.rag_service import RAGService

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    pass


def _render_template(template: str, values: dict[str, str]) -> str:
    for _, field, spec, conversion in Formatter().parse(template):
        if field is not None and (field not in values or spec or conversion):
            raise WorkflowError(f"Unsupported prompt template field: {field}")
    return template.format_map(values)


class AgentWorkflow:
    def __init__(
        self,
        session: AsyncSession,
        gateway: LLMGateway | None = None,
        rag: RAGService | None = None,
        mcp: MCPManager | None = None,
        on_event: Callable[[dict[str, Any], AgentWorkflowState], Awaitable[None]] | None = None,
        skill_provider: Callable[[UUID], Awaitable[list[tuple[UUID, str]]]] | None = None,
        access: WorkflowAccess | None = None,
    ):
        self.session = session
        self.gateway = gateway or LLMGateway()
        self.rag = rag or RAGService(session)
        self.mcp = mcp or MCPManager()
        self.on_event = on_event
        self.skill_provider = skill_provider
        self.access = access
        builder = StateGraph(AgentWorkflowState)
        for name in ("router_gate", "router", "knowledge_gate", "knowledge", "architect", "human_review",
                     "developer_gate", "developer", "complete"):
            builder.add_node(name, getattr(self, f"_{name}"))
        builder.add_conditional_edges(START, lambda state: state["entry_node"], {
            "router_gate": "router_gate", "router": "router",
            "knowledge": "knowledge", "architect": "architect",
            "developer_gate": "developer_gate", "developer": "developer",
        })
        builder.add_conditional_edges("router_gate", self._gate_route, {
            "review": "human_review", "continue": "router",
        })
        builder.add_edge("router", "knowledge_gate")
        builder.add_conditional_edges("knowledge_gate", self._gate_route, {
            "review": "human_review", "continue": "knowledge",
        })
        builder.add_conditional_edges("knowledge", self._after_knowledge, {
            "complete": "complete", "architect": "architect",
        })
        builder.add_conditional_edges("architect", self._gate_route, {
            "review": "human_review", "continue": "developer_gate",
        })
        builder.add_conditional_edges("developer_gate", self._gate_route, {
            "review": "human_review", "continue": "developer",
        })
        builder.add_edge("human_review", END)
        builder.add_edge("developer", "complete")
        builder.add_edge("complete", END)
        self.graph = builder.compile()

    async def _check_trace(self, trace: list[dict[str, Any]]) -> None:
        if self.access:
            require_trace = getattr(self.access, "require_trace", None)
            if require_trace is not None:
                await require_trace(trace)

    async def _record_resources(
        self, state: AgentWorkflowState, resources: list[tuple[ResourceType, UUID]]
    ) -> AgentWorkflowState:
        if self.access and getattr(self.access, "require_trace", None) is not None:
            await self._check_trace(state["events_log"])
            await self.access.require(resources)
            state = await self._save(state, "running", {
                "event": "identity_resource_access",
                "resources": [{"type": kind.value, "id": str(item)} for kind, item in resources],
            })
        return state

    @staticmethod
    def _gate_route(state: AgentWorkflowState) -> Literal["review", "continue"]:
        return "review" if state["pending_role"] else "continue"

    @staticmethod
    def _after_knowledge(state: AgentWorkflowState) -> Literal["complete", "architect"]:
        if state["route_decision"] is None:
            raise WorkflowError("Router decision is missing")
        return "complete" if state["route_decision"]["ticket_type"] == "CONSULTA" else "architect"

    async def _configuration(
        self, role: str
    ) -> tuple[AgentConfig, LLMModelConfig, PromptTemplate]:
        agents = (await self.session.scalars(
            select(AgentConfig).where(AgentConfig.role == role)
            .execution_options(populate_existing=True)
        )).all()
        if len(agents) != 1:
            raise WorkflowError(f"Expected exactly one agent for role {role}")
        agent = agents[0]
        model = await self.session.get(LLMModelConfig, agent.llm_model_id, populate_existing=True)
        prompt = await self.session.get(PromptTemplate, agent.prompt_id, populate_existing=True)
        if model is None or prompt is None or not prompt.is_active:
            raise WorkflowError(f"Missing model or active prompt for role {role}")
        if self.access:
            await self.access.require([
                (ResourceType.AGENT, agent.id),
                (ResourceType.MODEL, model.id),
                (ResourceType.PROMPT, prompt.id),
            ])
        return agent, model, prompt

    async def _save(
        self, state: AgentWorkflowState, status: str, event: dict[str, Any]
    ) -> AgentWorkflowState:
        await self._check_trace(state["events_log"])
        event = dict(event)
        if event["event"] == "node_completed":
            output_keys = {
                "router": "route_decision", "knowledge": "knowledge_summary",
                "architect": "architect_proposal", "developer": "developer_proposal",
            }
            event["output"] = state[output_keys[event["node"]]]
        elif event["event"] == "approval_required":
            event["architect_proposal"] = state["architect_proposal"]
        elif event["event"] == "workflow_completed":
            event["output"] = {
                key: state[key] for key in
                ("route_decision", "knowledge_summary", "architect_proposal", "developer_proposal")
            }
        event["total_tokens"] = state["total_tokens"]
        event["total_cost"] = state["total_cost"]
        updated = dict(state)
        updated["events_log"] = [*state["events_log"], event]
        execution = await self.session.get(ExecutionRun, UUID(state["execution_id"]))
        if execution is None:
            raise WorkflowError("Execution not found")
        execution.status = status
        execution.trace_json = updated["events_log"]
        execution.total_tokens = updated["total_tokens"]
        execution.estimated_cost_usd = updated["total_cost"]
        execution.final_output_json = {"workflow_state": updated}
        await self.session.commit()
        if self.on_event is not None:
            await self.on_event(event, updated)
        return updated

    async def start(
        self, execution_id: UUID, workspace_context: dict[str, Any] | None = None,
        run_options: dict[str, Any] | None = None,
    ) -> AgentWorkflowState:
        execution = await self.session.scalar(
            select(ExecutionRun).where(ExecutionRun.id == execution_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        if execution is None:
            raise WorkflowError("Execution not found")
        if self.access:
            await self._check_trace(execution.trace_json)
            await self.access.require([])
            if getattr(self.access, "owner_id", execution.user_id) != execution.user_id:
                raise WorkflowError("Execution owner mismatch")
        if execution.status != "running" or execution.final_output_json is not None:
            raise WorkflowError("Execution has already started")
        if not execution.input_ticket.strip():
            raise WorkflowError("Ticket must not be empty")
        state: AgentWorkflowState = {
            "execution_id": str(execution_id), "ticket_text": execution.input_ticket,
            "workspace_context": workspace_context or {}, "route_decision": None,
            "knowledge_summary": None, "architect_proposal": None, "developer_proposal": None,
            "approval_status": None, "human_feedback": None,
            "events_log": list(execution.trace_json) if self.access else [],
            "total_tokens": 0, "total_cost": 0.0, "entry_node": "router_gate", "pending_role": None,
            "run_options": {**(run_options or {}), "workflow_type": execution.workflow_type},
        }
        state = await self._save(state, "running", {"event": "workflow_started"})
        return await self._invoke(state)

    async def resume(
        self, execution_id: UUID, approved: bool, feedback: str | None = None
    ) -> AgentWorkflowState:
        state, should_run = await self.prepare_resume(execution_id, approved, feedback)
        if should_run:
            return await self._invoke(state)
        return state

    async def prepare_resume(
        self, execution_id: UUID, approved: bool, feedback: str | None = None
    ) -> tuple[AgentWorkflowState, bool]:
        if not isinstance(approved, bool):
            raise WorkflowError("Approval must be a boolean")
        execution = await self.session.scalar(
            select(ExecutionRun).where(ExecutionRun.id == execution_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        if execution is None or execution.status != "waiting_approval" or not execution.final_output_json:
            raise WorkflowError("Execution is not awaiting approval")
        if self.access:
            await self._check_trace(execution.trace_json)
            await self.access.require([])
            if getattr(self.access, "owner_id", execution.user_id) != execution.user_id:
                raise WorkflowError("Execution owner mismatch")
        state: AgentWorkflowState = execution.final_output_json["workflow_state"]
        if self.access and state.get("events_log") != execution.trace_json:
            raise WorkflowError("Execution trace does not match the saved state")
        pending = state["pending_role"]
        if pending not in ("router", "knowledge", "architect", "developer"):
            raise WorkflowError("Execution has invalid approval state")
        if self.access:
            options = state.get("run_options", {})
            try:
                selected_resources = []
                if options.get("model_id") is not None:
                    selected_resources.append((ResourceType.MODEL, UUID(options["model_id"])))
                selected_resources.extend(
                    (ResourceType.MCP, UUID(item)) for item in options.get("mcp_server_ids") or []
                )
            except (TypeError, ValueError, AttributeError) as exc:
                raise WorkflowError("Invalid execution resource selection") from exc
            await self.access.require(selected_resources)
            await self._configuration(pending)
        state["approval_status"] = "approved" if approved else "rejected"
        state["human_feedback"] = feedback
        state["pending_role"] = None
        if approved:
            state["entry_node"] = "developer_gate" if pending == "architect" else pending
        elif pending in ("router", "knowledge"):
            state = await self._save(state, "failed", {
                "event": "approval_rejected", "role": pending, "feedback": feedback,
            })
            return state, False
        else:
            state["entry_node"] = "architect"
        state = await self._save(
            state, "running", {"event": "approval_approved" if approved else "approval_rejected",
                               "role": pending, "feedback": feedback}
        )
        return state, True

    async def run_prepared(self, state: AgentWorkflowState) -> AgentWorkflowState:
        return await self._invoke(state)

    async def _invoke(self, state: AgentWorkflowState) -> AgentWorkflowState:
        try:
            return await self.graph.ainvoke(state)
        except Exception as exc:
            # Provider exceptions may contain credentials or prompt data.
            logger.error("Agent workflow failed (%s)", type(exc).__name__)  # NOSONAR
            await self.session.rollback()
            execution = await self.session.get(ExecutionRun, UUID(state["execution_id"]))
            if execution is not None:
                execution.status = "failed"
                execution.trace_json = [*execution.trace_json, {"event": "workflow_failed"}]
                if execution.final_output_json and "workflow_state" in execution.final_output_json:
                    snapshot = dict(execution.final_output_json["workflow_state"])
                    snapshot["events_log"] = execution.trace_json
                    execution.final_output_json = {"workflow_state": snapshot}
                await self.session.commit()
            raise

    async def _generate(
        self, state: AgentWorkflowState, role: str, output: type[BaseModel] | None = None,
        messages: list[dict[str, Any]] | None = None, tools: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], AgentWorkflowState]:
        agent, model, prompt = await self._configuration(role)
        model_id = state.get("run_options", {}).get("model_id")
        if model_id is not None:
            selected = await self.session.get(LLMModelConfig, UUID(model_id), populate_existing=True)
            if selected is None:
                raise WorkflowError("Selected execution model no longer exists")
            model = selected
        if messages is None:
            documentation = state["knowledge_summary"] or ""
            values = {
                "ticket": state["ticket_text"], "documentation": documentation,
                "workspace_context": json.dumps(state["workspace_context"], ensure_ascii=False),
                "human_feedback": state["human_feedback"] or "",
            }
            messages = [
                {"role": "system", "content": prompt.system_prompt},
                {"role": "user", "content": _render_template(prompt.user_prompt_template, values)},
                {"role": "user", "content": json.dumps({
                    "workspace_context": state["workspace_context"],
                    "route_decision": state["route_decision"],
                    "knowledge_summary": state["knowledge_summary"],
                    "architect_proposal": state["architect_proposal"],
                    "human_feedback": state["human_feedback"],
                }, ensure_ascii=False)},
            ]
            if output:
                messages.append({"role": "user", "content": (
                    "Return only JSON matching this schema: "
                    + json.dumps(output.model_json_schema(), ensure_ascii=False)
                )})
        kwargs: dict[str, Any] = {"execution_id": UUID(state["execution_id"]), "role": role}
        if output:
            kwargs["response_format"] = {"type": "json_object"}
        if tools:
            kwargs["tools"] = tools
        started = perf_counter()
        instructions = await self.skill_provider(agent.id) if self.skill_provider else []
        resources = [
            (ResourceType.AGENT, agent.id),
            (ResourceType.MODEL, model.id),
            (ResourceType.PROMPT, prompt.id),
            *((ResourceType.SKILL, skill_id) for skill_id, _ in instructions),
        ]
        if self.access:
            await self.access.require(resources)
            state = await self._record_resources(state, resources)
            await self._check_trace(state["events_log"])
        request_messages = [
            messages[0],
            *({"role": "system", "content": instruction} for _, instruction in instructions),
            *messages[1:],
        ]
        result = await self.gateway.generate(model, request_messages, **kwargs)
        duration_ms = (perf_counter() - started) * 1000
        updated = dict(state)
        updated["total_tokens"] += result["total_tokens"]
        updated["total_cost"] += result["cost_usd"]
        updated = await self._save(updated, "running", {
            "event": "llm_completed", "role": role, "total_tokens": result["total_tokens"],
            "cost_usd": result["cost_usd"], "model_id": str(model.id),
            "model_name": model.name, "duration_ms": duration_ms,
        })
        return result, messages, updated

    async def _structured(self, state: AgentWorkflowState, role: str, schema: type[BaseModel]):
        result, _, state = await self._generate(state, role, schema)
        try:
            output = schema.model_validate_json(result["content"])
        except (ValidationError, TypeError) as exc:
            raise WorkflowError(f"Invalid structured output from {role}") from exc
        return output.model_dump(mode="json"), state

    async def _router_gate(self, state: AgentWorkflowState) -> AgentWorkflowState:
        agent, _, _ = await self._configuration("router")
        state["pending_role"] = "router" if agent.requires_approval else None
        return state

    async def _router(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state = await self._save(state, "running", {"event": "node_started", "node": "router"})
        output, state = await self._structured(state, "router", RouterOutput)
        selected_type = state.get("run_options", {}).get("workflow_type", "auto")
        if selected_type != "auto":
            output["router_classification"] = output["ticket_type"]
            output["classification_source"] = "user"
            output["ticket_type"] = selected_type.upper()
            output["next_agents"] = (
                ["knowledge"] if selected_type == "consulta"
                else ["knowledge", "architect", "developer"]
            )
        state["route_decision"] = output
        return await self._save(state, "running", {"event": "node_completed", "node": "router"})

    async def _knowledge_gate(self, state: AgentWorkflowState) -> AgentWorkflowState:
        agent, _, _ = await self._configuration("knowledge")
        state["pending_role"] = "knowledge" if agent.requires_approval else None
        return state

    @staticmethod
    def _add_knowledge_tool(
        server: MCPServerConfig, tool: dict[str, Any],
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]], tools: list[dict[str, Any]],
    ) -> None:
        if tool["name"] not in server.enabled_tools_json:
            return
        encoded = json.dumps(tool, ensure_ascii=False)
        if any(secret and secret in encoded for secret in server.env_vars_json.values()):
            raise WorkflowError("MCP tool description contains a configured secret")
        alias = f"mcp_{len(tools)}"
        config_snapshot = (
            server.transport_type, server.command_or_url, list(server.args_json),
            dict(server.env_vars_json), list(server.enabled_tools_json), server.is_active,
        )
        available[alias] = (server.id, tool["name"], config_snapshot)
        tools.append({"type": "function", "function": {
            "name": alias,
            "description": f"{server.name}: {tool['name']} - {tool['description'] or ''}",
            "parameters": tool["inputSchema"],
        }})

    async def _knowledge_tools(
        self, agent: AgentConfig, state: AgentWorkflowState
    ) -> tuple[dict[str, tuple[UUID, str, tuple[Any, ...]]], list[dict[str, Any]]]:
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]] = {}
        tools: list[dict[str, Any]] = []
        selected_servers = state.get("run_options", {}).get("mcp_server_ids")
        server_ids = agent.allowed_mcp_ids if selected_servers is None else selected_servers
        if any(server_id not in agent.allowed_mcp_ids for server_id in server_ids):
            raise WorkflowError("MCP server authorization changed during execution")
        for server_id in server_ids:
            try:
                server = await self.session.get(MCPServerConfig, UUID(server_id), populate_existing=True)
            except ValueError as exc:
                raise WorkflowError("Invalid MCP server ID") from exc
            if server is None or not server.is_active:
                raise WorkflowError("Assigned MCP server is missing or inactive")
            if self.access:
                resources = [(ResourceType.AGENT, agent.id), (ResourceType.MCP, server.id)]
                await self.access.require(resources)
                state.update(await self._record_resources(state, resources))
                await self._check_trace(state["events_log"])
            discovered = await self.mcp.list_tools(server)
            for tool in discovered:
                self._add_knowledge_tool(server, tool, available, tools)
        return available, tools

    async def _knowledge_call(
        self, state: AgentWorkflowState, call: dict[str, Any],
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]], messages: list[dict[str, Any]],
    ) -> AgentWorkflowState:
        function = call.get("function", {})
        alias = function.get("name")
        if alias not in available or not call.get("id"):
            raise WorkflowError("Knowledge agent requested an unauthorized MCP tool")
        try:
            arguments = json.loads(function.get("arguments", ""))
        except (TypeError, json.JSONDecodeError) as exc:
            raise WorkflowError("Invalid MCP tool arguments") from exc
        if not isinstance(arguments, dict):
            raise WorkflowError("MCP tool arguments must be an object")
        server_id, name, snapshot = available[alias]
        current_agent, _, _ = await self._configuration("knowledge")
        server = await self.session.get(MCPServerConfig, server_id, populate_existing=True)
        if server is None or str(server_id) not in current_agent.allowed_mcp_ids:
            raise WorkflowError("MCP server authorization changed during execution")
        current = (
            server.transport_type, server.command_or_url, list(server.args_json),
            dict(server.env_vars_json), list(server.enabled_tools_json), server.is_active,
        )
        if current != snapshot:
            raise WorkflowError("MCP server configuration changed during execution")
        if self.access:
            resources = [(ResourceType.AGENT, current_agent.id), (ResourceType.MCP, server.id)]
            await self.access.require(resources)
            state = await self._record_resources(state, resources)
            await self._check_trace(state["events_log"])
        response = await self.mcp.execute_tool(server, name, arguments)
        if response.get("isError"):
            raise WorkflowError("MCP tool reported an error")
        content = json.dumps(response, ensure_ascii=False)
        if any(secret and secret in content for secret in server.env_vars_json.values()):
            raise WorkflowError("MCP tool output contains a configured secret")
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        return await self._save(state, "running", {
            "event": "tool_called", "server_id": str(server.id), "tool": name,
        })

    async def _knowledge(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state = await self._save(state, "running", {"event": "node_started", "node": "knowledge"})
        agent, _, _ = await self._configuration("knowledge")
        await self._check_trace(state["events_log"])
        # Sin ACL por documento, los roles no administradores no consultan el corpus global.
        use_global = self.access is None or getattr(self.access, "knowledge_scope", "global") != "none"
        if self.access and getattr(self.access, "require_trace", None) is not None:
            if getattr(self.access, "knowledge_scope", None) is None:
                raise WorkflowError("Execution knowledge policy is missing")
        chunks = await self.rag.search_similar(state["ticket_text"]) if use_global else []
        state["knowledge_summary"] = json.dumps(chunks, ensure_ascii=False, default=str)
        available, tools = await self._knowledge_tools(agent, state)
        messages = None
        total_tool_calls = 0
        for _ in range(6):
            result, messages, state = await self._generate(state, "knowledge", messages=messages, tools=tools)
            calls = result.get("tool_calls", [])
            if not calls:
                if not isinstance(result["content"], str):
                    raise WorkflowError("Knowledge agent returned no summary")
                state["knowledge_summary"] = result["content"]
                return await self._save(state, "running", {"event": "node_completed", "node": "knowledge"})
            if _ == 5:
                raise WorkflowError("Knowledge agent exceeded the MCP tool call limit")
            total_tool_calls += len(calls)
            if total_tool_calls > 10:
                raise WorkflowError("Knowledge agent exceeded the MCP tool call limit")
            messages.append({"role": "assistant", "content": result["content"], "tool_calls": calls})
            for call in calls:
                state = await self._knowledge_call(state, call, available, messages)
        raise WorkflowError("Knowledge agent did not complete")

    async def _architect(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state = await self._save(state, "running", {"event": "node_started", "node": "architect"})
        output, state = await self._structured(state, "architect", ArchitectOutput)
        state["architect_proposal"] = output
        agent, _, _ = await self._configuration("architect")
        state["pending_role"] = "architect" if agent.requires_approval else None
        return await self._save(state, "running", {"event": "node_completed", "node": "architect"})

    async def _human_review(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state["approval_status"] = "pending"
        return await self._save(state, "waiting_approval", {
            "event": "approval_required", "role": state["pending_role"],
        })

    async def _developer_gate(self, state: AgentWorkflowState) -> AgentWorkflowState:
        agent, _, _ = await self._configuration("developer")
        state["pending_role"] = "developer" if agent.requires_approval else None
        return state

    async def _developer(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state = await self._save(state, "running", {"event": "node_started", "node": "developer"})
        output, state = await self._structured(state, "developer", DeveloperOutput)
        state["developer_proposal"] = output
        return await self._save(state, "running", {"event": "node_completed", "node": "developer"})

    async def _complete(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state["pending_role"] = None
        return await self._save(state, "completed", {"event": "workflow_completed"})
