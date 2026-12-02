"""Register the visual actions on the MCP Python SDK."""

from typing import Literal

try:
    from mcp.server.mcpserver import MCPServer
except ModuleNotFoundError as exc:
    if exc.name != "mcp.server.mcpserver":
        raise
    from mcp.server.fastmcp import FastMCP as MCPServer

    _MCP_V2 = False
else:
    _MCP_V2 = True

from .actions import VisionActions
from .backend import VisionBackend
from .config import Settings

Transport = Literal["stdio", "sse", "streamable-http"]


_ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _require_loopback_host(host: str) -> str:
    """Restrict unauthenticated HTTP bindings to MCP SDK's DNS-rebinding-protected loopback hosts."""
    candidate = host.strip().lower()
    if candidate == "[::1]":
        candidate = "::1"
    if candidate in _ALLOWED_LOOPBACK_HOSTS:
        return candidate
    raise ValueError(
        "unauthenticated HTTP transports only allow loopback hosts "
        "(127.0.0.1, ::1, or localhost)"
    )


def create_server(
    include_freestyle: bool = False, *,
    settings: Settings | None = None, backend: VisionBackend | None = None,
    host: str = "127.0.0.1", port: int = 8765,
) -> MCPServer:
    """Create an atomic MCP server with an optional freestyle tool."""
    safe_host = _require_loopback_host(host)
    actions = VisionActions(settings if settings is not None else Settings.from_env(), backend)
    options = {} if _MCP_V2 else {"host": safe_host, "port": port}
    server = MCPServer("atomic", **options)
    for tool in (actions.transcribe, actions.grep, actions.inspect, actions.align, actions.diff):
        server.tool()(tool)
    if include_freestyle:
        server.tool()(actions.raw_mllm_call)
    return server


def run_server(
    settings: Settings, *, transport: Transport, host: str, port: int, include_freestyle: bool,
) -> None:
    safe_host = _require_loopback_host(host) if transport != "stdio" else "127.0.0.1"
    server = create_server(include_freestyle, settings=settings, host=safe_host, port=port)
    # SDK 1.x places the network binding on the constructor, 2.x on run().
    if _MCP_V2 and transport != "stdio":
        server.run(transport, host=safe_host, port=port)
    else:
        server.run(transport)
