"""Legacy fresh-open audit for the internal-name H02 Blender candidate only."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path

import bpy


JOB_SCHEMA = "kkchara.headmod.h02-job.v1"
CANDIDATE_STATUS = "CANDIDATE_H02_INTERNAL_STOCK_NAMES_NOT_TUTORIAL_GROUP_ACCEPTED"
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


def expected_names(abi: dict) -> tuple[list[str], list[str]]:
    mayuge = []
    for pattern in abi["mayugePatterns"]:
        mayuge.extend([pattern["closed"], pattern["open"]])
    face = [channel["name"] for channel in abi["eyeChannels"] + abi["mouthChannels"]]
    return face, mayuge


def inspect_shape_keys(obj: bpy.types.Object, expected: list[str], allowed_zero: set[str]) -> dict:
    keys = obj.data.shape_keys
    if keys is None:
        raise RuntimeError(f"Shape Keys are missing on {obj.name}")
    names = [key.name for key in keys.key_blocks]
    if names != ["Basis"] + expected:
        raise RuntimeError(f"Shape Key ABI order mismatch on {obj.name}")
    basis = keys.key_blocks[0]
    report = []
    for index, key in enumerate(keys.key_blocks[1:]):
        if not NAME_PATTERN.match(key.name):
            raise RuntimeError(f"Invalid Shape Key name: {key.name}")
        if not math.isclose(key.slider_min, 0.0, abs_tol=1e-7):
            raise RuntimeError(f"slider_min must be 0 on {key.name}: {key.slider_min}")
        if not math.isclose(key.slider_max, 1.0, abs_tol=1e-7):
            raise RuntimeError(f"slider_max must be 1 on {key.name}: {key.slider_max}")
        if not math.isclose(key.value, 0.0, abs_tol=1e-7):
            raise RuntimeError(f"Saved Shape Key value is not neutral on {key.name}: {key.value}")
        changed = 0
        maximum = 0.0
        sum_squared = 0.0
        for target_point, basis_point in zip(key.data, basis.data):
            length = (target_point.co - basis_point.co).length
            maximum = max(maximum, length)
            if length > 1e-8:
                changed += 1
                sum_squared += length * length
        if changed == 0 and key.name not in allowed_zero:
            raise RuntimeError(f"Non-default standard Shape Key has zero delta: {key.name}")
        report.append(
            {
                "index": index,
                "name": key.name,
                "changedVertices": changed,
                "maxDelta": maximum,
                "rmsChangedDelta": math.sqrt(sum_squared / changed) if changed else 0.0,
                "sliderMin": key.slider_min,
                "sliderMax": key.slider_max,
                "value": key.value,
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
        raise RuntimeError(f"Unsupported H02 job schema: {job.get('schema')}")
    output_blend = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    source_h01 = Path(job["sourceH01Blend"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output_blend):
        raise RuntimeError(f"Fresh-open target does not match the H02 output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite H02 audit: {audit_path}")
    if sha256_file(source_h01) != job["sourceH01Sha256"]:
        raise RuntimeError("Accepted H01 source hash changed after H02 build")
    if bpy.context.scene.get("h02_status") != "H02_BUILT_PENDING_FRESH_OPEN_AUDIT":
        raise RuntimeError(f"Unexpected H02 status: {bpy.context.scene.get('h02_status')}")

    abi = read_json(Path(job["abiDefinition"]).resolve())
    face_names, mayuge_names = expected_names(abi)
    if len(face_names) != 81 or len(mayuge_names) != 34:
        raise RuntimeError("ABI definition must contain exactly 81 face and 34 mayuge channels")
    face = require_object(job["faceCarrierObject"], "MESH")
    mayuge = require_object(job["mayugeCarrierObject"], "MESH")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError(f"Unexpected face carrier vertex count: {len(face.data.vertices)}")
    if len(mayuge.data.vertices) != int(job["expectedMayugeVertices"]):
        raise RuntimeError(f"Unexpected mayuge carrier vertex count: {len(mayuge.data.vertices)}")
    face_report = inspect_shape_keys(face, face_names, set())
    allowed_zero_mayuge = {
        "mayuge.mayu00_def_cl_0",
        "mayuge.mayu00_def_op_0",
    }
    mayuge_report = inspect_shape_keys(mayuge, mayuge_names, allowed_zero_mayuge)

    required_materials = set(job["requiredFaceMaterials"])
    actual_materials = {slot.material.name for slot in face.material_slots if slot.material}
    missing_materials = sorted(required_materials - actual_materials)
    if missing_materials:
        raise RuntimeError(f"Face carrier lost materials: {missing_materials}")

    hidden_auxiliary = []
    for name in job["hiddenAuxiliaryObjects"]:
        obj = require_object(name, "MESH")
        if not obj.hide_render or not obj.hide_viewport:
            raise RuntimeError(f"H02 hidden auxiliary object became visible: {name}")
        hidden_auxiliary.append(
            {
                "object": name,
                "vertices": len(obj.data.vertices),
                "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
            }
        )

    hair = []
    for name in job["retainedHairObjects"]:
        obj = require_object(name, "MESH")
        hair.append({"object": name, "vertices": len(obj.data.vertices), "polygons": len(obj.data.polygons)})

    armature = require_object(job["armatureObject"], "ARMATURE")
    rig = armature_signature(armature)
    if rig["sha256"] != job["expectedArmatureSha256"] or rig["boneCount"] != 641:
        raise RuntimeError(f"H02 armature signature mismatch: {rig}")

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
        raise RuntimeError("H02 retained fewer packed source images than H01")

    preview_report = []
    for filename in job["expectedPreviewFiles"]:
        path = Path(job["previewDirectory"]).resolve() / filename
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(f"H02 preview is missing or empty: {path}")
        preview_report.append({"path": str(path), "bytes": path.stat().st_size})

    compensation = abi["eyeOpenCompensation"]
    if not math.isclose(bpy.context.scene["h02_eye_open_target_gain"], compensation["targetGain"], abs_tol=1e-12):
        raise RuntimeError("Stored eye-open gain does not match the ABI")
    if not math.isclose(bpy.context.scene["h02_eye_close_subtract"], compensation["closeSubtract"], abs_tol=1e-12):
        raise RuntimeError("Stored eye-close subtraction does not match the ABI")

    payload = {
        "schema": "kkchara.headmod.h02-fresh-open-audit.v1",
        "status": CANDIDATE_STATUS,
        "qualification": "NOT_H02_ACCEPTANCE_MISSING_TUTORIAL_3_GROUP_92_KEY_BLENDER_AND_SB3_PROOF",
        "job": str(job_path),
        "outputBlend": str(output_blend),
        "outputSha256": sha256_file(output_blend),
        "outputBytes": output_blend.stat().st_size,
        "sourceH01Blend": str(source_h01),
        "sourceH01Sha256": sha256_file(source_h01),
        "armature": rig,
        "faceCarrier": face_report,
        "mayugeCarrier": mayuge_report,
        "hiddenAuxiliary": hidden_auxiliary,
        "retainedHair": hair,
        "packedImages": images,
        "compensation": compensation,
        "previews": preview_report,
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": CANDIDATE_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
