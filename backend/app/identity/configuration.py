from collections.abc import Sequence
from typing import Annotated, Literal, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1 import agents, mcp_servers, models, prompts
from app.application.configuration_access import (
    ConfigurationInvalid, ConfigurationNotFound, Identified,
)
from app.application.agents import AgentConflict, AgentNotFound
from app.application.models import ModelConflict, ModelNotFound
from app.application.mcp_servers import MCPServerConflict, MCPServerNotFound
from app.application.prompts import PromptConflict, PromptNotFound
from app.composition import configuration_access, configuration_deletion, mcp_server_service
from app.domain.model_catalog import ModelSource
from app.identity.api import CurrentUser, IdentityRoute, Session, Token, require_admin, require_execution_access
from app.identity.tokens import execution_allowed
from app.identity.grants import ResourceType, authorize_resource
from app.schemas.configuration import (
    AgentCreate, AgentRead, AgentUpdate, AgentVersionRead, AgentVersionSummary,
    LLMModelCreate, LLMModelPage, LLMModelRead, LLMModelUpdate,
    ModelCatalogStatus, ModelCatalogSync,
    MCPRegistryPage, MCPRegistryStatus, MCPServerCreate, MCPServerRead, MCPServerUpdate, MCPToolRead,
    PromptCreate, PromptRead, PromptUpdate, PromptVersionRead, PromptVersionSummary,
)

router = APIRouter(route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]
T = TypeVar("T", bound=Identified)


def _access(session: AsyncSession, identity: AsyncSession, actor: CurrentUser):
    async def authorize(kind: ResourceType, item_id: UUID, modify: bool) -> bool:
        return await authorize_resource(identity, actor, kind, item_id, modify=modify)
    return configuration_access(session, authorize)


async def require_resource(identity: AsyncSession, actor: CurrentUser, kind: ResourceType, item_id: UUID,
                           *, modify: bool = False) -> None:
    try:
        await _access(identity, identity, actor).require(kind, item_id, modify)
    except ConfigurationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def visible(items: Sequence[T], identity: AsyncSession, actor: CurrentUser, kind: ResourceType) -> list[T]:
    return await _access(identity, identity, actor).visible(items, actor.role, kind)


