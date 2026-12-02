import importlib.util
import math
import sys
import types
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "renderers" / "render_3d_blender.py"


def _load_renderer():
    spec = importlib.util.spec_from_file_location("render_3d_blender", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_blender_default_argv_without_double_dash():
    mod = _load_renderer()
    blender_argv = [
        "blender", "--background", "--factory-startup", "--python-exit-code", "1",
        "--python", str(SCRIPT_PATH),
    ]
    extracted = mod._extract_script_argv(blender_argv)
    assert extracted == []
    parsed = mod._args(extracted)
    assert parsed.input == Path("code.py")
    assert parsed.output_dir == Path(".")
    assert parsed.size == 512


def test_blender_argv_with_double_dash_passes_custom_options():
    mod = _load_renderer()
    blender_argv = [
        "C:/Program Files/Blender Foundation/Blender 5.0/blender.exe",
        "--background", "--python", str(SCRIPT_PATH),
        "--", "--input", "chair.py", "--output-dir", "out", "--size", "256",
    ]
    extracted = mod._extract_script_argv(blender_argv)
    assert extracted == ["--input", "chair.py", "--output-dir", "out", "--size", "256"]
    parsed = mod._args(extracted)
    assert parsed.input == Path("chair.py")
    assert parsed.output_dir == Path("out")
    assert parsed.size == 256


def test_blender_main_end_to_end_creates_all_five_artifacts(monkeypatch, tmp_path):
    mod = _load_renderer()
    code_file = tmp_path / "code.py"
    code_file.write_text("BUILT = True\n", encoding="utf-8")

    class FakeVec:
        def __init__(self, coords):
            self.c = tuple(float(v) for v in coords)

        def __getitem__(self, idx):
            return self.c[idx]

        def __add__(self, other):
            return FakeVec(a + b for a, b in zip(self.c, other.c))

        def __sub__(self, other):
            return FakeVec(a - b for a, b in zip(self.c, other.c))

        def __truediv__(self, scalar):
            return FakeVec(a / scalar for a in self.c)

        def __mul__(self, scalar):
            return FakeVec(a * scalar for a in self.c)

        @property
        def length(self):
            return math.sqrt(sum(a * a for a in self.c))

        def normalized(self):
            ln = self.length or 1.0
            return FakeVec(a / ln for a in self.c)

        def to_track_quat(self, *_):
            return types.SimpleNamespace(to_euler=lambda: (0.0, 0.0, 0.0))

    class FakeMatrix:
        def __matmul__(self, vec):
            return vec

    fake_obj = types.SimpleNamespace(
        type="MESH", hide_render=False,
        bound_box=[(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)],
    )
    fake_scene = types.SimpleNamespace(
        collection=types.SimpleNamespace(objects=types.SimpleNamespace(link=lambda obj: None)),
        camera=None,
        render=types.SimpleNamespace(
            engine="", resolution_x=0, resolution_y=0, resolution_percentage=0,
            image_settings=types.SimpleNamespace(media_type="", file_format="", color_mode=""),
            film_transparent=False, filepath="",
        ),
        view_settings=types.SimpleNamespace(view_transform=""),
    )

    def fake_gltf(**kwargs):
        Path(kwargs["filepath"]).write_bytes(b"glTF")
        return {"FINISHED"}

    def fake_render(**kwargs):
        Path(fake_scene.render.filepath).write_bytes(b"\x89PNG")
        return {"FINISHED"}

    fake_bpy = types.ModuleType("bpy")
    fake_bpy.ops = types.SimpleNamespace(
        wm=types.SimpleNamespace(read_factory_settings=lambda **kw: None),
        export_scene=types.SimpleNamespace(gltf=fake_gltf),
        render=types.SimpleNamespace(render=fake_render),
    )
    fake_bpy.context = types.SimpleNamespace(
        scene=fake_scene,
        evaluated_depsgraph_get=lambda: types.SimpleNamespace(
            object_instances=[types.SimpleNamespace(object=fake_obj, matrix_world=FakeMatrix())]
        ),
    )
    fake_bpy.data = types.SimpleNamespace(
        objects=types.SimpleNamespace(new=lambda name, data: types.SimpleNamespace(name=name, data=data, location=None, rotation_euler=None)),
        cameras=types.SimpleNamespace(new=lambda name: types.SimpleNamespace(name=name, type="", ortho_scale=0, clip_start=0, clip_end=0)),
        lights=types.SimpleNamespace(new=lambda name, type: types.SimpleNamespace(name=name, type=type, energy=0, size=0)),
    )
    fake_mathutils = types.ModuleType("mathutils")
    fake_mathutils.Vector = FakeVec

    monkeypatch.setitem(sys.modules, "bpy", fake_bpy)
    monkeypatch.setitem(sys.modules, "mathutils", fake_mathutils)

    monkeypatch.chdir(tmp_path)
    blender_argv = ["blender", "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(SCRIPT_PATH)]
    mod.main(mod._extract_script_argv(blender_argv))

    for expected in ("render.glb", "render_005.png", "render_015.png", "render_025.png", "render_035.png"):
        assert (tmp_path / expected).exists(), f"missing {expected}"
