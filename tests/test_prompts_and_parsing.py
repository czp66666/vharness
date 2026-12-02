import pytest

from vharness import prompts
from vharness.actions import parse_typography
from vharness.backend import extract_json_payload


def test_supplied_verbatim_grep_prompt():
    expected = """This is a 80x40px image. Find EVERY element that matches this query: "headings".
For each match return its category and a tight bounding box.
Use your standard bounding-box convention: [y_min, x_min, y_max, x_max] with each value NORMALIZED to the 0-1000 range (NOT pixels). Reply STRICT JSON array only:
[{"category": "text|photo|logo|icon|chart|illustration|shape|other", "bbox": [y_min, x_min, y_max, x_max], "text": "<exact text if category=text, else empty>", "confidence": <0..1>}]
Return [] if nothing matches."""
    assert prompts.GREP.format(w=80, h=40, query="headings") == expected


def test_supplied_verbatim_align_and_image_inspect_prompts():
    assert prompts.ALIGN.format(text="{hello}") == (
        "Does the following text match the text/content shown in this image region? "
        'Judge by meaning + wording, ignore font. Reply STRICT JSON only: {"match": true|false}. Text: {hello}'
    )
    assert prompts.INSPECT_IMAGE == (
        "Describe this visual element in detail: what it depicts, its colours, shapes, "
        "internal structure, and any embedded text. Be concrete."
    )


@pytest.mark.parametrize(("source", "expected"), [
    ('{"ok": true}', {"ok": True}),
    ("\ufeff [1, 2] ", [1, 2]),
    ("null", None),
    ('Here is the result\n```JSON\r\n{"match": false}\r\n```\r\nDone.', {"match": False}),
    ('Text before [note] [{"where":"quotes ] } work"}] and after.', [{"where": "quotes ] } work"}]),
    ('Result: {"data": [1, {"key": "value"}]} end.', {"data": [1, {"key": "value"}]}),
])
def test_extract_json_payload(source, expected):
    assert extract_json_payload(source) == expected


@pytest.mark.parametrize("source", [
    "", "no result", "{match: true}", 'Bad: [{"x": 1},]', 'Bad: {"nested": {"ok": 1}',
    'Bad: {"x": NaN}', '```json\n{"x": true,}\n```', '[{"x": 1}, {"y": Infinity}]', '{"x": 1e400}',
])
def test_extract_json_rejects_malformed_payload(source):
    with pytest.raises(ValueError, match="valid JSON"):
        extract_json_payload(source)


def test_typography_parsing_retains_text_and_line_breaks():
    raw = (
        "  Header  \r\n\r\nBody\r\n"
        "[type] family: sans-geometric · weight: semibold · width: condensed"
        " · slant: italic · text-colour: #aabbcc\r\n\r\n"
    )
    assert parse_typography(raw) == (
        "  Header  \r\n\r\nBody",
        {"family": "sans-geometric", "weight": "semibold", "width": "condensed",
         "slant": "italic", "text_colour": "#aabbcc"},
    )


@pytest.mark.parametrize("raw", [
    "Only visible text.\n", "[type] family: unknown",
    "[type] family: unknown · weight: bold · width: normal · slant: italic · text-colour: #000000",
    "[type] family: serif · weight: bold · width: normal · slant: italic · text-colour: #000000\nVisible text",
])
def test_typography_of_unstructured_response(raw):
    assert parse_typography(raw) == (raw, None)
