import asyncio
import os
import socket
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.domain.errors import MCPConfigurationError, MCPManagerError, MCPTimeoutError
from app.infrastructure.publications import PublicationStore
from app.models import MCPRegistryServer, MCPServerConfig
from app.services.mcp_manager import MCPManager
from tests.test_phase1 import login, phase_client

pytestmark = pytest.mark.asyncio
TEST_SERVER = str(Path(__file__).with_name("mcp_test_server.py"))


def config(transport="stdio"):
    return MCPServerConfig(
        name="test-server", transport_type=transport, command_or_url=sys.executable,
        args_json=[TEST_SERVER], env_vars_json={"MCP_TEST_VALUE": "configured"},
        enabled_tools_json=["echo"], is_active=True,
    )


async def test_stdio_discovery_execution_and_permissions():
    manager = MCPManager()
    server = config()
    tools = await manager.list_tools(server)
    assert [tool["name"] for tool in tools] == ["echo", "wait"]
    assert tools[0]["inputSchema"]["properties"]["message"]["type"] == "string"
    result = await manager.execute_tool(server, "echo", {"message": "hello"})
    assert result["isError"] is False
    assert result["content"][0]["text"] == "hello:configured"
    with pytest.raises(MCPConfigurationError):
        await manager.execute_tool(server, "other", {})
    server.is_active = False
    with pytest.raises(MCPConfigurationError):
        await manager.list_tools(server)
    with pytest.raises(MCPConfigurationError):
        await manager.execute_tool(server, "echo", {})


async def test_sse_discovery_and_execution():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable, TEST_SERVER, "sse", str(port),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(15):
            while True:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                    writer.close()
                    await writer.wait_closed()
                    break
                except OSError:
                    if process.returncode is not None:
                        raise RuntimeError("Test MCP server failed to start")
                    await asyncio.sleep(0.1)
        server = config("sse")
        server.command_or_url = f"http://127.0.0.1:{port}/sse"
        manager = MCPManager()
        assert [tool["name"] for tool in await manager.list_tools(server)] == ["echo", "wait"]
        result = await manager.execute_tool(server, "echo", {"message": "hello"})
        assert result["content"][0]["text"] == "hello:unset"
    finally:
        if process.returncode is None:
            process.terminate()
        await process.wait()


async def test_pagination_and_timeout_cleanup(monkeypatch):
    manager = MCPManager(timeout_seconds=0.05)
    server = config()
    first = SimpleNamespace(
        tools=[SimpleNamespace(name="one", description=None, inputSchema={"type": "object"})],
        nextCursor="next",
    )
    second = SimpleNamespace(
        tools=[SimpleNamespace(name="two", description="second", inputSchema={"type": "object"})],
        nextCursor=None,
    )
    session = SimpleNamespace(list_tools=AsyncMock(side_effect=[first, second]))

    @asynccontextmanager
    async def connected(_):
        yield session

    monkeypatch.setattr(manager, "_session", connected)
    assert [tool["name"] for tool in await manager.list_tools(server)] == ["one", "two"]
    assert session.list_tools.await_args_list[1].kwargs["params"].cursor == "next"
    session.list_tools.side_effect = [first, first]
    with pytest.raises(MCPManagerError):
        await manager.list_tools(server)

    closed = False

    @asynccontextmanager
    async def slow(_):
        nonlocal closed
        try:
            await asyncio.sleep(1)
            yield session
        finally:
            closed = True

    monkeypatch.setattr(manager, "_session", slow)
    with pytest.raises(MCPTimeoutError):
        await manager.execute_tool(server, "echo", {})
    assert closed


async def test_real_stdio_timeout_and_connection_failure():
    server = config()
    server.enabled_tools_json.append("wait")
    manager = MCPManager(timeout_seconds=2)
    with pytest.raises(MCPTimeoutError):
        await manager.execute_tool(server, "wait", {"seconds": 10})
    server.command_or_url = "/nonexistent/mcp-server"
    manager = MCPManager()
    with pytest.raises(MCPManagerError):
        await manager.list_tools(server)


