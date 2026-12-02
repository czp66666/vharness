"""Vision actions independent of the MCP transport."""

import asyncio
import re
from functools import partial

from pydantic import TypeAdapter, ValidationError

from . import prompts
from .backend import Message, VisionBackend, completion_text, create_backend, extract_json_payload
from .config import Settings
from .imaging import bbox_to_pixels, crop_normalized_bbox, encode_image, load_image
from .schemas import (
    ANGLES, CHAT_MESSAGES, VIEWS, AlignResult, Angle, BBoxInput, BoundingBox, DiffMode, GrepMatch,
    GrepResult, GrepResultMatch, ImageSize, InspectFormat, InspectImageResult, InspectTextResult, Layout,
    Match, PairwiseDiffResult, PairwiseMismatch, PositiveInt, RankedDiffResult, RankedDifference,
    TranscribeMode, TranscribeResult, Typography,
)

_GREP = TypeAdapter(list[GrepMatch])
_RANKED = TypeAdapter(list[RankedDifference])
_PAIRWISE = TypeAdapter(list[PairwiseMismatch])
CANONICAL_AZIMUTHS = (45, 135, 225, 315)
_TYPE_LINE = re.compile(
    r"\[type\]\s*family:\s*(?P<family>[\w-]+)\s*·\s*"
    r"weight:\s*(?P<weight>[\w-]+)\s*·\s*width:\s*(?P<width>[\w-]+)\s*·\s*"
    r"slant:\s*(?P<slant>[\w-]+)\s*·\s*text-colour:\s*(?P<text_colour>#[0-9a-fA-F]{6})"
)


def parse_typography(raw_response: str) -> tuple[str, dict | None]:
    """Extract a valid final typography line while preserving the transcription."""
    # Ignore blank lines after metadata but keep whitespace within the transcription.
    lines = raw_response.rstrip("\r\n").splitlines(keepends=True)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and (match := _TYPE_LINE.fullmatch(lines[-1].strip())):
        try:
            typography = Typography.model_validate(match.groupdict())
        except ValidationError:
            return raw_response, None
        text = "".join(lines[:-1])
        text = text.removesuffix("\n").removesuffix("\r")
        return text, typography.model_dump()
    return raw_response, None


