import json
import logging
import re
from collections.abc import Awaitable, Callable
from string import Formatter
from time import perf_counter
from typing import Any, Literal
from uuid import UUID

from app.application.llm import LLMRoute
from app.application.workflow_ports import (
    WorkflowAgent, WorkflowGateway, WorkflowKnowledge, WorkflowMCP,
    WorkflowMCPServer, WorkflowPrompt, WorkflowRepository, WorkflowRunner,
)
from app.application.workflow_state import AgentWorkflowState
from app.domain.authorization import ResourceType, WorkflowAccess
from app.domain.agent_template import render_agent_template

logger = logging.getLogger(__name__)


class WorkflowError(Exception):
    pass


def _model_route(state: AgentWorkflowState) -> LLMRoute:
    raw = state.get("run_options", {}).get("model")
    if not isinstance(raw, dict):
        raise WorkflowError("Missing model selection for execution")
    try:
        return LLMRoute(
            provider=str(raw["provider"]),
            model_identifier=str(raw["model_identifier"]),
            temperature=float(raw.get("temperature", 0.2)),
            max_tokens=int(raw.get("max_tokens", 4096)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise WorkflowError("Invalid model selection for execution") from exc


def _render_template(template: str, values: dict[str, str]) -> str:
    template = re.sub(r"(?<!\{)\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}(?!\})", r"{\1}", template)
    for _, field, spec, conversion in Formatter().parse(template):
        if field is not None and (field not in values or spec or conversion):
            raise WorkflowError(f"Unsupported prompt template field: {field}")
    return template.format_map(values)


# Used when the agent has no prompt assigned; its instructions come from the agent sections.
DEFAULT_USER_TEMPLATE = "{ticket}"


class AgentWorkflow:
    def __init__(
        self,
        repository: WorkflowRepository,
        gateway: WorkflowGateway,
        rag: WorkflowKnowledge,
        mcp: WorkflowMCP,
        runner_factory: Callable[["AgentWorkflow"], WorkflowRunner],
        on_event: Callable[[dict[str, Any], AgentWorkflowState], Awaitable[None]] | None = None,
        skill_provider: Callable[[UUID], Awaitable[list[tuple[UUID, str]]]] | None = None,
        access: WorkflowAccess | None = None,
        clock: Callable[[], float] = perf_counter,
    ):
        self.repository = repository
        self.gateway = gateway
        self.rag = rag
        self.mcp = mcp
        self.clock = clock
        self.on_event = on_event
        self.skill_provider = skill_provider
        self.access = access
        self.runner = runner_factory(self)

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
    def _project_id(state: AgentWorkflowState) -> UUID:
        raw = state.get("run_options", {}).get("project_id")
        if raw is None:
            raise WorkflowError("Execution must belong to a project")
        return UUID(raw)

    async def _router_agent(self, state: AgentWorkflowState) -> WorkflowAgent:
        agents = await self.repository.agents_for_role("router", self._project_id(state))
        if len(agents) != 1:
            raise WorkflowError("Expected exactly one router agent in the project")
        return agents[0]

    async def _child_agents(self, parent: WorkflowAgent, state: AgentWorkflowState) -> dict[str, WorkflowAgent]:
        children = await self.repository.child_agents(parent.id, self._project_id(state))
        return {str(agent.id): agent for agent in children}

    async def _configuration(
        self, agent: WorkflowAgent, state: AgentWorkflowState
    ) -> tuple[WorkflowAgent, LLMRoute, WorkflowPrompt | None, WorkflowPrompt]:
        role = agent.role
        model = _model_route(state)
        prompt = None
        if agent.prompt_id is not None:
            prompt = await self.repository.prompt(agent.prompt_id)
            if prompt is None or not prompt.is_active or prompt.is_draft or prompt.is_deleted or prompt.prompt_type != "user":
                raise WorkflowError(f"Assigned prompt is not active for role {role}")
        if agent.system_prompt_id is None:
            raise WorkflowError("Selecciona un prompt de sistema para el proyecto.")
        system_prompt = await self.repository.prompt(agent.system_prompt_id)
        if (system_prompt is None or not system_prompt.is_active or system_prompt.is_draft
                or system_prompt.is_deleted or system_prompt.prompt_type != "system"):
            raise WorkflowError("El prompt de sistema del proyecto no está disponible.")
        if self.access:
            resources = [(ResourceType.AGENT, agent.id), (ResourceType.PROMPT, system_prompt.id)]
            if prompt is not None:
                resources.append((ResourceType.PROMPT, prompt.id))
            await self.access.require(resources)
        return agent, model, prompt, system_prompt

    async def _save(
        self, state: AgentWorkflowState, status: str, event: dict[str, Any]
    ) -> AgentWorkflowState:
        await self._check_trace(state["events_log"])
        event = dict(event)
        if event["event"] == "workflow_completed":
            event["output"] = state["final_output"]
        event["total_tokens"] = state["total_tokens"]
        event["total_cost"] = state["total_cost"]
        updated = dict(state)
        updated["events_log"] = [*state["events_log"], event]
        if not await self.repository.save(updated, status):
            raise WorkflowError("Execution not found")
        if self.on_event is not None:
            await self.on_event(event, updated)
        return updated

    async def start(
        self, execution_id: UUID, workspace_context: dict[str, Any] | None = None,
        run_options: dict[str, Any] | None = None,
    ) -> AgentWorkflowState:
        execution = await self.repository.execution(execution_id, lock=True)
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
            "workspace_context": workspace_context or {}, "knowledge_summary": None,
            "agent_outputs": [], "final_output": None,
            "approval_status": None, "human_feedback": None,
            "events_log": list(execution.trace_json) if self.access else [],
            "total_tokens": 0, "total_cost": 0.0, "entry_node": "router_gate", "pending_role": None,
            "run_options": {
                **(run_options or {}), "workflow_type": execution.workflow_type,
                "project_id": str(execution.project_id) if execution.project_id else None,
            },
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
        execution = await self.repository.execution(execution_id, lock=True)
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
        if pending != "router":
            raise WorkflowError("Execution has invalid approval state")
        if self.access:
            options = state.get("run_options", {})
            try:
                selected_resources = []
                selected_resources.extend(
                    (ResourceType.MCP, UUID(item)) for item in options.get("mcp_server_ids") or []
                )
            except (TypeError, ValueError, AttributeError) as exc:
                raise WorkflowError("Invalid execution resource selection") from exc
            await self.access.require(selected_resources)
            await self._configuration(await self._router_agent(state), state)
        state["approval_status"] = "approved" if approved else "rejected"
        state["human_feedback"] = feedback
        state["pending_role"] = None
        if not approved:
            state = await self._save(state, "failed", {
                "event": "approval_rejected", "role": pending, "feedback": feedback,
            })
            return state, False
        state["entry_node"] = "router"
        state = await self._save(
            state, "running", {"event": "approval_approved" if approved else "approval_rejected",
                               "role": pending, "feedback": feedback}
        )
        return state, True

    async def run_prepared(self, state: AgentWorkflowState) -> AgentWorkflowState:
        return await self._invoke(state)

    async def _invoke(self, state: AgentWorkflowState) -> AgentWorkflowState:
        try:
            return await self.runner.run(state)
        except Exception as exc:
            # Provider exceptions may contain credentials or prompt data.
            logger.error("Agent workflow failed (%s)", type(exc).__name__)  # NOSONAR
            await self.repository.fail(UUID(state["execution_id"]))
            raise

    async def _generate(
        self, state: AgentWorkflowState, agent: WorkflowAgent, task: str | None = None,
        messages: list[dict[str, Any]] | None = None, tools: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], AgentWorkflowState]:
        role = agent.role
        agent, model, prompt, system_prompt = await self._configuration(agent, state)
        if messages is None:
            agent_instructions = render_agent_template(
                agent.name, agent.description, model.model_identifier,
                agent.tools or [], agent.agent_sections,
            ) if agent.agent_sections else agent.template_content
            children = await self._child_agents(agent, state)
            if children and agent.routing_instructions.strip():
                agent_instructions = "\n\n".join((
                    agent_instructions,
                    "## Agent Routing\n" + agent.routing_instructions.strip(),
                    "Agentes hijos permitidos: " + ", ".join(child.name for child in children.values()),
                ))
            documentation = state["knowledge_summary"] or ""
            values = {
                "ticket": state["ticket_text"], "documentation": documentation,
                "workspace_context": json.dumps(state["workspace_context"], ensure_ascii=False),
                "human_feedback": state["human_feedback"] or "",
                "ticket_title": state["ticket_text"].strip().splitlines()[0],
                "ticket_description": state["ticket_text"],
                "architecture_context": "\n\n".join((
                    json.dumps(state["workspace_context"], ensure_ascii=False), documentation,
                )),
            }
            messages = [
                {"role": "system", "content": "\n\n".join(
                    content for content in (system_prompt.system_prompt, agent_instructions)
                    if content.strip()
                )},
                {"role": "user", "content": _render_template(
                    prompt.user_prompt_template if prompt else DEFAULT_USER_TEMPLATE, values,
                )},
                {"role": "user", "content": json.dumps({
                    "workspace_context": state["workspace_context"],
                    "knowledge_summary": state["knowledge_summary"],
                    "agent_outputs": state["agent_outputs"],
                    "human_feedback": state["human_feedback"],
                    "task": task,
                }, ensure_ascii=False)},
            ]
        kwargs: dict[str, Any] = {"execution_id": UUID(state["execution_id"]), "role": role}
        if tools:
            kwargs["tools"] = tools
        started = self.clock()
        instructions = await self.skill_provider(agent.id) if self.skill_provider else []
        skill_mcp_resources = []
        for skill_id, _ in instructions:
            skill = await self.repository.skill(skill_id)
            if skill is None:
                raise WorkflowError("Assigned skill no longer exists")
            for server_id, names in skill.mcp_tools_json.items():
                selected_servers = state.get("run_options", {}).get("mcp_server_ids")
                if names and selected_servers is not None and server_id not in selected_servers:
                    raise WorkflowError("Execution excludes an MCP required by the assigned skill")
                if server_id not in agent.allowed_mcp_ids or not set(names).issubset(
                    agent.mcp_tools_json.get(server_id, [])
                ):
                    raise WorkflowError("Skill requires MCP tools not granted to this agent")
                skill_mcp_resources.append((ResourceType.MCP, UUID(server_id)))
        resources = [(ResourceType.AGENT, agent.id), (ResourceType.PROMPT, system_prompt.id)]
        if prompt is not None:
            resources.append((ResourceType.PROMPT, prompt.id))
        resources += [
            *((ResourceType.SKILL, skill_id) for skill_id, _ in instructions),
            *skill_mcp_resources,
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
        duration_ms = (self.clock() - started) * 1000
        updated = dict(state)
        updated["total_tokens"] += result["total_tokens"]
        updated["total_cost"] += result["cost_usd"]
        updated = await self._save(updated, "running", {
            "event": "llm_completed", "role": role, "total_tokens": result["total_tokens"],
            "cost_usd": result["cost_usd"], "model_provider": model.provider,
            "model_identifier": model.model_identifier, "duration_ms": duration_ms,
        })
        return result, messages, updated

    async def _router_gate(self, state: AgentWorkflowState) -> AgentWorkflowState:
        agent = await self._router_agent(state)
        state["pending_role"] = "router" if agent.requires_approval else None
        return state

    @staticmethod
    def _subagent_tool(children: dict[str, WorkflowAgent]) -> dict[str, Any]:
        return {"type": "function", "function": {
            "name": "call_subagent",
            "description": "Delegate a task to one of the allowed subagents. Use it as many times as needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "agent_id": {"type": "string", "enum": list(children), "description": "ID of the subagent"},
                    "task": {"type": "string", "description": "Concrete task for the subagent"},
                },
                "required": ["agent_id", "task"],
            },
        }}

    async def _run_agent(
        self, state: AgentWorkflowState, agent: WorkflowAgent, task: str | None = None,
    ) -> tuple[str, AgentWorkflowState]:
        available, tools = await self._mcp_tools(agent, state)
        children = await self._child_agents(agent, state)
        if children:
            tools.append(self._subagent_tool(children))
        messages = None
        total_tool_calls = 0
        for turn in range(6):
            result, messages, state = await self._generate(
                state, agent, task=task, messages=messages, tools=tools or None,
            )
            calls = result.get("tool_calls", [])
            if not calls:
                if not isinstance(result["content"], str):
                    raise WorkflowError(f"Agent {agent.role} returned no output")
                return result["content"], state
            if turn == 5:
                raise WorkflowError(f"Agent {agent.role} exceeded the tool call limit")
            total_tool_calls += len(calls)
            if total_tool_calls > 10:
                raise WorkflowError(f"Agent {agent.role} exceeded the tool call limit")
            messages.append({"role": "assistant", "content": result["content"], "tool_calls": calls})
            for call in calls:
                if call.get("function", {}).get("name") == "call_subagent":
                    state = await self._call_subagent(state, call, children, messages)
                else:
                    state = await self._mcp_call(state, call, agent, available, messages)
        raise WorkflowError(f"Agent {agent.role} did not complete")

    async def _call_subagent(
        self, state: AgentWorkflowState, call: dict[str, Any],
        children: dict[str, WorkflowAgent], messages: list[dict[str, Any]],
    ) -> AgentWorkflowState:
        if not call.get("id"):
            raise WorkflowError("Subagent call is missing its ID")
        try:
            arguments = json.loads(call["function"].get("arguments", ""))
        except (TypeError, json.JSONDecodeError) as exc:
            raise WorkflowError("Invalid subagent arguments") from exc
        if not isinstance(arguments, dict):
            raise WorkflowError("Subagent arguments must be an object")
        child = children.get(str(arguments.get("agent_id")))
        task = arguments.get("task")
        if child is None or not isinstance(task, str) or not task.strip():
            raise WorkflowError("Agent requested an unauthorized subagent")
        state = await self._save(state, "running", {
            "event": "node_started", "node": child.role, "agent_id": str(child.id),
        })
        output, state = await self._run_agent(state, child, task=task)
        state["agent_outputs"] = [*state["agent_outputs"], {
            "agent_id": str(child.id), "role": child.role, "task": task, "output": output,
        }]
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": output})
        return await self._save(state, "running", {
            "event": "node_completed", "node": child.role, "agent_id": str(child.id), "output": output,
        })

    async def _retrieve(self, state: AgentWorkflowState) -> AgentWorkflowState:
        # Sin ACL por documento, los roles no administradores no consultan el corpus global.
        use_global = self.access is None or getattr(self.access, "knowledge_scope", "global") != "none"
        if self.access and getattr(self.access, "require_trace", None) is not None:
            if getattr(self.access, "knowledge_scope", None) is None:
                raise WorkflowError("Execution knowledge policy is missing")
        project_id = getattr(self.access, "project_id", None)
        if getattr(self.access, "knowledge_scope", None) == "project" and project_id is None:
            raise WorkflowError("Execution project knowledge scope is missing")
        if project_id is not None:
            from app.domain.knowledge import KnowledgeScope
            project_access = getattr(self.access, "require_project", None)
            if not callable(project_access):
                raise WorkflowError("Project knowledge authorization is unavailable")
            async def authorize_knowledge():
                await project_access(project_id)
            chunks = await self.rag.search_similar(
                state["ticket_text"], scope=KnowledgeScope(project_id), authorize=authorize_knowledge,
            )
        else:
            chunks = await self.rag.search_similar(state["ticket_text"]) if use_global else []
        state["knowledge_summary"] = json.dumps(chunks, ensure_ascii=False, default=str)
        return state

    async def _router(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state = await self._save(state, "running", {"event": "node_started", "node": "router"})
        await self._check_trace(state["events_log"])
        state = await self._retrieve(state)
        agent = await self._router_agent(state)
        output, state = await self._run_agent(state, agent)
        state["final_output"] = output
        return await self._save(state, "running", {
            "event": "node_completed", "node": "router", "output": output,
        })

    @staticmethod
    def _add_knowledge_tool(
        server: WorkflowMCPServer, tool: dict[str, Any],
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]], tools: list[dict[str, Any]],
    ) -> None:
        if tool["name"] not in server.enabled_tools_json:
            return
        encoded = json.dumps(tool, ensure_ascii=False)
        if any(secret and secret in encoded for secret in [*server.env_vars_json.values(), *server.headers_json.values()]):
            raise WorkflowError("MCP tool description contains a configured secret")
        alias = f"mcp_{len(tools)}"
        config_snapshot = (
            server.transport_type, server.command_or_url, list(server.args_json),
            dict(server.env_vars_json), list(server.enabled_tools_json), server.is_active,
            dict(server.headers_json), server.deployment_type,
        )
        available[alias] = (server.id, tool["name"], config_snapshot)
        tools.append({"type": "function", "function": {
            "name": alias,
            "description": f"{server.name}: {tool['name']} - {tool['description'] or ''}",
            "parameters": tool["inputSchema"],
        }})

    async def _mcp_tools(
        self, agent: WorkflowAgent, state: AgentWorkflowState
    ) -> tuple[dict[str, tuple[UUID, str, tuple[Any, ...]]], list[dict[str, Any]]]:
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]] = {}
        tools: list[dict[str, Any]] = []
        selected_servers = state.get("run_options", {}).get("mcp_server_ids")
        server_ids = agent.allowed_mcp_ids if selected_servers is None else selected_servers
        if any(server_id not in agent.allowed_mcp_ids for server_id in server_ids):
            raise WorkflowError("MCP server authorization changed during execution")
        for server_id in server_ids:
            selected_tools = agent.mcp_tools_json.get(server_id, [])
            if not selected_tools:
                continue
            try:
                server = await self.repository.mcp_server(UUID(server_id))
            except ValueError as exc:
                raise WorkflowError("Invalid MCP server ID") from exc
            if server is None or not server.is_active:
                raise WorkflowError("Assigned MCP server is missing or inactive")
            if not set(selected_tools).issubset(server.enabled_tools_json):
                raise WorkflowError("Selected MCP tool authorization changed during execution")
            if self.access:
                resources = [(ResourceType.AGENT, agent.id), (ResourceType.MCP, server.id)]
                await self.access.require(resources)
                state.update(await self._record_resources(state, resources))
                await self._check_trace(state["events_log"])
            discovered = await self.mcp.list_tools(server)
            if not set(selected_tools).issubset(tool["name"] for tool in discovered):
                raise WorkflowError("A selected tool is no longer provided by the MCP server")
            for tool in discovered:
                if tool["name"] in selected_tools:
                    self._add_knowledge_tool(server, tool, available, tools)
        return available, tools

    async def _mcp_call(
        self, state: AgentWorkflowState, call: dict[str, Any],
        agent: WorkflowAgent,
        available: dict[str, tuple[UUID, str, tuple[Any, ...]]], messages: list[dict[str, Any]],
    ) -> AgentWorkflowState:
        function = call.get("function", {})
        alias = function.get("name")
        if alias not in available or not call.get("id"):
            raise WorkflowError("Agent requested an unauthorized MCP tool")
        try:
            arguments = json.loads(function.get("arguments", ""))
        except (TypeError, json.JSONDecodeError) as exc:
            raise WorkflowError("Invalid MCP tool arguments") from exc
        if not isinstance(arguments, dict):
            raise WorkflowError("MCP tool arguments must be an object")
        server_id, name, snapshot = available[alias]
        current_agent = next(
            (item for item in await self.repository.agents_for_role(agent.role, self._project_id(state))
             if item.id == agent.id),
            None,
        )
        if current_agent is None:
            raise WorkflowError("Agent authorization changed during execution")
        server = await self.repository.mcp_server(server_id)
        if server is None or str(server_id) not in current_agent.allowed_mcp_ids or name not in current_agent.mcp_tools_json.get(str(server_id), []):
            raise WorkflowError("MCP server authorization changed during execution")
        current = (
            server.transport_type, server.command_or_url, list(server.args_json),
            dict(server.env_vars_json), list(server.enabled_tools_json), server.is_active,
            dict(server.headers_json), server.deployment_type,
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
        if any(secret and secret in content for secret in [*server.env_vars_json.values(), *server.headers_json.values()]):
            raise WorkflowError("MCP tool output contains a configured secret")
        messages.append({"role": "tool", "tool_call_id": call["id"], "content": content})
        return await self._save(state, "running", {
            "event": "tool_called", "server_id": str(server.id), "tool": name,
        })

    async def _human_review(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state["approval_status"] = "pending"
        return await self._save(state, "waiting_approval", {
            "event": "approval_required", "role": state["pending_role"],
        })

    async def _complete(self, state: AgentWorkflowState) -> AgentWorkflowState:
        state["pending_role"] = None
        return await self._save(state, "completed", {"event": "workflow_completed"})
