"""SQL-backed MCP binding lookup."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.application.mcp_bindings import MCPBindingServer
from app.models import MCPServerConfig


class SqlAlchemyMCPBindingRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def get_server(self, server_id: UUID) -> MCPBindingServer | None:
        server = await self._session.get(MCPServerConfig, server_id)
        if server is None:
            return None
        return MCPBindingServer(server.name, server.is_active and not server.is_draft, list(server.enabled_tools_json))
