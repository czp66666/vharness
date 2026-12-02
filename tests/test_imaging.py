import os
import subprocess

import pytest
from PIL import Image

from conftest import decode_data_uri
from vharness.imaging import bbox_to_pixels, crop_normalized_bbox, encode_image, load_image, resolve_image_path
from vharness.schemas import BoundingBox


def test_relative_and_absolute_workspace_paths(workspace):
    expected = workspace / "target.png"
    assert resolve_image_path("target.png", workspace) == expected
    assert resolve_image_path(expected, workspace) == expected
    with load_image(expected, workspace) as image:
        assert image.size == (80, 40)
        assert image.getpixel((0, 0)) == (18, 52, 86)


@pytest.mark.parametrize("path", [
    "../outside.png", "../../etc/passwd", "missing.png", ".", "",
    "file:///target.png", "https://example.invalid/target.png", "HTTP://127.0.0.1/target.png",
    "//example.invalid/share/target.png", r"\\example.invalid\share\target.png",
    r"\\?\C:\target.png", r"C:target.png", "NUL.png", "target.png:stream", "bad\0.png",
    "data:image/png;base64,AAAA",
])
def test_rejects_nonworkspace_or_nonlocal_paths(workspace, path):
    with pytest.raises(ValueError):
        resolve_image_path(path, workspace)


def test_rejects_absolute_escape(workspace):
    with pytest.raises(ValueError, match="strictly inside"):
        resolve_image_path(workspace.parent / "outside.png", workspace)


def test_rejects_symlink_or_junction_escape(workspace):
    outside = workspace.parent
    link = workspace / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        # Directory junctions work on Windows without symlink privileges.
        result = subprocess.run(
            ["cmd", "/d", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True, check=False,
        )
        if result.returncode:
            pytest.fail("could not create a workspace junction for path-containment testing")
    try:
        with pytest.raises(ValueError, match="strictly inside"):
            resolve_image_path("link/outside.png", workspace)
    finally:
        if link.is_symlink():
            link.unlink()
        else:
            link.rmdir()


def test_rejects_unreadable_image(workspace):
    (workspace / "not.png").write_text("Not an image.", encoding="utf-8")
    with pytest.raises(ValueError, match="readable image"):
        load_image("not.png", workspace)


@pytest.mark.parametrize("bbox", [
    [-1, 0, 100, 100], [0, 0, 1001, 100], [80, 20, 60, 100], [0, 1, 100, 1],
    [float("nan"), 0, 100, 100], [0, 0, float("inf"), 100],
    [False, 0, 100, 100], ["0", 0, 100, 100], [0, 0, 100], [0, 0, 100, 100, 100],
])
def test_invalid_bbox(bbox):
    with pytest.raises(ValueError):
        BoundingBox.model_validate(bbox)


def test_pixel_edges_and_padding(workspace):
    assert bbox_to_pixels([251, 251, 499, 499], (80, 40)) == (20, 10, 40, 20)
    assert bbox_to_pixels([0, 0, 1000, 1000], (80, 40)) == (0, 0, 80, 40)
    assert bbox_to_pixels([0, 0, 500, 500], (80, 40), padding=50) == (0, 0, 80, 40)
    assert bbox_to_pixels([999.8, 999.8, 1000, 1000], (80, 40)) == (79, 39, 80, 40)
    with load_image("target.png", workspace) as image:
        assert crop_normalized_bbox(image, [251, 251, 499, 499]).size == (20, 10)
        with pytest.raises(ValueError, match="padding"):
            crop_normalized_bbox(image, [0, 0, 1000, 1000], padding=-1)
    with load_image("single.png", workspace) as image:
        assert crop_normalized_bbox(image, [99.99, 99.99, 100, 100]).size == (1, 1)


@pytest.mark.parametrize("image_format", ["PNG", "JPEG"])
def test_encode_round_trip(image_format):
    with Image.new("RGBA", (16, 9), "#12345680") as image:
        header, encoded, detected = decode_data_uri(encode_image(image, image_format))
        assert header == f"data:image/{image_format.lower()};base64"
        assert (encoded.size, detected) == (image.size, image_format)
        if image_format == "PNG":
            assert encoded.getpixel((0, 0)) == (18, 52, 86, 128)
        else:
            assert encoded.mode == "RGB"
