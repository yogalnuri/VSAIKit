from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.api.v1.common import commit, get_or_404
from app.models import MCPServerConfig
from app.schemas.configuration import MCPServerCreate, MCPServerRead, MCPServerUpdate

router = APIRouter(
    prefix="/mcp-servers", tags=["mcp-servers"], dependencies=[Depends(get_current_user)]
)
DB = Annotated[AsyncSession, Depends(get_db)]
MASK = "********"


def masked(server: MCPServerConfig) -> MCPServerRead:
    data = {
        key: getattr(server, key)
        for key in MCPServerRead.model_fields
        if key != "env_vars_json"
    }
    data["env_vars_json"] = {key: MASK for key in server.env_vars_json}
    return MCPServerRead.model_validate(data)


@router.get("", response_model=list[MCPServerRead])
async def list_servers(session: DB):
    servers = (await session.scalars(select(MCPServerConfig).order_by(MCPServerConfig.name))).all()
    return [masked(server) for server in servers]


@router.post("", response_model=MCPServerRead, status_code=status.HTTP_201_CREATED)
async def create_server(payload: MCPServerCreate, session: DB):
    if MASK in payload.env_vars_json.values():
        raise HTTPException(status_code=422, detail="A masked value cannot be used for a new variable")
    server = MCPServerConfig(**payload.model_dump())
    session.add(server)
    await commit(session)
    await session.refresh(server)
    return masked(server)


@router.get("/{item_id}", response_model=MCPServerRead)
async def read_server(item_id: UUID, session: DB):
    return masked(await get_or_404(session, MCPServerConfig, item_id))


@router.patch("/{item_id}", response_model=MCPServerRead)
@router.put("/{item_id}", response_model=MCPServerRead)
async def update_server(item_id: UUID, payload: MCPServerUpdate, session: DB):
    server = await get_or_404(session, MCPServerConfig, item_id)
    changes = payload.model_dump(exclude_unset=True)
    if "env_vars_json" in changes:
        values = changes["env_vars_json"]
        for key, value in values.items():
            if value == MASK:
                if key not in server.env_vars_json:
                    raise HTTPException(status_code=422, detail="Masked variable does not exist")
                values[key] = server.env_vars_json[key]
    for key, value in changes.items():
        setattr(server, key, value)
    await commit(session)
    await session.refresh(server)
    return masked(server)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(item_id: UUID, session: DB):
    await session.delete(await get_or_404(session, MCPServerConfig, item_id))
    await commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
