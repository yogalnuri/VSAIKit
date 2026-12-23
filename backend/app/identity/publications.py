"""Identity-authorized publication API; publication uses existing validated use cases."""

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.authorization import ResourceType
from app.domain.publication import NoPublicationDraft, PublicationConflict
from app.identity.api import CurrentUser, IdentityRoute, Session
from app.identity.configuration import DB, require_resource, update_agent, update_prompt, update_server
from app.identity.projects import (
    permitted_project, resource_authorizer, _actor, _project_error,
)
from app.identity.skills import update_package
from app.infrastructure.publications import PublicationStore
from app.models import AgentConfig, MCPServerConfig, PromptTemplate, SkillPackage
from app.models.project import Project
from app.schemas.configuration import AgentUpdate, MCPServerUpdate, PromptUpdate, SkillUpdate
from app.schemas.project import ProjectInstallation, ProjectWrite
from app.schemas.project_workflow import ProjectWorkflowDefinition
from app.services.projects import draft_installation, project_write_data
from app.identity.models import IdentityUser
from app.composition import project_service
from app.application.projects import ProjectConflict, ProjectForbidden, ProjectNotFound
from app.domain.projects import ProjectAssignmentError
from app.domain.errors import MCPBindingError

Kind = Literal["agents", "prompts", "skills", "mcp-servers", "projects"]
router = APIRouter(prefix="/publications", tags=["publications"], route_class=IdentityRoute)
MODELS = {"agents": AgentConfig, "prompts": PromptTemplate, "skills": SkillPackage,
          "mcp-servers": MCPServerConfig, "projects": Project}
KINDS = {"agents": ResourceType.AGENT, "prompts": ResourceType.PROMPT,
         "skills": ResourceType.SKILL, "mcp-servers": ResourceType.MCP}


class PublishRequest(BaseModel):
    expected_draft_revision: int = Field(ge=1)


async def require_publication(kind: Kind, resource_id: UUID, session: AsyncSession,
                              identity: AsyncSession, actor: IdentityUser, *, modify: bool = False):
    if kind == "projects":
        return await permitted_project(session, actor, resource_id, lock=modify)
    await require_resource(identity, actor, KINDS[kind], resource_id, modify=modify)
    row = await (PublicationStore(session).lock_resource(MODELS[kind], resource_id)
                 if modify else session.get(MODELS[kind], resource_id))
    if row is None or getattr(row, "deleted_at", None) is not None:
        raise HTTPException(status_code=404, detail="Resource not found")
    return row


async def ensure_baseline(kind: Kind, row: Any, session: AsyncSession) -> PublicationStore:
    store = PublicationStore(session)
    if await store.find(kind, row.id) is None:
        snapshot = None
        if kind == "projects":
            from app.infrastructure.project_repository import SqlAlchemyProjectRepository
            snapshot = await SqlAlchemyProjectRepository(session).publication_snapshot(row.id)
        await store.baseline(kind, row, snapshot)
        await session.commit()
    return store


@router.get("/{kind}/{resource_id}")
async def publication_status(kind: Kind, resource_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    row = await require_publication(kind, resource_id, session, identity, actor)
    store = await ensure_baseline(kind, row, session)
    return await store.status(kind, resource_id)


@router.get("/{kind}/{resource_id}/versions")
async def publication_versions(kind: Kind, resource_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    row = await require_publication(kind, resource_id, session, identity, actor)
    store = await ensure_baseline(kind, row, session)
    return await store.versions(kind, resource_id)


@router.get("/projects/{resource_id}/installation", response_model=ProjectInstallation)
async def project_installation_preview(resource_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    row = await require_publication("projects", resource_id, session, identity, actor)
    store = await ensure_baseline("projects", row, session)
    state = await store.find("projects", resource_id)
    return await draft_installation(
        session, (state.draft_snapshot if state else None) or {}, resource_authorizer(identity, actor)
    )


def update_payload(schema: Any, snapshot: dict[str, Any]) -> Any:
    return schema.model_validate({key: value for key, value in snapshot.items()
                                  if key in schema.model_fields} | {"is_draft": False})


@router.post("/{kind}/{resource_id}/publish")
async def publish_resource(kind: Kind, resource_id: UUID, payload: PublishRequest,
                           session: DB, identity: Session, actor: CurrentUser):
    await require_publication(kind, resource_id, session, identity, actor, modify=True)
    store = PublicationStore(session)
    try:
        state = await store.require_draft(kind, resource_id, payload.expected_draft_revision)
        snapshot = dict(state.draft_snapshot)
        snapshot["expected_draft_revision"] = payload.expected_draft_revision
        if kind == "agents":
            await update_agent(resource_id, update_payload(AgentUpdate, snapshot), session, identity, actor)
        elif kind == "prompts":
            await update_prompt(resource_id, update_payload(PromptUpdate, snapshot), session, identity, actor)
        elif kind == "mcp-servers":
            await update_server(resource_id, update_payload(MCPServerUpdate, snapshot), session, identity, actor)
        elif kind == "skills":
            await update_package(resource_id, update_payload(SkillUpdate, snapshot), session, identity, actor)
        else:
            project_payload = update_payload(ProjectWrite, snapshot)
            definitions = [ProjectWorkflowDefinition.model_validate({
                key: value for key, value in item.items() if key in ProjectWorkflowDefinition.model_fields
            }) for item in snapshot.get("workflows", [])]
            assigned = {item.agent_id for item in project_payload.agents}
            for definition in definitions:
                if not definition.agent_ids().issubset(assigned):
                    raise HTTPException(status_code=422, detail="Workflow agents must be assigned to project")
            # La validación de asignaciones revalida todos los recursos y permisos antes del commit.
            service = project_service(session, resource_authorizer(identity, actor))
            await service.validate(_actor(actor), resource_id, project_write_data(project_payload))
            from app.infrastructure.project_repository import SqlAlchemyProjectRepository
            repo = SqlAlchemyProjectRepository(session)
            await repo.replace_assignments(resource_id, project_write_data(project_payload))
            await repo.commit()
        return await store.status(kind, resource_id)
    except PublicationConflict as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except NoPublicationDraft as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ProjectAssignmentError, MCPBindingError) as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ProjectConflict, ProjectForbidden, ProjectNotFound) as exc:
        await session.rollback()
        raise _project_error(exc) from exc
