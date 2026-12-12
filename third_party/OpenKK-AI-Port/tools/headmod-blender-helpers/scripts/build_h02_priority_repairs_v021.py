"""Apply the V007 mandatory human-review repair pass to H02.

All 21 mandatory comparisons were judged at original resolution.  This pass
changes only the 14 visually rejected keys and preserves the seven retained
keys plus every unrelated authority key exactly.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


JOB_SCHEMA = "kkchara.headmod.h02-priority-repairs-job.v21"
REVISION = "V007_MANDATORY_HUMAN_REVIEW_REPAIRS_V021"
BUILD_STATUS = "CANDIDATE_H02_V021_PRIORITY_REPAIRS_BUILT_PENDING_FRESH_OPEN_AND_ALL92_REVIEW"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
V020 = load_module(SCRIPT_DIRECTORY / "build_h02_priority_repairs_v020.py", "h02_v021_v020")
V018 = V020.V018
COMMON = V020.COMMON
BASE = V020.BASE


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


def one_side_from_reference(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    """Keep only the target's active object-X side of a stable bilateral key."""
    basis = source["Basis"]
    current = source[recipe["target"]]
    reference = source[recipe["reference"]]
    x = basis[:, 0]
    current_delta = np.linalg.norm(current - basis, axis=1)
    negative_energy = float(np.sum(np.square(current_delta[x < 0.0])))
    positive_energy = float(np.sum(np.square(current_delta[x >= 0.0])))
    select_negative = negative_energy >= positive_energy
    side = x < 0.0 if select_negative else x >= 0.0
    target = basis.copy()
    target[side] += float(recipe.get("gain", 1.0)) * (reference[side] - basis[side])
    return target, {
        "selectedObjectXSide": "negative" if select_negative else "positive",
        "negativeEnergy": negative_energy,
        "positiveEnergy": positive_energy,
        "reference": recipe["reference"],
    }


def derive_targets(
    face_before: dict[str, np.ndarray],
    mayuge_before: dict[str, np.ndarray],
    job: dict,
) -> tuple[dict[str, dict[str, np.ndarray]], list[dict]]:
    targets: dict[str, dict[str, np.ndarray]] = {"face": {}, "mayuge": {}}
    details: list[dict] = []

    for recipe in job["repairs"]["faceLinear"]:
        target = V018.linear_target(face_before, recipe)
        targets["face"][recipe["target"]] = target
        details.append({"target": recipe["target"], "method": "linear", "recipe": recipe})

    wink_recipe = job["repairs"]["oneSideClose"]
    wink_target, wink_detail = V018.one_side_default_close(face_before, wink_recipe)
    targets["face"][wink_recipe["target"]] = wink_target
    details.append({"target": wink_recipe["target"], "method": "one-side-reference-close", "recipe": wink_recipe, **wink_detail})

    for recipe in job["repairs"]["mayugeOneSideReference"]:
        target, detail = one_side_from_reference(mayuge_before, recipe)
        targets["mayuge"][recipe["target"]] = target
        details.append({"target": recipe["target"], "method": "one-side-from-bilateral-reference", "recipe": recipe, **detail})

    names = list(targets["face"]) + list(targets["mayuge"])
    if len(names) != len(set(names)):
        raise RuntimeError("V021 repair targets are duplicated")
    expected = set(job["repairKeys"])
    if set(names) != expected:
        raise RuntimeError(
            f"V021 repair set differs from human decisions: missing={sorted(expected-set(names))}, "
            f"extra={sorted(set(names)-expected)}"
        )
    return targets, details


