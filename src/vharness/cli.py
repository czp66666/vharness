"""Command-line entry points for the MCP server and direct action calls."""

import argparse
import asyncio
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Sequence

from .actions import VisionActions
from .config import Settings


def _bbox(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--bbox", nargs=4, type=float, metavar=("Y_MIN", "X_MIN", "Y_MAX", "X_MAX"),
        help="crop to a bounding box normalized to 0–1000",
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vharness", description="Atomic visual tools for coding agents")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run the atomic MCP server")
    serve.add_argument("--transport", choices=("stdio", "sse", "streamable-http"), default="stdio")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, choices=range(1, 65536), default=8765, metavar="PORT")
    serve.add_argument("--workspace-root", type=Path)
    serve.add_argument("--freestyle", action="store_true")

    commands.add_parser("doctor", help="show runtime and provider settings")
    call = commands.add_parser("call", help="call a visual action and print JSON")
    actions = call.add_subparsers(dest="action", required=True)
    grep = actions.add_parser("grep", help="find matching elements")
    grep.add_argument("image_path")
    grep.add_argument("query")
    inspect = actions.add_parser("inspect", help="describe or transcribe a region")
    inspect.add_argument("image_path")
    inspect.add_argument("--format", choices=("text", "image"), default="image")
    _bbox(inspect)
    align = actions.add_parser("align", help="check text against an image")
    align.add_argument("image_path")
    align.add_argument("text")
    _bbox(align)
    transcribe = actions.add_parser("transcribe", help="derive a 2D or 3D structure")
    transcribe.add_argument("image_paths", nargs="+")
    transcribe.add_argument("--mode", choices=("html", "svg", "3d"), default="html")
    transcribe.add_argument("--azimuths", nargs="+", type=float)
    diff = actions.add_parser("diff", help="compare a reference image and a reproduction")
    diff.add_argument("reference_image_path")
    diff.add_argument("candidate_image_path")
    diff.add_argument("--mode", choices=("ranked", "pairwise"), default="ranked")
    diff.add_argument("--focus", default="")
    _bbox(diff)
    return parser


def _doctor(settings: Settings) -> None:
    print(f"Python: {platform.python_version()}")
    print(f"Pillow: {version('Pillow')}")
    print(f"MCP: {version('mcp')}")
    print(f"Provider: {settings.provider}")
    print(f"Model: {settings.model}")
    print(f"Base URL: {settings.base_url or '(none)'}")
    print(f"API key: {'set' if settings.api_key else 'unset'}")
    print(f"Workspace root: {settings.workspace_root}")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = vars(_parser().parse_args(argv))
    command = arguments.pop("command")
    try:
        settings = Settings.from_env(workspace_root=arguments.pop("workspace_root", None))
        if command == "doctor":
            _doctor(settings)
        elif command == "serve":
            from .server import run_server

            run_server(settings, include_freestyle=arguments.pop("freestyle"), **arguments)
        else:
            actions = VisionActions(settings)
            action = getattr(actions, arguments.pop("action"))
            print(json.dumps(asyncio.run(action(**arguments)), indent=2))
    except (ValueError, OSError) as exc:
        print(f"vharness: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
