"""Fresh-open audit for the tutorial-group H02 Blender candidate.

This audit proves the exact three-group/92-key Blender structure and preserved H01
assets.  It intentionally emits a candidate status: SB3 import and user visual
acceptance remain separate gates.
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


JOB_SCHEMA = "kkchara.headmod.h02-tutorial-job.v2"
EXPECTED_BUILD_STATUS = "CANDIDATE_H02_TUTORIAL_GROUPS_BUILT_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
AUDIT_STATUS = "CANDIDATE_H02_TUTORIAL_3_GROUP_92_KEY_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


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


def inspect_shape_keys(obj: bpy.types.Object, authority_entries: list[dict]) -> dict:
    if obj.data.shape_keys is None:
        raise RuntimeError(f"Shape Keys are missing on {obj.name}")
    expected_names = ["Basis"] + [entry["name"] for entry in authority_entries]
    actual_names = [key.name for key in obj.data.shape_keys.key_blocks]
    if actual_names != expected_names:
        raise RuntimeError(f"Tutorial Shape Key name/order mismatch on {obj.name}")
    basis = obj.data.shape_keys.key_blocks[0]
    report = []
    for entry, key in zip(authority_entries, obj.data.shape_keys.key_blocks[1:]):
        if not key.name.startswith(entry["group"] + "."):
            raise RuntimeError(f"Shape Key is in the wrong tutorial group: {key.name}")
        if not math.isclose(float(key.value), float(entry["savedValue"]), abs_tol=1e-7):
            raise RuntimeError(f"Saved Shape Key value mismatch on {key.name}: {key.value}")
        if not math.isclose(float(key.slider_min), float(entry["sliderMin"]), abs_tol=1e-6):
            raise RuntimeError(f"slider_min mismatch on {key.name}: {key.slider_min}")
        if not math.isclose(float(key.slider_max), float(entry["sliderMax"]), abs_tol=1e-7):
            raise RuntimeError(f"slider_max mismatch on {key.name}: {key.slider_max}")
        changed = 0
        maximum = 0.0
        sum_squared = 0.0
        for target_point, basis_point in zip(key.data, basis.data):
            length = (target_point.co - basis_point.co).length
            maximum = max(maximum, length)
            if length > 1e-8:
                changed += 1
                sum_squared += length * length
        tutorial_zero = int(entry["changedVertices"]) == 0
        if tutorial_zero and changed != 0:
            raise RuntimeError(f"Tutorial zero-delta placeholder moved vertices: {key.name}")
        if not tutorial_zero and changed == 0:
            raise RuntimeError(f"Required tutorial expression has zero delta: {key.name}")
        report.append(
            {
                "order": int(entry["order"]),
                "group": entry["group"],
                "name": key.name,
                "changedVertices": changed,
                "maxDelta": maximum,
                "rmsChangedDelta": math.sqrt(sum_squared / changed) if changed else 0.0,
                "sliderMin": float(key.slider_min),
                "sliderMax": float(key.slider_max),
                "savedValue": float(key.value),
                "tutorialZeroDelta": tutorial_zero,
            }
        )
    return {
        "object": obj.name,
        "vertices": len(obj.data.vertices),
        "polygons": len(obj.data.polygons),
        "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
        "shapeKeyCountExcludingBasis": len(report),
        "shapeKeys": report,
    }


def image_is_packed(image: bpy.types.Image) -> bool:
    if getattr(image, "packed_file", None) is not None:
        return True
    return bool(getattr(image, "packed_files", None))


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unsupported H02 tutorial job schema: {job.get('schema')}")

    output_blend = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output_blend):
        raise RuntimeError(f"Fresh-open target does not match the H02 output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite H02 tutorial fresh-open audit: {audit_path}")

    pinned_inputs = {
        "sourceCandidateSha256": (Path(job["sourceCandidateBlend"]).resolve(), job["sourceCandidateSha256"]),
        "acceptedH01Sha256": (Path(job["acceptedH01Blend"]).resolve(), job["acceptedH01Sha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (Path(job["tutorialBlend"]).resolve(), job["tutorialBlendSha256"]),
    }
    input_report = {}
    for label, (path, expected_hash) in pinned_inputs.items():
        actual_hash = sha256_file(path)
        if actual_hash.lower() != str(expected_hash).lower():
            raise RuntimeError(f"Pinned input hash changed for {label}: {actual_hash}")
        input_report[label] = {"path": str(path), "sha256": actual_hash}

    scene = bpy.context.scene
    if scene.get("h02_tutorial_schema") != JOB_SCHEMA:
        raise RuntimeError(f"Stored H02 tutorial schema mismatch: {scene.get('h02_tutorial_schema')}")
    if scene.get("h02_tutorial_status") != EXPECTED_BUILD_STATUS:
        raise RuntimeError(f"Unexpected stored H02 build status: {scene.get('h02_tutorial_status')}")
    if scene.get("h02_authority_sha256", "").lower() != job["authoritySha256"].lower():
        raise RuntimeError("Stored tutorial authority hash mismatch")
    if scene.get("h02_group_counts") != "eye_face=24;kuti_face=51;mayuge=17":
        raise RuntimeError(f"Stored H02 group count marker mismatch: {scene.get('h02_group_counts')}")

    authority = read_json(authority_path)
    entries = authority["shapeKeys"]
    eye_entries = [entry for entry in entries if entry["group"] == "eye_face"]
    mouth_entries = [entry for entry in entries if entry["group"] == "kuti_face"]
    mayuge_entries = [entry for entry in entries if entry["group"] == "mayuge"]
    if (len(eye_entries), len(mouth_entries), len(mayuge_entries)) != (24, 51, 17):
        raise RuntimeError("Authority group counts are no longer 24/51/17")

    face = require_object(job["faceCarrierObject"], "MESH")
    mayuge = require_object(job["mayugeCarrierObject"], "MESH")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError(f"Unexpected face carrier vertex count: {len(face.data.vertices)}")
    if len(mayuge.data.vertices) != int(job["expectedMayugeVertices"]):
        raise RuntimeError(f"Unexpected mayuge carrier vertex count: {len(mayuge.data.vertices)}")
    face_report = inspect_shape_keys(face, eye_entries + mouth_entries)
    mayuge_report = inspect_shape_keys(mayuge, mayuge_entries)
    if face_report["shapeKeyCountExcludingBasis"] != 75 or mayuge_report["shapeKeyCountExcludingBasis"] != 17:
        raise RuntimeError("Carrier Shape Key counts do not total 92")

    required_materials = set(job["requiredFaceMaterials"])
    actual_materials = {slot.material.name for slot in face.material_slots if slot.material}
    missing_materials = sorted(required_materials - actual_materials)
    if missing_materials:
        raise RuntimeError(f"Face carrier lost required materials: {missing_materials}")

    hidden_auxiliary = []
    for name in job["hiddenAuxiliaryObjects"]:
        obj = require_object(name, "MESH")
        if not obj.hide_render or not obj.hide_viewport:
            raise RuntimeError(f"Hidden H01 auxiliary became visible: {name}")
        hidden_auxiliary.append(
            {
                "object": name,
                "vertices": len(obj.data.vertices),
                "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
            }
        )

    retained_hair = []
    for name in job["retainedHairObjects"]:
        obj = require_object(name, "MESH")
        retained_hair.append({"object": name, "vertices": len(obj.data.vertices), "polygons": len(obj.data.polygons)})

    rig = armature_signature(require_object(job["armatureObject"], "ARMATURE"))
    if rig["boneCount"] != 641 or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"H02 tutorial candidate armature signature mismatch: {rig}")

    images = []
    for image in sorted(bpy.data.images, key=lambda item: item.name):
        if image.source in {"FILE", "TILED"} and not image_is_packed(image):
            raise RuntimeError(f"Unpacked retained image: {image.name}")
        images.append(
            {
                "name": image.name,
                "source": image.source,
                "packed": image_is_packed(image),
                "size": list(image.size),
            }
        )
    if len([image for image in images if image["source"] in {"FILE", "TILED"}]) < 29:
        raise RuntimeError("H02 tutorial candidate retained fewer packed source images than accepted H01")

    previews = []
    for filename in job["expectedPreviewFiles"]:
        path = Path(job["previewDirectory"]).resolve() / filename
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(f"Required H02 tutorial preview is missing: {path}")
        previews.append({"path": str(path), "bytes": path.stat().st_size})

    values = authority["values"]
    if not math.isclose(float(scene["h02_eye_open_target_gain"]), float(values["eyeOpenTargetGain"]), abs_tol=1e-12):
        raise RuntimeError("Stored eye-open gain no longer matches tutorial authority")
    if not math.isclose(float(scene["h02_eye_close_subtract"]), float(values["eyeCloseSubtract"]), abs_tol=1e-12):
        raise RuntimeError("Stored eye-close subtraction no longer matches tutorial authority")

    payload = {
        "schema": "kkchara.headmod.h02-tutorial-fresh-open-audit.v2",
        "status": AUDIT_STATUS,
        "qualification": "BLENDER_STRUCTURE_AUDITED_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "outputBlend": str(output_blend),
        "outputSha256": sha256_file(output_blend),
        "outputBytes": output_blend.stat().st_size,
        "inputs": input_report,
        "armature": rig,
        "groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17, "totalExcludingBasis": 92},
        "faceCarrier": face_report,
        "mayugeCarrier": mayuge_report,
        "hiddenAuxiliary": hidden_auxiliary,
        "retainedHair": retained_hair,
        "packedImages": images,
        "previews": previews,
        "pendingGates": ["USER_BLENDER_VISUAL_ACCEPTANCE", "FRESH_SB3_FBX_IMPORT", "GAME_RUNTIME_ACCEPTANCE"],
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": AUDIT_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
