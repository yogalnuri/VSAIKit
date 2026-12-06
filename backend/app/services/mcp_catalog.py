"""Compatibility entry points for the MCP registry adapter."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.mcp_catalog import refresh_registry
from app.domain.mcp_catalog import MCPRegistryReader
from app.infrastructure.mcp_registry_repository import SqlAlchemyMCPRegistryRepository
from app.models import MCPRegistryCatalog


async def registry_status(session: AsyncSession) -> MCPRegistryCatalog:
    return await SqlAlchemyMCPRegistryRepository(session).status()


async def synchronize_registry(session: AsyncSession, reader: MCPRegistryReader) -> int:
    return await refresh_registry(SqlAlchemyMCPRegistryRepository(session), reader)
