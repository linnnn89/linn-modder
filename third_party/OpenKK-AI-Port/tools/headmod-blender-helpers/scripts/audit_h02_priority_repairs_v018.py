"""Fresh-open recomputation audit for the H02 V018 priority repairs."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


EXPECTED_STATUS = "CANDIDATE_H02_V018_PRIORITY_REPAIRS_BUILT_PENDING_FRESH_OPEN_AND_ALL92_REVIEW"
AUDIT_STATUS = "CANDIDATE_H02_V018_PRIORITY_REPAIRS_FRESH_OPEN_AUDITED_PENDING_ALL92_REVIEW_NOT_SB3_ACCEPTED"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
BUILDER = load_module(SCRIPT_DIRECTORY / "build_h02_priority_repairs_v018.py", "h02_v018_builder")
BASE_AUDIT = load_module(SCRIPT_DIRECTORY / "audit_h02_tutorial_groups.py", "h02_v018_base_audit")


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


def append_objects(path: Path, names: list[str]):
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        missing = [name for name in names if name not in data_from.objects]
        if missing:
            raise RuntimeError(f"V018 source objects are missing: {missing}")
        data_to.objects = names
    if any(obj is None or obj.type != "MESH" or obj.data.shape_keys is None for obj in data_to.objects):
        raise RuntimeError("V018 failed to append source carriers")
    return data_to.objects


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != BUILDER.JOB_SCHEMA or job.get("revision") != BUILDER.REVISION:
        raise RuntimeError(f"Unexpected V018 audit job: {job.get('schema')} / {job.get('revision')}")

    output = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    source_path = Path(job["sourceCandidateBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    human_review_path = Path(job["humanReviewReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output):
        raise RuntimeError(f"V018 audit must fresh-open the output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite V018 audit: {audit_path}")

    for label, path, expected in (
        ("sourceCandidate", source_path, job["sourceCandidateSha256"]),
        ("authority", authority_path, job["authoritySha256"]),
        ("tutorial", tutorial_path, job["tutorialBlendSha256"]),
        ("humanReview", human_review_path, job["humanReviewSha256"]),
    ):
        actual = BUILDER.V017.V016.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V018 audit pinned input mismatch for {label}: {actual}")

    scene = bpy.context.scene
    if scene.get("h02_tutorial_status") != EXPECTED_STATUS or scene.get("h02_v018_revision") != BUILDER.REVISION:
        raise RuntimeError("V018 scene receipt is missing or invalid")
    if str(scene.get("h02_v018_source_candidate_sha256", "")).lower() != job["sourceCandidateSha256"].lower():
        raise RuntimeError("V018 stored source hash mismatch")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or mayuge is None or armature is None:
        raise RuntimeError("V018 output carriers or armature are missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]) or len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("V018 output topology changed")

    authority = read_json(authority_path)
    face_entries = [entry for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}]
    mayuge_entries = [entry for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face_structure = BASE_AUDIT.inspect_shape_keys(face, face_entries)
    mayuge_structure = BASE_AUDIT.inspect_shape_keys(mayuge, mayuge_entries)
    rig = BASE_AUDIT.armature_signature(armature)
    if rig["boneCount"] != 641 or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V018 armature signature mismatch: {rig}")

    materials = [slot.material.name for slot in face.material_slots if slot.material]
    required = {"faceA", "faceB", "tongue", "lower teeth", "upper teeth", "iris", "pupil"}
    if not required.issubset(set(materials)):
        raise RuntimeError(f"V018 required materials changed: {materials}")

    source_face, source_mayuge = append_objects(source_path, [job["faceCarrierObject"], job["mayugeCarrierObject"]])
    source_face_map = BUILDER.V017.V016.key_map(source_face)
    source_mayuge_map = BUILDER.V017.V016.key_map(source_mayuge)
    current_face_map = BUILDER.V017.V016.key_map(face)
    current_mayuge_map = BUILDER.V017.V016.key_map(mayuge)
    targets, derivation_details = BUILDER.derive_targets(source_face_map, source_mayuge_map, source_face, job)
    target_names = set(targets["face"]) | set(targets["mayuge"])

    recompute = []
    for group, current in (("face", current_face_map), ("mayuge", current_mayuge_map)):
        for name, expected in targets[group].items():
            error = np.linalg.norm(current[name] - expected, axis=1)
            maximum = float(error.max())
            if maximum > 1e-7:
                raise RuntimeError(f"V018 recomputation mismatch for {name}: {maximum}")
            recompute.append({
                "name": name,
                "maximumError": maximum,
                "coordinateSha256": BUILDER.COMMON.coordinate_sha256(current[name]),
            })

    changed_unrelated = []
    for source_map, current_map in ((source_face_map, current_face_map), (source_mayuge_map, current_mayuge_map)):
        for name, coordinates in source_map.items():
            if name == "Basis" or name in target_names:
                continue
            if BUILDER.COMMON.coordinate_sha256(coordinates) != BUILDER.COMMON.coordinate_sha256(current_map[name]):
                changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V018 changed unrelated Shape Keys: {changed_unrelated}")

    f24 = job["repairs"]["nonTongueScale"]
    tongue_vertices = BUILDER.material_vertices(source_face, f24["tongueMaterialName"])
    f24_tongue_error = np.linalg.norm(
        current_face_map[f24["target"]][tongue_vertices] - source_face_map[f24["target"]][tongue_vertices],
        axis=1,
    )
    maximum_f24_tongue_error = float(f24_tongue_error.max())
    if maximum_f24_tongue_error > 1e-7:
        raise RuntimeError(f"V018 changed accepted f24 tongue coordinates: {maximum_f24_tongue_error}")

    output_hash = BUILDER.V017.V016.sha256_file(output)
    payload = {
        "schema": "kkchara.headmod.h02-priority-repairs-fresh-open-audit.v18",
        "status": AUDIT_STATUS,
        "qualification": "FRESH_OPEN_BLENDER_CANDIDATE_NOT_ALL92_VISUALLY_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "outputBlend": str(output),
        "outputBlendSha256": output_hash,
        "outputBytes": output.stat().st_size,
        "armature": rig,
        "structure": {
            "groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17},
            "gameShapeKeyCount": 92,
            "faceCarrier": face_structure,
            "mayugeCarrier": mayuge_structure,
            "materials": materials,
        },
        "mandatoryReviewRule": job["mandatoryReviewRule"],
        "mandatoryReviewCount": len(job["mandatoryReviewKeys"]),
        "derivationDetails": derivation_details,
        "recomputation": sorted(recompute, key=lambda item: item["name"]),
        "maximumRecomputeError": max(item["maximumError"] for item in recompute),
        "f24TongueVertexCount": int(len(tongue_vertices)),
        "maximumF24TongueCoordinateError": maximum_f24_tongue_error,
        "changedTargetCount": len(target_names),
        "unrelatedAuthorityShapeKeyCount": 92 - len(target_names),
        "unrelatedShapeKeysPreserved": True,
        "assertions": {
            "all29MandatoryHumanReviewKeysRebuilt": len(target_names) == 29,
            "allOtherAuthorityShapeKeysPreserved": True,
            "f24AcceptedTongueCoordinatesPreserved": True,
            "f20TongueRepairPreserved": True,
            "armaturePreserved": True,
        },
        "pendingGates": ["ALL_92_RERENDER_AND_PRIORITY_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": AUDIT_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