async def _delete(session: AsyncSession, identity: AsyncSession, actor: CurrentUser,
                  kind: ResourceType, item_id: UUID) -> None:
    try:
        await configuration_deletion(session, identity).delete(actor.role, kind, item_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (AgentNotFound, ModelNotFound, MCPServerNotFound, PromptNotFound) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (AgentConflict, ModelConflict, MCPServerConflict, PromptConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/models", response_model=list[LLMModelRead])
async def list_models(session: DB, identity: Session, actor: CurrentUser):
    return await visible(await models.list_models(session), identity, actor, ResourceType.MODEL)


@router.get("/models/page", response_model=LLMModelPage)
async def paged_models(
    session: DB, identity: Session, actor: CurrentUser,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    source: ModelSource | None = None,
    q: Annotated[str, Query(max_length=200)] = "",
):
    visible_ids = await _access(session, identity, actor).visible_ids(actor.role, ResourceType.MODEL)
    return await models.model_page(session, page, page_size, visible_ids, source=source, q=q)


@router.post("/models", response_model=LLMModelRead, status_code=status.HTTP_201_CREATED)
async def create_model(payload: LLMModelCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await models.create_model(payload, session)


@router.get("/models/catalogs", response_model=list[ModelCatalogStatus])
async def model_catalogs(session: DB, actor: CurrentUser):
    require_admin(actor)
    return await models.catalog_status(session)


@router.post("/models/sync")
async def sync_models(payload: ModelCatalogSync, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await models.synchronize_catalog(payload, session)


@router.get("/models/{item_id}", response_model=LLMModelRead)
async def read_model(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MODEL, item_id)
    return await models.read_model(item_id, session)


@router.patch("/models/{item_id}", response_model=LLMModelRead)
@router.put("/models/{item_id}", response_model=LLMModelRead)
async def update_model(item_id: UUID, payload: LLMModelUpdate, session: DB,
                       identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MODEL, item_id, modify=True)
    return await models.update_model(item_id, payload, session)


@router.delete("/models/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await _delete(session, identity, actor, ResourceType.MODEL, item_id)
    return Response(status_code=204)


@router.post("/models/{item_id}/test", dependencies=[Depends(require_execution_access)])
async def test_model(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MODEL, item_id, modify=True)
    return await models.test_model(item_id, session)


@router.get("/prompts", response_model=list[PromptRead])
async def list_prompts(session: DB, identity: Session, actor: CurrentUser):
    items = await _access(session, identity, actor).editable(
        await prompts.list_prompts(session), actor.role, ResourceType.PROMPT
    )
    return [PromptRead.model_validate(item).model_copy(update={
        "can_modify": can_modify,
    }) for item, can_modify in items]


@router.post("/prompts", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def create_prompt(payload: PromptCreate, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    return await prompts.create_prompt(payload, session)


@router.get("/prompts/{item_id}", response_model=PromptRead)
async def read_prompt(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id)
    return await prompts.read_prompt(item_id, session)


@router.get("/prompts/{item_id}/versions", response_model=list[PromptVersionSummary])
async def list_prompt_versions(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id)
    return await prompts.list_versions(item_id, session)


@router.get("/prompts/{item_id}/versions/{version}", response_model=PromptVersionRead)
async def read_prompt_version(item_id: UUID, version: int, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id)
    result = await prompts.read_version(item_id, version, session)
    return result.model_copy(update={
        "can_modify": await authorize_resource(identity, actor, ResourceType.PROMPT, item_id, modify=True),
    })


@router.patch("/prompts/{item_id}", response_model=PromptRead)
@router.put("/prompts/{item_id}", response_model=PromptRead)
async def update_prompt(item_id: UUID, payload: PromptUpdate, session: DB,
                        identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id, modify=True)
    return await prompts.update_prompt(item_id, payload, session)


@router.delete("/prompts/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await _delete(session, identity, actor, ResourceType.PROMPT, item_id)
    return Response(status_code=204)


@router.post("/prompts/{item_id}/clone", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def clone_prompt(item_id: UUID, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await prompts.clone_prompt(item_id, session)


@router.get("/mcp-servers", response_model=list[MCPServerRead])
async def list_servers(session: DB, identity: Session, actor: CurrentUser):
    servers = await mcp_server_service(session).list()
    return [mcp_servers.masked(server) for server in
            await visible(servers, identity, actor, ResourceType.MCP)]


@router.post("/mcp-servers", response_model=MCPServerRead, status_code=status.HTTP_201_CREATED)
async def create_server(payload: MCPServerCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await mcp_servers.create_server(payload, session)


@router.get("/mcp-servers/catalog/page", response_model=MCPRegistryPage)
async def mcp_catalog_page(
    session: DB, actor: CurrentUser, kind: Literal["local", "remote", "unconfigured"] = "local",
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    q: Annotated[str, Query(max_length=200)] = "",
):
    return await mcp_servers.catalog_page(session, kind, page, page_size, q)


@router.get("/mcp-servers/catalog/status", response_model=MCPRegistryStatus)
async def mcp_catalog_status(session: DB, actor: CurrentUser):
    return await mcp_servers.catalog_status(session)


@router.post("/mcp-servers/catalog/refresh")
async def refresh_mcp_catalog(session: DB, actor: CurrentUser):
    require_admin(actor)
    return await mcp_servers.refresh_catalog(session)


@router.get("/mcp-servers/{item_id}", response_model=MCPServerRead)
async def read_server(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MCP, item_id)
    return await mcp_servers.read_server(item_id, session)


@router.patch("/mcp-servers/{item_id}", response_model=MCPServerRead)
@router.put("/mcp-servers/{item_id}", response_model=MCPServerRead)
async def update_server(item_id: UUID, payload: MCPServerUpdate, session: DB,
                        identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MCP, item_id, modify=True)
    return await mcp_servers.update_server(item_id, payload, session)


@router.post("/mcp-servers/{item_id}/discover", response_model=list[MCPToolRead])
async def discover_tools(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MCP, item_id, modify=True)
    return await mcp_servers.discover_tools(item_id, session)


@router.delete("/mcp-servers/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await _delete(session, identity, actor, ResourceType.MCP, item_id)
    return Response(status_code=204)


async def validate_agent_access(
    session: AsyncSession, identity: AsyncSession, actor: CurrentUser,
    model_id: UUID | None, prompt_id: UUID | None, mcp_ids: list[UUID],
) -> None:
    try:
        await _access(session, identity, actor).validate_agent_references(model_id, prompt_id, mcp_ids)
    except ConfigurationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/agents", response_model=list[AgentRead])
async def list_agents(session: DB, identity: Session, actor: CurrentUser, token: Token):
    items = await _access(session, identity, actor).editable(
        await agents.list_agents(session), actor.role, ResourceType.AGENT, execution_scope=lambda: execution_allowed(token)
    )
    return [AgentRead.model_validate(item).model_copy(update={
        "can_modify": can_modify,
    }) for item, can_modify in items]


@router.post("/agents", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(payload: AgentCreate, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    await validate_agent_access(
        session, identity, actor, payload.llm_model_id, payload.prompt_id, payload.allowed_mcp_ids,
    )
    return await agents.create_agent(payload, session)


@router.get("/agents/{item_id}", response_model=AgentRead)
async def read_agent(item_id: UUID, session: DB, identity: Session, actor: CurrentUser, token: Token):
    await require_resource(identity, actor, ResourceType.AGENT, item_id)
    agent = await agents.read_agent(item_id, session)
    if agent.is_draft and execution_allowed(token):
        raise HTTPException(status_code=404, detail="Agent has no published version")
    return agent


@router.get("/agents/{item_id}/versions", response_model=list[AgentVersionSummary])
async def list_agent_versions(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.AGENT, item_id)
    return await agents.list_versions(item_id, session)


@router.get("/agents/{item_id}/versions/{version}", response_model=AgentVersionRead)
async def read_agent_version(item_id: UUID, version: int, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.AGENT, item_id)
    result = await agents.read_version(item_id, version, session)
    return result.model_copy(update={
        "can_modify": await authorize_resource(identity, actor, ResourceType.AGENT, item_id, modify=True),
    })


@router.patch("/agents/{item_id}", response_model=AgentRead)
@router.put("/agents/{item_id}", response_model=AgentRead)
async def update_agent(item_id: UUID, payload: AgentUpdate, session: DB,
                       identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.AGENT, item_id, modify=True)
    agent = await agents.locked_agent(session, item_id)
    changes = payload.model_dump(exclude_unset=True)
    if payload.is_draft is False:
        from app.infrastructure.publications import PublicationStore
        store = PublicationStore(session)
        state = await store.find("agents", item_id, lock=True)
        skill_ids = (state.draft_snapshot or {}).get("skill_ids") if state else None
        if skill_ids is None:
            skill_ids = await store.agent_skill_ids(item_id)
        for skill_id in skill_ids:
            await require_resource(identity, actor, ResourceType.SKILL, UUID(skill_id))
    try:
        await _access(session, identity, actor).validate_agent_update(agent, changes)
    except ConfigurationInvalid as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ConfigurationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return await agents.update_agent(item_id, payload, session)


@router.delete("/agents/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await _delete(session, identity, actor, ResourceType.AGENT, item_id)
    return Response(status_code=204)
