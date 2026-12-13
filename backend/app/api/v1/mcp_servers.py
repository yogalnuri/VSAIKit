import logging
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.api.v1.common import commit
from app.application.mcp_servers import (
    MASK as MASK, MCPServer, MCPServerChanged, MCPServerConflict, MCPServerInvalid, MCPServerNotFound,
    MCPServerSensitiveOutput, contains_secret as contains_secret,
)
from app.composition import mcp_server_service
from app.domain.errors import MCPConfigurationError, MCPManagerError, MCPTimeoutError
from app.models import MCPServerConfig
from app.schemas.configuration import (
    MCPRegistryPage, MCPRegistryStatus, MCPServerCreate, MCPServerRead, MCPServerUpdate, MCPToolRead,
)
from app.domain.mcp_catalog import MCPRegistryError
from app.infrastructure.mcp_catalog import HttpMCPRegistryReader
from app.services.mcp_catalog import registry_status, synchronize_registry
from app.services.mcp_manager import MCPManager
from app.domain.publication import PublicationConflict, sanitize_snapshot

router = APIRouter(
    prefix="/mcp-servers", tags=["mcp-servers"], dependencies=[Depends(get_current_user)]
)
DB = Annotated[AsyncSession, Depends(get_db)]
logger = logging.getLogger(__name__)


def masked(server: MCPServer | MCPServerConfig) -> MCPServerRead:
    data = {
        key: getattr(server, key)
        for key in MCPServerRead.model_fields
        if key not in ("env_vars_json", "headers_json")
    }
    data["env_vars_json"] = {key: MASK for key in server.env_vars_json}
    data["headers_json"] = {key: MASK for key in server.headers_json}
    data["env_vars_json"] = dict(server.env_vars_json)
    data["headers_json"] = dict(server.headers_json)
    return MCPServerRead.model_validate(sanitize_snapshot("mcp-servers", data))


@router.get("", response_model=list[MCPServerRead])
async def list_servers(session: DB):
    servers = await mcp_server_service(session).list()
    return [masked(server) for server in servers]


@router.get("/catalog/page", response_model=MCPRegistryPage)
async def catalog_page(
    session: DB, kind: Literal["local", "remote", "unconfigured"] = "local",
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    q: Annotated[str, Query(max_length=200)] = "",
):
    result = await mcp_server_service(session).registry_page(kind, page, page_size, q)
    return MCPRegistryPage(items=result.items, total=result.total, page=page, page_size=page_size, kind=kind, query=q)


@router.get("/catalog/status", response_model=MCPRegistryStatus)
async def catalog_status(session: DB):
    return await mcp_server_service(session).registry_status()


@router.post("/catalog/refresh")
async def refresh_catalog(session: DB):
    try:
        count = await synchronize_registry(session, HttpMCPRegistryReader())
    except MCPRegistryError as exc:
        logger.warning("MCP registry refresh failed: %s", exc)
        await session.rollback()
        catalog = await registry_status(session)
        catalog.last_error = str(exc)
        await commit(session)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    await commit(session)
    return {"servers": count}


async def validate_registry(session: AsyncSession, registry_id: UUID | None) -> None:
    try:
        await mcp_server_service(session).validate_registry(registry_id)
    except MCPServerInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("", response_model=MCPServerRead, status_code=status.HTTP_201_CREATED)
async def create_server(payload: MCPServerCreate, session: DB):
    try:
        return masked(await mcp_server_service(session).create(payload.model_dump()))
    except MCPServerInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (MCPServerConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{item_id}", response_model=MCPServerRead)
async def read_server(item_id: UUID, session: DB):
    try:
        return masked(await mcp_server_service(session).get(item_id))
    except MCPServerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{item_id}/discover", response_model=list[MCPToolRead])
async def discover_tools(item_id: UUID, session: DB):
    try:
        return await mcp_server_service(session).discover(item_id, MCPManager())
    except MCPServerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (MCPServerChanged, MCPServerConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except MCPServerSensitiveOutput as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except MCPConfigurationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except MCPTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except MCPManagerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

@router.patch("/{item_id}", response_model=MCPServerRead)
@router.put("/{item_id}", response_model=MCPServerRead)
async def update_server(item_id: UUID, payload: MCPServerUpdate, session: DB):
    try:
        return masked(await mcp_server_service(session).update(item_id, payload.model_dump(exclude_unset=True)))
    except MCPServerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MCPServerInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (MCPServerConflict, PublicationConflict) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_server(item_id: UUID, session: DB):
    try:
        await mcp_server_service(session).delete(item_id)
    except MCPServerNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except MCPServerConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
