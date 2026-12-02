import asyncio
import json
import subprocess
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.server.stdio import stdio_server

from vharness import server

ATOMIC = {"grep", "inspect", "align", "transcribe", "diff"}


def _tool_output(result):
    if hasattr(result, "model_dump"):
        payload = result.model_dump(by_alias=True)
        return payload.get("structuredContent") or json.loads(payload["content"][0]["text"])
    if isinstance(result, tuple):
        return result[1]
    return json.loads(result[0].text)


@asynccontextmanager
async def _stdio_connection(params):
    async with AsyncExitStack() as stack:
        try:
            streams = await stack.enter_async_context(stdio_client(params))
        except PermissionError as exc:
            if sys.platform != "win32" or exc.winerror != 5:
                raise
        else:
            yield streams
            return

    # Some Windows sandboxes block the proactor's named pipes. Run the same
    # command and MCP wire protocol over native anonymous pipes in that case.
    with subprocess.Popen(
        [params.command, *params.args], cwd=params.cwd, env={**get_default_environment(), **params.env},
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ) as child:
        async with stdio_server(anyio.wrap_file(child.stdout), anyio.wrap_file(child.stdin)) as streams:
            try:
                yield streams
            finally:
                if child.poll() is None:
                    child.terminate()
                await streams[1].aclose()


async def test_server_registration_and_direct_call(settings):
    instance = server.create_server(settings=settings)
    assert instance.name == "atomic"
    tools = await instance.list_tools()
    assert {tool.name for tool in tools} == ATOMIC
    result = await instance.call_tool("inspect", {"image_path": "target.png", "format": "text"})
    assert _tool_output(result)["text"] == "Mock text"


async def test_real_stdio_client_session(workspace):
    src = Path(__file__).resolve().parents[1] / "src"
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "vharness.cli", "serve", "--freestyle", "--workspace-root", str(workspace)],
        cwd=workspace, env={"PYTHONPATH": str(src), "VHARNESS_PROVIDER": "mock"},
    )
    scenarios = [
        ("grep", {"image_path": "target.png", "query": "text"}, "matches"),
        ("inspect", {"image_path": "target.png", "bbox": [0, 0, 500, 500]}, "description"),
        ("align", {"image_path": "target.png", "text": "sample"}, "match"),
        ("transcribe", {"image_paths": ["target.png"], "mode": "svg"}, "structure"),
        ("diff", {"reference_image_path": "target.png", "candidate_image_path": "render.png"}, "differences"),
        ("raw_mllm_call", {"messages": [{"role": "user", "content": [
            {"type": "text", "text": "describe"}, {"type": "image_url", "image_url": {"url": "target.png"}},
        ]}]}, "choices"),
    ]
    async with asyncio.timeout(30), _stdio_connection(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tool_list = await session.list_tools()
        assert {tool.name for tool in tool_list.tools} == ATOMIC | {"raw_mllm_call"}
        for name, arguments, key in scenarios:
            result = await session.call_tool(name, arguments)
            assert not result.model_dump(by_alias=True)["isError"], result
            assert key in _tool_output(result)
        for args in ({"image_path": "../outside.png"}, {"image_path": "target.png", "bbox": [False, 0, 1, 1]}):
            result = await session.call_tool("inspect", args)
            assert result.model_dump(by_alias=True)["isError"]


def test_serve_transport_binding(monkeypatch, settings):
    called = []

    class FakeServer:
        def run(self, transport, **options):
            called.append((transport, options))

    monkeypatch.setattr(server, "create_server", lambda *args, **options: FakeServer())
    monkeypatch.setattr(server, "_MCP_V2", True)
    for transport in ("stdio", "sse", "streamable-http"):
        server.run_server(settings, transport=transport, host="localhost", port=8766, include_freestyle=False)
    assert called == [
        ("stdio", {}),
        ("sse", {"host": "localhost", "port": 8766}),
        ("streamable-http", {"host": "localhost", "port": 8766}),
    ]


def test_http_transport_rejects_non_loopback_host(settings):
    import pytest

    for bad_host in ("0.0.0.0", "::", "127.0.0.2", "localhost.", "192.168.1.10", "example.com", ""):
        with pytest.raises(ValueError, match="loopback"):
            server.create_server(settings=settings, host=bad_host)
        for transport in ("sse", "streamable-http"):
            with pytest.raises(ValueError, match="loopback"):
                server.run_server(settings, transport=transport, host=bad_host, port=8765, include_freestyle=False)

    assert server._require_loopback_host("127.0.0.1") == "127.0.0.1"
    assert server._require_loopback_host("::1") == "::1"
    assert server._require_loopback_host("[::1]") == "::1"
    assert server._require_loopback_host("LocalHost") == "localhost"
