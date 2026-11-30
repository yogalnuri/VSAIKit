import asyncio
import os
import sys

from mcp.server.fastmcp import FastMCP

port = int(sys.argv[2]) if len(sys.argv) > 2 else 8000
server = FastMCP("test-server", host="127.0.0.1", port=port)


@server.tool()
def echo(message: str) -> str:
    return f"{message}:{os.environ.get('MCP_TEST_VALUE', 'unset')}"


@server.tool()
async def wait(seconds: float) -> str:
    await asyncio.sleep(seconds)
    return "done"


if __name__ == "__main__":
    server.run(transport=sys.argv[1] if len(sys.argv) > 1 else "stdio")
