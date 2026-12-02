"""Rasterize code.svg at the reference canvas size using headless Chromium."""

if __package__:
    from .render_html import canvas_size, chromium_page, renderer_parser
else:
    from render_html import canvas_size, chromium_page, renderer_parser


def main() -> None:
    parser = renderer_parser(__doc__, "code.svg")
    args = parser.parse_args()
    try:
        with chromium_page(args.input, canvas_size(args)) as (page, url):
            page.set_content(
                '<body style="margin:0"><img style="display:block;width:100vw;height:100vh" '
                f'src="{url}" alt=""></body>',
                wait_until="load",
            )
            page.locator("img").evaluate("image => image.decode()")
            page.screenshot(path=args.output, animations="disabled", omit_background=True, type="png")
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