def repair_stats(name: str, target: np.ndarray, basis: np.ndarray) -> dict:
    delta = np.linalg.norm(target - basis, axis=1)
    changed = delta > 1e-8
    return {
        "name": name,
        "coordinateSha256": COMMON.coordinate_sha256(target),
        "changedVertices": int(np.count_nonzero(changed)),
        "maximumDelta": float(delta.max()),
        "rmsChangedDelta": float(np.sqrt(np.mean(np.square(delta[changed])))) if np.any(changed) else 0.0,
    }


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("revision") != REVISION:
        raise RuntimeError(f"Unexpected V021 job: {job.get('schema')} / {job.get('revision')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    human_review_path = Path(job["humanReviewReport"]).resolve()
    triage_path = Path(job["machineTriageReport"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"V021 builder must open the pinned V020 candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite V021 output: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (tutorial_path, job["tutorialBlendSha256"]),
        "humanReviewSha256": (human_review_path, job["humanReviewSha256"]),
        "machineTriageSha256": (triage_path, job["machineTriageSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = V018.V017.V016.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V021 pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V021 source carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V021 source armature is missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError("V021 face carrier topology changed")
    if len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("V021 mayuge carrier topology changed")

    authority = read_json(authority_path)
    if [key.name for key in face.data.shape_keys.key_blocks] != V018.V017.V016.expected_names(authority, {"eye_face", "kuti_face"}):
        raise RuntimeError("V021 face Shape Key order differs from authority")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != V018.V017.V016.expected_names(authority, {"mayuge"}):
        raise RuntimeError("V021 mayuge Shape Key order differs from authority")

    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V021 source armature mismatch: {rig_before}")
    material_names_before = [slot.material.name for slot in face.material_slots if slot.material]

    face_before = V018.V017.V016.key_map(face)
    mayuge_before = V018.V017.V016.key_map(mayuge)
    targets, derivation_details = derive_targets(face_before, mayuge_before, job)
    for name, coordinates in targets["face"].items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)
    for name, coordinates in targets["mayuge"].items():
        COMMON.set_key_coordinates(mayuge.data.shape_keys.key_blocks[name], coordinates)

    face_after = V018.V017.V016.key_map(face)
    mayuge_after = V018.V017.V016.key_map(mayuge)
    target_names = set(targets["face"]) | set(targets["mayuge"])
    changed_unrelated = []
    for before, after in ((face_before, face_after), (mayuge_before, mayuge_after)):
        for name, coordinates in before.items():
            if name == "Basis" or name in target_names:
                continue
            if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(after[name]):
                changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V021 changed unrelated Shape Keys: {changed_unrelated}")

    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_v021_revision"] = REVISION
    scene["h02_v021_job"] = str(job_path)
    scene["h02_v021_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_v021_changed_keys"] = json.dumps(sorted(target_names), ensure_ascii=False)

    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    material_names_after = [slot.material.name for slot in bpy.data.objects[job["faceCarrierObject"]].material_slots if slot.material]
    if rig_after != rig_before or material_names_after != material_names_before:
        raise RuntimeError("V021 changed the armature or face material slots")

    report_repairs = []
    for name, target in targets["face"].items():
        report_repairs.append(repair_stats(name, target, face_before["Basis"]))
    for name, target in targets["mayuge"].items():
        report_repairs.append(repair_stats(name, target, mayuge_before["Basis"]))

    payload = {
        "schema": "kkchara.headmod.h02-priority-repairs-build-report.v21",
        "status": BUILD_STATUS,
        "qualification": "BLENDER_CANDIDATE_PENDING_FRESH_OPEN_AND_ALL92_VISUAL_REVIEW_NOT_SB3_ACCEPTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": V018.V017.V016.sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "materials": material_names_after,
        "mandatoryReviewRule": job["mandatoryReviewRule"],
        "mandatoryReviewCount": len(job["mandatoryReviewKeys"]),
        "repairCount": len(job["repairKeys"]),
        "retainedKeys": job["retainedKeys"],
        "derivationDetails": derivation_details,
        "repairs": sorted(report_repairs, key=lambda item: item["name"]),
        "changedTargetCount": len(target_names),
        "unrelatedAuthorityShapeKeyCount": 92 - len(target_names),
        "unrelatedShapeKeysPreserved": True,
        "pendingGates": ["FRESH_OPEN_RECOMPUTATION", "ALL_92_RERENDER_AND_PRIORITY_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output), "changedKeys": sorted(target_names)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
