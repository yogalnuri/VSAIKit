from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.application.projects import ProjectConflict, ProjectForbidden, ProjectNotFound
from app.composition import project_assignment_service, project_service
from app.domain.authorization import AccessContext, ResourceType, UserRole
from app.domain.errors import MCPBindingError
from app.domain.projects import ProjectAssignmentError, can_manage_projects
from app.identity.api import CurrentUser, IdentityRoute, Session
from app.identity.grants import authorize_resource, granted_resource_ids
from app.identity.models import IdentityUser
from app.infrastructure.project_repository import SqlAlchemyProjectRepository
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate, SkillPackage
from app.models.project import Project, ProjectAgent, ProjectWorkflow
from app.schemas.project import (
    ProjectAgentEffective, ProjectBundle, ProjectBundleAgent, ProjectBundleMCP, ProjectBundleModel,
    ProjectBundlePrompt, ProjectBundleSkill, ProjectRead, ProjectWrite,
)
from app.services.projects import (
    Authorize, effective_schema, project_read_schema, project_write_data,
)
from app.schemas.project_workflow import ProjectWorkflowDefinition, ProjectWorkflowRead, ProjectWorkflowUpdate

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
    assigned = set((await session.scalars(
        select(ProjectAgent.agent_id).where(ProjectAgent.project_id == project_id)
    )).all())
    if not definition.agent_ids().issubset(assigned):
        raise HTTPException(status_code=422, detail="Todos los agentes del flujo deben estar asignados al proyecto.")
    assignments = project_assignment_service(session, resource_authorizer(identity, actor))
    for agent_id in definition.agent_ids():
        try:
            await assignments.require_published(ResourceType.AGENT, agent_id)
        except ProjectAssignmentError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


async def require_workflow_agents_preserved(session: AsyncSession, project_id: UUID, payload: ProjectWrite) -> None:
    assigned = {item.agent_id for item in payload.agents}
    workflows = (await session.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == project_id)
    )).all()
    for workflow in workflows:
        definition = ProjectWorkflowDefinition.model_validate(workflow.definition_json)
        if not definition.agent_ids().issubset(assigned):
            raise HTTPException(
                status_code=409,
                detail="Modifica o elimina los flujos que usan un agente antes de quitarlo del proyecto.",
            )


