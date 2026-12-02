"""Resolve, crop, and encode local workspace images."""

import base64
import math
import ntpath
import os
from io import BytesIO
from pathlib import Path, PureWindowsPath
from typing import Literal, Sequence

from PIL import Image, ImageOps

from .schemas import BoundingBox


def resolve_image_path(image_path: str | Path, workspace_root: str | Path | None = None) -> Path:
    """Resolve a regular file strictly beneath the workspace, following local symlinks."""
    raw = str(image_path)
    windows_path = PureWindowsPath(raw)
    drive = windows_path.drive
    unsafe = (
        not raw or "\0" in raw or raw.startswith("//") or drive.startswith("\\\\")
        or (drive and not windows_path.is_absolute())
        or ":" in raw[len(drive):]
    )
    if unsafe or any(_windows_reserved(part) for part in windows_path.parts if part != windows_path.anchor):
        raise ValueError("image_path must be a local filesystem path in the workspace")
    path = Path(raw)
    if windows_path.anchor and not path.is_absolute():
        raise ValueError("invalid or ambiguous absolute image path")
    try:
        root = (Path(workspace_root) if workspace_root is not None else Path.cwd()).resolve(strict=True)
        if not root.is_dir():
            raise ValueError("workspace root must be an existing directory")
        candidate = root / path
        if not Path(os.path.abspath(candidate)).is_relative_to(root):
            raise ValueError("image path must resolve strictly inside the workspace root")
        resolved = candidate.resolve()
        if resolved == root or not resolved.is_relative_to(root):
            raise ValueError("image path must resolve strictly inside the workspace root")
        if not resolved.is_file():
            raise ValueError("image path must point to an existing regular file")
    except (OSError, RuntimeError) as exc:
        raise ValueError("cannot resolve image path") from exc
    return resolved


def _windows_reserved(part: str) -> bool:
    if part in {".", ".."}:
        return False
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def load_image(image_path: str | Path, workspace_root: str | Path | None = None) -> Image.Image:
    path = resolve_image_path(image_path, workspace_root)
    try:
        with Image.open(path) as source:
            return ImageOps.exif_transpose(source)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("workspace file is not a readable image") from exc


def bbox_to_pixels(
    bbox: BoundingBox | Sequence[float], size: tuple[int, int], padding: int = 0,
) -> tuple[int, int, int, int]:
    """Cover the entire box, with optional padding measured in image pixels."""
    if type(padding) is not int or padding < 0:
        raise ValueError("padding must be a non-negative integer number of pixels")
    width, height = size
    if width < 1 or height < 1:
        raise ValueError("image dimensions must be positive")
    top, left, bottom, right = BoundingBox.model_validate(bbox).root
    x1 = min(width - 1, max(0, math.floor(left * width / 1000) - padding))
    y1 = min(height - 1, max(0, math.floor(top * height / 1000) - padding))
    x2 = min(width, max(x1 + 1, math.ceil(right * width / 1000) + padding))
    y2 = min(height, max(y1 + 1, math.ceil(bottom * height / 1000) + padding))
    return x1, y1, x2, y2


def crop_normalized_bbox(
    image: Image.Image, bbox: BoundingBox | Sequence[float], padding: int = 0,
) -> Image.Image:
    return image.crop(bbox_to_pixels(bbox, image.size, padding))


def encode_image(image: Image.Image, image_format: Literal["PNG", "JPEG"] = "PNG") -> str:
    if image_format == "PNG":
        if image.mode not in {"1", "L", "LA", "P", "RGB", "RGBA", "I;16"}:
            image = image.convert("RGBA")
        media_type = "image/png"
    elif image_format == "JPEG":
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
        media_type = "image/jpeg"
    else:
        raise ValueError("image format must be PNG or JPEG")
    with BytesIO() as buffer:
        image.save(buffer, format=image_format)
        payload = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:{media_type};base64,{payload}"
