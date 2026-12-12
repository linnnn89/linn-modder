"""Render full-head and mouth-closeup overlays for H03 mouth-only review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from render_h03_stock_template_alignment_v001 import (
    add_camera,
    assign_materials,
    changed_centroid,
    material,
    set_visible,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=1100)
    parser.add_argument("--tag", default="v002")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite preview directory: {output_dir}")
    output_dir.mkdir(parents=True)

    source_face = bpy.data.objects[job["sourceFaceObject"]]
    source_mayuge = bpy.data.objects[job["sourceMayugeObject"]]
    stock_face = bpy.data.objects[job["stockFaceObject"]]
    source_hair = [
        bpy.data.objects[name]
        for name in ("H01_HAIR_FRONT", "H01_HAIR_BACK", "H01_HAIR_ACCESSORY")
        if name in bpy.data.objects
    ]
    source_visible = {source_face, source_mayuge, *source_hair}
    for obj in (source_face, source_mayuge, stock_face):
        if obj.data.shape_keys is not None:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0

    skin = material("H03_V002_SOURCE_SKIN", (0.70, 0.34, 0.25, 1.0))
    detail = material("H03_V002_SOURCE_DETAIL", (0.30, 0.045, 0.03, 1.0))
    tongue = material("H03_V002_SOURCE_TONGUE", (0.78, 0.10, 0.15, 1.0))
    tooth = material("H03_V002_SOURCE_TOOTH", (0.95, 0.88, 0.70, 1.0))
    iris = material("H03_V002_SOURCE_IRIS", (0.95, 0.42, 0.02, 1.0), emission=True)
    pupil = material("H03_V002_SOURCE_PUPIL", (0.012, 0.006, 0.004, 1.0))
    brow = material("H03_V002_SOURCE_BROW", (0.10, 0.014, 0.01, 1.0))
    hair = material("H03_V002_SOURCE_HAIR", (0.52, 0.015, 0.02, 1.0))
    stock_wire_mat = material("H03_V002_STOCK_WIRE", (0.0, 0.95, 1.0, 1.0), emission=True)
    assign_materials(source_face, {"tongue": tongue, "teeth": tooth, "iris": iris, "pupil": pupil, "faceb": detail}, skin)
    source_mayuge.data.materials.clear()
    source_mayuge.data.materials.append(brow)
    for obj in source_hair:
        obj.data.materials.clear()
        obj.data.materials.append(hair)

    render_collection = bpy.data.collections.new("H03_V002_REVIEW_RENDER_TEMP")
    bpy.context.scene.collection.children.link(render_collection)
    stock_wire = stock_face.copy()
    stock_wire.data = stock_face.data.copy()
    stock_wire.name = "H03_V002_STOCK_TEMPLATE_WIREFRAME_RENDER"
    render_collection.objects.link(stock_wire)
    stock_wire.data.materials.clear()
    stock_wire.data.materials.append(stock_wire_mat)
    for polygon in stock_wire.data.polygons:
        polygon.material_index = 0
    modifier = stock_wire.modifiers.new("H03_V002_TEMPLATE_WIREFRAME", "WIREFRAME")
    modifier.thickness = 0.00025
    modifier.use_replace = True

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    stock_mouth = changed_centroid(stock_face, job["stockMouthDiagnosticKey"], epsilon)
    stock_eye = changed_centroid(stock_face, job["stockEyeDiagnosticKey"], epsilon)
    source_mouth = changed_centroid(source_face, job["mouthDiagnosticKey"], epsilon)
    full_target = (stock_mouth + stock_eye) * 0.5 + Vector((0.0, 0.0, 0.025))
    mouth_target = (stock_mouth + source_mouth) * 0.5

    camera_collection = bpy.data.collections.new("H03_V002_REVIEW_CAMERAS_TEMP")
    bpy.context.scene.collection.children.link(camera_collection)
    cameras = {
        "full-front": add_camera(camera_collection, "H03_V002_FULL_FRONT", full_target + Vector((0.0, -0.8, 0.0)), full_target, 0.36),
        "full-profile": add_camera(camera_collection, "H03_V002_FULL_PROFILE", full_target + Vector((0.8, 0.0, 0.0)), full_target, 0.36),
        "mouth-front": add_camera(camera_collection, "H03_V002_MOUTH_FRONT", mouth_target + Vector((0.0, -0.8, 0.0)), mouth_target, 0.12),
        "mouth-profile": add_camera(camera_collection, "H03_V002_MOUTH_PROFILE", mouth_target + Vector((0.8, 0.0, 0.0)), mouth_target, 0.12),
    }

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "WORLD"
    scene.display.shading.background_type = "VIEWPORT"
    scene.display.shading.background_color = (0.006, 0.009, 0.018)
    scene.render.resolution_x = int(args.resolution)
    scene.render.resolution_y = int(args.resolution)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = False

    visible = source_visible | {stock_wire}
    renders = []
    for name, camera in cameras.items():
        scene.camera = camera
        set_visible(all_scene_objects, visible)
        if name.startswith("mouth-"):
            for obj in source_hair:
                obj.hide_render = True
        path = output_dir / f"h03-mouth-calibration-{name}-overlay-{args.tag}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        renders.append({"view": name, "path": str(path), "hairVisible": not name.startswith("mouth-")})

    manifest = {
        "schema": "kkchara.headmod.h03-mouth-calibration-render-manifest.v2",
        "status": "H03_MOUTH_ONLY_ALIGNMENT_OVERLAYS_RENDERED_FOR_USER_REVIEW",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "colorLegend": {"candidate": "warm/red", "officialStockTemplate": "cyan wire"},
        "alignmentAuthority": ["mouth"],
        "eyeRole": "OBSERVATION_ONLY",
        "renders": renders,
    }
    manifest_path = output_dir / f"h03-mouth-calibration-render-manifest-{args.tag}.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "output": str(output_dir), "renders": len(renders)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
