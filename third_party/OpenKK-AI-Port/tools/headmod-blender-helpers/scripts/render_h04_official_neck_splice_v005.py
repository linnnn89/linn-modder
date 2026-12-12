"""Render an H04 neck splice candidate and seam guides for visual review."""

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

from render_h03_stock_template_alignment_v001 import add_camera, assign_materials, material, set_visible


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=1200)
    parser.add_argument("--tag", default="v005")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def seam_indices(obj: bpy.types.Object, group_name: str) -> set[int]:
    group = obj.vertex_groups.get(group_name)
    if group is None:
        raise RuntimeError(f"Missing seam group: {obj.name}/{group_name}")
    result = set()
    for vertex in obj.data.vertices:
        if any(item.group == group.index and item.weight > 0.5 for item in vertex.groups):
            result.add(vertex.index)
    return result


def seam_curve(
    source: bpy.types.Object,
    group_name: str,
    name: str,
    collection: bpy.types.Collection,
    surface: bpy.types.Material,
) -> bpy.types.Object:
    indices = seam_indices(source, group_name)
    old_to_new = {old: new for new, old in enumerate(sorted(indices))}
    points = [source.matrix_world @ source.data.vertices[old].co for old in sorted(indices)]
    edges = [
        (old_to_new[edge.vertices[0]], old_to_new[edge.vertices[1]])
        for edge in source.data.edges
        if edge.vertices[0] in indices and edge.vertices[1] in indices
    ]
    mesh = bpy.data.meshes.new(f"{name}_MESH")
    mesh.from_pydata(points, edges, [])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.data.materials.append(surface)
    skin = obj.modifiers.new(f"{name}_SKIN", "SKIN")
    skin.branch_smoothing = 1.0
    subdivision = obj.modifiers.new(f"{name}_SUBDIVISION", "SUBSURF")
    subdivision.levels = 1
    subdivision.render_levels = 1
    skin_data = mesh.skin_vertices[0].data
    for datum in skin_data:
        datum.radius = (0.00055, 0.00055)
    return obj