async def test_catalog_page_returns_registry_entries(phase_client):
    client, session = phase_client
    headers = await login(client)
    entries = [
        MCPRegistryServer(
            registry_name="example/local", title="Local server", description="Local description",
            version="1.2.3", packages=[{"identifier": "local-package"}], remotes=[],
            metadata_json={"source": "test"}, is_available=True,
        ),
        MCPRegistryServer(
            registry_name="example/remote", title="Remote server", description="Remote description",
            version="2.0", packages=[], remotes=[{"type": "sse", "url": "https://example.test/mcp"}],
            metadata_json={}, is_available=False,
        ),
        MCPRegistryServer(
            registry_name="example/empty", title="Empty server", description="No configuration",
            version="1.0", packages=[], remotes=[], metadata_json={}, is_available=True,
        ),
    ]
    session.add_all(entries)
    await session.commit()

    for kind, entry in zip(("local", "remote", "unconfigured"), entries):
        response = await client.get(
            "/api/v1/mcp-servers/catalog/page",
            params={"kind": kind, "page": 1, "page_size": 1, "q": entry.registry_name},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert (data["total"], data["page"], data["page_size"], data["kind"], data["query"]) == (
            1, 1, 1, kind, entry.registry_name,
        )
        assert data["items"] == [{
            "id": str(entry.id), "registry_name": entry.registry_name, "title": entry.title,
            "description": entry.description, "version": entry.version, "packages": entry.packages,
            "remotes": entry.remotes, "metadata_json": entry.metadata_json,
            "is_available": entry.is_available, "created_at": entry.created_at.isoformat().replace("+00:00", "Z"),
            "updated_at": entry.updated_at.isoformat().replace("+00:00", "Z"),
        }]


async def test_discovery_endpoint_persists_and_handles_errors(phase_client, monkeypatch):
    client, session = phase_client
    headers = await login(client)
    server = await session.scalar(
        select(MCPServerConfig).where(MCPServerConfig.name == "Filesystem Workspace MCP")
    )
    path = f"/api/v1/mcp-servers/{server.id}/discover"
    assert (await client.post(path)).status_code == 401
    assert (await client.post(f"/api/v1/mcp-servers/{uuid.uuid4()}/discover", headers=headers)).status_code == 404
    tools = [{"name": "read_file", "description": "Read a file", "inputSchema": {"type": "object"}}]
    mock = AsyncMock(return_value=tools)
    monkeypatch.setattr(MCPManager, "list_tools", mock)
    response = await client.post(path, headers=headers)
    assert response.status_code == 200
    assert response.json() == tools
    await session.refresh(server)
    draft = await PublicationStore(session).working("mcp-servers", server)
    assert draft.enabled_tools_json == ["read_file"]
    assert draft.discovered_tools_json == tools

    mock.side_effect = MCPTimeoutError("timeout")
    assert (await client.post(path, headers=headers)).status_code == 504
    mock.side_effect = MCPManagerError("failed")
    assert (await client.post(path, headers=headers)).status_code == 502
    mock.side_effect = MCPConfigurationError("inactive")
    assert (await client.post(path, headers=headers)).status_code == 409
    await session.refresh(server)
    draft = await PublicationStore(session).working("mcp-servers", server)
    assert draft.enabled_tools_json == ["read_file"]


    await PublicationStore(session).save(
        "mcp-servers", server, {"env_vars_json": {"SECRET": "private-value"}}, draft=True,
    )
    await session.commit()
    mock.side_effect = None
    mock.return_value = [{"name": "echo", "description": "private-value", "inputSchema": {}}]
    response = await client.post(path, headers=headers)
    assert response.status_code == 502
    assert "private-value" not in response.text
    await session.refresh(server)
    draft = await PublicationStore(session).working("mcp-servers", server)
    assert draft.enabled_tools_json == ["read_file"]



@pytest.mark.skipif(
    os.environ.get("MCP_FILESYSTEM_TEST") != "1",
    reason="Set MCP_FILESYSTEM_TEST=1 to run the official filesystem MCP server",
)
async def test_official_filesystem_discovery(phase_client):
    client, session = phase_client
    headers = await login(client)
    server = await session.scalar(
        select(MCPServerConfig).where(MCPServerConfig.name == "Filesystem Workspace MCP")
    )
    response = await client.post(f"/api/v1/mcp-servers/{server.id}/discover", headers=headers)
    assert response.status_code == 200, response.text
    names = {tool["name"] for tool in response.json()}
    assert {"read_file", "list_directory"} <= names
    await session.refresh(server)
    assert set(server.enabled_tools_json) == names
    result = await MCPManager().execute_tool(server, "list_directory", {"path": "/workspace"})
    assert result["isError"] is False
