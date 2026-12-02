"""Screenshot the .page element of code.html using headless Chromium."""

import argparse
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath
from urllib.parse import quote, unquote, urlsplit

from PIL import Image

_ORIGIN = "https://vharness.invalid"


def renderer_parser(description: str, source_name: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--input", type=Path, default=Path(source_name))
    parser.add_argument("--output", type=Path, default=Path("render.png"))
    parser.add_argument("--target", type=Path, default=Path("target.png"))
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    return parser


def canvas_size(args: argparse.Namespace) -> tuple[int, int]:
    if args.width is None and args.height is None:
        with Image.open(args.target) as target:
            return target.size
    if args.width is None or args.height is None or args.width <= 0 or args.height <= 0:
        raise ValueError("--width and --height must both be positive")
    return args.width, args.height


@contextmanager
def chromium_page(source: Path, size: tuple[int, int]):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise RuntimeError("install VHarness with the 'render' extra to use the Chromium renderers") from exc

    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("renderer input must be a file")
    root = source.parent

    def serve_local(route):
        url = urlsplit(route.request.url)
        if f"{url.scheme}://{url.netloc}" != _ORIGIN or route.request.method != "GET":
            route.abort()
            return
        try:
            relative = unquote(url.path[1:])
            windows_path = PureWindowsPath(relative)
            if windows_path.anchor or ":" in relative or ".." in windows_path.parts:
                raise ValueError
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file():
                raise ValueError
        except (OSError, RuntimeError, ValueError):
            route.fulfill(status=404, body="File not found")
            return
        route.fulfill(path=str(path))

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(
                    viewport={"width": size[0], "height": size[1]}, device_scale_factor=1,
                    service_workers="block",
                )
                page.route("**/*", serve_local)
                yield page, f"{_ORIGIN}/{quote(source.name)}"
            finally:
                browser.close()
    except Error as exc:
        raise RuntimeError(str(exc)) from None


def main() -> None:
    parser = renderer_parser(__doc__, "code.html")
    args = parser.parse_args()
    try:
        with chromium_page(args.input, canvas_size(args)) as (page, url):
            page.goto(url, wait_until="load")
            page.evaluate("document.fonts.ready")
            page.locator(".page").screenshot(path=args.output, animations="disabled", type="png")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
