"""Shared validation for action inputs and model responses."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, TypeAdapter, model_validator

InspectFormat = Literal["text", "image"]
TranscribeMode = Literal["html", "svg", "3d"]
DiffMode = Literal["ranked", "pairwise"]
Coordinate = Annotated[float, Field(strict=True, ge=0, le=1000)]
BBoxInput = Annotated[list[Coordinate], Field(min_length=4, max_length=4)]
Angle = Annotated[float, Field(strict=True, allow_inf_nan=False)]
PositiveInt = Annotated[int, Field(strict=True, gt=0)]
ANGLES = TypeAdapter(list[Angle])
VIEWS = TypeAdapter(list[Annotated[str, Field(min_length=1)]])


class BoundingBox(RootModel[tuple[Coordinate, Coordinate, Coordinate, Coordinate]]):
    """Normalized [y_min, x_min, y_max, x_max] box."""

    @model_validator(mode="after")
    def ordered(self) -> Self:
        top, left, bottom, right = self.root
        if top >= bottom or left >= right:
            raise ValueError("bbox must have strictly increasing y and x coordinates")
        return self


class ResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ImageSize(ResponseModel):
    width: PositiveInt
    height: PositiveInt


class GrepMatch(ResponseModel):
    category: Literal["text", "photo", "logo", "icon", "chart", "illustration", "shape", "other"]
    bbox: BoundingBox
    text: str
    confidence: Annotated[float, Field(strict=True, ge=0, le=1)]


class GrepResultMatch(GrepMatch):
    pixel_bbox: tuple[int, int, int, int]


class GrepResult(ResponseModel):
    image_size: ImageSize
    matches: list[GrepResultMatch]


class Typography(ResponseModel):
    family: Literal["serif", "slab-serif", "sans-geometric", "sans-humanist",
                    "sans-grotesque", "monospace", "display", "script"]
    weight: Literal["thin", "light", "regular", "medium", "semibold", "bold", "black"]
    width: Literal["condensed", "normal", "expanded"]
    slant: Literal["italic", "normal"]
    text_colour: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class RegionResult(ResponseModel):
    cropped: bool
    bbox: BoundingBox | None


class InspectTextResult(RegionResult):
    format: Literal["text"] = "text"
    text: str
    typography: Typography | None
    raw_response: str


class InspectImageResult(RegionResult):
    format: Literal["image"] = "image"
    description: str


class Match(ResponseModel):
    match: Annotated[bool, Field(strict=True)]


class AlignResult(Match, RegionResult):
    pass


class Block(ResponseModel):
    block: str


class Graphic(ResponseModel):
    graphic: str


class Layout(ResponseModel):
    layout: Literal["flow", "row", "grid"]
    children: list[Block | Graphic | Layout]
    rows: PositiveInt | None = None
    cols: PositiveInt | None = None

    @model_validator(mode="after")
    def grid_dimensions(self) -> Self:
        if self.layout == "grid" and (self.rows is None or self.cols is None):
            raise ValueError("grid containers require rows and cols")
        if self.layout != "grid" and (self.rows is not None or self.cols is not None):
            raise ValueError("only grid containers carry rows and cols")
        return self


class TranscribeResult(ResponseModel):
    mode: TranscribeMode
    structure: dict
    views: PositiveInt


class RankedDifference(ResponseModel):
    where: str
    what: str
    prominence: Literal["high", "medium", "low"]


class PairwiseMismatch(ResponseModel):
    tag: str
    target_bbox: BoundingBox
    render_bbox: BoundingBox | None


class RankedDiffResult(ResponseModel):
    mode: Literal["ranked"] = "ranked"
    differences: list[RankedDifference]


class PairwiseDiffResult(ResponseModel):
    mode: Literal["pairwise"] = "pairwise"
    mismatches: list[PairwiseMismatch]


class TextPart(ResponseModel):
    type: Literal["text"]
    text: str


class ImageURL(ResponseModel):
    url: Annotated[str, Field(min_length=1)]
    detail: Literal["auto", "low", "high"] | None = None


class ImagePart(ResponseModel):
    type: Literal["image_url"]
    image_url: ImageURL


class ChatMessage(ResponseModel):
    role: Literal["system", "developer", "user", "assistant"]
    content: str | Annotated[list[Annotated[TextPart | ImagePart, Field(discriminator="type")]], Field(min_length=1)]
    name: str | None = None


CHAT_MESSAGES = TypeAdapter(Annotated[list[ChatMessage], Field(min_length=1)])
