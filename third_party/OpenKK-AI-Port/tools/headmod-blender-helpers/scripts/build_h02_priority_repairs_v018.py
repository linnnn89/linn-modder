"""Apply the first mandatory human-review repair pass to H02.

The input is the pinned V017 Blender candidate.  Every repair is recomputed
from topology-identical Shape Keys already present on that candidate.  No
tutorial mesh coordinates are copied.  The pass repairs all keys selected by
the mandatory rule: risk rank 1-20 or any normalized mismatch component > 0.3.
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


JOB_SCHEMA = "kkchara.headmod.h02-priority-repairs-job.v18"
REVISION = "MANDATORY_HUMAN_REVIEW_REPAIRS_V018"
BUILD_STATUS = "CANDIDATE_H02_V018_PRIORITY_REPAIRS_BUILT_PENDING_FRESH_OPEN_AND_ALL92_REVIEW"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
V017 = load_module(SCRIPT_DIRECTORY / "build_h02_machine_triage_repairs_v017.py", "h02_v018_v017")
COMMON = V017.V016.COMMON
BASE = V017.V016.BASE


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


def material_vertices(obj: bpy.types.Object, material_name: str) -> np.ndarray:
    material_index = None
    for index, slot in enumerate(obj.material_slots):
        # A fresh-open audit appends the pinned source beside the current file.
        # Blender then suffixes duplicated material datablocks (for example
        # ``tongue.001``), while polygon material indices remain identical.
        if slot.material and (
            slot.material.name == material_name
            or slot.material.name.startswith(material_name + ".")
        ):
            material_index = index
            break
    if material_index is None:
        raise RuntimeError(f"Material is missing on {obj.name}: {material_name}")
    vertices: set[int] = set()
    for polygon in obj.data.polygons:
        if polygon.material_index == material_index:
            vertices.update(int(vertex) for vertex in polygon.vertices)
    if not vertices:
        raise RuntimeError(f"Material has no vertices on {obj.name}: {material_name}")
    return np.asarray(sorted(vertices), dtype=np.int64)


def linear_target(source: dict[str, np.ndarray], recipe: dict) -> np.ndarray:
    basis = source["Basis"]
    target = basis.copy()
    for term in recipe["terms"]:
        name = term["source"]
        if name not in source:
            raise RuntimeError(f"V018 formula source is missing: {name}")
        target += float(term["coefficient"]) * (source[name] - basis)
    axis_scale = np.asarray(recipe.get("axisScale", [1.0, 1.0, 1.0]), dtype=np.float64)
    if axis_scale.shape != (3,):
        raise RuntimeError(f"Invalid V018 axisScale for {recipe['target']}: {axis_scale}")
    return basis + (target - basis) * axis_scale[None, :]


def one_side_default_close(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    basis = source["Basis"]
    current = source[recipe["target"]]
    default_closed = source[recipe["defaultClosed"]]
    x = basis[:, 0]
    current_delta = np.linalg.norm(current - basis, axis=1)
    negative_energy = float(np.sum(np.square(current_delta[x < 0.0])))
    positive_energy = float(np.sum(np.square(current_delta[x >= 0.0])))
    close_negative = negative_energy >= positive_energy
    side = x < 0.0 if close_negative else x >= 0.0
    target = basis.copy()
    target[side] += float(recipe["gain"]) * (default_closed[side] - basis[side])
    return target, {
        "selectedObjectXSide": "negative" if close_negative else "positive",
        "negativeEnergy": negative_energy,
        "positiveEnergy": positive_energy,
    }


def non_tongue_scaled(source: dict[str, np.ndarray], face: bpy.types.Object, recipe: dict) -> tuple[np.ndarray, dict]:
    basis = source["Basis"]
    current = source[recipe["target"]]
    tongue = material_vertices(face, recipe["tongueMaterialName"])
    non_tongue = np.ones(len(basis), dtype=bool)
    non_tongue[tongue] = False
    target = current.copy()
    target[non_tongue] = basis[non_tongue] + float(recipe["nonTongueGain"]) * (
        current[non_tongue] - basis[non_tongue]
    )
    return target, {
        "tongueVertexCount": int(len(tongue)),
        "tongueCoordinatesPreserved": bool(np.array_equal(target[tongue], current[tongue])),
        "nonTongueGain": float(recipe["nonTongueGain"]),
    }


def derive_targets(
    face_before: dict[str, np.ndarray],
    mayuge_before: dict[str, np.ndarray],
    face: bpy.types.Object,
    job: dict,
) -> tuple[dict[str, dict[str, np.ndarray]], list[dict]]:
    targets = {"face": {}, "mayuge": {}}
    details: list[dict] = []
    for recipe in job["repairs"]["faceLinear"]:
        target = linear_target(face_before, recipe)
        targets["face"][recipe["target"]] = target
        details.append({"target": recipe["target"], "method": "linear", "recipe": recipe})
    for recipe in job["repairs"]["mayugeLinear"]:
        target = linear_target(mayuge_before, recipe)
        targets["mayuge"][recipe["target"]] = target
        details.append({"target": recipe["target"], "method": "linear", "recipe": recipe})

    wink = job["repairs"]["oneSideDefaultClose"]
    wink_target, wink_detail = one_side_default_close(face_before, wink)
    targets["face"][wink["target"]] = wink_target
    details.append({"target": wink["target"], "method": "one-side-default-close", **wink_detail})

    tongue = job["repairs"]["nonTongueScale"]
    tongue_target, tongue_detail = non_tongue_scaled(face_before, face, tongue)
    targets["face"][tongue["target"]] = tongue_target
    details.append({"target": tongue["target"], "method": "non-tongue-scale", **tongue_detail})

    names = list(targets["face"]) + list(targets["mayuge"])
    if len(names) != len(set(names)):
        raise RuntimeError("V018 repair targets are duplicated")
    expected = set(job["mandatoryReviewKeys"])
    if set(names) != expected:
        raise RuntimeError(
            f"V018 repair set differs from mandatory human review: missing={sorted(expected-set(names))}, "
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
        raise RuntimeError(f"Unexpected V018 job: {job.get('schema')} / {job.get('revision')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    human_review_path = Path(job["humanReviewReport"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"V018 builder must open the pinned V017 candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite V018 output: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (tutorial_path, job["tutorialBlendSha256"]),
        "humanReviewSha256": (human_review_path, job["humanReviewSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = V017.V016.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V018 pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V018 source carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V018 source armature is missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]):
        raise RuntimeError("V018 face carrier topology changed")
    if len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("V018 mayuge carrier topology changed")

    authority = read_json(authority_path)
    if [key.name for key in face.data.shape_keys.key_blocks] != V017.V016.expected_names(authority, {"eye_face", "kuti_face"}):
        raise RuntimeError("V018 face Shape Key order differs from authority")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != V017.V016.expected_names(authority, {"mayuge"}):
        raise RuntimeError("V018 mayuge Shape Key order differs from authority")

    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V018 source armature mismatch: {rig_before}")
    material_names_before = [slot.material.name for slot in face.material_slots if slot.material]

    face_before = V017.V016.key_map(face)
    mayuge_before = V017.V016.key_map(mayuge)
    targets, derivation_details = derive_targets(face_before, mayuge_before, face, job)
    for name, coordinates in targets["face"].items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)
    for name, coordinates in targets["mayuge"].items():
        COMMON.set_key_coordinates(mayuge.data.shape_keys.key_blocks[name], coordinates)

    face_after = V017.V016.key_map(face)
    mayuge_after = V017.V016.key_map(mayuge)
    target_names = set(targets["face"]) | set(targets["mayuge"])
    changed_unrelated = []
    for before, after in ((face_before, face_after), (mayuge_before, mayuge_after)):
        for name, coordinates in before.items():
            if name == "Basis" or name in target_names:
                continue
            if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(after[name]):
                changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V018 changed unrelated Shape Keys: {changed_unrelated}")

    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_v018_revision"] = REVISION
    scene["h02_v018_job"] = str(job_path)
    scene["h02_v018_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_v018_changed_keys"] = json.dumps(sorted(target_names), ensure_ascii=False)

    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    material_names_after = [slot.material.name for slot in bpy.data.objects[job["faceCarrierObject"]].material_slots if slot.material]
    if rig_after != rig_before or material_names_after != material_names_before:
        raise RuntimeError("V018 changed the armature or face material slots")

    report_repairs = []
    for name, target in targets["face"].items():
        report_repairs.append(repair_stats(name, target, face_before["Basis"]))
    for name, target in targets["mayuge"].items():
        report_repairs.append(repair_stats(name, target, mayuge_before["Basis"]))

    payload = {
        "schema": "kkchara.headmod.h02-priority-repairs-build-report.v18",
        "status": BUILD_STATUS,
        "qualification": "BLENDER_CANDIDATE_PENDING_FRESH_OPEN_AND_ALL92_VISUAL_REVIEW_NOT_SB3_ACCEPTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": V017.V016.sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "materials": material_names_after,
        "mandatoryReviewRule": job["mandatoryReviewRule"],
        "mandatoryReviewCount": len(job["mandatoryReviewKeys"]),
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
