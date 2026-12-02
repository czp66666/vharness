import copy
import json

import pytest

from conftest import decode_data_uri
from vharness.actions import VisionActions
from vharness.backend import MockBackend


class RecordingBackend:
    def __init__(self, text=None):
        self.text = text
        self.requests = []

    async def complete(self, messages, *, max_tokens):
        self.requests.append((messages, max_tokens))
        if self.text is None:
            return await MockBackend().complete(messages, max_tokens=max_tokens)
        return {"choices": [{"message": {"content": self.text}}]}

    @property
    def content(self):
        return self.requests[-1][0][-1]["content"]

    @property
    def prompt(self):
        return self.content[0]["text"]

    def image_size(self, index=1):
        return decode_data_uri(self.content[index]["image_url"]["url"])[1].size


@pytest.fixture
def recorder():
    return RecordingBackend()


@pytest.fixture
def recorded(settings, recorder):
    return VisionActions(settings, recorder)


async def test_grep(recorded, recorder):
    result = await recorded.grep("target.png", "headings")
    assert result == {
        "image_size": {"width": 80, "height": 40},
        "matches": [{"category": "text", "bbox": [100, 200, 800, 900], "text": "Mock text",
                     "pixel_bbox": [16, 4, 72, 32], "confidence": 0.95}],
    }
    assert recorder.prompt.startswith('This is a 80x40px image. Find EVERY element that matches this query: "headings".')
    assert recorder.image_size() == (80, 40)
    assert recorder.requests[0][1] == 4096


async def test_grep_empty_response(recorded, recorder):
    recorder.text = "\n```json\n[]\n```"
    assert (await recorded.grep("target.png", "headings"))["matches"] == []


async def test_inspect_cropped_text(recorded, recorder):
    result = await recorded.inspect("target.png", "text", [0, 0, 250, 500])
    assert result["text"] == "Mock text"
    assert result["typography"]["text_colour"] == "#123456"
    assert "[type]" in result["raw_response"]
    assert result["format"] == "text"
    assert result["bbox"] == [0, 0, 250, 500]
    assert result["cropped"] is True
    assert recorder.image_size() == (40, 10)


async def test_inspect_default_image(actions):
    result = await actions.inspect("target.png")
    assert result == {"format": "image", "description": "A mock image with a rectangular shape.",
                      "cropped": False, "bbox": None}


async def test_align_with_and_without_crop(recorded, recorder):
    assert await recorded.align("target.png", "Mock {text}") == {"match": True, "cropped": False, "bbox": None}
    assert recorder.prompt.endswith("Text: Mock {text}")
    assert recorder.image_size() == (80, 40)
    recorder.text = 'Result: {"match": false}'
    bbox = [250, 100, 750, 900]
    assert await recorded.align("target.png", "Other", bbox) == {"match": False, "cropped": True, "bbox": bbox}
    assert recorder.image_size() == (64, 20)


@pytest.mark.parametrize("mode", ["html", "svg"])
async def test_transcribe_2d(recorded, recorder, mode):
    structure = {"layout": "grid", "rows": 1, "cols": 2, "children": [
        {"layout": "flow", "children": [{"block": "block_1"}]}, {"graphic": "asset_02"},
    ]}
    recorder.text = json.dumps(structure)
    assert await recorded.transcribe(["target.png"], mode) == {"structure": structure, "mode": mode, "views": 1}
    assert recorder.image_size() == (80, 40)


@pytest.mark.parametrize(("paths", "angles", "expected"), [
    (["target.png"] * 4, None, "45, 135, 225, 315"),
    (["target.png", "single.png"], None, "0, 180"),
    (["single.png"], [25.5], "25.5"),
    (["single.png"], [45.00001], "45.00001"),
    (["single.png"], None, "0"),
])
async def test_transcribe_3d_azimuths(recorded, recorder, paths, angles, expected):
    result = await recorded.transcribe(paths, "3d", angles)
    assert result["mode"] == "3d"
    assert result["views"] == len(paths)
    assert result["structure"]["parts"][0]["shape"] == "cube"
    assert f"{len(paths)} rendered views" in recorder.prompt
    assert f"azimuth {expected} degrees" in recorder.prompt
    assert len(recorder.content) == len(paths) + 1
    assert recorder.image_size(len(paths)) == ((1, 1) if paths[-1] == "single.png" else (80, 40))


