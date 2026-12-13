"""Database-free smoke test: import the app, build the OpenAPI spec, list the MCP tools. Runs on any OS."""
import asyncio

from mcp import Client

from app.main import app
from verbatix_ci_mcp.client import ApiClient
from verbatix_ci_mcp.server import build_server

spec = app.openapi()
assert spec["info"]["version"] and spec["paths"], "OpenAPI spec is empty"


async def tools() -> list[str]:
    async with Client(build_server(ApiClient("http://localhost:8000", "unused"))) as c:
        return sorted(t.name for t in (await c.list_tools()).tools)


names = asyncio.run(tools())
assert len(names) == 12, names
print(f"ok: {len(spec['paths'])} API paths, {len(names)} MCP tools")
