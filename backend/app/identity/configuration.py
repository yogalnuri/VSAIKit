from collections.abc import Sequence
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.api.v1 import agents, mcp_servers, models, prompts
from app.api.v1.common import get_or_404
from app.db.base import Base
from app.domain.authorization import UserRole
from app.identity.api import CurrentUser, IdentityRoute, Session, require_admin, require_execution_access
from app.identity.grants import ResourceType, authorize_resource, remove_resource_grants
from app.models import AgentConfig, LLMModelConfig, MCPServerConfig, PromptTemplate
from app.schemas.configuration import (
    AgentCreate, AgentRead, AgentUpdate, LLMModelCreate, LLMModelRead, LLMModelUpdate,
    MCPServerCreate, MCPServerRead, MCPServerUpdate, MCPToolRead,
    PromptCreate, PromptRead, PromptUpdate,
)

router = APIRouter(route_class=IdentityRoute)
DB = Annotated[AsyncSession, Depends(get_db)]
T = TypeVar("T", bound=Base)


async def require_resource(identity: AsyncSession, actor: CurrentUser, kind: ResourceType, item_id: UUID,
                           *, modify: bool = False) -> None:
    if not await authorize_resource(identity, actor, kind, item_id, modify=modify):
        raise HTTPException(status_code=404, detail="Resource not found")


async def visible(items: Sequence[T], identity: AsyncSession, actor: CurrentUser, kind: ResourceType) -> list[T]:
    if actor.role == UserRole.ADMINISTRATOR:
        return list(items)
    return [item for item in items if await authorize_resource(identity, actor, kind, item.id)]


@router.get("/models", response_model=list[LLMModelRead])
async def list_models(session: DB, identity: Session, actor: CurrentUser):
    return await visible(await models.list_models(session), identity, actor, ResourceType.MODEL)


@router.post("/models", response_model=LLMModelRead, status_code=status.HTTP_201_CREATED)
async def create_model(payload: LLMModelCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await models.create_model(payload, session)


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
    require_admin(actor)
    if await session.get(LLMModelConfig, item_id) is not None:
        await models.delete_model(item_id, session)
    await remove_resource_grants(identity, ResourceType.MODEL, item_id)
    return Response(status_code=204)


@router.post("/models/{item_id}/test", dependencies=[Depends(require_execution_access)])
async def test_model(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.MODEL, item_id, modify=True)
    return await models.test_model(item_id, session)


@router.get("/prompts", response_model=list[PromptRead])
async def list_prompts(session: DB, identity: Session, actor: CurrentUser):
    return await visible(await prompts.list_prompts(session), identity, actor, ResourceType.PROMPT)


@router.post("/prompts", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def create_prompt(payload: PromptCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await prompts.create_prompt(payload, session)


@router.get("/prompts/{item_id}", response_model=PromptRead)
async def read_prompt(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id)
    return await prompts.read_prompt(item_id, session)


@router.patch("/prompts/{item_id}", response_model=PromptRead)
@router.put("/prompts/{item_id}", response_model=PromptRead)
async def update_prompt(item_id: UUID, payload: PromptUpdate, session: DB,
                        identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.PROMPT, item_id, modify=True)
    return await prompts.update_prompt(item_id, payload, session)


@router.delete("/prompts/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_prompt(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    if await session.get(PromptTemplate, item_id) is not None:
        await prompts.delete_prompt(item_id, session)
    await remove_resource_grants(identity, ResourceType.PROMPT, item_id)
    return Response(status_code=204)


@router.post("/prompts/{item_id}/clone", response_model=PromptRead, status_code=status.HTTP_201_CREATED)
async def clone_prompt(item_id: UUID, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await prompts.clone_prompt(item_id, session)


@router.get("/mcp-servers", response_model=list[MCPServerRead])
async def list_servers(session: DB, identity: Session, actor: CurrentUser):
    servers = (await session.scalars(select(MCPServerConfig).order_by(MCPServerConfig.name))).all()
    return [mcp_servers.masked(server) for server in
            await visible(servers, identity, actor, ResourceType.MCP)]


@router.post("/mcp-servers", response_model=MCPServerRead, status_code=status.HTTP_201_CREATED)
async def create_server(payload: MCPServerCreate, session: DB, actor: CurrentUser):
    require_admin(actor)
    return await mcp_servers.create_server(payload, session)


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
    require_admin(actor)
    if await session.get(MCPServerConfig, item_id) is not None:
        await mcp_servers.delete_server(item_id, session)
    await remove_resource_grants(identity, ResourceType.MCP, item_id)
    return Response(status_code=204)


async def validate_agent_access(
    session: AsyncSession, identity: AsyncSession, actor: CurrentUser,
    model_id: UUID, prompt_id: UUID, mcp_ids: list[UUID],
) -> None:
    for kind, model, item_ids in (
        (ResourceType.MODEL, LLMModelConfig, [model_id]),
        (ResourceType.PROMPT, PromptTemplate, [prompt_id]),
        (ResourceType.MCP, MCPServerConfig, mcp_ids),
    ):
        for item_id in set(item_ids):
            await require_resource(identity, actor, kind, item_id)
            await get_or_404(session, model, item_id)


@router.get("/agents", response_model=list[AgentRead])
async def list_agents(session: DB, identity: Session, actor: CurrentUser):
    return await visible(await agents.list_agents(session), identity, actor, ResourceType.AGENT)


@router.post("/agents", response_model=AgentRead, status_code=status.HTTP_201_CREATED)
async def create_agent(payload: AgentCreate, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    await validate_agent_access(
        session, identity, actor, payload.llm_model_id, payload.prompt_id, payload.allowed_mcp_ids,
    )
    return await agents.create_agent(payload, session)


@router.get("/agents/{item_id}", response_model=AgentRead)
async def read_agent(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.AGENT, item_id)
    return await agents.read_agent(item_id, session)


@router.patch("/agents/{item_id}", response_model=AgentRead)
@router.put("/agents/{item_id}", response_model=AgentRead)
async def update_agent(item_id: UUID, payload: AgentUpdate, session: DB,
                       identity: Session, actor: CurrentUser):
    await require_resource(identity, actor, ResourceType.AGENT, item_id, modify=True)
    agent = await get_or_404(session, AgentConfig, item_id)
    changes = payload.model_dump(exclude_unset=True)
    try:
        mcp_ids = [UUID(str(value)) for value in changes.get("allowed_mcp_ids", agent.allowed_mcp_ids)]
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Invalid MCP server configuration") from exc
    await validate_agent_access(
        session, identity, actor, changes.get("llm_model_id", agent.llm_model_id),
        changes.get("prompt_id", agent.prompt_id), mcp_ids,
    )
    return await agents.update_agent(item_id, payload, session)


@router.delete("/agents/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(item_id: UUID, session: DB, identity: Session, actor: CurrentUser):
    require_admin(actor)
    if await session.get(AgentConfig, item_id) is not None:
        await agents.delete_agent(item_id, session)
    await remove_resource_grants(identity, ResourceType.AGENT, item_id)
    return Response(status_code=204)
