"""Atomic prompt templates based on Figures 9–10 of arXiv:2611.17797."""

GREP = """This is a {w}x{h}px image. Find EVERY element that matches this query: "{query}".
For each match return its category and a tight bounding box.
Use your standard bounding-box convention: [y_min, x_min, y_max, x_max] with each value NORMALIZED to the 0-1000 range (NOT pixels). Reply STRICT JSON array only:
[{{"category": "text|photo|logo|icon|chart|illustration|shape|other", "bbox": [y_min, x_min, y_max, x_max], "text": "<exact text if category=text, else empty>", "confidence": <0..1>}}]
Return [] if nothing matches."""

INSPECT_TEXT = """Copy the visible text exactly, in reading order, keeping all line breaks.
After the transcription, add one metadata line. Choose one value for each field:
- family: serif, slab-serif, sans-geometric, sans-humanist, sans-grotesque, monospace, display, script
- weight: thin, light, regular, medium, semibold, bold, black
- width: condensed, normal, expanded
- slant: italic, normal
Use the colour of the glyphs for the hex value. Write the metadata in this format:
[type] family: <f> · weight: <w> · width: <wd> · slant: <s> · text-colour: #RRGGBB
Return only the transcription and the metadata line."""

INSPECT_IMAGE = (
    "Describe this visual element in detail: what it depicts, its colours, shapes, "
    "internal structure, and any embedded text. Be concrete."
)

ALIGN = (
    "Does the following text match the text/content shown in this image region? "
    'Judge by meaning + wording, ignore font. Reply STRICT JSON only: {{"match": true|false}}. Text: {text}'
)

TRANSCRIBE_2D = """Recover the document structure before the builder adds any content.
Identify top-level regions, their reading order, horizontal groupings, and flow within regions.
Omit coordinates, dimensions, styles, content, and code. Return only a JSON tree:
{"layout": "flow|row|grid", "children": [...]}
Use {"block": "block_N"} and {"graphic": "asset_NN"} as leaf nodes for text and graphics.
Give each nested region its own layout and children. Every grid also needs integer rows and cols."""

TRANSCRIBE_3D = """You are given {n} rendered views of ONE object on a turntable: azimuth {az} degrees.
The images appear in the given angle order and share a camera height and distance.
Compare the views to infer depth and distinguish shapes that share a silhouette.
Identify the main parts, primitive geometry, relative positions, proportions, and visible materials and colours.
Return a hierarchical JSON object describing the parts, spatial relations, and material attributes. Omit code."""

DIFF_RANKED = """Compare image 2 (the candidate render) to image 1 (the reference).
Order differences from most to least visually prominent. Start with overall structure, layout, and major elements.
Check for missing or extra elements, dominant and background colours, scale differences, and duplicated or ghosted labels.
Put small details after the major discrepancies.{focus}
Return only a JSON array of {{"where": "<element or area>", "what": "<difference>", "prominence": "high|medium|low"}} objects.
Use [] when the images match."""

DIFF_PAIRWISE = """Compare image 2 (the reproduction) to image 1 (the target).
Check text, geometry, colour, layout, proportions, missing parts, depth, and occlusion.{focus}
For each mismatch give a short element tag, a tight target box, and a separate box around the corresponding render element.
Use [y_min, x_min, y_max, x_max] normalized to 0–1000 in each image, and null if the element is missing from the render.
Return only a JSON array of {{"tag": "...", "target_bbox": [y, x, y, x], "render_bbox": [y, x, y, x]}} objects.
Use [] when the content matches."""
