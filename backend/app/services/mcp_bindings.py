"""Compatibility entry point for MCP binding validation."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.mcp_bindings import normalize_bindings
from app.infrastructure.mcp_bindings import SqlAlchemyMCPBindingRepository


async def normalize_mcp_bindings(
    session: AsyncSession, ids: list[UUID] | list[str], tools: dict[str, list[str]] | None,
    current: dict[str, list[str]] | None = None, *, draft: bool = False,
) -> dict[str, list[str]]:
    return await normalize_bindings(SqlAlchemyMCPBindingRepository(session), ids, tools, current, draft=draft)
