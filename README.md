# VHarness

VHarness implements the five atomic visual actions from Yang et al.'s *Vision-as-a-Tool: Visual Harness for Multimodal Agentic Coding*. Coding agents can query an external vision model for layout, text, geometry, and rendering feedback. [Paper](https://arxiv.org/abs/2611.17797) · [Authors' project](https://vision-as-a-tool.github.io/)

```mermaid
flowchart LR
    A[Coding agent] <-->|mcp__atomic__*| M[MCP server · atomic]
    M <--> V[Vision actions · workspace images]
    V <-->|multimodal chat| B[External MLLM]
```

## Setup

Python 3.11 or later is required. Install from the repository root.

```sh
python -m pip install -e .
vharness doctor
```

Use [.env.example](.env.example) as a reference for values to export in the shell that starts VHarness. You can also supply them through the MCP client environment. The program reads environment variables directly.

| Provider | Environment example |
| --- | --- |
| OpenAI | `VHARNESS_PROVIDER=openai`, `OPENAI_API_KEY` from your environment, model defaults to `gpt-4o-mini` |
| Native Gemini | `VHARNESS_PROVIDER=gemini`, `GEMINI_API_KEY` from your environment, model defaults to `gemini-2.5-flash` |
| OpenRouter | `VHARNESS_PROVIDER=openai`, `VHARNESS_BASE_URL=https://openrouter.ai/api/v1`, `VHARNESS_MODEL=openai/gpt-4o-mini`, `VHARNESS_API_KEY` from your environment |
| Local vLLM | `VHARNESS_PROVIDER=openai`, `VHARNESS_BASE_URL=http://127.0.0.1:8000/v1`, `VHARNESS_MODEL` set to the serving name of a vision model, `VHARNESS_API_KEY` when the server requires it |
| Offline mock | `VHARNESS_PROVIDER=mock` |

`VHARNESS_API_KEY` takes precedence over the provider-specific key. `VHARNESS_BASE_URL` takes precedence over `OPENAI_BASE_URL` (used only when `VHARNESS_PROVIDER=openai`) and the provider default. Timeout, retry count, and generation limit default to 120 seconds, 2 retries, and 4096 tokens. Set `VHARNESS_WORKSPACE_ROOT` to the directory containing your images. The default is the server or CLI process's working directory. All file inputs, including freestyle attachments, must resolve to local files beneath that directory.

## MCP clients

Install the package, put `vharness` on the client's PATH, and substitute the absolute path to your task workspace in these examples. On Windows you can use forward slashes in paths, for example `D:/work/case`. Export credentials before launching the client.

**Codex CLI** in `~/.codex/config.toml`

```toml
[mcp_servers.atomic]
command = "vharness"
args = ["serve", "--workspace-root", "/absolute/path/to/case"]
env_vars = ["VHARNESS_PROVIDER", "VHARNESS_API_KEY", "VHARNESS_BASE_URL", "VHARNESS_MODEL", "OPENAI_API_KEY", "OPENAI_BASE_URL", "GEMINI_API_KEY"]
```

**Claude Code** in `.mcp.json`

```json
{
  "mcpServers": {
    "atomic": {
      "type": "stdio",
      "command": "vharness",
      "args": ["serve", "--workspace-root", "/absolute/path/to/case"],
      "env": {
        "VHARNESS_PROVIDER": "${VHARNESS_PROVIDER:-openai}",
        "VHARNESS_API_KEY": "${VHARNESS_API_KEY:-}",
        "VHARNESS_BASE_URL": "${VHARNESS_BASE_URL:-}",
        "VHARNESS_MODEL": "${VHARNESS_MODEL:-}"
      }
    }
  }
}
```

See the client configuration references for [Codex](https://developers.openai.com/codex/mcp) and [Claude Code](https://code.claude.com/docs/en/mcp).

For an HTTP client, run `vharness serve --transport streamable-http` for `http://127.0.0.1:8765/mcp` or `vharness serve --transport sse` for `http://127.0.0.1:8765/sse`. Both take `--host` (restricted to loopback addresses `127.0.0.1`, `::1`, or `localhost` since HTTP transport runs without authentication), `--port`, and `--workspace-root`. The server uses `MCPServer` on SDK 2.x and `FastMCP` on SDK 1.x. Append `--freestyle` to expose `raw_mllm_call` alongside the five atomic tools.

## Actions and CLI

All boxes use normalized `[y_min, x_min, y_max, x_max]` values in 0–1000. `grep` also returns `pixel_bbox` as `[left, top, right, bottom]`, with exclusive right and bottom edges. `diff` crops the same normalized region in both inputs. Pairwise boxes refer to the images the vision model saw, so they are relative to the crops when a box is supplied.

```sh
vharness call grep target.png "headings and icons"
vharness call inspect target.png --format text --bbox 0 0 200 1000
vharness call align target.png "Quarterly results"
vharness call transcribe target.png --mode svg
vharness call transcribe target_005.png target_015.png target_025.png target_035.png --mode 3d
vharness call diff target.png render.png --mode pairwise --focus "header"
```

For Python integrations, construct `VisionActions(Settings.from_env())` from `vharness.actions` and `vharness.config`. Its methods are async and accept an injected backend implementing `VisionBackend.complete`. Native Gemini translates its candidate output into a Chat Completions envelope for freestyle use.

## Renderers and agent skills

From a checkout, run the scripts with the task directory as the working directory. Install `python -m pip install -e ".[render]"` and `python -m playwright install chromium` for the first two renderers.

| Task | Command | Output |
| --- | --- | --- |
| [Image-to-HTML](skills/image_to_html_vharness.md) | `python /path/to/vharness/renderers/render_html.py` | `render.png`, a screenshot of `.page` |
| [Image-to-SVG](skills/image_to_svg_vharness.md) | `python /path/to/vharness/renderers/render_svg.py` | `render.png` at the target canvas size |
| [Image-to-3D](skills/image_to_3d_vharness.md) | `blender --background --factory-startup --python-exit-code 1 --python /path/to/vharness/renderers/render_3d_blender.py` | `render_005.png`, `render_015.png`, `render_025.png`, `render_035.png`, and `render.glb` |

The Chromium scripts use the dimensions of `target.png` by default. Pass `--target` or both `--width` and `--height` for another viewport. The Blender script executes `code.py` in Blender 5.0 and renders the scene with azimuths 45°, 135°, 225°, and 315° at 30° elevation. Pass Blender script options after `--`, for example `-- --input code.py --size 512`. Run the Blender renderer on scripts you trust.

The [baseline and freestyle instructions](skills/baselines_and_freestyle.md) cover the appendix ablations. The atomic prompt contracts follow Figures 9–10. The prompt excerpts supplied with this implementation are retained verbatim where applicable, with the rest of the appendix wording adapted for this MIT-licensed repository. Exact experiment wording is in the [paper appendix](https://arxiv.org/pdf/2611.17797#page=15).

## Roadmap

- **Physics-as-a-Tool** for simulation observations, including contacts, forces, and state changes.
- **Interaction & Causality-as-a-Tool** for action-conditioned observations and comparisons in interactive 3D scenes.

## 中文简介

VHarness 把视觉推理交给独立的多模态模型，通过 MCP 提供布局转录、元素检索、区域检查、文本对齐和渲染差异对比。编码代理可以在 HTML、SVG 和 Blender 3D 的生成与渲染循环中按需调用这些工具。设置 `VHARNESS_PROVIDER=mock` 即可在本地离线运行。