def main() -> None:
    args = arguments()
    tag = args.tag.strip()
    if not tag or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for character in tag):
        raise ValueError(f"Unsafe render tag: {tag!r}")
    tag_upper = tag.upper().replace("-", "_")
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite preview directory: {output_dir}")
    output_dir.mkdir(parents=True)

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    for obj in (target, mayuge, donor):
        obj.show_in_front = False
        obj.display_type = "TEXTURED"
    for obj in (target, mayuge):
        if obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0

    prefix = f"H04_{tag_upper}"
    skin = material(f"{prefix}_TARGET_SKIN", (0.72, 0.27, 0.16, 1.0))
    detail = material(f"{prefix}_TARGET_DETAIL", (0.25, 0.025, 0.018, 1.0))
    tongue = material(f"{prefix}_TARGET_TONGUE", (0.82, 0.08, 0.13, 1.0))
    tooth = material(f"{prefix}_TARGET_TOOTH", (0.96, 0.88, 0.70, 1.0))
    iris = material(f"{prefix}_TARGET_IRIS", (0.95, 0.40, 0.01, 1.0), emission=True)
    pupil = material(f"{prefix}_TARGET_PUPIL", (0.01, 0.003, 0.002, 1.0))
    brow = material(f"{prefix}_TARGET_BROW", (0.08, 0.008, 0.006, 1.0))
    hair_material = material(f"{prefix}_TARGET_HAIR", (0.45, 0.008, 0.012, 1.0))
    donor_material = material(f"{prefix}_OFFICIAL_NECK", (0.0, 0.65, 0.92, 1.0), emission=True)
    target_seam_material = material(f"{prefix}_TARGET_SEAM", (0.15, 1.0, 0.08, 1.0), emission=True)
    donor_seam_material = material(f"{prefix}_DONOR_SEAM", (1.0, 0.05, 0.85, 1.0), emission=True)
    assign_materials(target, {"tongue": tongue, "teeth": tooth, "iris": iris, "pupil": pupil, "faceb": detail}, skin)
    mayuge.data.materials.clear()
    mayuge.data.materials.append(brow)
    donor.data.materials.clear()
    donor.data.materials.append(donor_material)
    for polygon in donor.data.polygons:
        polygon.material_index = 0

    hair_objects = [
        bpy.data.objects[name]
        for name in ("H01_HAIR_FRONT", "H01_HAIR_BACK", "H01_HAIR_ACCESSORY")
        if name in bpy.data.objects
    ]
    for obj in hair_objects:
        obj.data.materials.clear()
        obj.data.materials.append(hair_material)

    guide_collection = bpy.data.collections.new(f"{prefix}_SEAM_GUIDES_TEMP")
    bpy.context.scene.collection.children.link(guide_collection)
    target_seam = seam_curve(target, job["targetSeamVertexGroup"], f"{prefix}_TARGET_SEAM_GUIDE", guide_collection, target_seam_material)
    donor_seam = seam_curve(donor, job["officialSeamVertexGroup"], f"{prefix}_DONOR_SEAM_GUIDE", guide_collection, donor_seam_material)

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True
    points = [target.matrix_world @ vertex.co for vertex in target.data.vertices]
    minimum = Vector((min(point[i] for point in points) for i in range(3)))
    maximum = Vector((max(point[i] for point in points) for i in range(3)))
    full_center = (minimum + maximum) * 0.5
    full_center.z = 0.055
    seam_center = Vector((0.0, -0.005, 0.005))
    camera_collection = bpy.data.collections.new(f"{prefix}_REVIEW_CAMERAS_TEMP")
    bpy.context.scene.collection.children.link(camera_collection)
    cameras = {
        "full-front": add_camera(camera_collection, "H04_FULL_FRONT", full_center + Vector((0.0, -0.8, 0.0)), full_center, 0.31),
        "full-profile": add_camera(camera_collection, "H04_FULL_PROFILE", full_center + Vector((0.8, 0.0, 0.0)), full_center, 0.31),
        "seam-front": add_camera(camera_collection, "H04_SEAM_FRONT", seam_center + Vector((0.0, -0.8, 0.0)), seam_center, 0.16),
        "seam-profile": add_camera(camera_collection, "H04_SEAM_PROFILE", seam_center + Vector((0.8, 0.0, 0.0)), seam_center, 0.16),
        "seam-back": add_camera(camera_collection, "H04_SEAM_BACK", seam_center + Vector((0.0, 0.8, 0.0)), seam_center, 0.16),
        "seam-bottom": add_camera(camera_collection, "H04_SEAM_BOTTOM", seam_center + Vector((0.0, 0.0, -0.8)), seam_center, 0.16),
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

    base_visible = {target, mayuge, donor}
    guide_visible = base_visible | {target_seam, donor_seam}
    renders = []
    for view, camera in cameras.items():
        scene.camera = camera
        visible = guide_visible if view.startswith("seam-") else base_visible
        set_visible(all_scene_objects, visible)
        path = output_dir / f"h04-official-neck-splice-{view}-{tag}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        renders.append({"view": view, "path": str(path), "seamGuides": view.startswith("seam-")})

    for view in ("full-front", "full-profile"):
        scene.camera = cameras[view]
        set_visible(all_scene_objects, base_visible | set(hair_objects))
        path = output_dir / f"h04-official-neck-splice-{view}-with-hair-{tag}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        renders.append({"view": f"{view}-with-hair", "path": str(path), "seamGuides": False})

    for view in ("full-front", "full-profile"):
        scene.camera = cameras[view]
        set_visible(all_scene_objects, {target, mayuge})
        path = output_dir / f"h04-official-neck-splice-{view}-target-only-{tag}.png"
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        renders.append({"view": f"{view}-target-only", "path": str(path), "seamGuides": False})

    manifest = {
        "schema": f"kkchara.headmod.h04-official-neck-splice-render-manifest.{tag.lstrip('vV')}",
        "status": "H04_OFFICIAL_NECK_SPLICE_RENDERED_FOR_USER_VISUAL_REVIEW",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "legend": {
            "targetHead": "warm red",
            "officialStaticNeck": "cyan",
            "targetCutFrontier": "green",
            "officialSnappedFrontier": "magenta",
        },
        "renders": renders,
    }
    (output_dir / f"h04-official-neck-splice-render-manifest-{tag}.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": manifest["status"], "renders": len(renders), "output": str(output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
