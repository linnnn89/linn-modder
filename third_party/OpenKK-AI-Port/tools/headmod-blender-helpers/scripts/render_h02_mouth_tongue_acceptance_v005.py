"""Render formal-material front/profile acceptance images for H02 mouth/tongue keys."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


KEYS = [
    "kuti_face.f20_0",
    "kuti_face.f21_lick_op_0",
    "kuti_face.f2122_licksuck_cl_0",
    "kuti_face.f22_suck_op_0",
    "kuti_face.f23_kiss_0",
    "kuti_face.f24_optongue_op_0",
]


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("tutorial", "candidate"), required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--texture-root")
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reset_keys() -> None:
    for obj in bpy.data.objects:
        if obj.type == "MESH" and obj.data.shape_keys is not None:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0


def remap_tutorial_textures(texture_root: Path) -> list[dict]:
    paths = {
        "tex_chr_LUK_00_C.png": texture_root / "tex_chr_LUK_00_C.png",
        "tex_ehl_LUK_00_C.png": texture_root / "tex_ehl_LUK_00_C.png",
        "tex_eye_LUK_00_C.png": texture_root / "tex_eye_LUK_00_C.png",
        "tex_acc_LUK_00_C.png": texture_root / "hairacc0" / "tex_acc_LUK_00_C.png",
    }
    report = []
    for image in bpy.data.images:
        canonical = image.name.split(".png", 1)[0] + ".png" if ".png" in image.name else image.name
        target = paths.get(canonical)
        if target is None:
            continue
        if not target.is_file():
            raise RuntimeError(f"Tutorial texture is missing: {target}")
        image.filepath = str(target)
        image.filepath_raw = str(target)
        image.reload()
        if min(image.size) <= 0:
            raise RuntimeError(f"Tutorial texture did not load: {target}")
        report.append({"image": image.name, "path": str(target), "size": list(image.size)})
    if not report:
        raise RuntimeError("No tutorial textures were remapped")
    return report


def world_bounds(objects: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    minimum = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    maximum = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return minimum, maximum


def aim_camera(camera: bpy.types.Object, target: Vector) -> None:
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()


def configure_scene() -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.studio_light = "studio.sl"
    scene.display.shading.use_studiolight_view_rotation = True
    scene.display.shading.studiolight_intensity = 1.2
    scene.display.shading.color_type = "TEXTURE"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "WORLD"
    scene.display.shading.show_specular_highlight = True
    scene.world.color = (0.055, 0.055, 0.055)
    return scene


def set_hair_hidden(hair: list[bpy.types.Object], hidden: bool) -> None:
    for obj in hair:
        obj.hide_render = hidden


def main() -> None:
    args = parse_args()
    output_dir = Path(args.output_dir).resolve()
    if output_dir.exists():
        raise RuntimeError(f"Refusing to reuse acceptance render directory: {output_dir}")
    output_dir.mkdir(parents=True)
    source_blend = Path(bpy.data.filepath).resolve()

    if args.mode == "tutorial":
        face = bpy.data.objects.get("Face")
        companions = [bpy.data.objects.get(name) for name in ("Face.001", "Face.002")]
        hair = [bpy.data.objects.get("Hair")]
        auxiliary = [bpy.data.objects.get("Acc")]
        if not args.texture_root:
            raise RuntimeError("--texture-root is required for tutorial mode")
        texture_report = remap_tutorial_textures(Path(args.texture_root).resolve())
    else:
        face = bpy.data.objects.get("H02_FACE_MORPH_CARRIER")
        companions = [bpy.data.objects.get("H02_MAYUGE_MORPH_CARRIER")]
        hair = [
            bpy.data.objects.get("H01_HAIR_FRONT"),
            bpy.data.objects.get("H01_HAIR_BACK"),
            bpy.data.objects.get("H01_HAIR_ACCESSORY"),
        ]
        auxiliary = []
        texture_report = []
    companions = [obj for obj in companions if obj is not None]
    hair = [obj for obj in hair if obj is not None]
    auxiliary = [obj for obj in auxiliary if obj is not None]
    for obj in auxiliary:
        obj.hide_render = True
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError(f"{args.mode} face carrier is missing")
    missing = [name for name in KEYS if face.data.shape_keys.key_blocks.get(name) is None]
    if missing:
        raise RuntimeError(f"Acceptance keys are missing: {missing}")

    scene = configure_scene()
    face_bounds = world_bounds([face] + companions)
    face_minimum, face_maximum = face_bounds
    face_center = (face_minimum + face_maximum) * 0.5
    face_dimensions = face_maximum - face_minimum
    distance = max(face_dimensions) * 4.0

    camera_data = bpy.data.cameras.new(f"H02_{args.mode.upper()}_MOUTH_ACCEPTANCE_CAMERA_DATA")
    camera_data.type = "ORTHO"
    camera_data.clip_start = 0.001
    camera_data.clip_end = max(1000.0, distance * 10.0)
    camera = bpy.data.objects.new(f"H02_{args.mode.upper()}_MOUTH_ACCEPTANCE_CAMERA", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera

    outputs = []
    for key_name in KEYS:
        reset_keys()
        face.data.shape_keys.key_blocks[key_name].value = 1.0
        for view in ("front", "profile"):
            if view == "front":
                set_hair_hidden(hair, False)
                camera.location = Vector((face_center.x, face_minimum.y - distance, face_center.z))
                camera_data.ortho_scale = max(face_dimensions.x, face_dimensions.z) * 1.08
                target = face_center
                hair_hidden = False
            else:
                set_hair_hidden(hair, True)
                camera.location = Vector((face_minimum.x - distance, face_center.y, face_center.z))
                camera_data.ortho_scale = max(face_dimensions.y, face_dimensions.z) * 1.08
                target = face_center
                hair_hidden = True
            aim_camera(camera, target)
            safe = key_name.replace(".", "_")
            output = output_dir / f"{args.mode}__{safe}__{view}.png"
            scene.render.filepath = str(output)
            bpy.ops.render.render(write_still=True)
            outputs.append({
                "mode": args.mode,
                "key": key_name,
                "view": view,
                "hairHidden": hair_hidden,
                "path": str(output),
                "bytes": output.stat().st_size,
            })

    reset_keys()
    set_hair_hidden(hair, False)
    scene.camera = None
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.cameras.remove(camera_data)
    report = {
        "schema": "kkchara.headmod.h02-mouth-tongue-acceptance-renders.v5",
        "mode": args.mode,
        "sourceBlend": str(source_blend),
        "sourceBlendSha256": sha256_file(source_blend),
        "keys": KEYS,
        "textures": texture_report,
        "savedValuesChanged": False,
        "renders": outputs,
    }
    report_path = output_dir / f"{args.mode}-mouth-tongue-render-report-v005.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": "FORMAL_MOUTH_TONGUE_RENDERS_COMPLETE", "mode": args.mode, "count": len(outputs)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
