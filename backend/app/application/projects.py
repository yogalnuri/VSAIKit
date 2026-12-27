"""Project assignment use cases, independent of persistence and HTTP."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.application.mcp_bindings import MCPBindingRepository, normalize_bindings
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.projects import (
    ProjectAssignmentError, can_access_project, can_manage_projects, merge_mcp_tools, require_agent_hierarchy,
    require_project_tools,
)

Authorize = Callable[[ResourceType, UUID], Awaitable[None]]


@dataclass(frozen=True)
class Resource:
    id: UUID
    deleted_at: datetime | None
    is_draft: bool
    is_active: bool
    prompt_type: str | None = None


@dataclass(frozen=True)
class AgentResource:
    resource: Resource
    prompt_id: UUID | None
    allowed_mcp_ids: list[str]
    mcp_tools: dict[str, list[str]]
    role: str = ""


@dataclass(frozen=True)
class SkillResource:
    resource: Resource
    mcp_tools: dict[str, list[str]]


@dataclass(frozen=True)
class AgentAssignment:
    agent_id: UUID
    prompt_id: UUID | None
    skill_ids: list[UUID]
    mcp_tools: dict[str, list[str]]
    mcp_ids: list[UUID]
    parent_ids: list[UUID] = field(default_factory=list)
    temperature: float = 0.2
    max_tokens: int = 4096


@dataclass(frozen=True)
class ProjectAssignments:
    prompt_ids: list[UUID]
    skill_ids: list[UUID]
    mcp_ids: list[UUID]
    mcp_tools: dict[str, list[str]]
    agents: list[AgentAssignment]
    provider_kinds: list[str] = field(default_factory=list)
    system_prompt_id: UUID | None = None


@dataclass(frozen=True)
class EffectiveAgent:
    project_id: UUID
    agent_id: UUID
    prompt_id: UUID | None
    skill_ids: list[UUID]
    mcp_tools: dict[str, list[str]]
    temperature: float = 0.2
    max_tokens: int = 4096


@dataclass(frozen=True)
class ProjectWrite:
    name: str
    description: str
    assignments: ProjectAssignments
    execution_target: str = "client"
    response_output_dir: str | None = None
    is_draft: bool = True
    expected_draft_revision: int | None = None
    expected_published_version: int | None = None


@dataclass(frozen=True)
class Project:
    id: UUID
    owner_id: UUID
    name: str
    description: str
    created_at: datetime
    updated_at: datetime
    assignments: ProjectAssignments
    execution_target: str = "client"
    response_output_dir: str = ""
    is_draft: bool = False


class ProjectForbidden(Exception):
    pass


class ProjectNotFound(Exception):
    pass


class ProjectAgentNotFound(ProjectNotFound):
    pass


class ProjectConflict(Exception):
    pass


class ProjectRepository(Protocol):
    async def list_projects(self, owner_id: UUID | None) -> list[Project]: ...

    async def list_projects_by_ids(self, project_ids: list[UUID]) -> list[Project]: ...

    async def get_project(self, project_id: UUID, *, lock: bool = False) -> Project | None: ...

    async def create_project(self, owner_id: UUID, name: str, description: str) -> UUID: ...

    async def replace_assignments(self, project_id: UUID, data: ProjectWrite) -> None: ...

    async def delete_project(self, project_id: UUID) -> None: ...

    async def commit(self) -> None: ...


ProjectResource = Resource | AgentResource | SkillResource


class ProjectAssignmentRepository(Protocol):
    async def resource(self, kind: ResourceType, item_id: UUID) -> ProjectResource | None: ...

    async def standard_skills(self, agent_id: UUID) -> list[Resource]: ...

    async def enabled_provider_kinds(self) -> set[str]: ...


class ProjectAssignmentService:
    def __init__(self, repository: ProjectAssignmentRepository, authorize: Authorize, bindings: MCPBindingRepository):
        self._repository = repository
        self._authorize = authorize
        self._bindings = bindings

    async def require_published(self, kind: ResourceType, item_id: UUID) -> ProjectResource:
        await self._authorize(kind, item_id)
        item = await self._repository.resource(kind, item_id)
        details = item.resource if isinstance(item, (AgentResource, SkillResource)) else item
        if details is None or details.deleted_at is not None or details.is_draft or not details.is_active:
            raise ProjectAssignmentError("El recurso debe existir, estar publicado y activo para asignarlo al proyecto.")
        return item

    async def validate_draft(self, assignments: ProjectAssignments) -> None:
        references = {
            ResourceType.AGENT: {item.agent_id for item in assignments.agents},
            ResourceType.PROMPT: set(assignments.prompt_ids),
            ResourceType.SKILL: set(assignments.skill_ids),
            ResourceType.MCP: set(assignments.mcp_ids),
        }
        if assignments.system_prompt_id is not None:
            references[ResourceType.PROMPT].add(assignments.system_prompt_id)
        for assignment in assignments.agents:
            references[ResourceType.AGENT].update(assignment.parent_ids)
            if assignment.prompt_id is not None:
                references[ResourceType.PROMPT].add(assignment.prompt_id)
            references[ResourceType.SKILL].update(assignment.skill_ids)
            references[ResourceType.MCP].update(assignment.mcp_ids)
        for kind, ids in references.items():
            for item_id in ids:
                await self._authorize(kind, item_id)

    async def effective_agent(
        self, project_id: UUID, assignment: AgentAssignment, project_tools: dict[str, list[str]]
    ) -> EffectiveAgent:
        agent = await self.require_published(ResourceType.AGENT, assignment.agent_id)
        if not isinstance(agent, AgentResource):
            raise ProjectAssignmentError("La asignación no corresponde a un agente.")
        require_project_tools(assignment.mcp_tools, project_tools)
        merged_tools = merge_mcp_tools(project_tools, assignment.mcp_tools)
        prompt_id = assignment.prompt_id or agent.prompt_id
        if prompt_id is not None:
            prompt = await self.require_published(ResourceType.PROMPT, prompt_id)
            if isinstance(prompt, Resource) and prompt.prompt_type != "user":
                raise ProjectAssignmentError("El prompt del agente debe ser de usuario.")
        standard_skills = [
            item.id for item in await self._repository.standard_skills(agent.resource.id)
            if item.deleted_at is None and not item.is_draft
        ]
        skill_ids = list(dict.fromkeys([*standard_skills, *assignment.skill_ids]))
        for skill_id in skill_ids:
            skill = await self.require_published(ResourceType.SKILL, skill_id)
            if not isinstance(skill, SkillResource):
                raise ProjectAssignmentError("La asignación no corresponde a una skill.")
            for server_id, tools in skill.mcp_tools.items():
                if server_id not in merged_tools or not set(tools).issubset(merged_tools[server_id]):
                    raise ProjectAssignmentError("Asigna al agente de este proyecto los MCP y tools requeridos por sus skills.")
        for server_id in merged_tools:
            await self._authorize(ResourceType.MCP, UUID(server_id))
        await normalize_bindings(self._bindings, list(merged_tools), merged_tools)
        return EffectiveAgent(
            project_id, agent.resource.id, prompt_id, skill_ids, merged_tools,
            assignment.temperature, assignment.max_tokens,
        )

    async def validate(self, project_id: UUID, assignments: ProjectAssignments) -> None:
        enabled = await self._repository.enabled_provider_kinds()
        if not set(assignments.provider_kinds).issubset(enabled):
            raise ProjectAssignmentError("Los proveedores del proyecto deben estar habilitados en el catálogo.")
        for item in assignments.prompt_ids:
            await self.require_published(ResourceType.PROMPT, item)
        if assignments.system_prompt_id is not None:
            prompt = await self.require_published(ResourceType.PROMPT, assignments.system_prompt_id)
            if not isinstance(prompt, Resource) or prompt.prompt_type != "system":
                raise ProjectAssignmentError("El prompt general del proyecto debe ser de sistema.")
        for item in assignments.skill_ids:
            await self.require_published(ResourceType.SKILL, item)
        for item in assignments.mcp_ids:
            await self._authorize(ResourceType.MCP, item)
        await normalize_bindings(self._bindings, assignments.mcp_ids, assignments.mcp_tools)
        for assignment in assignments.agents:
            await self.effective_agent(project_id, assignment, assignments.mcp_tools)
        roles: dict[UUID, str] = {}
        for assignment in assignments.agents:
            agent = await self.require_published(ResourceType.AGENT, assignment.agent_id)
            if isinstance(agent, AgentResource):
                roles[assignment.agent_id] = agent.role
        require_agent_hierarchy(roles, {item.agent_id: item.parent_ids for item in assignments.agents})


class ProjectService:
    """Project management and assignment orchestration over a caller-owned transaction."""

    def __init__(self, repository: ProjectRepository, assignments: ProjectAssignmentService):
        self._repository = repository
        self._assignments = assignments

    @staticmethod
    def _require_manager(actor: AccessContext) -> None:
        if not can_manage_projects(actor.role):
            raise ProjectForbidden("Solo administradores y gestores pueden gestionar proyectos.")

    async def list_accessible(self, actor: AccessContext, granted_ids: list[UUID]) -> list[Project]:
        if actor.role == UserRole.ADMINISTRATOR:
            return await self._repository.list_projects(None)
        return await self._repository.list_projects_by_ids(granted_ids)

    async def list(self, actor: AccessContext) -> list[Project]:
        self._require_manager(actor)
        return await self._repository.list_projects(None if actor.role == UserRole.ADMINISTRATOR else actor.user_id)

    async def get(self, actor: AccessContext, project_id: UUID, *, lock: bool = False) -> Project:
        self._require_manager(actor)
        project = await self._repository.get_project(project_id, lock=lock)
        if project is None or not can_access_project(actor.role, actor.user_id, project.owner_id):
            raise ProjectNotFound("Proyecto no encontrado.")
        return project

    async def create(self, actor: AccessContext, data: ProjectWrite) -> Project:
        self._require_manager(actor)
        project_id = await self._repository.create_project(actor.user_id, data.name, data.description)
        if data.is_draft:
            await self._assignments.validate_draft(data.assignments)
        else:
            await self._assignments.validate(project_id, data.assignments)
        await self._repository.replace_assignments(project_id, data)
        await self._repository.commit()
        return await self.get(actor, project_id)

    async def update(self, actor: AccessContext, project_id: UUID, data: ProjectWrite) -> Project:
        await self.get(actor, project_id, lock=True)
        if data.is_draft:
            await self._assignments.validate_draft(data.assignments)
        else:
            await self._assignments.validate(project_id, data.assignments)
        await self._repository.replace_assignments(project_id, data)
        await self._repository.commit()
        return await self.get(actor, project_id)

    async def validate(self, actor: AccessContext, project_id: UUID, data: ProjectWrite) -> None:
        await self.get(actor, project_id, lock=True)
        await self._assignments.validate(project_id, data.assignments)

    async def delete(self, actor: AccessContext, project_id: UUID) -> None:
        await self.get(actor, project_id, lock=True)
        await self._repository.delete_project(project_id)
        await self._repository.commit()

    async def effective_agent(self, actor: AccessContext, project_id: UUID, agent_id: UUID) -> EffectiveAgent:
        project = await self.get(actor, project_id)
        if project.is_draft:
            raise ProjectNotFound("Project has no published version")
        assignment = next((item for item in project.assignments.agents if item.agent_id == agent_id), None)
        if assignment is None:
            raise ProjectAgentNotFound("Agente no asignado a este proyecto.")
        return await self._assignments.effective_agent(project_id, assignment, project.assignments.mcp_tools)
