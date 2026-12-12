"""Render stock-only, candidate-only, and wire-overlay H03 alignment evidence."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--resolution", type=int, default=900)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def material(name: str, color: tuple[float, float, float, float], emission: bool = False):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    principled = nodes.get("Principled BSDF")
    if principled is not None:
        principled.inputs["Base Color"].default_value = color
        principled.inputs["Roughness"].default_value = 0.62
        if emission:
            principled.inputs["Emission Color"].default_value = color
            principled.inputs["Emission Strength"].default_value = 2.2
    return mat


def assign_materials(obj, palette: dict[str, object], fallback) -> None:
    existing_names = [slot.material.name.lower() if slot.material else "" for slot in obj.material_slots]
    obj.data.materials.clear()
    for name in existing_names:
        chosen = fallback
        for token, mat in palette.items():
            if token in name:
                chosen = mat
                break
        obj.data.materials.append(chosen)


def changed_centroid(obj, key_name: str, epsilon: float) -> Vector:
    keys = obj.data.shape_keys.key_blocks
    basis = keys["Basis"]
    key = keys[key_name]
    points = [
        obj.matrix_world @ base.co
        for base, target in zip(basis.data, key.data, strict=True)
        if (target.co - base.co).length > epsilon
    ]
    return sum(points, Vector()) / len(points)


def look_at(obj, target: Vector) -> None:
    obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()


def add_camera(collection, name: str, location: Vector, target: Vector, ortho_scale: float):
    data = bpy.data.cameras.new(name + "_DATA")
    data.type = "ORTHO"
    data.ortho_scale = ortho_scale
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    obj.location = location
    look_at(obj, target)
    return obj


def set_visible(objects, visible: set) -> None:
    for obj in objects:
        obj.hide_render = obj not in visible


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
    for obj in (source_face, source_mayuge, stock_face):
        if obj.data.shape_keys is not None:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0

    skin = material("H03_REVIEW_SOURCE_SKIN", (0.72, 0.34, 0.23, 1.0))
    detail = material("H03_REVIEW_SOURCE_DETAIL", (0.36, 0.08, 0.05, 1.0))
    tongue = material("H03_REVIEW_SOURCE_TONGUE", (0.75, 0.12, 0.18, 1.0))
    tooth = material("H03_REVIEW_SOURCE_TOOTH", (0.92, 0.86, 0.66, 1.0))
    iris = material("H03_REVIEW_SOURCE_IRIS", (0.95, 0.48, 0.03, 1.0), emission=True)
    pupil = material("H03_REVIEW_SOURCE_PUPIL", (0.015, 0.009, 0.006, 1.0))
    brow = material("H03_REVIEW_SOURCE_BROW", (0.12, 0.025, 0.02, 1.0))
    stock_solid_mat = material("H03_REVIEW_STOCK_SOLID", (0.035, 0.34, 0.85, 1.0))
    stock_wire_mat = material("H03_REVIEW_STOCK_WIRE", (0.0, 0.95, 1.0, 1.0), emission=True)
    assign_materials(
        source_face,
        {"tongue": tongue, "teeth": tooth, "iris": iris, "pupil": pupil, "faceb": detail},
        skin,
    )
    source_mayuge.data.materials.clear()
    source_mayuge.data.materials.append(brow)
    stock_face.data.materials.clear()
    stock_face.data.materials.append(stock_solid_mat)
    for polygon in stock_face.data.polygons:
        polygon.material_index = 0

    render_collection = bpy.data.collections.new("H03_REVIEW_RENDER_TEMP")
    bpy.context.scene.collection.children.link(render_collection)
    stock_wire = stock_face.copy()
    stock_wire.data = stock_face.data.copy()
    stock_wire.name = "H03_STOCK_TEMPLATE_WIREFRAME_RENDER"
    render_collection.objects.link(stock_wire)
    stock_wire.data.materials.clear()
    stock_wire.data.materials.append(stock_wire_mat)
    for polygon in stock_wire.data.polygons:
        polygon.material_index = 0
    modifier = stock_wire.modifiers.new("H03_TEMPLATE_WIREFRAME", "WIREFRAME")
    modifier.thickness = 0.00028
    modifier.use_replace = True

    all_scene_objects = list(bpy.context.scene.objects)
    for obj in all_scene_objects:
        if obj.type not in {"CAMERA", "LIGHT"}:
            obj.hide_render = True

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    mouth = changed_centroid(stock_face, job["stockMouthAlignmentKey"], epsilon)
    eye = changed_centroid(stock_face, job["stockEyeAlignmentKey"], epsilon)
    target = (mouth + eye) * 0.5 + Vector((0.0, 0.0, 0.025))
    camera_collection = bpy.data.collections.new("H03_REVIEW_CAMERAS_LIGHTS_TEMP")
    bpy.context.scene.collection.children.link(camera_collection)
    cameras = {
        "front": add_camera(camera_collection, "H03_REVIEW_FRONT", target + Vector((0.0, -0.8, 0.0)), target, 0.30),
        "profile": add_camera(camera_collection, "H03_REVIEW_PROFILE", target + Vector((0.8, 0.0, 0.0)), target, 0.30),
    }

    for index, offset in enumerate(((-0.22, -0.35, 0.30), (0.25, -0.16, 0.12), (0.0, 0.25, 0.22))):
        data = bpy.data.lights.new(f"H03_REVIEW_LIGHT_{index}_DATA", "AREA")
        data.energy = (650.0, 450.0, 350.0)[index]
        data.shape = "DISK"
        data.size = 0.22
        obj = bpy.data.objects.new(f"H03_REVIEW_LIGHT_{index}", data)
        camera_collection.objects.link(obj)
        obj.location = target + Vector(offset)
        look_at(obj, target)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "WORLD"
    scene.render.resolution_x = int(args.resolution)
    scene.render.resolution_y = int(args.resolution)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGBA"
    scene.display.shading.background_type = "VIEWPORT"
    scene.display.shading.background_color = (0.006, 0.009, 0.018)

    modes = {
        "stock": {stock_face},
        "candidate": {source_face, source_mayuge},
        "overlay": {source_face, source_mayuge, stock_wire},
    }
    renders = []
    for view, camera in cameras.items():
        scene.camera = camera
        for mode, visible in modes.items():
            set_visible(all_scene_objects, visible)
            for light in camera_collection.objects:
                if light.type == "LIGHT":
                    light.hide_render = False
            path = output_dir / f"h03-alignment-{view}-{mode}-v001.png"
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            renders.append({"view": view, "mode": mode, "path": str(path)})

    manifest = {
        "schema": "kkchara.headmod.h03-stock-template-alignment-render-manifest.v1",
        "status": "H03_STOCK_TEMPLATE_ALIGNMENT_PREVIEWS_RENDERED_FOR_USER_REVIEW",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "colorLegend": {"candidate": "warm/orange", "stockTemplate": "blue solid or cyan wire"},
        "landmarks": {"stockMouth": [float(v) for v in mouth], "stockEye": [float(v) for v in eye]},
        "renders": renders,
    }
    manifest_path = output_dir / "h03-stock-template-alignment-render-manifest-v001.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": manifest["status"], "output": str(output_dir), "renders": len(renders)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
