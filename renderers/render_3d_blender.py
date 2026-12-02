"""Render canonical 3D turntable views and export a GLB in headless Blender 5.0."""

import argparse
import math
import runpy
import sys
from contextlib import chdir
from pathlib import Path

VIEWS = (("005", 45), ("015", 135), ("025", 225), ("035", 315))
ELEVATION_DEGREES = 30


def _args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("code.py"))
    parser.add_argument("--output-dir", type=Path, default=Path("."))
    parser.add_argument("--size", type=int, default=512, help="square render size in pixels")
    args = parser.parse_args(argv)
    if args.size <= 0:
        parser.error("--size must be positive")
    return args


def main(argv: list[str]) -> None:
    args = _args(argv)
    try:
        import bpy
        from mathutils import Vector
    except ImportError as exc:
        raise SystemExit("run this script inside Blender using --background --python") from exc

    source = args.input.resolve(strict=True)
    output = args.output_dir.resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with chdir(source.parent):
        runpy.run_path(str(source), run_name="__main__")
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = []
    for instance in depsgraph.object_instances:
        obj = instance.object
        if obj.type in {"MESH", "CURVE", "SURFACE", "FONT", "META", "CURVES"} and not obj.hide_render:
            points.extend(instance.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if not points:
        raise ValueError("code.py produced no renderable geometry")
    lower = Vector(tuple(min(point[axis] for point in points) for axis in range(3)))
    upper = Vector(tuple(max(point[axis] for point in points) for axis in range(3)))
    center = (lower + upper) / 2
    radius = (upper - lower).length / 2
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError("geometry bounds must have a positive finite radius")

    output.mkdir(parents=True, exist_ok=True)
    status = bpy.ops.export_scene.gltf(
        filepath=str(output / "render.glb"), export_format="GLB", use_active_scene=True,
        export_cameras=False, export_lights=False, export_animations=False,
    )
    if "FINISHED" not in status:
        raise RuntimeError("GLB export failed")

    camera = bpy.data.objects.new("VHarness camera", bpy.data.cameras.new("VHarness camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 2.2 * radius
    camera.data.clip_start = max(1e-6, radius / 1000)
    camera.data.clip_end = max(1.0, radius * 10)

    for name, direction, intensity in (
        ("Key", (3, -4, 5), 130), ("Fill", (-4, -2, 2), 75), ("Rim", (2, 4, 4), 95),
    ):
        data = bpy.data.lights.new(f"VHarness {name}", type="AREA")
        data.energy = intensity * radius**2
        data.size = radius * 3
        light = bpy.data.objects.new(data.name, data)
        scene.collection.objects.link(light)
        light.location = center + Vector(direction).normalized() * (radius * 4)
        light.rotation_euler = (center - light.location).to_track_quat("-Z", "Y").to_euler()

    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = scene.render.resolution_y = args.size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True
    scene.view_settings.view_transform = "Standard"
    elevation = math.radians(ELEVATION_DEGREES)
    for suffix, degrees in VIEWS:
        azimuth = math.radians(degrees)
        direction = Vector((math.cos(elevation) * math.cos(azimuth),
                            math.cos(elevation) * math.sin(azimuth), math.sin(elevation)))
        camera.location = center + direction * (4 * radius)
        camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(output / f"render_{suffix}.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"render failed at azimuth {degrees}")


def _extract_script_argv(raw_argv: list[str]) -> list[str]:
    """Return script arguments, ignoring Blender flags when invoked without `--`."""
    if "--" in raw_argv:
        return raw_argv[raw_argv.index("--") + 1:]
    exe_stem = Path(raw_argv[0]).stem.lower() if raw_argv else ""
    if "bpy" in sys.modules or exe_stem == "blender" or "--python" in raw_argv or "-P" in raw_argv:
        return []
    return raw_argv[1:]


if __name__ == "__main__":
    main(_extract_script_argv(sys.argv))
