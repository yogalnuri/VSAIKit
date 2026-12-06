import asyncio
import json
from typing import Any, AsyncIterator

import httpx

from app.domain.mcp_catalog import MCPRegistryError, registry_objects


class HttpMCPRegistryReader:
    async def pages(self) -> AsyncIterator[dict[str, Any]]:
        cursors: set[str] = set()
        params = {"limit": "100", "version": "latest"}
        try:
            async with asyncio.timeout(600):
                async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
                    while True:
                        async with client.stream(
                            "GET", "https://registry.modelcontextprotocol.io/v0.1/servers", params=params,
                        ) as response:
                            response.raise_for_status()
                            content = bytearray()
                            async for chunk in response.aiter_bytes():
                                content.extend(chunk)
                                if len(content) > 16 * 1024 * 1024:
                                    raise MCPRegistryError("Una página del registro MCP supera 16 MiB.")
                        page = json.loads(content)
                        if not isinstance(page, dict) or not isinstance(page.get("metadata"), dict) or "servers" not in page:
                            raise MCPRegistryError("Respuesta del registro MCP inválida.")
                        count = page["metadata"].get("count")
                        if type(count) is not int or count != len(registry_objects(page["servers"])):
                            raise MCPRegistryError("El número de registros MCP no coincide con la página.")
                        yield page
                        cursor = page["metadata"].get("nextCursor")
                        if cursor is None or cursor == "":
                            break
                        if not isinstance(cursor, str) or cursor in cursors:
                            raise MCPRegistryError("Cursor de paginación MCP inválido o repetido.")
                        cursors.add(cursor)
                        params["cursor"] = cursor
        except httpx.HTTPStatusError as exc:
            raise MCPRegistryError(f"El registro MCP respondió HTTP {exc.response.status_code}.") from exc
        except (httpx.RequestError, TimeoutError) as exc:
            raise MCPRegistryError("No se pudo descargar el catálogo MCP dentro del tiempo permitido.") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise MCPRegistryError("El registro MCP devolvió JSON inválido.") from exc
