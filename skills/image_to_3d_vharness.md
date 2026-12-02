# Image-to-3D with VHarness

Create `code.py`, a Blender 5.0 Python script that builds geometry and procedural materials in the active scene. Work from `target_005.png`, `target_015.png`, `target_025.png`, and `target_035.png`. They depict the same object at azimuths 45°, 135°, 225°, and 315° and a 30° elevation.

1. Call `mcp__atomic__transcribe` with `mode: "3d"` and all four paths in angle order. Use `grep` and cropped `inspect` calls for ambiguous details. Cross-check silhouette, depth, occlusion, and colours across views.
2. Build the main volumes and relative arrangement in Blender. Add procedural details and distinct Principled BSDF materials. The renderer supplies its camera, lights, and export.
3. Run `blender --background --factory-startup --python-exit-code 1 --python /path/to/vharness/renderers/render_3d_blender.py` in the workspace.
4. Compare each `target_NNN.png` with the same-numbered `render_NNN.png` using `diff`. Fix discrepancies that recur across views first, then refine local geometry and material properties.

Deliver `code.py`, the four renders, and `render.glb`.
