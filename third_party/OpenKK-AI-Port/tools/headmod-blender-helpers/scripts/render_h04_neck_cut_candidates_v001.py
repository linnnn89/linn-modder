"""Render several non-destructive H04 diagonal neck-cut candidates.

The candidate rule is evaluated in world profile space as z < slope*y +
intercept.  Target deletion is restricted to connected component 1.  Official
retention is restricted to connected component 2.  Preview meshes contain only
Basis geometry and are never saved back to the accepted Blend.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from render_h03_stock_template_alignment_v001 import add_camera, material, set_visible


CANDIDATES = [
    ("A", 0.65, 0.012),
    ("B", 0.75, 0.015),
    ("C", 0.85, 0.018),
    ("D", 0.95, 0.020),
    ("E", 0.75, 0.022),
    ("F", 0.85, 0.025),
]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=1000)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def component_ids(mesh: bpy.types.Mesh) -> list[int]:
    adjacency = [set() for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    result = [-1] * len(mesh.vertices)
    component_id = 0
    for start in range(len(mesh.vertices)):
        if result[start] >= 0:
            continue
        queue = deque([start])
        result[start] = component_id
        while queue:
            current = queue.popleft()
            for neighbour in adjacency[current]:
                if result[neighbour] < 0:
                    result[neighbour] = component_id
                    queue.append(neighbour)
        component_id += 1
    return result


def make_subset(
    source: bpy.types.Object,
    name: str,
    collection: bpy.types.Collection,
    keep_vertex,
    component_filter: int | None,
) -> tuple[bpy.types.Object, dict]:
    mesh = source.data
    ids = component_ids(mesh)
    basis = mesh.shape_keys.key_blocks[0] if mesh.shape_keys else None
    source_coordinates = [datum.co.copy() for datum in basis.data] if basis else [vertex.co.copy() for vertex in mesh.vertices]
    world_coordinates = [source.matrix_world @ coordinate for coordinate in source_coordinates]
    keep = []
    for index, world in enumerate(world_coordinates):
        in_component = component_filter is None or ids[index] == component_filter
        keep.append(bool(in_component and keep_vertex(world)) if component_filter is not None else bool(keep_vertex(world, ids[index])))
    kept_polygons = [polygon for polygon in mesh.polygons if all(keep[index] for index in polygon.vertices)]
    used = sorted({index for polygon in kept_polygons for index in polygon.vertices})
    remap = {old: new for new, old in enumerate(used)}
    vertices = [source_coordinates[index] for index in used]
    faces = [[remap[index] for index in polygon.vertices] for polygon in kept_polygons]
    subset_mesh = bpy.data.meshes.new(f"{name}_MESH")
    subset_mesh.from_pydata(vertices, [], faces)
    subset_mesh.update()
    subset = bpy.data.objects.new(name, subset_mesh)
    collection.objects.link(subset)
    subset.matrix_world = source.matrix_world.copy()
    return subset, {
        "sourceVertexCount": len(mesh.vertices),
        "keptVertexCount": len(used),
        "sourcePolygonCount": len(mesh.polygons),
        "keptPolygonCount": len(kept_polygons),
    }


def add_uniform_material(obj: bpy.types.Object, surface: bpy.types.Material) -> None:
    obj.data.materials.clear()
    obj.data.materials.append(surface)
    for polygon in obj.data.polygons:
        polygon.material_index = 0


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite preview directory: {output_dir}")
    output_dir.mkdir(parents=True)
    target = bpy.data.objects[job["targetFaceObject"]]
    stock = bpy.data.objects[job["stockFaceObject"]]

    target_material = material("H04_CUT_TARGET", (0.8, 0.13, 0.03, 1.0))
    donor_material = material("H04_CUT_OFFICIAL_DONOR", (0.0, 0.72, 0.95, 1.0), emission=True)

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True
    points = [target.matrix_world @ vertex.co for vertex in target.data.vertices]
    minimum = Vector((min(point[i] for point in points) for i in range(3)))
    maximum = Vector((max(point[i] for point in points) for i in range(3)))
    center = (minimum + maximum) * 0.5
    center.z = 0.03
    camera_collection = bpy.data.collections.new("H04_CUT_CANDIDATE_CAMERAS_TEMP")
    bpy.context.scene.collection.children.link(camera_collection)
    cameras = {
        "front": add_camera(camera_collection, "H04_CUT_FRONT", center + Vector((0.0, -0.8, 0.0)), center, 0.25),
        "profile": add_camera(camera_collection, "H04_CUT_PROFILE", center + Vector((0.8, 0.0, 0.0)), center, 0.25),
        "bottom": add_camera(camera_collection, "H04_CUT_BOTTOM", center + Vector((0.0, 0.0, -0.8)), center, 0.25),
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

    renders = []
    statistics = []
    for label, slope, intercept in CANDIDATES:
        collection = bpy.data.collections.new(f"H04_CUT_CANDIDATE_{label}")
        bpy.context.scene.collection.children.link(collection)
        line = lambda world, s=slope, i=intercept: s * float(world.y) + i
        target_preview, target_stats = make_subset(
            target,
            f"H04_TARGET_CUT_{label}",
            collection,
            lambda world, component: not (component == 1 and float(world.z) < line(world)),
            None,
        )
        donor_preview, donor_stats = make_subset(
            stock,
            f"H04_OFFICIAL_DONOR_{label}",
            collection,
            lambda world: float(world.z) <= line(world),
            2,
        )
        add_uniform_material(target_preview, target_material)
        add_uniform_material(donor_preview, donor_material)
        visible = {target_preview, donor_preview}
        for view, camera in cameras.items():
            scene.camera = camera
            set_visible(list(bpy.context.scene.objects), visible)
            path = output_dir / f"h04-neck-cut-{label}-s{slope:.2f}-i{intercept:.3f}-{view}-v001.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            renders.append({"candidate": label, "slope": slope, "intercept": intercept, "view": view, "path": str(path)})
        statistics.append({
            "candidate": label,
            "slope": slope,
            "intercept": intercept,
            "target": target_stats,
            "officialDonor": donor_stats,
        })

    manifest = {
        "schema": "kkchara.headmod.h04-neck-cut-candidate-render-manifest.v1",
        "status": "H04_NECK_CUT_CANDIDATES_RENDERED_NO_SOURCE_MUTATION",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "rule": "world z < slope*world_y + intercept; target deletion only in component 1; official retention only in component 2",
        "legend": {"targetRetained": "warm red", "officialDonorRetained": "cyan"},
        "statistics": statistics,
        "renders": renders,
    }
    (output_dir / "h04-neck-cut-candidate-render-manifest-v001.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": manifest["status"], "candidates": len(CANDIDATES), "renders": len(renders), "output": str(output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
