"""Build the H02 stock-ABI Shape Key acceptance blend from an H01 blend.

This script runs inside Blender. It never overwrites its output, derives vertex
identity from the preserved mmd_vertex_order group, transfers real source PMX
Morph deltas through a measured affine transform, and stops at Blender H02.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector


JOB_SCHEMA = "kkchara.headmod.h02-job.v1"
BUILD_STATUS = "H02_BUILT_PENDING_FRESH_OPEN_AUDIT"
NAME_PATTERN = re.compile(r"^(?:eye_face|kuti_face|mayuge)\..+_0$")


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    return parser.parse_args(argv)


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def rounded_vector(vector) -> list[float]:
    return [round(float(value), 8) for value in vector]


def armature_signature(obj: bpy.types.Object) -> dict:
    bones = []
    for bone in sorted(obj.data.bones, key=lambda item: item.name):
        bones.append(
            {
                "name": bone.name,
                "parent": bone.parent.name if bone.parent else None,
                "headLocal": rounded_vector(bone.head_local),
                "tailLocal": rounded_vector(bone.tail_local),
                "roll": round(float(bone.matrix_local.to_euler().z), 8),
                "matrixLocal": [rounded_vector(row) for row in bone.matrix_local],
            }
        )
    canonical = json.dumps(bones, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {
        "boneCount": len(bones),
        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def require_object(name: str, object_type: str | None = None) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise RuntimeError(f"Required object is missing: {name}")
    if object_type and obj.type != object_type:
        raise RuntimeError(f"Object {name} is {obj.type}, expected {object_type}")
    return obj


def set_visibility(obj: bpy.types.Object, visible: bool) -> None:
    obj.hide_viewport = not visible
    obj.hide_render = not visible
    obj.hide_set(not visible)


def decode_mmd_vertex_order(obj: bpy.types.Object, source_vertex_count: int) -> tuple[list[int], float]:
    group = obj.vertex_groups.get("mmd_vertex_order")
    if group is None:
        raise RuntimeError(f"{obj.name} has no mmd_vertex_order group")
    decoded = []
    maximum_error = 0.0
    for vertex in obj.data.vertices:
        weight = group.weight(vertex.index)
        source_index = int(round(weight * source_vertex_count))
        if not 0 <= source_index < source_vertex_count:
            raise RuntimeError(f"Decoded source index out of range on {obj.name}: {source_index}")
        maximum_error = max(maximum_error, abs(weight - source_index / source_vertex_count))
        decoded.append(source_index)
    if maximum_error > 5e-7:
        raise RuntimeError(f"mmd_vertex_order decode error is too large on {obj.name}: {maximum_error}")
    return decoded, maximum_error


def changed_source_indices(source_obj: bpy.types.Object, morph_name: str, epsilon: float = 1e-8) -> set[int]:
    keys = source_obj.data.shape_keys.key_blocks
    basis = keys[0]
    morph = keys[morph_name]
    return {
        index
        for index in range(len(source_obj.data.vertices))
        if (morph.data[index].co - basis.data[index].co).length > epsilon
    }


def retain_source_indices(obj: bpy.types.Object, keep_indices: set[int], source_vertex_count: int) -> dict:
    decoded, decode_error = decode_mmd_vertex_order(obj, source_vertex_count)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    remove = [vertex for vertex in bm.verts if decoded[vertex.index] not in keep_indices]
    if remove:
        bmesh.ops.delete(bm, geom=remove, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return {
        "object": obj.name,
        "keptVertices": len(obj.data.vertices),
        "keptPolygons": len(obj.data.polygons),
        "decodeError": decode_error,
    }


def remove_source_indices(obj: bpy.types.Object, remove_indices: set[int], source_vertex_count: int) -> dict:
    decoded, decode_error = decode_mmd_vertex_order(obj, source_vertex_count)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    remove = [vertex for vertex in bm.verts if decoded[vertex.index] in remove_indices]
    if remove:
        bmesh.ops.delete(bm, geom=remove, context="VERTS")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return {
        "object": obj.name,
        "keptVertices": len(obj.data.vertices),
        "keptPolygons": len(obj.data.polygons),
        "decodeError": decode_error,
    }


def join_objects(objects: list[bpy.types.Object], active: bpy.types.Object, output_name: str) -> bpy.types.Object:
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    active.name = output_name
    active.data.name = f"{output_name}_MESH"
    return active


def affine_fit(source_points: np.ndarray, target_points: np.ndarray) -> dict:
    design = np.column_stack([source_points, np.ones(len(source_points), dtype=np.float64)])
    solution, _, _, _ = np.linalg.lstsq(design, target_points, rcond=None)
    predicted = design @ solution
    residual = np.linalg.norm(predicted - target_points, axis=1)
    linear = solution[:3, :].T
    translation = solution[3, :]
    singular_values = np.linalg.svd(linear, compute_uv=False)
    return {
        "linear": linear,
        "translation": translation,
        "report": {
            "matrix3x4": [
                [float(linear[row, column]) for column in range(3)] + [float(translation[row])]
                for row in range(3)
            ],
            "determinant": float(np.linalg.det(linear)),
            "singularValues": [float(value) for value in singular_values],
            "rmsResidual": float(np.sqrt(np.mean(residual * residual))),
            "maxResidual": float(np.max(residual)),
        },
    }


def source_morph_names(abi: dict) -> set[str]:
    names = {abi["eyeOpenCompensation"]["closeSourceMorph"]}
    for pattern in abi["mayugePatterns"]:
        names.update(item["source"] for item in pattern["recipe"])
    for group in (abi["eyeChannels"], abi["mouthChannels"]):
        for channel in group:
            names.update(item["source"] for item in channel["recipe"])
    return names


def transformed_source_deltas(
    target_obj: bpy.types.Object,
    source_obj: bpy.types.Object,
    morph_names: set[str],
) -> tuple[dict[str, np.ndarray], dict]:
    source_count = len(source_obj.data.vertices)
    decoded, decode_error = decode_mmd_vertex_order(target_obj, source_count)
    source_keys = source_obj.data.shape_keys.key_blocks
    source_basis = source_keys[0]
    source_world_matrix = np.asarray(source_obj.matrix_world.to_3x3(), dtype=np.float64)
    target_world_matrix = np.asarray(target_obj.matrix_world.to_3x3(), dtype=np.float64)
    target_world_inverse = np.linalg.inv(target_world_matrix)

    source_basis_world = np.asarray(
        [(source_obj.matrix_world @ source_basis.data[index].co)[:] for index in decoded], dtype=np.float64
    )
    target_basis_local = np.asarray([vertex.co[:] for vertex in target_obj.data.vertices], dtype=np.float64)
    target_basis_world = np.asarray(
        [(target_obj.matrix_world @ vertex.co)[:] for vertex in target_obj.data.vertices], dtype=np.float64
    )
    fit = affine_fit(source_basis_world, target_basis_world)
    if fit["report"]["maxResidual"] > 1e-5:
        raise RuntimeError(
            f"Source-to-H01 affine fit failed on {target_obj.name}: {fit['report']['maxResidual']}"
        )

    transformed = {}
    for name in sorted(morph_names):
        morph = source_keys.get(name)
        if morph is None:
            raise RuntimeError(f"Required source Morph is missing: {name}")
        source_delta_local = np.asarray(
            [(morph.data[index].co - source_basis.data[index].co)[:] for index in decoded], dtype=np.float64
        )
        source_delta_world = source_delta_local @ source_world_matrix.T
        target_delta_world = source_delta_world @ fit["linear"].T
        transformed[name] = target_delta_world @ target_world_inverse.T
    return transformed, {
        "object": target_obj.name,
        "vertices": len(target_obj.data.vertices),
        "uniqueSourceIndices": len(set(decoded)),
        "duplicateSourceIndices": len(decoded) - len(set(decoded)),
        "decodeError": decode_error,
        "affine": fit["report"],
        "basisLocal": target_basis_local,
    }


def recipe_delta(recipe: list[dict], transformed: dict[str, np.ndarray], vertex_count: int) -> np.ndarray:
    delta = np.zeros((vertex_count, 3), dtype=np.float64)
    for item in recipe:
        delta += transformed[item["source"]] * float(item["coefficient"])
    return delta


def add_shape_keys(
    obj: bpy.types.Object,
    channels: list[dict],
    transformed: dict[str, np.ndarray],
    abi: dict,
) -> list[dict]:
    if obj.data.shape_keys is not None:
        raise RuntimeError(f"Target object already has Shape Keys: {obj.name}")
    basis_key = obj.shape_key_add(name="Basis", from_mix=False)
    basis_local = np.asarray([vertex.co[:] for vertex in obj.data.vertices], dtype=np.float64)
    compensation = abi["eyeOpenCompensation"]
    reports = []
    for channel in channels:
        name = channel["name"]
        if not NAME_PATTERN.match(name):
            raise RuntimeError(f"Invalid standard Shape Key name: {name}")
        delta = recipe_delta(channel["recipe"], transformed, len(obj.data.vertices))
        if channel.get("openCorrected", False):
            delta *= float(compensation["targetGain"])
            delta += transformed[compensation["closeSourceMorph"]] * float(compensation["closeSubtract"])
        key = obj.shape_key_add(name=name, from_mix=False)
        key.relative_key = basis_key
        key.interpolation = "KEY_LINEAR"
        key.slider_min = float(abi["naming"]["sliderMin"])
        key.slider_max = float(abi["naming"]["sliderMax"])
        key.value = 0.0
        coordinates = basis_local + delta
        key.data.foreach_set("co", coordinates.astype(np.float32).reshape(-1))
        lengths = np.linalg.norm(delta, axis=1)
        changed = lengths > 1e-8
        reports.append(
            {
                "index": len(reports),
                "name": name,
                "semanticZh": channel["semanticZh"],
                "openCorrected": bool(channel.get("openCorrected", False)),
                "changedVertices": int(np.count_nonzero(changed)),
                "maxDelta": float(np.max(lengths)) if len(lengths) else 0.0,
                "rmsChangedDelta": float(np.sqrt(np.mean(lengths[changed] ** 2))) if np.any(changed) else 0.0,
                "recipe": channel["recipe"],
            }
        )
    return reports


def expand_mayuge_channels(abi: dict) -> list[dict]:
    channels = []
    for pattern in abi["mayugePatterns"]:
        for state, name in (("cl", pattern["closed"]), ("op", pattern["open"])):
            channels.append(
                {
                    "name": name,
                    "semanticZh": f"{pattern['semanticZh']} ({state})",
                    "recipe": pattern["recipe"],
                }
            )
    return channels


def reset_shape_values(objects: list[bpy.types.Object]) -> None:
    for obj in objects:
        if obj.data.shape_keys is None:
            continue
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0


def world_bounds(objects: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    points = []
    for obj in objects:
        points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    minimum = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    maximum = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return minimum, maximum


def aim_camera(camera: bpy.types.Object, target: Vector) -> None:
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()


def render_previews(
    preview_directory: Path,
    face_obj: bpy.types.Object,
    mayuge_obj: bpy.types.Object,
    visible_head_objects: list[bpy.types.Object],
) -> list[dict]:
    preview_directory.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.show_specular_highlight = True
    scene.world.color = (0.055, 0.055, 0.055)

    minimum, maximum = world_bounds(visible_head_objects)
    center = (minimum + maximum) * 0.5
    dimensions = maximum - minimum
    distance = max(dimensions) * 4.0
    camera_data = bpy.data.cameras.new("H02_PREVIEW_CAMERA_DATA")
    camera_data.type = "ORTHO"
    camera_data.clip_start = 0.001
    camera_data.clip_end = max(1000.0, distance * 10.0)
    camera_data.ortho_scale = max(dimensions.x, dimensions.z) * 1.08
    camera = bpy.data.objects.new("H02_PREVIEW_CAMERA", camera_data)
    scene.collection.objects.link(camera)
    camera.location = Vector((center.x, minimum.y - distance, center.z))
    aim_camera(camera, center)
    scene.camera = camera

    expressions = [
        ("neutral", {}),
        ("def_close", {"eye_face.f00_def_cl_0": 1.0}),
        ("smile", {"eye_face.f00_egao_op_0": 1.0, "kuti_face.f00_uresi_op_0": 1.0, "mayuge.mayu00_doya_op_0": 1.0}),
        ("winkL", {"eye_face.f00_winkl_op_0": 1.0, "kuti_face.f00_bisyou_op_0": 1.0, "mayuge.mayu00_winkl_op_0": 1.0}),
        ("sad", {"eye_face.f00_kanasi_op_0": 1.0, "kuti_face.f00_sabisi_op_0": 1.0, "mayuge.mayu00_koma_op_0": 1.0}),
        ("angry", {"eye_face.f00_ikari_op_0": 1.0, "kuti_face.f00_ikari_op_0": 1.0, "mayuge.mayu00_oko_op_0": 1.0}),
        ("vowel_A", {"kuti_face.f00_a_l_op_0": 1.0}),
        ("cat", {"kuti_face.f00_neko_cl_0": 1.0}),
        ("tongue", {"kuti_face.f00_name02_op_0": 1.0}),
        ("gag", {"eye_face.f00_gag_0": 1.0}),
    ]
    outputs = []
    carriers = [face_obj, mayuge_obj]
    for label, values in expressions:
        reset_shape_values(carriers)
        for name, value in values.items():
            owner = mayuge_obj if name.startswith("mayuge.") else face_obj
            owner.data.shape_keys.key_blocks[name].value = value
        scene.view_settings.look = "AgX - Medium High Contrast"
        output = preview_directory / f"H02_{label}_v001.png"
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        outputs.append({"expression": label, "path": str(output), "bytes": output.stat().st_size})
    reset_shape_values(carriers)
    scene.camera = None
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.cameras.remove(camera_data)
    return outputs


def purge_orphans() -> None:
    for _ in range(8):
        result = bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
        if "CANCELLED" in result:
            break


def write_name_report(path: Path, abi: dict) -> None:
    compensation = abi["eyeOpenCompensation"]
    lines = [
        "# H02 Koikatu Headmod 标准 Shape Key 名称",
        "",
        "本表从 `bo_head_00.unity3d` 的 `cf_O_mayuge` 与 `cf_O_face` 离线读取并锁定顺序。",
        "",
        "命名硬规则：前缀必须带英文句点（`mayuge.` / `eye_face.` / `kuti_face.`），名称必须以 `_0` 结束。",
        "",
        "`cl` 表示 closed/闭合状态；`op` 表示 open/睁开或张开状态。Maker/FaceBlendShape 运行时按索引工作；此处保留 stock 名称和顺序用于可复用替换。",
        "",
        "## 开眼补偿",
        "",
        f"运行时最大睁眼仍会混合 `{compensation['runtimeOpenWeight']}` Open 与 `{compensation['runtimeCloseWeight']}` Close。",
        "",
        f"精确构造：`Open_corrected = {compensation['targetGain']:.12f} * Open_target {compensation['closeSubtract']:+.12f} * Close`。",
        "",
        f"教程快捷近似为 `Open_target {compensation['tutorialRoundedCloseSubtract']:+.1f} * Close`。这些是坐标混合系数，不是 Shape Key slider_min；验收文件 slider 统一为 0..1。",
        "",
        "## cf_O_mayuge：34 通道",
        "",
        "| 顺序 | 标准名称 | 含义 |",
        "|---:|---|---|",
    ]
    order = 0
    for pattern in abi["mayugePatterns"]:
        for state, name in (("cl", pattern["closed"]), ("op", pattern["open"])):
            lines.append(f"| {order} | `{name}` | {pattern['semanticZh']} ({state}) |")
            order += 1
    lines.extend(
        [
            "",
            "## cf_O_face / eye_face：28 通道",
            "",
            "| 顺序 | 标准名称 | 含义 |",
            "|---:|---|---|",
        ]
    )
    for channel in abi["eyeChannels"]:
        lines.append(f"| {channel['index']} | `{channel['name']}` | {channel['semanticZh']} |")
    lines.extend(
        [
            "",
            "## cf_O_face / kuti_face：53 通道",
            "",
            "| 顺序 | 标准名称 | 含义 |",
            "|---:|---|---|",
        ]
    )
    for channel in abi["mouthChannels"]:
        lines.append(f"| {channel['index']} | `{channel['name']}` | {channel['semanticZh']} |")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unsupported H02 job schema: {job.get('schema')}")

    source_h01 = Path(job["sourceH01Blend"]).resolve()
    source_morph_blend = Path(job["sourceMorphBlend"]).resolve()
    abi_path = Path(job["abiDefinition"]).resolve()
    output_blend = Path(job["outputBlend"]).resolve()
    build_report_path = Path(job["buildReport"]).resolve()
    preview_directory = Path(job["previewDirectory"]).resolve()
    name_report_path = Path(job["standardNameReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_h01):
        raise RuntimeError(f"Open blend is not the H01 job input: {bpy.data.filepath}")
    for path in (output_blend, build_report_path, name_report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite H02 output: {path}")
    output_blend.parent.mkdir(parents=True, exist_ok=True)

    h01_hash = sha256_file(source_h01)
    if h01_hash != job["sourceH01Sha256"]:
        raise RuntimeError(f"H01 hash mismatch: {h01_hash}")
    source_morph_hash = sha256_file(source_morph_blend)
    if source_morph_hash != job["sourceMorphSha256"]:
        raise RuntimeError(f"Source Morph blend hash mismatch: {source_morph_hash}")
    abi = read_json(abi_path)
    if abi.get("schema") != "kkchara.headmod.shapekey-abi.v1":
        raise RuntimeError(f"Unsupported ABI definition: {abi.get('schema')}")

    armature = require_object(job["armatureObject"], "ARMATURE")
    armature_before = armature_signature(armature)
    if armature_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError("H01 armature signature does not match the accepted value")

    with bpy.data.libraries.load(str(source_morph_blend), link=False) as (data_from, data_to):
        if job["sourceMorphObject"] not in data_from.objects:
            raise RuntimeError(f"Source Morph object is missing: {job['sourceMorphObject']}")
        data_to.objects = [job["sourceMorphObject"]]
    source_obj = data_to.objects[0]
    bpy.context.scene.collection.objects.link(source_obj)
    if source_obj.data.shape_keys is None:
        raise RuntimeError("Source Morph object has no Shape Keys")
    available_morphs = set(source_obj.data.shape_keys.key_blocks.keys())
    required_morphs = source_morph_names(abi)
    missing_morphs = sorted(required_morphs - available_morphs)
    if missing_morphs:
        raise RuntimeError(f"Required source Morphs are missing: {missing_morphs}")

    source_count = len(source_obj.data.vertices)
    eyebrow_source_indices = changed_source_indices(source_obj, job["eyebrowIdentificationMorph"])
    face_b = require_object(job["faceSurfaceBObject"], "MESH")
    mayuge = face_b.copy()
    mayuge.data = face_b.data.copy()
    mayuge.name = job["mayugeCarrierObject"]
    mayuge.data.name = f"{job['mayugeCarrierObject']}_MESH"
    face_b.users_collection[0].objects.link(mayuge)
    mayuge_partition = retain_source_indices(mayuge, eyebrow_source_indices, source_count)
    face_partition = remove_source_indices(face_b, eyebrow_source_indices, source_count)
    if len(mayuge.data.vertices) != int(job["expectedMayugeVertices"]):
        raise RuntimeError(f"Unexpected mayuge vertex count: {len(mayuge.data.vertices)}")

    main_components = [require_object(name, "MESH") for name in job["faceCarrierComponents"]]
    face_active = require_object(job["faceCarrierActiveObject"], "MESH")
    face = join_objects(main_components, face_active, job["faceCarrierObject"])
    face["h02_role"] = "cf_O_face compatible carrier"
    mayuge["h02_role"] = "cf_O_mayuge compatible carrier"
    set_visibility(face, True)
    set_visibility(mayuge, True)

    all_morph_names = source_morph_names(abi)
    face_transformed, face_transfer = transformed_source_deltas(face, source_obj, all_morph_names)
    mayuge_transformed, mayuge_transfer = transformed_source_deltas(mayuge, source_obj, all_morph_names)
    face_channels = [dict(channel) for channel in abi["eyeChannels"] + abi["mouthChannels"]]
    mayuge_channels = expand_mayuge_channels(abi)
    face_shape_report = add_shape_keys(face, face_channels, face_transformed, abi)
    mayuge_shape_report = add_shape_keys(mayuge, mayuge_channels, mayuge_transformed, abi)

    bpy.data.objects.remove(source_obj, do_unlink=True)
    purge_orphans()
    bpy.ops.file.pack_all()

    visible_head_objects = [
        face,
        mayuge,
        require_object("H01_HAIR_FRONT", "MESH"),
        require_object("H01_HAIR_BACK", "MESH"),
        require_object("H01_HAIR_ACCESSORY", "MESH"),
    ]
    previews = render_previews(preview_directory, face, mayuge, visible_head_objects)
    reset_shape_values([face, mayuge])
    write_name_report(name_report_path, abi)

    scene = bpy.context.scene
    scene["h02_schema"] = JOB_SCHEMA
    scene["h02_status"] = BUILD_STATUS
    scene["h02_source_h01"] = str(source_h01)
    scene["h02_source_h01_sha256"] = h01_hash
    scene["h02_source_morph_blend"] = str(source_morph_blend)
    scene["h02_source_morph_sha256"] = source_morph_hash
    scene["h02_abi_definition"] = str(abi_path)
    scene["h02_job_json"] = str(job_path)
    scene["h02_armature_sha256"] = armature_before["sha256"]
    scene["h02_eye_open_target_gain"] = float(abi["eyeOpenCompensation"]["targetGain"])
    scene["h02_eye_close_subtract"] = float(abi["eyeOpenCompensation"]["closeSubtract"])
    scene["h02_tutorial_rounded_close_subtract"] = float(
        abi["eyeOpenCompensation"]["tutorialRoundedCloseSubtract"]
    )

    bpy.ops.wm.save_as_mainfile(filepath=str(output_blend), compress=True, check_existing=False)
    armature_after = armature_signature(require_object(job["armatureObject"], "ARMATURE"))
    if armature_after != armature_before:
        raise RuntimeError("Armature signature changed while building H02")

    face_transfer.pop("basisLocal", None)
    mayuge_transfer.pop("basisLocal", None)
    report = {
        "schema": "kkchara.headmod.h02-build-report.v1",
        "status": BUILD_STATUS,
        "job": str(job_path),
        "sourceH01Blend": str(source_h01),
        "sourceH01Sha256": h01_hash,
        "sourceMorphBlend": str(source_morph_blend),
        "sourceMorphSha256": source_morph_hash,
        "abiDefinition": str(abi_path),
        "outputBlend": str(output_blend),
        "outputBytes": output_blend.stat().st_size,
        "armature": armature_after,
        "partitions": {"mayuge": mayuge_partition, "faceWithoutMayuge": face_partition},
        "transfer": {"face": face_transfer, "mayuge": mayuge_transfer},
        "carriers": {
            "face": {
                "object": face.name,
                "vertices": len(face.data.vertices),
                "polygons": len(face.data.polygons),
                "materials": [slot.material.name if slot.material else None for slot in face.material_slots],
                "shapeKeyCountExcludingBasis": len(face_shape_report),
                "shapeKeys": face_shape_report,
            },
            "mayuge": {
                "object": mayuge.name,
                "vertices": len(mayuge.data.vertices),
                "polygons": len(mayuge.data.polygons),
                "materials": [slot.material.name if slot.material else None for slot in mayuge.material_slots],
                "shapeKeyCountExcludingBasis": len(mayuge_shape_report),
                "shapeKeys": mayuge_shape_report,
            },
        },
        "compensation": abi["eyeOpenCompensation"],
        "standardNameReport": str(name_report_path),
        "previews": previews,
    }
    write_json(build_report_path, report)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_blend)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
