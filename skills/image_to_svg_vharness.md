# Image-to-SVG with VHarness

Recreate `target.png` as a standalone vector document in `code.svg`. Set explicit canvas dimensions or a matching viewBox. Use vector geometry, strokes, fills, gradients, and actual SVG text. Keep all content self-contained and vector-based.

1. Call `mcp__atomic__transcribe` with `mode: "svg"` to identify groups and reading order. Use `grep` to locate important elements. Use `inspect` within relevant boxes for local shape, colour, and text details.
2. Draw the major forms first, then add internal geometry and labels. Use `align` for ambiguous wording.
3. Rasterize with `python /path/to/vharness/renderers/render_svg.py`. Use ranked `diff` against `target.png` for overall discrepancies. Switch to pairwise mode or a local crop when correcting specific elements.
4. Iterate the SVG and rerender to check that the modifications improve the visual match.

Deliver `code.svg` and the matching `render.png`.
