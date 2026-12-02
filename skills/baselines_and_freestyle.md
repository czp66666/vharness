# Baselines and freestyle ablation

These are operational adaptations of Figures 11–14. Use the paper for the exact experiment prompts. [Appendix A.4](https://arxiv.org/pdf/2611.17797#page=17)

## Without VHarness

- **HTML, Figure 11.** View `target.png` directly. Write the region skeleton first, then place real text and provided graphics in document flow inside a single `.page` container. Use only workspace assets. Render the page, compare `render.png` directly against the target, and revise `code.html`.
- **SVG, Figure 11.** View the target directly and construct an independent vector file on the matching canvas. Use editable text and vector geometry. Rasterize and compare positions, fills, strokes, and type. Iterate `code.svg`.
- **3D, Figure 12.** View the four canonical target images directly. Build the scene in `code.py` with Blender 5.0 and assign procedural Principled BSDF materials to the parts. The harness supplies the rig. Compare the colour renders to their same-angle reference images and revise proportions, part counts, orientation, and materials.

## Freestyle

For **HTML (Figure 13)** or **3D (Figure 14)**, use the corresponding construction and render loop above. Use the general-purpose vision tool for descriptions, comparisons, or geometry questions. The agent chooses the prompt and when to call it. Configure the server with `--freestyle` and use only `mcp__atomic__raw_mllm_call` for the ablation so visual assistance comes from the free-form interface.

```json
{
  "messages": [
    {
      "role": "user",
      "content": [
        {"type": "text", "text": "What layout differences stand out in the render?"},
        {"type": "image_url", "image_url": {"url": "target.png"}},
        {"type": "image_url", "image_url": {"url": "render.png"}}
      ]
    }
  ],
  "max_tokens": 4096
}
```

Use local workspace paths for attachments. The tool returns the Chat Completions envelope. For 3D, provide the matching target and render images with their angles when asking for a multiview comparison.
