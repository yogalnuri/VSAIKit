from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.application.projects import ProjectConflict, ProjectForbidden, ProjectNotFound
from app.composition import project_assignment_service, project_service
from app.core.config import settings
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.errors import MCPBindingError
from app.domain.projects import ProjectAssignmentError, can_manage_projects, require_reachable_from_router
from app.identity.api import CurrentUser, IdentityRoute, Session
from app.identity.grants import authorize_resource, effective_access_level, granted_resource_ids
from app.identity.models import IdentityUser
from app.identity.rag_tokens import RagTokenUnavailable, issue_rag_token
from app.infrastructure.project_queries import (
    agent_parent_links, assigned_agent_ids, mcp_servers_by_ids, project_knowledge_chunks,
    project_workflows, provider_by_kind, providers_by_kinds, skills_by_ids,
)
from app.infrastructure.project_repository import SqlAlchemyProjectRepository
from app.models import AgentConfig, MCPServerConfig, PromptTemplate, SkillPackage
from app.models.project import Project, ProjectWorkflow
from app.models.rag import RagDefinition
from app.schemas.project import (
    ProjectAgentEffective, ProjectBundle, ProjectBundleAgent, ProjectBundleMCP, ProjectBundleProvider,
    ProjectBundlePrompt, ProjectBundleRag, ProjectBundleSkill, ProjectBundleKnowledgeChunk, ProjectCreateOrUpdate,
    ProjectRead, ProjectWrite,
)
from app.services.projects import (
    Authorize, effective_schema, project_installation, project_read_schema, project_write_data,
)
from app.schemas.project_workflow import ProjectWorkflowDefinition, ProjectWorkflowRead, ProjectWorkflowUpdate
from app.infrastructure.publications import PublicationStore

router = APIRouter(prefix="/projects", tags=["projects"], route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]


def require_project_manager(actor: IdentityUser) -> None:
    if not can_manage_projects(UserRole(actor.role)):
        raise HTTPException(status_code=403, detail="Solo administradores y gestores pueden gestionar proyectos.")


