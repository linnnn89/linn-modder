"""Apply the first machine-vision-guided H02 expression repairs.

Only two face keys and four proven reversed eyebrow L/R pairs are changed.
All calculations use coordinates already present on the topology-identical V015
candidate; tutorial coordinates are never transplanted.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


JOB_SCHEMA = "kkchara.headmod.h02-machine-triage-repairs-job.v16"
REVISION = "MACHINE_TRIAGE_FIRST_REPAIRS_V016"
BUILD_STATUS = "CANDIDATE_H02_V016_MACHINE_TRIAGE_REPAIRS_BUILT_PENDING_FRESH_OPEN_AND_VISUAL_REVIEW"
FACE_TARGETS = ("eye_face.f02_smile_op_0", "kuti_face.f16_amaze_0")


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v016_common")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v016_base")


def parse_args():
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


def key_map(obj) -> dict[str, np.ndarray]:
    if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
        raise RuntimeError("Expected a mesh with Shape Keys")
    return {
        key.name: COMMON.key_coordinates(key)
        for key in obj.data.shape_keys.key_blocks
    }


def expected_names(authority: dict, groups: set[str]) -> list[str]:
    entries = sorted(
        (entry for entry in authority["shapeKeys"] if entry["group"] in groups),
        key=lambda entry: int(entry["order"]),
    )
    return ["Basis"] + [entry["name"] for entry in entries]


def derive_targets(face_before: dict[str, np.ndarray], mayuge_before: dict[str, np.ndarray], job: dict):
    config = job["repairs"]
    required_face = {
        "Basis",
        config["eyeSmileOpen"]["target"],
        config["eyeSmileOpen"]["openBase"],
        config["eyeSmileOpen"]["smileClosed"],
        config["eyeSmileOpen"]["defaultClosed"],
        config["mouthAmaze"]["target"],
    }
    missing_face = sorted(required_face - set(face_before))
    if missing_face:
        raise RuntimeError(f"V016 face keys are missing: {missing_face}")

    eye = config["eyeSmileOpen"]
    eye_target = (
        face_before[eye["openBase"]]
        + float(eye["smileClosedDeltaGain"])
        * (face_before[eye["smileClosed"]] - face_before[eye["defaultClosed"]])
    )

    mouth = config["mouthAmaze"]
    basis = face_before["Basis"]
    mouth_target = basis + float(mouth["sourceDeltaScale"]) * (
        face_before[mouth["target"]] - basis
    )

    mayuge_targets: dict[str, np.ndarray] = {}
    for pair in config["mayugeSwapPairs"]:
        left, right = pair["left"], pair["right"]
        if left not in mayuge_before or right not in mayuge_before:
            raise RuntimeError(f"V016 mayuge pair is missing: {left} / {right}")
        mayuge_targets[left] = mayuge_before[right].copy()
        mayuge_targets[right] = mayuge_before[left].copy()

    return {
        "face": {
            eye["target"]: eye_target,
            mouth["target"]: mouth_target,
        },
        "mayuge": mayuge_targets,
    }


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("revision") != REVISION:
        raise RuntimeError(f"Unexpected V016 job: {job.get('schema')} / {job.get('revision')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"V016 builder must open the pinned V015 candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite V016 output: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (tutorial_path, job["tutorialBlendSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V016 pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V016 source carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V016 source armature is missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError("V016 face carrier topology changed")
    if len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("V016 mayuge carrier topology changed")

    authority = read_json(authority_path)
    face_names = [key.name for key in face.data.shape_keys.key_blocks]
    mayuge_names = [key.name for key in mayuge.data.shape_keys.key_blocks]
    if face_names != expected_names(authority, {"eye_face", "kuti_face"}):
        raise RuntimeError("V016 face Shape Key order differs from authority")
    if mayuge_names != expected_names(authority, {"mayuge"}):
        raise RuntimeError("V016 mayuge Shape Key order differs from authority")

    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V016 source armature mismatch: {rig_before}")

    face_before = key_map(face)
    mayuge_before = key_map(mayuge)
    targets = derive_targets(face_before, mayuge_before, job)
    for name, coordinates in targets["face"].items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)
    for name, coordinates in targets["mayuge"].items():
        COMMON.set_key_coordinates(mayuge.data.shape_keys.key_blocks[name], coordinates)

    face_after = key_map(face)
    mayuge_after = key_map(mayuge)
    target_names = set(targets["face"]) | set(targets["mayuge"])
    changed_unrelated = []
    for name, coordinates in {**face_before, **mayuge_before}.items():
        if name == "Basis" or name in target_names:
            continue
        after = face_after.get(name, mayuge_after.get(name))
        if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(after):
            changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V016 changed unrelated Shape Keys: {changed_unrelated}")

    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_v016_revision"] = REVISION
    scene["h02_v016_job"] = str(job_path)
    scene["h02_v016_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_v016_changed_keys"] = json.dumps(sorted(target_names), ensure_ascii=False)

    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V016 changed the armature")

    face_basis = face_before["Basis"]
    report_repairs = []
    for name, target in targets["face"].items():
        delta = np.linalg.norm(target - face_basis, axis=1)
        report_repairs.append({
            "name": name,
            "coordinateSha256": COMMON.coordinate_sha256(target),
            "changedVertices": int(np.count_nonzero(delta > 1e-8)),
            "maximumDelta": float(delta.max()),
            "rmsChangedDelta": float(np.sqrt(np.mean(np.square(delta[delta > 1e-8])))) if np.any(delta > 1e-8) else 0.0,
        })
    mayuge_basis = mayuge_before["Basis"]
    for name, target in targets["mayuge"].items():
        delta = np.linalg.norm(target - mayuge_basis, axis=1)
        report_repairs.append({
            "name": name,
            "coordinateSha256": COMMON.coordinate_sha256(target),
            "changedVertices": int(np.count_nonzero(delta > 1e-8)),
            "maximumDelta": float(delta.max()),
            "rmsChangedDelta": float(np.sqrt(np.mean(np.square(delta[delta > 1e-8])))) if np.any(delta > 1e-8) else 0.0,
        })

    payload = {
        "schema": "kkchara.headmod.h02-machine-triage-repairs-build-report.v16",
        "status": BUILD_STATUS,
        "qualification": "BLENDER_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "repairConfiguration": job["repairs"],
        "repairs": sorted(report_repairs, key=lambda item: item["name"]),
        "changedTargetCount": len(target_names),
        "unrelatedAuthorityShapeKeyCount": 92 - len(target_names),
        "unrelatedShapeKeysPreserved": True,
        "pendingGates": ["FRESH_OPEN_RECOMPUTATION_AUDIT", "ALL_92_MACHINE_VISION_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output), "changedKeys": sorted(target_names)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
