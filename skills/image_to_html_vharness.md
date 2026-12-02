# Image-to-HTML with VHarness

Reproduce `target.png` in `code.html` as a self-contained HTML document. Use the provided local graphics in `assets/` and check `provided_assets.json` for filenames and native pixel dimensions. Put all visible content inside one `<div class="page">` at the target width.

1. Call `mcp__atomic__transcribe` with `image_paths: ["target.png"]` and `mode: "html"`. Write the region skeleton in reading order, using flow, rows, and grids where indicated.
2. Call `mcp__atomic__grep` for text or visual groups. Use `inspect` on matching boxes to recover exact copy and typography and `align` to verify uncertain text. Map the described visual elements to the supplied assets.
3. Fill the skeleton with visible text and local assets. Let content flow inside each region and use normal document layout to determine placement. Each readable string should appear once in the output. Keep styles inline in the document and create any additional decorations in CSS or code.
4. Run `python /path/to/vharness/renderers/render_html.py` from the task workspace. Call `diff` in ranked mode with the target and generated PNG. Use pairwise comparison or a normalized crop for individual discrepancies and repeat after edits.

Deliver `code.html` and the matching `render.png`.