async def permitted_project(session: AsyncSession, actor: IdentityUser, item_id: UUID, *, lock: bool = False) -> Project:
    try:
        await project_service(session, _unused_authorizer).get(_actor(actor), item_id, lock=lock)
    except (ProjectForbidden, ProjectNotFound) as exc:
        raise _project_error(exc) from exc
    project = await session.get(Project, item_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    return project


def _actor(actor: IdentityUser) -> AccessContext:
    return AccessContext(actor.id, UserRole(actor.role))


async def _unused_authorizer(kind: ResourceType, item_id: UUID) -> None:
    raise RuntimeError("Resource authorization is not available for this operation")


def _project_error(exc: ProjectForbidden | ProjectNotFound | ProjectConflict) -> HTTPException:
    status_code = 403 if isinstance(exc, ProjectForbidden) else 409 if isinstance(exc, ProjectConflict) else 404
    return HTTPException(status_code=status_code, detail=str(exc))


def resource_authorizer(identity: AsyncSession, actor: IdentityUser) -> Authorize:
    async def authorize(kind: ResourceType, item_id: UUID) -> None:
        if not await authorize_resource(identity, actor, kind, item_id):
            raise HTTPException(status_code=404, detail="Recurso no disponible para este usuario.")
    return authorize


def workflow_schema(workflow: ProjectWorkflow) -> ProjectWorkflowRead:
    return ProjectWorkflowRead.model_validate({
        **workflow.definition_json, "id": workflow.id,
        "project_id": workflow.project_id, "version": workflow.version,
    })


async def validate_workflow_agents(
    session: AsyncSession, identity: AsyncSession, actor: IdentityUser,
    project_id: UUID, definition: ProjectWorkflowDefinition,
) -> None:
    state = await PublicationStore(session).find("projects", project_id)
    if state and state.draft_snapshot is not None:
        agents = state.draft_snapshot.get("agents", [])
        assigned = {UUID(item["agent_id"]) for item in agents}
        parents = {
            UUID(item["agent_id"]): [UUID(parent) for parent in item.get("parent_agent_ids", [])]
            for item in agents
        }
    else:
        assigned = await assigned_agent_ids(session, project_id)
    if not definition.agent_ids().issubset(assigned):
        raise HTTPException(status_code=422, detail="Todos los agentes del flujo deben estar asignados al proyecto.")
    if not (state and state.draft_snapshot is not None):
        parents = await agent_parent_links(session, project_id)
    try:
        require_reachable_from_router(definition.router_agent_id, definition.agent_ids(), parents)
    except ProjectAssignmentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    assignments = project_assignment_service(session, resource_authorizer(identity, actor))
    for agent_id in definition.agent_ids():
        try:
            await assignments.require_published(ResourceType.AGENT, agent_id)
        except ProjectAssignmentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


async def require_workflow_agents_preserved(session: AsyncSession, project_id: UUID, payload: ProjectWrite) -> None:
    assigned = {item.agent_id for item in payload.agents}
    state = await PublicationStore(session).find("projects", project_id)
    if state and state.draft_snapshot is not None:
        definitions = [ProjectWorkflowDefinition.model_validate({
            key: value for key, value in item.items() if key in ProjectWorkflowDefinition.model_fields
        }) for item in state.draft_snapshot.get("workflows", [])]
        if any(not definition.agent_ids().issubset(assigned) for definition in definitions):
            raise HTTPException(status_code=422, detail="Preserve agents used by staged workflows")
        return
    workflows = await project_workflows(session, project_id)
    for workflow in workflows:
        definition = ProjectWorkflowDefinition.model_validate(workflow.definition_json)
        if not definition.agent_ids().issubset(assigned):
            raise HTTPException(
                status_code=422,
                detail="Modifica o elimina los flujos que usan un agente antes de quitarlo del proyecto.",
            )


async def working_project_snapshot(session: AsyncSession, project: Project) -> dict:
    store = PublicationStore(session)
    state = await store.find("projects", project.id, lock=True)
    if state is None:
        snapshot = await SqlAlchemyProjectRepository(session).publication_snapshot(project.id)
        state = await store.baseline("projects", project, snapshot)
    if state.draft_snapshot is not None:
        return dict(state.draft_snapshot)
    return await SqlAlchemyProjectRepository(session).publication_snapshot(project.id)


async def stage_workflows(session: AsyncSession, project: Project, snapshot: dict) -> None:
    await PublicationStore(session).save("projects", project, snapshot, draft=True)
    await session.commit()


@router.get("/{item_id}/workflows", response_model=list[ProjectWorkflowRead])
async def list_project_workflows(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    if UserRole(actor.role) != UserRole.ADMINISTRATOR and item_id not in await granted_resource_ids(
        identity, actor, ResourceType.PROJECT
    ):
        await permitted_project(session, actor, item_id)
    elif await session.get(Project, item_id) is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    workflows = await project_workflows(session, item_id)



@router.post("/{item_id}/workflows", response_model=ProjectWorkflowRead, status_code=status.HTTP_201_CREATED)
async def create_project_workflow(
    item_id: UUID, payload: ProjectWorkflowDefinition, session: DB, identity: Session, actor: CurrentUser,
):
    project = await permitted_project(session, actor, item_id, lock=True)
    await validate_workflow_agents(session, identity, actor, item_id, payload)
    snapshot = await working_project_snapshot(session, project)
    workflow = {**payload.model_dump(mode="json"), "id": str(uuid4()), "project_id": str(item_id), "version": 1}
    snapshot["workflows"] = [*snapshot.get("workflows", []), workflow]
    await stage_workflows(session, project, snapshot)
    return ProjectWorkflowRead.model_validate(workflow)


@router.put("/{item_id}/workflows/{workflow_id}", response_model=ProjectWorkflowRead)
async def update_project_workflow(
    item_id: UUID, workflow_id: UUID, payload: ProjectWorkflowUpdate,
    session: DB, identity: Session, actor: CurrentUser,
):
    project = await permitted_project(session, actor, item_id, lock=True)
    snapshot = await working_project_snapshot(session, project)
    workflow = next((item for item in snapshot.get("workflows", []) if item["id"] == str(workflow_id)), None)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Flujo no encontrado.")
    if workflow["version"] != payload.expected_version:
        raise HTTPException(status_code=409, detail="El flujo ha cambiado; recarga antes de guardar.")
    await validate_workflow_agents(session, identity, actor, item_id, payload)
    workflow.update(payload.model_dump(mode="json", exclude={"expected_version"}))
    workflow["version"] += 1
    await stage_workflows(session, project, snapshot)
    return ProjectWorkflowRead.model_validate(workflow)


@router.delete("/{item_id}/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project_workflow(item_id: UUID, workflow_id: UUID, session: DB, actor: CurrentUser):
    project = await permitted_project(session, actor, item_id, lock=True)
    snapshot = await working_project_snapshot(session, project)
    workflow = next((item for item in snapshot.get("workflows", []) if item["id"] == str(workflow_id)), None)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Flujo no encontrado.")
    snapshot["workflows"] = [item for item in snapshot["workflows"] if item["id"] != str(workflow_id)]
    await stage_workflows(session, project, snapshot)
    return Response(status_code=204)


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: DB, actor: CurrentUser):
    try:
        projects = await project_service(session, _unused_authorizer).list(_actor(actor))
        return [project_read_schema(project) for project in projects]
    except ProjectForbidden as exc:
        raise _project_error(exc) from exc


@router.get("/accessible", response_model=list[ProjectRead])
async def list_accessible_projects(session: DB, identity: Session, actor: CurrentUser):
    granted = await granted_resource_ids(identity, actor, ResourceType.PROJECT)
    projects = await project_service(session, _unused_authorizer).list_accessible(_actor(actor), granted)
    return [project_read_schema(project) for project in projects]


async def persist(
    session: AsyncSession, identity: AsyncSession, actor: IdentityUser, project: Project, payload: ProjectWrite,
) -> ProjectRead:
    try:
        await permitted_project(session, actor, project.id, lock=True)
        await require_workflow_agents_preserved(session, project.id, payload)
        result = await project_service(session, resource_authorizer(identity, actor)).update(
            _actor(actor), project.id, project_write_data(payload)
        )
        return project_read_schema(result)
    except (ProjectForbidden, ProjectNotFound, ProjectConflict) as exc:
        await session.rollback()
        raise _project_error(exc) from exc
    except (ProjectAssignmentError, MCPBindingError) as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Los recursos del proyecto han cambiado o siguen referenciados.") from exc


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(payload: ProjectCreateOrUpdate, session: DB, identity: Session, actor: CurrentUser):
    try:
        result = await project_service(session, resource_authorizer(identity, actor)).create(
            _actor(actor), project_write_data(payload)
        )
        return project_read_schema(result)
    except (ProjectForbidden, ProjectNotFound, ProjectConflict) as exc:
        await session.rollback()
        raise _project_error(exc) from exc
    except (ProjectAssignmentError, MCPBindingError) as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Los recursos del proyecto han cambiado o siguen referenciados.") from exc


@router.get("/{item_id}", response_model=ProjectRead)
async def get_project(item_id: UUID, session: DB, actor: CurrentUser):
    try:
        result = await project_service(session, _unused_authorizer).get(_actor(actor), item_id)
        return project_read_schema(result)
    except (ProjectForbidden, ProjectNotFound) as exc:
        raise _project_error(exc) from exc


@router.put("/{item_id}", response_model=ProjectRead)
async def update_project(item_id: UUID, payload: ProjectCreateOrUpdate, session: DB, identity: Session, actor: CurrentUser):
    try:
        await permitted_project(session, actor, item_id, lock=True)
        if not payload.is_draft:
            await require_workflow_agents_preserved(session, item_id, payload)
        result = await project_service(session, resource_authorizer(identity, actor)).update(
            _actor(actor), item_id, project_write_data(payload)
        )
        return project_read_schema(result)
    except (ProjectForbidden, ProjectNotFound, ProjectConflict) as exc:
        await session.rollback()
        raise _project_error(exc) from exc
    except (ProjectAssignmentError, MCPBindingError) as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Los recursos del proyecto han cambiado o siguen referenciados.") from exc


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(item_id: UUID, session: DB, actor: CurrentUser):
    try:
        await project_service(session, _unused_authorizer).delete(_actor(actor), item_id)
    except (ProjectForbidden, ProjectNotFound, ProjectConflict) as exc:
        raise _project_error(exc) from exc
    return Response(status_code=204)


class RagTokenRead(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_in: int
    rag_url: str
    access_level: Literal["read", "write"]


@router.post("/{item_id}/rag-token", response_model=RagTokenRead)
async def issue_project_rag_token(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    project = await session.get(Project, item_id)
    if project is None or project.is_draft:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    if UserRole(actor.role) == UserRole.ADMINISTRATOR:
        access_level = "write"
    else:
        access_level = await effective_access_level(identity, actor.id, ResourceType.PROJECT, item_id)
        if access_level is None:
            raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    if project.rag_definition_id is None:
        raise HTTPException(status_code=404, detail="El proyecto no tiene RAG asignado.")
    rag = await session.get(RagDefinition, project.rag_definition_id)
    if rag is None:
        raise HTTPException(status_code=404, detail="RAG no encontrado.")
    try:
        token = issue_rag_token(user_id=actor.id, project_id=item_id, rag_id=rag.id, access_level=access_level)
    except RagTokenUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RagTokenRead(
        token=token, expires_in=settings.RAG_TOKEN_TTL_MINUTES * 60,
        rag_url=rag.base_url, access_level=access_level,
    )


@router.get("/{item_id}/agents/{agent_id}/effective", response_model=ProjectAgentEffective)
async def get_effective_agent(item_id: UUID, agent_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    try:
        result = await project_service(session, resource_authorizer(identity, actor)).effective_agent(
            _actor(actor), item_id, agent_id
        )
        return effective_schema(result)
    except (ProjectForbidden, ProjectNotFound) as exc:
        raise _project_error(exc) from exc
    except (ProjectAssignmentError, MCPBindingError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}/bundle", response_model=ProjectBundle)
async def get_project_bundle(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    if UserRole(actor.role) != UserRole.ADMINISTRATOR and item_id not in await granted_resource_ids(
        identity, actor, ResourceType.PROJECT
    ):
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    data = await SqlAlchemyProjectRepository(session).get_project(item_id)
    if data is None or data.is_draft:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    assignments = project_assignment_service(session, resource_authorizer(identity, actor))
    try:
        for prompt_id in data.assignments.prompt_ids:
            await assignments.require_published(ResourceType.PROMPT, prompt_id)
        for skill_id in data.assignments.skill_ids:
            await assignments.require_published(ResourceType.SKILL, skill_id)
        for mcp_id in data.assignments.mcp_ids:
            await resource_authorizer(identity, actor)(ResourceType.MCP, mcp_id)
        effective = [
            await assignments.effective_agent(item_id, assignment, data.assignments.mcp_tools)
            for assignment in data.assignments.agents
        ]
    except (ProjectAssignmentError, MCPBindingError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    prompt_ids = {*data.assignments.prompt_ids, *(item.prompt_id for item in effective if item.prompt_id)}
    skill_ids = {*data.assignments.skill_ids, *(skill for item in effective for skill in item.skill_ids)}
    mcp_ids = {*data.assignments.mcp_ids, *(UUID(key) for item in effective for key in item.mcp_tools)}

    agents = []
    parents = await agent_parent_links(session, item_id)
    for item in effective:
        agent = await session.get(AgentConfig, item.agent_id)
        if agent is None:
            raise HTTPException(status_code=409, detail="Un agente del proyecto ya no está disponible.")
        agents.append(ProjectBundleAgent(
            id=agent.id, name=agent.name, role=agent.role,
            description=agent.description, version=agent.version,
            prompt_id=item.prompt_id, skill_ids=item.skill_ids, mcp_tools_json=item.mcp_tools,
            temperature=item.temperature, max_tokens=item.max_tokens,
            tools=list(agent.tools), requires_approval=agent.requires_approval,
            routing_instructions=agent.routing_instructions,
            agent_sections=dict(agent.agent_sections), template_content=agent.template_content,
            response_template=agent.response_template, response_template_name=agent.response_template_name,
            parent_agent_ids=parents.get(agent.id, []),
        ))
    providers = []
    for kind in data.assignments.provider_kinds:
        provider = await provider_by_kind(session, kind)
        if provider is None:
            raise HTTPException(status_code=409, detail="Un proveedor del proyecto ya no está disponible.")
        providers.append(ProjectBundleProvider(kind=provider.kind, display_name=provider.display_name, base_url=provider.base_url, auth_type=provider.auth_type, is_local=provider.is_local))
    prompts = []
    for prompt_id in prompt_ids:
        prompt = await session.get(PromptTemplate, prompt_id)
        if prompt is None:
            raise HTTPException(status_code=409, detail="Un prompt del proyecto ya no está disponible.")
        prompts.append(ProjectBundlePrompt(
            id=prompt.id, slug=prompt.slug, name=prompt.name, description=prompt.description,
            version=prompt.version, prompt_type=prompt.prompt_type, system_prompt=prompt.system_prompt,
            user_prompt_template=prompt.user_prompt_template, output_schema_json=prompt.output_schema_json,
            tools=list(prompt.tools),
        ))
    skills = []
    for skill_id in skill_ids:
        skill = await session.get(SkillPackage, skill_id)
        if skill is None:
            raise HTTPException(status_code=409, detail="Una skill del proyecto ya no está disponible.")
        skills.append(ProjectBundleSkill(
            id=skill.id, name=skill.name, title=skill.title, description=skill.description,
            format=skill.format, entrypoint=skill.entrypoint, files=dict(skill.files),
            tools=list(skill.tools), mcp_tools_json=dict(skill.mcp_tools_json),
            install_command=skill.install_command,
        ))
    mcp_servers = []
    for mcp_id in mcp_ids:
        server = await session.get(MCPServerConfig, mcp_id)
        if server is None:
            raise HTTPException(status_code=409, detail="Un MCP del proyecto ya no está disponible.")
        mcp_servers.append(ProjectBundleMCP(
            id=server.id, name=server.name, description=server.description,
            transport_type=server.transport_type, enabled_tools=list(server.enabled_tools_json),
            install_command=server.install_command,
        ))
    workflows = await project_workflows(session, item_id)
    chunks = await project_knowledge_chunks(session, item_id, [agent.id for agent in agents])
    knowledge = [
        ProjectBundleKnowledgeChunk(
            id=chunk.id, agent_id=chunk.agent_id, source_name=chunk.source_name, content=chunk.content,
            chunk_index=chunk.metadata_json.get("chunk_index"),
        ) for chunk in chunks
    ]
    rag = None
    project_row = await session.get(Project, item_id)
    if project_row is not None and project_row.rag_definition_id is not None:
        definition = await session.get(RagDefinition, project_row.rag_definition_id)
        if definition is None:
            raise HTTPException(status_code=409, detail="El RAG del proyecto ya no está disponible.")
        rag = ProjectBundleRag(id=definition.id, name=definition.name, base_url=definition.base_url)
    await resource_authorizer(identity, actor)(ResourceType.PROJECT, item_id)
    for agent in agents:
        await resource_authorizer(identity, actor)(ResourceType.AGENT, agent.id)
    return ProjectBundle(
        project=project_read_schema(data), agents=agents, prompts=prompts, skills=skills,
        mcp_servers=mcp_servers, providers=providers, workflows=[workflow_schema(item) for item in workflows],
        knowledge=knowledge, rag=rag, installation=project_installation(data.name, providers, mcp_servers, skills),
    )
