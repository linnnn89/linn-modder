"""Render a read-only axis-scale grid for one existing candidate Shape Key."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load render helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HELPER = load_module(Path(__file__).resolve().parent / "render_h02_all_shapekeys_v001.py", "h02_grid_render_helper")


def parse_float_list(value: str) -> list[float]:
    result = [float(item) for item in value.split(",") if item]
    if not result:
        raise argparse.ArgumentTypeError("Expected at least one comma-separated float")
    return result


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--key", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--x-scales", required=True, type=parse_float_list)
    parser.add_argument("--z-scales", required=True, type=parse_float_list)
    parser.add_argument("--y-scale", type=float, default=1.0)
    parser.add_argument("--resolution", type=int, default=512)
    parser.add_argument("--front-hair-hidden", action="store_true")
    return parser.parse_args(argv)


def set_coordinates(key, coordinates: np.ndarray) -> None:
    key.data.foreach_set("co", coordinates.astype(np.float32).reshape(-1))


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    if output_dir.exists():
        raise RuntimeError(f"Refusing to reuse grid-render directory: {output_dir}")
    output_dir.mkdir(parents=True)
    face = HELPER.require_mesh("H02_FACE_MORPH_CARRIER")
    mayuge = HELPER.require_mesh("H02_MAYUGE_MORPH_CARRIER")
    key = face.data.shape_keys.key_blocks.get(args.key)
    if key is None:
        raise RuntimeError(f"Candidate Shape Key is missing: {args.key}")
    basis = HELPER.key_coordinates(face.data.shape_keys.key_blocks[0])
    original = HELPER.key_coordinates(key)
    delta = original - basis
    HELPER.reset_all_shape_keys()

    companions = [face, mayuge]
    hair = [
        obj
        for obj in (
            bpy.data.objects.get("H01_HAIR_FRONT"),
            bpy.data.objects.get("H01_HAIR_BACK"),
            bpy.data.objects.get("H01_HAIR_ACCESSORY"),
        )
        if obj is not None
    ]
    scene = HELPER.configure_scene(args.resolution)
    minimum, maximum = HELPER.world_bounds(companions)
    center = (minimum + maximum) * 0.5
    dimensions = maximum - minimum
    distance = max(dimensions) * 4.0
    camera_data = bpy.data.cameras.new("H02_AXIS_GRID_CAMERA_DATA")
    camera_data.type = "ORTHO"
    camera_data.clip_start = 0.001
    camera_data.clip_end = max(1000.0, distance * 10.0)
    camera = bpy.data.objects.new("H02_AXIS_GRID_CAMERA", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera

    rows = []
    for x_scale in args.x_scales:
        for z_scale in args.z_scales:
            scale = np.asarray([x_scale, args.y_scale, z_scale], dtype=np.float64)
            set_coordinates(key, basis + delta * scale[None, :])
            key.value = 1.0
            item = {"xScale": x_scale, "yScale": args.y_scale, "zScale": z_scale, "renders": {}}
            stem = f"x{x_scale:.3f}__y{args.y_scale:.3f}__z{z_scale:.3f}".replace(".", "p")
            for view in ("front", "profile"):
                if view == "front":
                    HELPER.set_hidden(hair, args.front_hair_hidden)
                    camera.location = Vector((center.x, minimum.y - distance, center.z))
                    camera_data.ortho_scale = max(dimensions.x, dimensions.z) * 1.08
                else:
                    HELPER.set_hidden(hair, True)
                    camera.location = Vector((minimum.x - distance, center.y, center.z))
                    camera_data.ortho_scale = max(dimensions.y, dimensions.z) * 1.08
                HELPER.aim_camera(camera, center)
                path = output_dir / f"{stem}__{view}.png"
                scene.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                item["renders"][view] = str(path)
            rows.append(item)

    key.value = 0.0
    set_coordinates(key, original)
    HELPER.set_hidden(hair, False)
    scene.camera = None
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.cameras.remove(camera_data)
    manifest = {
        "schema": "kkchara.headmod.h02-key-axis-grid.v1",
        "sourceBlend": bpy.data.filepath,
        "sourceBlendSha256": HELPER.sha256_file(Path(bpy.data.filepath)),
        "shapeKey": args.key,
        "sourceCoordinateSha256": __import__("hashlib").sha256(original.astype("<f4").tobytes()).hexdigest(),
        "resolution": args.resolution,
        "frontHairHidden": bool(args.front_hair_hidden),
        "grid": rows,
        "savedBlendChanged": False,
    }
    HELPER.write_json(output_dir / "h02-key-axis-grid-manifest-v001.json", manifest)
    print(json.dumps({"status": "H02_KEY_AXIS_GRID_RENDERED_READ_ONLY", "key": args.key, "variants": len(rows), "output": str(output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
