"""Render H04 topology components before any neck mutation."""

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


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=1200)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def component_ids(mesh: bpy.types.Mesh) -> list[int]:
    adjacency = [set() for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    result = [-1] * len(mesh.vertices)
    next_id = 0
    for start in range(len(mesh.vertices)):
        if result[start] >= 0:
            continue
        queue = deque([start])
        result[start] = next_id
        while queue:
            current = queue.popleft()
            for neighbour in adjacency[current]:
                if result[neighbour] < 0:
                    result[neighbour] = next_id
                    queue.append(neighbour)
        next_id += 1
    return result


def duplicate_component_colored(
    source: bpy.types.Object,
    name: str,
    collection: bpy.types.Collection,
    colors: dict[int, bpy.types.Material],
    fallback: bpy.types.Material,
) -> bpy.types.Object:
    duplicate = source.copy()
    duplicate.data = source.data.copy()
    duplicate.name = name
    collection.objects.link(duplicate)
    duplicate.data.materials.clear()
    component_material_indices = {}
    for component_id, component_material in sorted(colors.items()):
        component_material_indices[component_id] = len(duplicate.data.materials)
        duplicate.data.materials.append(component_material)
    fallback_index = len(duplicate.data.materials)
    duplicate.data.materials.append(fallback)
    ids = component_ids(duplicate.data)
    for polygon in duplicate.data.polygons:
        component_id = ids[polygon.vertices[0]]
        polygon.material_index = component_material_indices.get(component_id, fallback_index)
    return duplicate


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output_dir = args.output_dir.resolve()
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite preview directory: {output_dir}")
    output_dir.mkdir(parents=True)

    target = bpy.data.objects[job["targetFaceObject"]]
    stock = bpy.data.objects[job["stockFaceObject"]]
    render_collection = bpy.data.collections.new("H04_INPUT_TOPOLOGY_RENDER_TEMP")
    bpy.context.scene.collection.children.link(render_collection)

    target_front = material("H04_TARGET_FRONT_COMPONENT", (0.95, 0.15, 0.04, 1.0), emission=True)
    target_outer = material("H04_TARGET_OUTER_COMPONENT", (1.0, 0.55, 0.02, 1.0), emission=True)
    target_other = material("H04_TARGET_OTHER_COMPONENTS", (0.15, 0.03, 0.025, 1.0))
    stock_main = material("H04_STOCK_MAIN_COMPONENT", (0.0, 0.9, 1.0, 1.0), emission=True)
    stock_ears = material("H04_STOCK_EAR_COMPONENTS", (0.05, 0.4, 0.8, 1.0), emission=True)
    stock_other = material("H04_STOCK_OTHER_COMPONENTS", (0.02, 0.08, 0.12, 1.0))
    wire_material = material("H04_STOCK_WIRE", (0.0, 1.0, 1.0, 1.0), emission=True)

    target_components = duplicate_component_colored(
        target,
        "H04_TARGET_COMPONENTS",
        render_collection,
        {0: target_front, 1: target_outer},
        target_other,
    )
    stock_components = duplicate_component_colored(
        stock,
        "H04_STOCK_COMPONENTS",
        render_collection,
        {2: stock_main, 0: stock_ears, 4: stock_ears},
        stock_other,
    )
    stock_wire = stock.copy()
    stock_wire.data = stock.data.copy()
    stock_wire.name = "H04_STOCK_WIREFRAME"
    render_collection.objects.link(stock_wire)
    stock_wire.data.materials.clear()
    stock_wire.data.materials.append(wire_material)
    for polygon in stock_wire.data.polygons:
        polygon.material_index = 0
    wire = stock_wire.modifiers.new("H04_STOCK_WIREFRAME", "WIREFRAME")
    wire.thickness = 0.00022
    wire.use_replace = True

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True

    points = [target.matrix_world @ vertex.co for vertex in target.data.vertices]
    minimum = Vector((min(point[i] for point in points) for i in range(3)))
    maximum = Vector((max(point[i] for point in points) for i in range(3)))
    center = (minimum + maximum) * 0.5
    center.z = min(center.z, 0.07)
    camera_collection = bpy.data.collections.new("H04_INPUT_TOPOLOGY_CAMERAS_TEMP")
    bpy.context.scene.collection.children.link(camera_collection)
    cameras = {
        "front": add_camera(camera_collection, "H04_FRONT", center + Vector((0.0, -0.8, 0.0)), center, 0.34),
        "profile": add_camera(camera_collection, "H04_PROFILE", center + Vector((0.8, 0.0, 0.0)), center, 0.34),
        "back": add_camera(camera_collection, "H04_BACK", center + Vector((0.0, 0.8, 0.0)), center, 0.34),
        "bottom": add_camera(camera_collection, "H04_BOTTOM", center + Vector((0.0, 0.0, -0.8)), center, 0.34),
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
    variants = {
        "target-components": {target_components},
        "official-components": {stock_components},
        "target-with-official-wire": {target_components, stock_wire},
    }
    for variant, visible in variants.items():
        for view, camera in cameras.items():
            scene.camera = camera
            set_visible(all_scene_objects, visible)
            path = output_dir / f"h04-{variant}-{view}-v001.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            renders.append({"variant": variant, "view": view, "path": str(path)})

    manifest = {
        "schema": "kkchara.headmod.h04-neck-splice-input-render-manifest.v1",
        "status": "H04_INPUT_TOPOLOGY_RENDERED_NO_GEOMETRY_MUTATION",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "legend": {
            "targetComponent0": "red; front face shell",
            "targetComponent1": "orange; outer/back head and neck shell",
            "officialComponent2": "cyan; main face/neck shell",
            "officialComponents0And4": "blue; detached ears",
        },
        "renders": renders,
        "mutationsSaved": 0,
    }
    (output_dir / "h04-neck-splice-input-render-manifest-v001.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"status": manifest["status"], "renders": len(renders), "output": str(output_dir)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
