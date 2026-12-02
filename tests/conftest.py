import base64
import shutil
from io import BytesIO
from uuid import uuid4

import pytest
from PIL import Image

from vharness.actions import VisionActions
from vharness.backend import MockBackend
from vharness.config import Settings


@pytest.fixture
def workspace(pytestconfig):
    # Keep real filesystem fixtures in the checkout and inherit its ACL on Windows.
    cache = pytestconfig.rootpath / ".pytest_cache"
    case = cache / f"vharness-{uuid4().hex}"
    root = case / "workspace"
    root.mkdir(parents=True)
    try:
        Image.new("RGB", (80, 40), "#123456").save(root / "target.png")
        Image.new("RGB", (100, 80), "#abcdef").save(root / "render.png")
        Image.new("RGB", (1, 1), "red").save(root / "single.png")
        Image.new("RGB", (2, 2), "blue").save(case / "outside.png")
        yield root
    finally:
        if case.resolve().parent == cache.absolute():
            shutil.rmtree(case)


@pytest.fixture
def settings(workspace):
    return Settings(provider="mock", workspace_root=workspace)


@pytest.fixture
def actions(settings):
    return VisionActions(settings, MockBackend())


def decode_data_uri(uri):
    header, data = uri.split(",", 1)
    with Image.open(BytesIO(base64.b64decode(data, validate=True))) as image:
        return header, image.copy(), image.format
