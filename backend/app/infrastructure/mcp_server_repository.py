"""MCP configuration and registry query adapters."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.mcp_servers import (
    MCPServer, MCPServerConflict, MCPServerInvalid, RegistryItem, RegistryPage, RegistryStatus,
)
from app.models import MCPRegistryCatalog, MCPRegistryServer, MCPServerConfig
from app.schemas.configuration import MCPServerCreate
from app.infrastructure.publications import PublicationStore


def _snapshot(server: MCPServerConfig) -> MCPServer:
    return MCPServer(
        server.id, server.name, server.description, server.deployment_type, server.registry_id,
        server.transport_type, server.command_or_url, list(server.args_json), dict(server.env_vars_json),
        list(server.enabled_tools_json), dict(server.headers_json), server.is_active,
        list(server.discovered_tools_json), server.created_at, server.updated_at, server.is_draft,
        install_command=server.install_command,
    )


class PydanticMCPServerValidator:
    def validate(self, values: dict[str, Any]) -> dict[str, Any]:
        try:
            return MCPServerCreate.model_validate(values).model_dump()
        except ValidationError as exc:
            raise MCPServerInvalid("Conexión MCP inválida. Revisa transporte, URL y cabeceras.") from exc


class SqlAlchemyMCPServerRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def _commit(self) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise MCPServerConflict("Resource conflicts with existing data or is still referenced") from exc

    async def list(self) -> list[MCPServer]:
        servers = (await self._session.scalars(select(MCPServerConfig).order_by(MCPServerConfig.name))).all()
        return [_snapshot(server) for server in servers]

    async def get(self, item_id: UUID, *, lock: bool = False) -> MCPServer | None:
        if lock:
            server = (await self._session.scalars(
                select(MCPServerConfig).where(MCPServerConfig.id == item_id)
                .with_for_update().execution_options(populate_existing=True)
            )).one_or_none()
        else:
            server = await self._session.get(MCPServerConfig, item_id)
        if server is not None and lock:
            server = await PublicationStore(self._session).working("mcp-servers", server)
        return None if server is None else _snapshot(server)

    async def registry_exists(self, registry_id: UUID) -> bool:
        return await self._session.get(MCPRegistryServer, registry_id) is not None

    async def create(self, values: dict[str, Any]) -> MCPServer:
        server = MCPServerConfig(**values)
        self._session.add(server)
        await self._session.flush()
        await self._session.refresh(server)
        await PublicationStore(self._session).baseline("mcp-servers", server)
        await self._commit()
        await self._session.refresh(server)
        return _snapshot(server)

    async def update(self, item_id: UUID, values: dict[str, Any]) -> MCPServer:
        server = await self._session.get(MCPServerConfig, item_id)
        if server is None:
            raise RuntimeError("MCP server disappeared during update")
        expected = values.pop("expected_draft_revision", None)
        expected_published = values.pop("expected_published_version", None)
        result = await PublicationStore(self._session).save(
            "mcp-servers", server, values, draft=values.get("is_draft", True), expected=expected,
            expected_published=expected_published,
        )
        await self._commit()
        await self._session.refresh(server)
        if result["is_draft"]:
            server = await PublicationStore(self._session).working("mcp-servers", server)
        return _snapshot(server)

    async def save_discovered(self, item_id: UUID, tools: list[dict[str, Any]]) -> None:
        server = await self._session.get(MCPServerConfig, item_id)
        if server is None:
            raise RuntimeError("MCP server disappeared during discovery")
        await PublicationStore(self._session).save("mcp-servers", server, {
            "enabled_tools_json": [tool["name"] for tool in tools], "discovered_tools_json": tools,
        }, draft=True)
        await self._commit()

    async def delete(self, item_id: UUID) -> None:
        server = await self._session.get(MCPServerConfig, item_id)
        if server is None:
            raise RuntimeError("MCP server disappeared during deletion")
        await self._session.delete(server)
        await self._commit()

    async def registry_page(
        self, kind: Literal["local", "remote", "unconfigured"], page: int, page_size: int, query: str
    ) -> RegistryPage:
        local = func.jsonb_array_length(MCPRegistryServer.packages)
        remote = func.jsonb_array_length(MCPRegistryServer.remotes)
        condition = local > 0 if kind == "local" else remote > 0 if kind == "remote" else and_(local == 0, remote == 0)
        if query.strip():
            condition = and_(condition, or_(
                MCPRegistryServer.registry_name.icontains(query.strip(), autoescape=True),
                MCPRegistryServer.title.icontains(query.strip(), autoescape=True),
            ))
        total = await self._session.scalar(select(func.count()).select_from(MCPRegistryServer).where(condition))
        rows = (await self._session.scalars(select(MCPRegistryServer).where(condition)
            .order_by(MCPRegistryServer.title, MCPRegistryServer.id)
            .offset((page - 1) * page_size).limit(page_size))).all()
        items = [RegistryItem(
            id=item.id, registry_name=item.registry_name, title=item.title, description=item.description,
            version=item.version, packages=item.packages, remotes=item.remotes, metadata_json=item.metadata_json,
            is_available=item.is_available, created_at=item.created_at, updated_at=item.updated_at,
        ) for item in rows]
        return RegistryPage(items, total or 0)

    async def registry_status(self) -> RegistryStatus:
        catalog = await self._session.scalar(
            select(MCPRegistryCatalog).where(MCPRegistryCatalog.source == "official")
        )
        return RegistryStatus(catalog.synced_at, catalog.last_error) if catalog else RegistryStatus(None, None)