@pytest.mark.parametrize(("paths", "mode", "angles"), [
    ([], "html", None), (["target.png", "render.png"], "svg", None),
    ([], "3d", None), (["target.png"], "3d", [45, 135]),
    (["target.png"], "3d", [float("inf")]), (["target.png"], "3d", [False]),
    (["target.png"], "svg", [45]), (["target.png"], "unknown", None),
])
async def test_transcribe_rejects_invalid_inputs_before_backend(recorded, recorder, paths, mode, angles):
    with pytest.raises(ValueError):
        await recorded.transcribe(paths, mode, angles)
    assert recorder.requests == []


async def test_diff_ranked_with_focus(recorded, recorder):
    result = await recorded.diff("target.png", "render.png", focus="  width of header  ")
    assert result == {"mode": "ranked", "differences": [
        {"where": "centre", "what": "The candidate is wider", "prominence": "high"},
    ]}
    assert "\nAdditional focus: width of header\n" in recorder.prompt
    assert recorder.image_size(1) == (80, 40)
    assert recorder.image_size(2) == (100, 80)


async def test_diff_pairwise_with_normalized_crops(recorded, recorder):
    recorder.text = (
        '[{"tag":"main label","target_bbox":[100,200,800,900],"render_bbox":null},'
        '{"tag":"title","target_bbox":[0,0,1000,1000],"render_bbox":[250,0,750,1000]}]'
    )
    result = await recorded.diff("target.png", "render.png", "pairwise", bbox=[250, 0, 750, 500])
    assert result["mode"] == "pairwise"
    assert result["mismatches"][0]["render_bbox"] is None
    assert result["mismatches"][1]["render_bbox"] == [250, 0, 750, 1000]
    assert "Additional focus" not in recorder.prompt
    assert recorder.image_size(1) == (40, 20)
    assert recorder.image_size(2) == (50, 40)


async def test_actions_reject_schema_invalid_responses(recorded, recorder):
    for raw, action, args in (
        ('{"match": "false"}', recorded.align, ("target.png", "text")),
        ('{"layout": "grid", "children": []}', recorded.transcribe, (["target.png"],)),
        ('["part"]', recorded.transcribe, (["target.png"], "3d")),
        ('[{"category":"text","bbox":[0,0,1001,1000],"text":"x","confidence":1}]',
         recorded.grep, ("target.png", "text")),
        ('[{"where":"x","what":"y","prominence":"critical"}]', recorded.diff, ("target.png", "render.png")),
        ('[{"tag":"title","target_bbox":[0,0,0,1],"render_bbox":null}]',
         recorded.diff, ("target.png", "render.png", "pairwise")),
    ):
        recorder.text = raw
        with pytest.raises(ValueError):
            await action(*args)


async def test_freestyle_preserves_request_and_returns_envelope(recorded, recorder):
    messages = [
        {"role": "system", "content": "Describe the picture"},
        {"role": "user", "content": [
            {"type": "text", "text": "What do you see?"},
            {"type": "image_url", "image_url": {"url": "./target.png", "detail": "low"}},
            {"type": "image_url", "image_url": {"url": "single.png"}},
        ]},
    ]
    original = copy.deepcopy(messages)
    result = await recorded.raw_mllm_call(messages, max_tokens=33)
    assert messages == original
    assert recorder.requests[0][0][0] == original[0]
    assert recorder.content[0] == original[1]["content"][0]
    assert recorder.content[1]["image_url"]["detail"] == "low"
    assert recorder.image_size(1) == (80, 40)
    assert recorder.image_size(2) == (1, 1)
    assert recorder.requests[0][1] == 33
    assert result["choices"][0]["message"]["content"] == "Mock vision response."


@pytest.mark.parametrize("path", ["../outside.png", "file:///tmp/img", "http://127.0.0.1/image", "data:image/png;base64,a"])
async def test_freestyle_rejects_unsafe_attachments(recorded, recorder, path):
    messages = [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": path}}]}]
    with pytest.raises(ValueError):
        await recorded.raw_mllm_call(messages)
    assert recorder.requests == []