class VisionActions:
    def __init__(self, settings: Settings, backend: VisionBackend | None = None):
        self.settings = settings
        self.backend = backend if backend is not None else create_backend(settings)

    def _prepare_image(self, path: str, bbox: BoundingBox | None = None) -> tuple[ImageSize, str]:
        with load_image(path, self.settings.workspace_root) as image:
            size = ImageSize(width=image.width, height=image.height)
            if bbox is None:
                return size, encode_image(image)
            with crop_normalized_bbox(image, bbox) as crop:
                return size, encode_image(crop)

    async def _ask(self, prompt: str, *images: str) -> str:
        content = [{"type": "text", "text": prompt}]
        content.extend({"type": "image_url", "image_url": {"url": url}} for url in images)
        result = await self.backend.complete(
            [{"role": "user", "content": content}], max_tokens=self.settings.max_tokens,
        )
        return completion_text(result)

    async def grep(self, image_path: str, query: str) -> dict:
        """Find every element matching a natural-language query in a workspace image."""
        size, image = await asyncio.to_thread(self._prepare_image, image_path)
        raw = await self._ask(prompts.GREP.format(w=size.width, h=size.height, query=query), image)
        matches = _GREP.validate_python(extract_json_payload(raw))
        result = GrepResult(image_size=size, matches=[
            GrepResultMatch(
                **match.model_dump(), pixel_bbox=bbox_to_pixels(match.bbox, (size.width, size.height)),
            )
            for match in matches
        ])
        return result.model_dump(mode="json")

    async def inspect(
        self, image_path: str, format: InspectFormat = "image", bbox: BBoxInput | None = None,
    ) -> dict:
        """Describe an image region, or transcribe its text and infer its typography."""
        if format not in ("text", "image"):
            raise ValueError("inspect format must be text or image")
        region = BoundingBox.model_validate(bbox) if bbox is not None else None
        _, image = await asyncio.to_thread(self._prepare_image, image_path, region)
        if format == "text":
            raw = await self._ask(prompts.INSPECT_TEXT, image)
            text, typography = parse_typography(raw)
            return InspectTextResult(
                text=text, typography=typography, raw_response=raw, cropped=region is not None, bbox=region,
            ).model_dump(mode="json")
        description = (await self._ask(prompts.INSPECT_IMAGE, image)).strip()
        return InspectImageResult(
            description=description, cropped=region is not None, bbox=region,
        ).model_dump(mode="json")

    async def align(self, image_path: str, text: str, bbox: BBoxInput | None = None) -> dict:
        """Judge whether the supplied text matches the image region's content."""
        region = BoundingBox.model_validate(bbox) if bbox is not None else None
        _, image = await asyncio.to_thread(self._prepare_image, image_path, region)
        raw = await self._ask(prompts.ALIGN.format(text=text), image)
        match = Match.model_validate(extract_json_payload(raw))
        return AlignResult(match=match.match, cropped=region is not None, bbox=region).model_dump(mode="json")

    async def transcribe(
        self, image_paths: list[str], mode: TranscribeMode = "html", azimuths: list[Angle] | None = None,
    ) -> dict:
        """Recover a document layout tree or a 3D object's structure from turntable views."""
        paths = VIEWS.validate_python(image_paths)
        if mode not in ("html", "svg", "3d"):
            raise ValueError("transcribe mode must be html, svg, or 3d")
        if mode == "3d":
            if not paths:
                raise ValueError("3d transcribe requires at least one image")
            if azimuths is None:
                angles = CANONICAL_AZIMUTHS if len(paths) == 4 else [i * 360 / len(paths) for i in range(len(paths))]
            else:
                angles = ANGLES.validate_python(azimuths)
                if len(angles) != len(paths):
                    raise ValueError("azimuths must contain one value per image")
            angle_list = ", ".join(str(angle).removesuffix(".0") for angle in angles)
            prompt = prompts.TRANSCRIBE_3D.format(n=len(paths), az=angle_list)
        else:
            if len(paths) != 1:
                raise ValueError(f"{mode} transcribe requires exactly one image")
            if azimuths is not None:
                raise ValueError("azimuths are only supported in 3d mode")
            prompt = prompts.TRANSCRIBE_2D
        images = await asyncio.to_thread(lambda: [self._prepare_image(path)[1] for path in paths])
        structure = extract_json_payload(await self._ask(prompt, *images))
        if mode != "3d":
            structure = Layout.model_validate(structure).model_dump(mode="json", exclude_none=True)
        return TranscribeResult(mode=mode, structure=structure, views=len(paths)).model_dump(mode="json")

    async def diff(
        self, reference_image_path: str, candidate_image_path: str, mode: DiffMode = "ranked",
        focus: str = "", bbox: BBoxInput | None = None,
    ) -> dict:
        """Compare reference and candidate images, optionally within the same normalized region."""
        if mode not in ("ranked", "pairwise"):
            raise ValueError("diff mode must be ranked or pairwise")
        region = BoundingBox.model_validate(bbox) if bbox is not None else None
        prepare = partial(self._prepare_image, bbox=region)
        (_, reference), (_, candidate) = await asyncio.gather(
            asyncio.to_thread(prepare, reference_image_path), asyncio.to_thread(prepare, candidate_image_path),
        )
        template = prompts.DIFF_RANKED if mode == "ranked" else prompts.DIFF_PAIRWISE
        prompt = template.format(focus=f"\nAdditional focus: {focus.strip()}" if focus.strip() else "")
        payload = extract_json_payload(await self._ask(prompt, reference, candidate))
        if mode == "ranked":
            return RankedDiffResult(differences=_RANKED.validate_python(payload)).model_dump(mode="json")
        return PairwiseDiffResult(mismatches=_PAIRWISE.validate_python(payload)).model_dump(mode="json")

    async def raw_mllm_call(self, messages: list[dict], max_tokens: PositiveInt = 4096) -> dict:
        """Send a freestyle vision request with text and local workspace image paths."""
        if type(max_tokens) is not int or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer")
        validated = CHAT_MESSAGES.validate_python(messages)
        normalized: list[Message] = [message.model_dump(exclude_none=True) for message in validated]
        for message in normalized:
            if isinstance(message["content"], str):
                continue
            for part in message["content"]:
                if part["type"] == "image_url":
                    image_url = part["image_url"]
                    _, image_url["url"] = await asyncio.to_thread(self._prepare_image, image_url["url"])
        return await self.backend.complete(normalized, max_tokens=max_tokens)
