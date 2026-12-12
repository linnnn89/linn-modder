"""Render donor front-exclusion candidates from the rejected H04 v005 geometry."""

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

from render_h03_stock_template_alignment_v001 import add_camera, material, set_visible


CANDIDATES = [
    ("Y1", -0.065),
    ("Y2", -0.055),
    ("Y3", -0.045),
    ("Y4", -0.035),
    ("Y5", -0.025),
]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=1000)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def donor_subset(source, name, collection, minimum_world_y):
    matrix = source.matrix_world
    keep = [float((matrix @ vertex.co).y) >= minimum_world_y for vertex in source.data.vertices]
    polygons = [polygon for polygon in source.data.polygons if all(keep[index] for index in polygon.vertices)]
    used = sorted({index for polygon in polygons for index in polygon.vertices})
    remap = {old: new for new, old in enumerate(used)}
    mesh = bpy.data.meshes.new(f"{name}_MESH")
    mesh.from_pydata(
        [source.data.vertices[index].co.copy() for index in used],
        [],
        [[remap[index] for index in polygon.vertices] for polygon in polygons],
    )
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.matrix_world = matrix.copy()
    return obj, {"vertices": len(used), "polygons": len(polygons)}


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite preview directory: {output_dir}")
    output_dir.mkdir(parents=True)
    target = bpy.data.objects[job["targetFaceObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    target_material = material("H04_V006_YCUT_TARGET", (0.72, 0.27, 0.16, 1.0))
    donor_material = material("H04_V006_YCUT_DONOR", (0.0, 0.72, 0.95, 1.0), emission=True)
    target.data.materials.clear()
    target.data.materials.append(target_material)
    for polygon in target.data.polygons:
        polygon.material_index = 0

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True
    center = Vector((0.0, -0.01, 0.015))
    cameras_collection = bpy.data.collections.new("H04_V006_YCUT_CAMERAS_TEMP")
    bpy.context.scene.collection.children.link(cameras_collection)
    cameras = {
        "front": add_camera(cameras_collection, "H04_YCUT_FRONT", center + Vector((0.0, -0.8, 0.0)), center, 0.19),
        "profile": add_camera(cameras_collection, "H04_YCUT_PROFILE", center + Vector((0.8, 0.0, 0.0)), center, 0.19),
        "bottom": add_camera(cameras_collection, "H04_YCUT_BOTTOM", center + Vector((0.0, 0.0, -0.8)), center, 0.19),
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

    rows = []
    renders = []
    for label, minimum_world_y in CANDIDATES:
        collection = bpy.data.collections.new(f"H04_V006_YCUT_{label}")
        bpy.context.scene.collection.children.link(collection)
        subset, stats = donor_subset(donor, f"H04_DONOR_{label}", collection, minimum_world_y)
        subset.data.materials.append(donor_material)
        for polygon in subset.data.polygons:
            polygon.material_index = 0
        for view, camera in cameras.items():
            scene.camera = camera
            set_visible(list(bpy.context.scene.objects), {target, subset})
            path = output_dir / f"h04-donor-front-exclusion-{label}-y{minimum_world_y:+.3f}-{view}-v002.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            renders.append({"candidate": label, "minimumWorldY": minimum_world_y, "view": view, "path": str(path)})
        rows.append({"candidate": label, "minimumWorldY": minimum_world_y, **stats})
    manifest = {
        "schema": "kkchara.headmod.h04-donor-front-exclusion-candidates.v2",
        "status": "H04_DONOR_FRONT_EXCLUSION_CANDIDATES_RENDERED_FROM_REJECTED_V005",
        "sourceBlend": bpy.data.filepath,
        "rule": "retain already-cropped donor only when world_y >= threshold",
        "statistics": rows,
        "renders": renders,
        "sourceMutationsSaved": 0,
    }
    (output_dir / "h04-donor-front-exclusion-candidate-manifest-v002.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": manifest["status"], "candidates": len(rows), "renders": len(renders)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
