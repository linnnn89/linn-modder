"""Fresh-open recomputation audit for the H02 direct-reconstruction pilot."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
BUILDER = load_module(SCRIPT_DIRECTORY / "build_h02_direct_reconstruction_pilot_v001.py", "h02_direct_builder")
BASE_AUDIT = load_module(SCRIPT_DIRECTORY / "audit_h02_tutorial_groups.py", "h02_direct_base_audit")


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


def normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def append_object(path: Path, name: str) -> bpy.types.Object:
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        if name not in data_from.objects:
            raise RuntimeError(f"Object missing from pinned blend: {name}")
        data_to.objects = [name]
    obj = data_to.objects[0]
    if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
        raise RuntimeError(f"Failed to append Shape Key object: {name}")
    return obj


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != BUILDER.JOB_SCHEMA:
        raise RuntimeError(f"Unexpected direct-reconstruction audit job: {job.get('schema')}")
    output = Path(job["outputBlend"]).resolve()
    source_path = Path(job["sourceCandidateBlend"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output):
        raise RuntimeError(f"Audit must fresh-open the pilot output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite direct-reconstruction audit: {audit_path}")
    for label, path, expected in (
        ("sourceCandidate", source_path, job["sourceCandidateSha256"]),
        ("tutorial", tutorial_path, job["tutorialBlendSha256"]),
        ("authority", authority_path, job["authoritySha256"]),
        ("humanReview", Path(job["humanReviewReport"]), job["humanReviewSha256"]),
        ("machineTriage", Path(job["machineTriageReport"]), job["machineTriageSha256"]),
    ):
        actual = BUILDER.SHAPE.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned input mismatch during audit for {label}: {actual}")

    receipt = job["receiptNamespace"]
    scene = bpy.context.scene
    if scene.get("h02_tutorial_status") != job["buildStatus"] or scene.get(f"{receipt}_revision") != job["revision"]:
        raise RuntimeError("Direct-reconstruction scene receipt is missing")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or mayuge is None or armature is None:
        raise RuntimeError("Output carriers or armature are missing")
    authority = read_json(authority_path)
    face_entries = [entry for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}]
    mayuge_entries = [entry for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face_structure = BASE_AUDIT.inspect_shape_keys(face, face_entries)
    mayuge_structure = BASE_AUDIT.inspect_shape_keys(mayuge, mayuge_entries)
    rig = BASE_AUDIT.armature_signature(armature)
    if rig["boneCount"] != int(job["expectedBoneCount"]) or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"Armature signature changed: {rig}")

    source_face = append_object(source_path, job["faceCarrierObject"])
    source_mayuge = append_object(source_path, job["mayugeCarrierObject"])
    tutorial_face = append_object(tutorial_path, job["tutorialFaceObject"])
    source_face_map = BUILDER.SHAPE.key_map(source_face)
    source_mayuge_map = BUILDER.SHAPE.key_map(source_mayuge)
    output_face_map = BUILDER.SHAPE.key_map(face)
    output_mayuge_map = BUILDER.SHAPE.key_map(mayuge)
    expected, details = BUILDER.derive_targets(source_face, tutorial_face, job)

    recomputation = []
    for name, coordinates in expected.items():
        errors = np.linalg.norm(output_face_map[name] - coordinates, axis=1)
        maximum = float(errors.max(initial=0.0))
        if maximum > 1e-7:
            raise RuntimeError(f"Direct-reconstruction recomputation mismatch for {name}: {maximum}")
        recomputation.append({"name": name, "maximumError": maximum, "coordinateSha256": BUILDER.COMMON.coordinate_sha256(output_face_map[name])})

    changed_unrelated = []
    for name, coordinates in source_face_map.items():
        if name == "Basis" or name in expected:
            continue
        if BUILDER.COMMON.coordinate_sha256(coordinates) != BUILDER.COMMON.coordinate_sha256(output_face_map[name]):
            changed_unrelated.append(name)
    for name, coordinates in source_mayuge_map.items():
        if BUILDER.COMMON.coordinate_sha256(coordinates) != BUILDER.COMMON.coordinate_sha256(output_mayuge_map[name]):
            changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"Unrelated Shape Keys changed: {changed_unrelated}")

    reconstructed_changed = {
        name: BUILDER.COMMON.coordinate_sha256(source_face_map[name]) != BUILDER.COMMON.coordinate_sha256(output_face_map[name])
        for name in expected
    }
    materials = [slot.material.name for slot in face.material_slots if slot.material]
    assertions = {
        "allFourTargetsReconstructed": len(expected) == 4 and all(reconstructed_changed.values()),
        "candidateDisplacementVectorsUnused": all(not detail["candidateDisplacementVectorsUsed"] for detail in details),
        "unrelated88AuthorityKeysPreserved": len(changed_unrelated) == 0 and 92 - len(expected) == 88,
        "mayugeCarrierExactPreserved": all(BUILDER.COMMON.coordinate_sha256(source_mayuge_map[name]) == BUILDER.COMMON.coordinate_sha256(output_mayuge_map[name]) for name in source_mayuge_map),
        "f20TongueExpressionPreserved": BUILDER.COMMON.coordinate_sha256(source_face_map["kuti_face.f20_0"]) == BUILDER.COMMON.coordinate_sha256(output_face_map["kuti_face.f20_0"]),
        "f24TongueExpressionPreserved": BUILDER.COMMON.coordinate_sha256(source_face_map["kuti_face.f24_optongue_op_0"]) == BUILDER.COMMON.coordinate_sha256(output_face_map["kuti_face.f24_optongue_op_0"]),
        "armaturePreserved": True,
    }
    if not all(assertions.values()):
        raise RuntimeError(f"Direct-reconstruction audit assertions failed: {assertions}")

    payload = {
        "schema": "kkchara.headmod.h02-direct-reconstruction-pilot-fresh-open-audit.v1",
        "revision": job["revision"],
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_DIRECT_RECONSTRUCTION_PILOT_PENDING_VISUAL_REVIEW_NOT_SB3_ACCEPTED",
        "job": str(job_path),
        "outputBlend": str(output),
        "outputBlendSha256": BUILDER.SHAPE.sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig,
        "materials": materials,
        "structure": {"groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17}, "gameShapeKeyCount": 92, "faceCarrier": face_structure, "mayugeCarrier": mayuge_structure},
        "reconstructedKeys": sorted(expected),
        "reconstructedChangedFromSource": reconstructed_changed,
        "derivations": details,
        "recomputation": sorted(recomputation, key=lambda row: row["name"]),
        "maximumRecomputeError": max(row["maximumError"] for row in recomputation),
        "unrelatedAuthorityShapeKeyCount": 88,
        "unrelatedShapeKeysPreserved": True,
        "assertions": assertions,
        "pendingGates": ["FOUR_KEY_VISUAL_COMPARISON", "ALL_92_RERENDER_AND_PRIORITY_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": job["auditStatus"], "audit": str(audit_path), "keys": sorted(expected)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
