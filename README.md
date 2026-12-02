# VHarness

[![CI](https://github.com/czp66666/vharness/actions/workflows/ci.yml/badge.svg)](https://github.com/czp66666/vharness/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![arXiv:2611.17797](https://img.shields.io/badge/arXiv-2611.17797-b31b1b.svg)](https://arxiv.org/abs/2611.17797)

An independent open-source implementation of the **Vision-as-a-Tool (VaaT)** MCP harness from Yang et al.'s *Vision-as-a-Tool: Visual Harness for Multimodal Agentic Coding*. VHarness decouples visual reasoning from code generation by exposing five atomic visual actions over MCP so text-only or multimodal coding agents can query an external MLLM on demand for layout, typography, geometry, and render-vs-target diffs.

[Paper](https://arxiv.org/abs/2611.17797) · [Authors' project](https://vision-as-a-tool.github.io/) · [中文简介](#中文简介)

```mermaid
flowchart LR
    A[Coding agent] <-->|mcp__atomic__*| M[MCP server · atomic]
    M <--> V[Vision actions · workspace images]
    V <-->|multimodal chat| B[External MLLM]
```

## Atomic Tools

| MCP tool | Purpose | Key arguments | Structured output |
| --- | --- | --- | --- |
| `mcp__atomic__transcribe` | Extract global 2D document layout tree or 3D multi-view part hierarchy | `image_paths`, `mode` (`html` \| `svg` \| `3d`), optional `azimuths` | Layout JSON tree (`flow` / `row` / `grid`) or 3D parts & relations |
| `mcp__atomic__grep` | Locate all visual elements matching a natural-language query | `image_path`, `query` | Matches with normalized `bbox`, `pixel_bbox`, category, text, confidence |
| `mcp__atomic__inspect` | Describe a visual region or transcribe exact text + typography | `image_path`, `format` (`image` \| `text`), optional `bbox` | Concrete description, or exact text + parsed `[type]` typography metadata |
| `mcp__atomic__align` | Verify whether candidate text matches an image region | `image_path`, `text`, optional `bbox` | Boolean `match` verdict |
| `mcp__atomic__diff` | Compare a candidate render against the reference target | `reference_image_path`, `candidate_image_path`, `mode` (`ranked` \| `pairwise`), optional `focus`, `bbox` | Prominence-ranked differences or pairwise target/render bounding boxes |
| `mcp__atomic__raw_mllm_call` *(optional, `--freestyle`)* | Free-form multimodal chat for ablation studies | `messages`, `max_tokens` | OpenAI Chat Completions envelope |

## Setup

Python 3.11 or later is required. Clone the repository and install in editable mode:

```sh
git clone https://github.com/czp66666/vharness.git
cd vharness
python -m pip install -e .
vharness doctor
```

Run the test suite (no API key needed):

```sh
python -m pip install -e ".[test]"
pytest
```

Use [.env.example](.env.example) as a reference for environment variables to export in the shell that starts VHarness, or supply them through the MCP client environment. VHarness reads environment variables directly.

| Provider | Environment example |
| --- | --- |
| OpenAI | `VHARNESS_PROVIDER=openai`, `OPENAI_API_KEY` from your environment, model defaults to `gpt-4o-mini` |
| Native Gemini | `VHARNESS_PROVIDER=gemini`, `GEMINI_API_KEY` from your environment, model defaults to `gemini-2.5-flash` |
| OpenRouter | `VHARNESS_PROVIDER=openai`, `VHARNESS_BASE_URL=https://openrouter.ai/api/v1`, `VHARNESS_MODEL=openai/gpt-4o-mini`, `VHARNESS_API_KEY` from your environment |
| Local vLLM | `VHARNESS_PROVIDER=openai`, `VHARNESS_BASE_URL=http://127.0.0.1:8000/v1`, `VHARNESS_MODEL` set to the serving name of a vision model, `VHARNESS_API_KEY` when the server requires it |
| Offline mock | `VHARNESS_PROVIDER=mock` |

`VHARNESS_API_KEY` takes precedence over the provider-specific key. `VHARNESS_BASE_URL` takes precedence over `OPENAI_BASE_URL` (used only when `VHARNESS_PROVIDER=openai`) and the provider default. Timeout, retry count, and generation limit default to 120 seconds, 2 retries, and 4096 tokens. Set `VHARNESS_WORKSPACE_ROOT` to the directory containing your images (default: current working directory). All file inputs, including freestyle attachments, must resolve to local regular files strictly beneath that directory.

## MCP Clients

Install the package, ensure `vharness` is on the client's `PATH`, and substitute the absolute path to your task workspace in these examples. On Windows you can use forward slashes in paths (for example `D:/work/case`). Export credentials before launching the client.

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

For an HTTP client, run `vharness serve --transport streamable-http` for `http://127.0.0.1:8765/mcp` or `vharness serve --transport sse` for `http://127.0.0.1:8765/sse`. Both accept `--host` (restricted to loopback addresses `127.0.0.1`, `::1`, or `localhost` since HTTP transport runs without authentication), `--port`, and `--workspace-root`. The server uses `MCPServer` on MCP SDK 2.x and `FastMCP` on SDK 1.x. Append `--freestyle` to expose `raw_mllm_call` alongside the five atomic tools.

## Actions and CLI

All boxes use normalized `[y_min, x_min, y_max, x_max]` values in `0–1000`. `grep` also returns `pixel_bbox` as `[left, top, right, bottom]` with exclusive right and bottom edges. `diff` crops the same normalized region in both inputs; pairwise boxes refer to the images the vision model saw, so they are relative to the crops when `--bbox` is supplied.

```sh
vharness call grep target.png "headings and icons"
vharness call inspect target.png --format text --bbox 0 0 200 1000
vharness call align target.png "Quarterly results"
vharness call transcribe target.png --mode svg
vharness call transcribe target_005.png target_015.png target_025.png target_035.png --mode 3d
vharness call diff target.png render.png --mode pairwise --focus "header"
```

For Python integrations, construct `VisionActions(Settings.from_env())` from `vharness.actions` and `vharness.config`. Its methods are async and accept an injected backend implementing `VisionBackend.complete`. Native Gemini translates its candidate output into a Chat Completions envelope for freestyle use.

## Renderers and Agent Skills

Run the renderer scripts with the task directory as the working directory. Install `python -m pip install -e ".[render]"` and `python -m playwright install chromium` for the HTML and SVG renderers.

| Task | Command | Output |
| --- | --- | --- |
| [Image-to-HTML](skills/image_to_html_vharness.md) | `python /path/to/vharness/renderers/render_html.py` | `render.png`, a screenshot of `.page` |
| [Image-to-SVG](skills/image_to_svg_vharness.md) | `python /path/to/vharness/renderers/render_svg.py` | `render.png` at the target canvas size |
| [Image-to-3D](skills/image_to_3d_vharness.md) | `blender --background --factory-startup --python-exit-code 1 --python /path/to/vharness/renderers/render_3d_blender.py` | `render_005.png`, `render_015.png`, `render_025.png`, `render_035.png`, and `render.glb` |

The Chromium scripts use the dimensions of `target.png` by default. Pass `--target` or both `--width` and `--height` for another viewport. The Blender script executes `code.py` in Blender 5.0 and renders the scene at azimuths 45°, 135°, 225°, and 315° with 30° elevation. Pass script options after `--`, for example `-- --input code.py --size 512`. Run the Blender renderer only on scripts you trust.

The [baseline and freestyle instructions](skills/baselines_and_freestyle.md) cover the paper's appendix ablations. The atomic prompt contracts follow Figures 9–10, with prompt excerpts retained where applicable and the remaining appendix wording adapted for this MIT-licensed repository. Exact experiment wording is in the [paper appendix](https://arxiv.org/pdf/2611.17797#page=15).

## Repository Layout

```text
vharness/
├── src/vharness/        # MCP server, 5 atomic visual actions, OpenAI/Gemini/mock backends, imaging & schemas
├── renderers/           # Headless Playwright (HTML/SVG) and Blender 5.0 (3D turntable + GLB) renderers
├── skills/              # Agent skill instructions for HTML, SVG, 3D, and baseline/freestyle ablations
├── tests/               # Unit and MCP server tests (offline, no API key required)
├── .env.example         # Environment variable reference
└── pyproject.toml       # Package metadata and entry point (`vharness`)
```

## Roadmap

- **Physics-as-a-Tool** for simulation observations and part-level physical priors (density, friction, contacts, forces, and state stability).
- **Interaction & Causality-as-a-Tool** for action-conditioned clearance sweeps, dynamic probes, and counterfactual state-machine checks in interactive 3D scenes.

## Citation

If you use the Vision-as-a-Tool paradigm or VHarness design in your research, please cite the original paper:

```bibtex
@article{yang2026vharness,
  title   = {Vision-as-a-Tool: Visual Harness for Multimodal Agentic Coding},
  author  = {Yang, Haolin and Wu, Wenshan and Jiang, Jin and Cheng, Yu and Xia, Yan and Song, Ting and Huang, Yangyu and Peng, Zhiliang and Wang, Wenhui and Bao, Hangbo and Zhang, Yuzhe and Wei, Wen-Da and Lv, Tengchao and Dong, Li and Cui, Lei and Wei, Furu},
  journal = {arXiv preprint arXiv:2611.17797},
  year    = {2026}
}
```

## 中文简介

**VHarness** 是对论文 [*Vision-as-a-Tool: Visual Harness for Multimodal Agentic Coding*](https://arxiv.org/abs/2611.17797) 的独立开源复现。它将视觉推理从代码生成中解耦出来，通过标准 MCP 协议向编程智能体（Codex CLI、Claude Code 等）提供五个原子视觉动作：

- `transcribe`：提取 2D 文档全局布局树或 3D 多视角部件层次结构；
- `grep`：按自然语言查询定位图像中的元素与边界框；
- `inspect`：对指定区域做细节描述，或精准转录文字与排版属性；
- `align`：核验给定文本是否与图像区域内容一致；
- `diff`：对比目标参考图与渲染结果，输出按显著度排序的差异或成对位置框。

配合 `renderers/` 中的 HTML/SVG/Blender 3D 渲染脚本与 `skills/` 提示词模板，编程智能体可以在“写代码 → 渲染 → 视觉校验 → 迭代修复”的闭环中按需调用外部多模态模型（支持 OpenAI 兼容接口、原生 Gemini、OpenRouter、本地 vLLM）。设置 `VHARNESS_PROVIDER=mock` 即可在本地完全离线完成测试与联调。
