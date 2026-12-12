"""Rebuild an H02 Blender candidate with the tutorial's exact three Shape Key groups.

Run inside Blender with the previous H02 candidate open.  The previous file is a
geometry donor only: this script snapshots its source-model deformations, removes
the internal stock-name keys, and creates the exact 24 eye_face, 51 kuti_face,
and 17 mayuge keys recorded from the tutorial project.  Outputs are fail-if-exists.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


JOB_SCHEMA = "kkchara.headmod.h02-tutorial-job.v2"
BUILD_STATUS = "CANDIDATE_H02_TUTORIAL_GROUPS_BUILT_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"


EYE_RECIPES = {
    "eye_face.f00_def_cl_0": [("eye_face.f00_def_cl_0", 1.0)],
    "eye_face.f00_def_op_0": [("eye_face.f00_def_op_0", 1.0)],
    "eye_face.f02_smile_cl_0": [("eye_face.f00_egao_cl_0", 1.0)],
    "eye_face.f02_smile_op_0": [("eye_face.f00_egao_op_0", 1.0)],
    "eye_face.f04_smile_op_0": [("eye_face.f00_bisyou_op_0", 1.0)],
    "eye_face.f05_winkL_0": [("eye_face.f00_winkl_op_0", 1.0)],
    "eye_face.f06_winkR_0": [("eye_face.f00_winkr_op_0", 1.0)],
    "eye_face.f07_sad_op_0": [("eye_face.f00_setunai_op_0", 1.0)],
    "eye_face.f08_shy_op_0": [("eye_face.f00_tere_op_0", 1.0)],
    "eye_face.f09_angry_op_0": [("eye_face.f00_ikari_op_0", 1.0)],
    "eye_face.f10_serious_op_0": [("eye_face.f00_sinken_op_0", 1.0)],
    "eye_face.f11_bored_op_0": [("eye_face.f00_tumara_op_0", 1.0)],
    "eye_face.f12_pain_op_0": [("eye_face.f00_kurusi_op_0", 1.0)],
    "eye_face.f13_disgust_op_0": [("eye_face.f00_keno_op_0", 1.0)],
    "eye_face.f14_consider_op_0": [("eye_face.f00_sian_op_0", 1.0)],
    "eye_face.f15_sorrow_op_0": [("eye_face.f00_kanasi_op_0", 1.0)],
    "eye_face.f16_cry_op_0": [("eye_face.f00_naki_op_0", 1.0)],
    "eye_face.f17_anxious_op_0": [("eye_face.f00_aseri_op_0", 1.0)],
    "eye_face.f18_depressed_op_0": [("eye_face.f00_rakutan_op_0", 1.0)],
    "eye_face.f19_embarrassed_op_0": [("eye_face.f00_komaru_op_0", 1.0)],
    "eye_face.f20_doya_op_0": [("eye_face.f00_doya_op_0", 1.0)],
    # The tutorial project deliberately keeps this material-driven special slot at zero delta.
    "eye_face.f21_special_0": [],
    # The tutorial collapses the six gyu slots to two shared left/right geometric bases.
    "eye_face.f33_0": [("eye_face.f00_gyul_op_0", 1.0)],
    "eye_face.f34_0": [("eye_face.f00_gyur_op_0", 1.0)],
}


MOUTH_RECIPES = {
    "kuti_face.f00_def_cl_0": [("kuti_face.f00_def_cl_0", 1.0)],
    "kuti_face.f00_def_op_0": [("kuti_face.f00_def_op_0", 1.0)],
    # The donor has no dedicated smile-close key; its restrained doya-close is the closest
    # source-model lip-corner basis and is reduced to avoid duplicating the stronger doya slot.
    "kuti_face.f01_smile_cl_0": [("kuti_face.f00_doya_cl_0", 0.75)],
    "kuti_face.f01_smile_op_0": [("kuti_face.f00_egao_op_0", 1.0)],
    "kuti_face.f02_happy_cl_0": [("kuti_face.f00_uresi_cl_0", 1.0)],
    "kuti_face.f02_happy_op_0": [("kuti_face.f00_uresi_op_0", 1.0)],
    "kuti_face.f03_happys_op_0": [("kuti_face.f00_uresi_s_op_0", 1.0)],
    "kuti_face.f04_happyss_op_0": [("kuti_face.f00_uresi_ss_op_0", 1.0)],
    "kuti_face.f05_doki_cl_0": [("kuti_face.f00_doki_cl_0", 1.0)],
    "kuti_face.f05_doki_op_0": [("kuti_face.f00_doki_s_op_0", 1.0)],
    "kuti_face.f06_dokis_cl_0": [("kuti_face.f00_doki_s_cl_0", 1.0)],
    "kuti_face.f07_dokiss_cl_0": [("kuti_face.f00_doki_ss_cl_0", 1.0)],
    "kuti_face.f07_dokiss_op_0": [("kuti_face.f00_doki_ss_op_0", 1.0)],
    "kuti_face.f08_angry_cl_0": [("kuti_face.f00_ikari_cl_0", 1.0)],
    "kuti_face.f08_angry_op_0": [("kuti_face.f00_ikari_op_0", 1.0)],
    "kuti_face.f09_angry2_op_0": [("kuti_face.f00_ikari02_op_0", 1.0)],
    "kuti_face.f10_serious_cl_0": [("kuti_face.f00_sinken03_cl_0", 1.0)],
    "kuti_face.f10_serious_op_0": [("kuti_face.f00_sinken02_op_0", 1.0)],
    "kuti_face.f11_serious2_op_0": [("kuti_face.f00_sinken03_op_0", 1.0)],
    "kuti_face.f12_disgust_op_0": [("kuti_face.f00_keno_op_0", 1.0)],
    "kuti_face.f13_lonely_op_0": [("kuti_face.f00_sabisi_op_0", 1.0)],
    "kuti_face.f14_anxious_op_0": [("kuti_face.f00_aseri_op_0", 1.0)],
    "kuti_face.f15_unsatisfied_cl_0": [("kuti_face.f00_human_cl_0", 1.0)],
    "kuti_face.f15_unsatisfied_op_0": [("kuti_face.f00_akire_op_0", 1.0)],
    "kuti_face.f16_amaze_0": [("kuti_face.f00_odoro_op_0", 1.0)],
    "kuti_face.f17_surprise_op_0": [("kuti_face.f00_odoro_s_op_0", 1.0)],
    "kuti_face.f18_surprises_op_0": [("kuti_face.f00_odoro_op_0", 1.0)],
    "kuti_face.f19_doya_cl_0": [("kuti_face.f00_doya_cl_0", 1.0)],
    "kuti_face.f19_doya_op_0": [("kuti_face.f00_doya_op_0", 1.0)],
    "kuti_face.f20_0": [("kuti_face.f00_pero_cl_0", 1.0)],
    "kuti_face.f21_lick_op_0": [("kuti_face.f00_name_op_0", 1.0)],
    # The tutorial uses one shared closed lip basis for lick and suck.  The donor's
    # small N-close is the source-model neutral closed pucker without exposed tongue.
    "kuti_face.f2122_licksuck_cl_0": [("kuti_face.f00_n_s_cl_0", 1.0)],
    "kuti_face.f22_suck_op_0": [("kuti_face.f00_kuwae_op_0", 1.0)],
    "kuti_face.f23_kiss_0": [("kuti_face.f00_kisu_op_0", 1.0)],
    "kuti_face.f24_optongue_op_0": [("kuti_face.f00_name02_op_0", 1.0)],
    "kuti_face.f37_neko_cl_0": [("kuti_face.f00_neko_cl_0", 1.0)],
    "kuti_face.f37_neko_op_0": [("kuti_face.f00_neko_op_0", 1.0)],
    "kuti_face.f38_triangle_op_0": [("kuti_face.f00_san_op_0", 1.0)],
    "kuti_face.f39_transform_op_0": [("kuti_face.f00_niko_op_0", 1.0)],
    "kuti_face.f42_tabe_op_0": [("kuti_face.f00_tabe_op_0", 1.0)],
    # The tutorial's shared N close is a structural placeholder with zero delta.
    "kuti_face.faiueo_cl_0": [],
    "kuti_face.fahalf_0": [("kuti_face.f00_a_s_op_0", 1.0)],
    "kuti_face.fihalf_0": [("kuti_face.f00_i_s_op_0", 1.0)],
    "kuti_face.fuhalf_0": [("kuti_face.f00_u_s_op_0", 1.0)],
    "kuti_face.fe_0": [("kuti_face.f00_e_l_op_0", 1.0)],
    "kuti_face.fohalf_0": [("kuti_face.f00_o_s_op_0", 1.0)],
    "kuti_face.fa_0": [("kuti_face.f00_a_l_op_0", 1.0)],
    "kuti_face.fi_0": [("kuti_face.f00_i_l_op_0", 1.0)],
    "kuti_face.fu_0": [("kuti_face.f00_u_l_op_0", 1.0)],
    "kuti_face.fehalf_0": [("kuti_face.f00_e_s_op_0", 1.0)],
    "kuti_face.fo_0": [("kuti_face.f00_o_l_op_0", 1.0)],
}


MAYUGE_SOURCE_KEYS = [
    "mayuge.mayu00_def_cl_0",
    "mayuge.mayu00_oko_cl_0",
    "mayuge.mayu00_koma_cl_0",
    "mayuge.mayu00_tmara_cl_0",
    "mayuge.mayu00_gimoL_cl_0",
    "mayuge.mayu00_gimoR_cl_0",
    "mayuge.mayu00_sianL_cl_0",
    "mayuge.mayu00_sianR_cl_0",
    "mayuge.mayu00_oko2L_cl_0",
    "mayuge.mayu00_oko2R_cl_0",
    "mayuge.mayu00_sinken_cl_0",
    "mayuge.mayu00_huan_cl_0",
    "mayuge.mayu00_odoro_cl_0",
    "mayuge.mayu00_rakutan_cl_0",
    "mayuge.mayu00_doya_cl_0",
    "mayuge.mayu00_winkl_cl_0",
    "mayuge.mayu00_winkr_cl_0",
]
MAYUGE_RECIPES = {
    f"mayuge.mayu{index:02d}_0": [(source_name, 1.0)] if index else []
    for index, source_name in enumerate(MAYUGE_SOURCE_KEYS)
}


PREVIEW_SPECS = [
    ("neutral", {}, "front"),
    ("eye_close", {"eye_face.f00_def_cl_0": 1.0}, "front"),
    ("smile", {"eye_face.f02_smile_op_0": 1.0, "kuti_face.f01_smile_op_0": 1.0, "mayuge.mayu14_0": 1.0}, "front"),
    ("angry", {"eye_face.f09_angry_op_0": 1.0, "kuti_face.f08_angry_op_0": 1.0, "mayuge.mayu01_0": 1.0}, "front"),
    ("f20_tongue_front", {"kuti_face.f20_0": 1.0}, "front"),
    ("f20_tongue_profile", {"kuti_face.f20_0": 1.0}, "profile"),
    ("f21_lick", {"kuti_face.f21_lick_op_0": 1.0}, "front"),
    ("f2122_licksuck_close", {"kuti_face.f2122_licksuck_cl_0": 1.0}, "front"),
    ("f22_suck", {"kuti_face.f22_suck_op_0": 1.0}, "front"),
    ("f23_kiss", {"kuti_face.f23_kiss_0": 1.0}, "front"),
    ("f24_open_tongue_front", {"kuti_face.f24_optongue_op_0": 1.0}, "front"),
    ("f24_open_tongue_profile", {"kuti_face.f24_optongue_op_0": 1.0}, "profile"),
    ("f37_neko_close", {"kuti_face.f37_neko_cl_0": 1.0}, "front"),
    ("f37_neko_open", {"kuti_face.f37_neko_op_0": 1.0}, "front"),
    ("f38_triangle", {"kuti_face.f38_triangle_op_0": 1.0}, "front"),
    ("f39_transform", {"kuti_face.f39_transform_op_0": 1.0}, "front"),
    ("f42_tabe", {"kuti_face.f42_tabe_op_0": 1.0}, "front"),
    ("vowel_a", {"kuti_face.fa_0": 1.0}, "front"),
    ("mayuge_sorrow", {"mayuge.mayu02_0": 1.0}, "front"),
]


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
    return {"boneCount": len(bones), "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}


def require_object(name: str, object_type: str | None = None) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is None:
        raise RuntimeError(f"Required object is missing: {name}")
    if object_type and obj.type != object_type:
        raise RuntimeError(f"Object {name} is {obj.type}, expected {object_type}")
    return obj


def key_coordinates(key_block) -> np.ndarray:
    coordinates = np.empty(len(key_block.data) * 3, dtype=np.float64)
    key_block.data.foreach_get("co", coordinates)
    return coordinates.reshape((-1, 3))


def snapshot_shape_keys(obj: bpy.types.Object) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    if obj.data.shape_keys is None:
        raise RuntimeError(f"Geometry donor has no Shape Keys: {obj.name}")
    blocks = obj.data.shape_keys.key_blocks
    basis = key_coordinates(blocks[0])
    return basis, {key.name: key_coordinates(key) for key in blocks[1:]}


def remove_all_shape_keys(obj: bpy.types.Object) -> None:
    if obj.data.shape_keys is None:
        return
    for key in reversed(list(obj.data.shape_keys.key_blocks)):
        obj.shape_key_remove(key)
    if obj.data.shape_keys is not None:
        raise RuntimeError(f"Failed to remove donor Shape Keys from {obj.name}")


def build_coordinates(
    basis: np.ndarray,
    donor_coordinates: dict[str, np.ndarray],
    recipe: list[tuple[str, float]],
) -> np.ndarray:
    result = basis.copy()
    for source_name, coefficient in recipe:
        if source_name not in donor_coordinates:
            raise RuntimeError(f"Required donor Shape Key is missing: {source_name}")
        result += (donor_coordinates[source_name] - basis) * float(coefficient)
    return result


def rebuild_keys(
    obj: bpy.types.Object,
    authority_entries: list[dict],
    recipes: dict[str, list[tuple[str, float]]],
) -> list[dict]:
    expected_names = [entry["name"] for entry in authority_entries]
    if set(recipes) != set(expected_names):
        raise RuntimeError(
            f"Recipe coverage mismatch for {obj.name}: missing={sorted(set(expected_names) - set(recipes))}, "
            f"extra={sorted(set(recipes) - set(expected_names))}"
        )
    basis, donor_coordinates = snapshot_shape_keys(obj)
    remove_all_shape_keys(obj)
    basis_key = obj.shape_key_add(name="Basis", from_mix=False)
    basis_key.data.foreach_set("co", basis.astype(np.float32).reshape(-1))
    reports = []
    for entry in authority_entries:
        name = entry["name"]
        recipe = recipes[name]
        coordinates = build_coordinates(basis, donor_coordinates, recipe)
        key = obj.shape_key_add(name=name, from_mix=False)
        key.relative_key = basis_key
        key.interpolation = "KEY_LINEAR"
        key.slider_min = float(entry["sliderMin"])
        key.slider_max = float(entry["sliderMax"])
        key.value = float(entry["savedValue"])
        key.data.foreach_set("co", coordinates.astype(np.float32).reshape(-1))
        lengths = np.linalg.norm(coordinates - basis, axis=1)
        changed = lengths > 1e-8
        reports.append(
            {
                "order": int(entry["order"]),
                "group": entry["group"],
                "name": name,
                "recipe": [{"source": source, "coefficient": coefficient} for source, coefficient in recipe],
                "changedVertices": int(np.count_nonzero(changed)),
                "maxDelta": float(np.max(lengths)) if len(lengths) else 0.0,
                "rmsChangedDelta": float(np.sqrt(np.mean(lengths[changed] ** 2))) if np.any(changed) else 0.0,
                "sliderMin": float(key.slider_min),
                "sliderMax": float(key.slider_max),
                "savedValue": float(key.value),
                "tutorialReference": {
                    "changedVertices": int(entry["changedVertices"]),
                    "maxDelta": float(entry["maxDelta"]),
                    "constructionRule": entry["constructionRule"],
                },
            }
        )
    return reports


def reset_shape_values(objects: list[bpy.types.Object]) -> None:
    for obj in objects:
        if obj.data.shape_keys is not None:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0


def world_bounds(objects: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    minimum = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    maximum = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return minimum, maximum


def aim_camera(camera: bpy.types.Object, target: Vector) -> None:
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()


def render_previews(
    preview_directory: Path,
    face_obj: bpy.types.Object,
    mayuge_obj: bpy.types.Object,
) -> list[dict]:
    if preview_directory.exists():
        raise RuntimeError(f"Refusing to reuse H02 preview directory: {preview_directory}")
    preview_directory.mkdir(parents=True)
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

    minimum, maximum = world_bounds([face_obj, mayuge_obj])
    center = (minimum + maximum) * 0.5
    dimensions = maximum - minimum
    distance = max(dimensions) * 4.0
    camera_data = bpy.data.cameras.new("H02_V002_PREVIEW_CAMERA_DATA")
    camera_data.type = "ORTHO"
    camera_data.clip_start = 0.001
    camera_data.clip_end = max(1000.0, distance * 10.0)
    camera_data.ortho_scale = max(dimensions.x, dimensions.z) * 1.12
    camera = bpy.data.objects.new("H02_V002_PREVIEW_CAMERA", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera

    outputs = []
    carriers = [face_obj, mayuge_obj]
    for label, values, view in PREVIEW_SPECS:
        reset_shape_values(carriers)
        for name, value in values.items():
            owner = mayuge_obj if name.startswith("mayuge.") else face_obj
            owner.data.shape_keys.key_blocks[name].value = float(value)
        if view == "front":
            camera.location = Vector((center.x, minimum.y - distance, center.z))
        elif view == "profile":
            camera.location = Vector((minimum.x - distance, center.y, center.z))
        else:
            raise RuntimeError(f"Unsupported preview view: {view}")
        aim_camera(camera, center)
        scene.view_settings.look = "AgX - Medium High Contrast"
        output = preview_directory / f"H02_v002_{label}.png"
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        outputs.append({"expression": label, "view": view, "path": str(output), "bytes": output.stat().st_size})
    reset_shape_values(carriers)
    scene.camera = None
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.cameras.remove(camera_data)
    return outputs


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unsupported H02 tutorial job schema: {job.get('schema')}")

    source_candidate = Path(job["sourceCandidateBlend"]).resolve()
    accepted_h01 = Path(job["acceptedH01Blend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_blend = Path(job["tutorialBlend"]).resolve()
    output_blend = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    preview_directory = Path(job["previewDirectory"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_candidate):
        raise RuntimeError(f"Open blend is not the declared H02 geometry donor: {bpy.data.filepath}")
    for path in (output_blend, report_path, Path(job["freshOpenAudit"]).resolve()):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite H02 tutorial-group output: {path}")
    output_blend.parent.mkdir(parents=True, exist_ok=True)

    pinned_inputs = {
        "sourceCandidateSha256": (source_candidate, job["sourceCandidateSha256"]),
        "acceptedH01Sha256": (accepted_h01, job["acceptedH01Sha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (tutorial_blend, job["tutorialBlendSha256"]),
    }
    for label, (path, expected_hash) in pinned_inputs.items():
        actual_hash = sha256_file(path)
        if actual_hash.lower() != str(expected_hash).lower():
            raise RuntimeError(f"Pinned input hash mismatch for {label}: {actual_hash}")

    authority = read_json(authority_path)
    entries = authority["shapeKeys"]
    eye_entries = [entry for entry in entries if entry["group"] == "eye_face"]
    mouth_entries = [entry for entry in entries if entry["group"] == "kuti_face"]
    mayuge_entries = [entry for entry in entries if entry["group"] == "mayuge"]
    if (len(eye_entries), len(mouth_entries), len(mayuge_entries)) != (24, 51, 17):
        raise RuntimeError("Tutorial authority must define exactly 24 eye, 51 mouth, and 17 eyebrow keys")
    if [entry["order"] for entry in entries] != list(range(1, 93)):
        raise RuntimeError("Tutorial authority order must be exactly 1..92")

    armature = require_object(job["armatureObject"], "ARMATURE")
    armature_before = armature_signature(armature)
    if armature_before["boneCount"] != 641 or armature_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"Geometry donor armature is not the accepted H01 rig: {armature_before}")
    face = require_object(job["faceCarrierObject"], "MESH")
    mayuge = require_object(job["mayugeCarrierObject"], "MESH")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError(f"Unexpected face carrier vertex count: {len(face.data.vertices)}")
    if len(mayuge.data.vertices) != int(job["expectedMayugeVertices"]):
        raise RuntimeError(f"Unexpected mayuge carrier vertex count: {len(mayuge.data.vertices)}")

    face_reports = rebuild_keys(face, eye_entries + mouth_entries, EYE_RECIPES | MOUTH_RECIPES)
    mayuge_reports = rebuild_keys(mayuge, mayuge_entries, MAYUGE_RECIPES)
    face["h02_role"] = "tutorial Face carrier: eye_face + kuti_face"
    mayuge["h02_role"] = "tutorial Face.002 carrier: mayuge"
    face["h02_tutorial_group_counts"] = "eye_face=24;kuti_face=51"
    mayuge["h02_tutorial_group_counts"] = "mayuge=17"

    bpy.ops.file.pack_all()
    previews = render_previews(preview_directory, face, mayuge)
    expected_preview_names = [item for item in job["expectedPreviewFiles"]]
    actual_preview_names = [Path(item["path"]).name for item in previews]
    if actual_preview_names != expected_preview_names:
        raise RuntimeError(f"Preview contract mismatch: {actual_preview_names}")
    reset_shape_values([face, mayuge])

    scene = bpy.context.scene
    scene["h02_tutorial_schema"] = JOB_SCHEMA
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_authority_definition"] = str(authority_path)
    scene["h02_authority_sha256"] = job["authoritySha256"]
    scene["h02_tutorial_blend"] = str(tutorial_blend)
    scene["h02_tutorial_blend_sha256"] = job["tutorialBlendSha256"]
    scene["h02_source_candidate"] = str(source_candidate)
    scene["h02_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_accepted_h01_sha256"] = job["acceptedH01Sha256"]
    scene["h02_group_counts"] = "eye_face=24;kuti_face=51;mayuge=17"
    scene["h02_eye_open_target_gain"] = float(authority["values"]["eyeOpenTargetGain"])
    scene["h02_eye_close_subtract"] = float(authority["values"]["eyeCloseSubtract"])
    scene["h02_tutorial_rounded_close_subtract"] = float(authority["values"]["tutorialRoundedCloseSubtract"])

    bpy.ops.wm.save_as_mainfile(filepath=str(output_blend), compress=True, check_existing=False)
    armature_after = armature_signature(require_object(job["armatureObject"], "ARMATURE"))
    if armature_after != armature_before:
        raise RuntimeError("Armature signature changed during H02 tutorial-group rebuild")

    report = {
        "schema": "kkchara.headmod.h02-tutorial-build-report.v2",
        "status": BUILD_STATUS,
        "qualification": "NOT_ACCEPTED_PENDING_FRESH_OPEN_USER_BLENDER_REVIEW_AND_SB3_IMPORT",
        "job": str(job_path),
        "inputs": {
            label: {"path": str(path), "sha256": sha256_file(path)}
            for label, (path, _expected_hash) in pinned_inputs.items()
        },
        "outputBlend": str(output_blend),
        "outputBytes": output_blend.stat().st_size,
        "armature": armature_after,
        "groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17, "totalExcludingBasis": 92},
        "carriers": {
            "face": {
                "object": face.name,
                "vertices": len(face.data.vertices),
                "polygons": len(face.data.polygons),
                "materials": [slot.material.name if slot.material else None for slot in face.material_slots],
                "shapeKeys": face_reports,
            },
            "mayuge": {
                "object": mayuge.name,
                "vertices": len(mayuge.data.vertices),
                "polygons": len(mayuge.data.polygons),
                "materials": [slot.material.name if slot.material else None for slot in mayuge.material_slots],
                "shapeKeys": mayuge_reports,
            },
        },
        "previews": previews,
    }
    write_json(report_path, report)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_blend)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
