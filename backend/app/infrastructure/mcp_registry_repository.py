"""PostgreSQL adapter for the MCP registry catalog."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.mcp_catalog import MCPRegistryEntry
from app.models import MCPRegistryCatalog, MCPRegistryServer


class SqlAlchemyMCPRegistryRepository:
    def __init__(self, session: AsyncSession):
        self._session = session
        self._catalog: MCPRegistryCatalog | None = None

    async def status(self) -> MCPRegistryCatalog:
        await self._session.execute(text("SELECT pg_advisory_xact_lock(7823, 1)"))
        catalog = await self._session.scalar(
            select(MCPRegistryCatalog).where(MCPRegistryCatalog.source == "official")
        )
        if catalog is None:
            catalog = MCPRegistryCatalog(source="official", payload={})
            self._session.add(catalog)
        return catalog

    async def begin_refresh(self) -> None:
        self._catalog = await self.status()

    async def mark_all_unavailable(self) -> None:
        await self._session.execute(update(MCPRegistryServer).values(is_available=False))

    async def upsert(self, entries: list[MCPRegistryEntry]) -> None:
        values = [{
            "registry_name": entry.name, "title": entry.title, "description": entry.description,
            "version": entry.version, "packages": entry.packages, "remotes": entry.remotes,
            "metadata_json": entry.metadata, "is_available": entry.available,
        } for entry in entries]
        if not values:
            return
        statement = insert(MCPRegistryServer).values(values)
        await self._session.execute(statement.on_conflict_do_update(
            index_elements=["registry_name"],
            set_={**{key: getattr(statement.excluded, key) for key in values[0] if key != "registry_name"},
                  "updated_at": datetime.now(timezone.utc)},
        ))

    async def finish_refresh(self, pagination: list[Any], count: int) -> None:
        if self._catalog is None:
            raise RuntimeError("Registry refresh was not started")
        self._catalog.payload = {"pagination": pagination, "server_count": count}
        self._catalog.synced_at = datetime.now(timezone.utc)
        self._catalog.last_error = None
        await self._session.flush()