@router.get("/{item_id}/workflows", response_model=list[ProjectWorkflowRead])
async def list_project_workflows(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    if UserRole(actor.role) != UserRole.ADMINISTRATOR and item_id not in await granted_resource_ids(
        identity, actor, ResourceType.PROJECT
    ):
        await permitted_project(session, actor, item_id)
    elif await session.get(Project, item_id) is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    workflows = (await session.scalars(
        select(ProjectWorkflow).where(ProjectWorkflow.project_id == item_id).order_by(ProjectWorkflow.created_at)
    )).all()
    return [workflow_schema(workflow) for workflow in workflows]


@router.post("/{item_id}/workflows", response_model=ProjectWorkflowRead, status_code=status.HTTP_201_CREATED)
async def create_project_workflow(
    item_id: UUID, payload: ProjectWorkflowDefinition, session: DB, identity: Session, actor: CurrentUser,
):
    await permitted_project(session, actor, item_id, lock=True)
    await validate_workflow_agents(session, identity, actor, item_id, payload)
    workflow = ProjectWorkflow(project_id=item_id, definition_json=payload.model_dump(mode="json"), version=1)
    session.add(workflow)
    await session.commit()
    await session.refresh(workflow)
    return workflow_schema(workflow)


@router.put("/{item_id}/workflows/{workflow_id}", response_model=ProjectWorkflowRead)
async def update_project_workflow(
    item_id: UUID, workflow_id: UUID, payload: ProjectWorkflowUpdate,
    session: DB, identity: Session, actor: CurrentUser,
):
    await permitted_project(session, actor, item_id, lock=True)
    workflow = await session.scalar(
        select(ProjectWorkflow).where(
            ProjectWorkflow.id == workflow_id, ProjectWorkflow.project_id == item_id,
        ).with_for_update().execution_options(populate_existing=True)
    )
    if workflow is None:
        raise HTTPException(status_code=404, detail="Flujo no encontrado.")
    if workflow.version != payload.expected_version:
        raise HTTPException(status_code=409, detail="El flujo ha cambiado; recarga antes de guardar.")
    await validate_workflow_agents(session, identity, actor, item_id, payload)
    workflow.definition_json = payload.model_dump(mode="json", exclude={"expected_version"})
    workflow.version += 1
    await session.commit()
    return workflow_schema(workflow)


@router.delete("/{item_id}/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project_workflow(item_id: UUID, workflow_id: UUID, session: DB, actor: CurrentUser):
    await permitted_project(session, actor, item_id, lock=True)
    workflow = await session.scalar(select(ProjectWorkflow).where(
        ProjectWorkflow.id == workflow_id, ProjectWorkflow.project_id == item_id,
    ))
    if workflow is None:
        raise HTTPException(status_code=404, detail="Flujo no encontrado.")
    await session.delete(workflow)
    await session.commit()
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
async def create_project(payload: ProjectWrite, session: DB, identity: Session, actor: CurrentUser):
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
async def update_project(item_id: UUID, payload: ProjectWrite, session: DB, identity: Session, actor: CurrentUser):
    try:
        await permitted_project(session, actor, item_id, lock=True)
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
    if data is None:
        raise HTTPException(status_code=404, detail="Proyecto no encontrado.")
    assignments = project_assignment_service(session, resource_authorizer(identity, actor))
    try:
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
    for item in effective:
        agent = await session.get(AgentConfig, item.agent_id)
        agents.append(ProjectBundleAgent(
            id=agent.id, name=agent.name, role=agent.role,
            description=agent.description, version=agent.version,
            prompt_id=item.prompt_id, skill_ids=item.skill_ids, mcp_tools_json=item.mcp_tools,
            tools=list(agent.tools), requires_approval=agent.requires_approval,
            routing_instructions=agent.routing_instructions,
            agent_sections=dict(agent.agent_sections), llm_model_id=agent.llm_model_id,
            response_template=agent.response_template,
        ))
    model_ids = {agent.llm_model_id for agent in agents if agent.llm_model_id is not None}
    models = []
    for model_id in model_ids:
        model = await session.get(LLMModelConfig, model_id)
        if model is not None:
            models.append(ProjectBundleModel(
                id=model.id, name=model.name, provider=model.provider, model_identifier=model.model_identifier,
            ))
    prompts = []
    for prompt_id in prompt_ids:
        prompt = await session.get(PromptTemplate, prompt_id)
        if prompt is not None:
            prompts.append(ProjectBundlePrompt(
                id=prompt.id, slug=prompt.slug, name=prompt.name, description=prompt.description,
                version=prompt.version, system_prompt=prompt.system_prompt,
                user_prompt_template=prompt.user_prompt_template, output_schema_json=prompt.output_schema_json,
                tools=list(prompt.tools),
            ))
    skills = []
    for skill_id in skill_ids:
        skill = await session.get(SkillPackage, skill_id)
        if skill is not None:
            skills.append(ProjectBundleSkill(
                id=skill.id, name=skill.name, title=skill.title, description=skill.description,
                format=skill.format, entrypoint=skill.entrypoint, files=dict(skill.files),
                tools=list(skill.tools), mcp_tools_json=dict(skill.mcp_tools_json),
            ))
    mcp_servers = []
    for mcp_id in mcp_ids:
        server = await session.get(MCPServerConfig, mcp_id)
        if server is not None:
            mcp_servers.append(ProjectBundleMCP(
                id=server.id, name=server.name, description=server.description,
                transport_type=server.transport_type, enabled_tools=list(server.enabled_tools_json),
            ))
    return ProjectBundle(
        project=project_read_schema(data), agents=agents, prompts=prompts, skills=skills,
        mcp_servers=mcp_servers, models=models,
    )
