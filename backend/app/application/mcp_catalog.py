"""Manual MCP registry refresh use case."""

from typing import Any, Protocol

from app.domain.mcp_catalog import MCPRegistryEntry, MCPRegistryError, MCPRegistryReader, registry_entries


class MCPRegistryRepository(Protocol):
    async def begin_refresh(self) -> None: ...

    async def mark_all_unavailable(self) -> None: ...

    async def upsert(self, entries: list[MCPRegistryEntry]) -> None: ...

    async def finish_refresh(self, pagination: list[Any], count: int) -> None: ...


async def refresh_registry(repository: MCPRegistryRepository, reader: MCPRegistryReader) -> int:
    """Stage a refresh; the caller owns the transaction and commits only on success."""
    await repository.begin_refresh()
    # Se conservan las entradas ausentes, pero dejan de estar disponibles.
    await repository.mark_all_unavailable()
    names: set[str] = set()
    pagination: list[Any] = []
    async for page in reader.pages():
        entries = registry_entries([page])
        for entry in entries:
            if entry.name in names:
                raise MCPRegistryError("El registro MCP repite un servidor entre páginas.")
            names.add(entry.name)
        if entries:
            await repository.upsert(entries)
        pagination.append(page["metadata"])
    await repository.finish_refresh(pagination, len(names))
    return len(names)
