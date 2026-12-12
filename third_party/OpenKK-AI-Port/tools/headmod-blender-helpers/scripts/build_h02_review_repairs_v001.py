"""Generic, receipt-pinned H02 repair builder driven by human review.

The job supplies topology-safe linear formulas and optional one-sided formulas.
Only explicitly listed repair keys may change; every other authority key is
coordinate-hash protected.  This script produces a Blender candidate, not an
SB3 or game acceptance claim.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import bpy
import numpy as np


JOB_SCHEMA = "kkchara.headmod.h02-review-repairs-job.v1"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
LEGACY = load_module(SCRIPT_DIRECTORY / "build_h02_priority_repairs_v022.py", "h02_review_builder_legacy")
V018 = LEGACY.V018
COMMON = LEGACY.COMMON
BASE = LEGACY.BASE
SHAPE = V018.V017.V016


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


def formula_delta(source: dict[str, np.ndarray], recipe: dict) -> np.ndarray:
    basis = source["Basis"]
    delta = np.zeros_like(basis, dtype=np.float64)
    for term in recipe["terms"]:
        name = term["source"]
        if name not in source:
            raise RuntimeError(f"Formula source is missing: {name}")
        delta += float(term["coefficient"]) * (source[name] - basis)
    axis_scale = np.asarray(recipe.get("axisScale", [1.0, 1.0, 1.0]), dtype=np.float64)
    if axis_scale.shape != (3,):
        raise RuntimeError(f"Invalid axisScale for {recipe['target']}: {axis_scale}")
    return delta * axis_scale[None, :]


def one_side_target(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    basis = source["Basis"]
    current = source[recipe["target"]]
    x = basis[:, 0]
    current_delta = np.linalg.norm(current - basis, axis=1)
    negative_energy = float(np.sum(np.square(current_delta[x < 0.0])))
    positive_energy = float(np.sum(np.square(current_delta[x >= 0.0])))
    select_negative = negative_energy >= positive_energy
    side = x < 0.0 if select_negative else x >= 0.0
    target = basis.copy()
    delta = formula_delta(source, recipe)
    target[side] += delta[side]
    return target, {
        "selectedObjectXSide": "negative" if select_negative else "positive",
        "negativeEnergy": negative_energy,
        "positiveEnergy": positive_energy,
    }


def mirrored_delta(basis: np.ndarray, coordinates: np.ndarray) -> tuple[np.ndarray, float]:
    mirrored_positions = basis.copy()
    mirrored_positions[:, 0] *= -1.0
    distances = np.sum(np.square(mirrored_positions[:, None, :] - basis[None, :, :]), axis=2)
    partners = np.argmin(distances, axis=1)
    maximum_basis_error = float(np.sqrt(distances[np.arange(len(basis)), partners]).max())
    if maximum_basis_error > 1e-5:
        raise RuntimeError(f"Mirror mapping is not topology-safe: {maximum_basis_error}")
    delta = coordinates[partners] - basis[partners]
    delta = delta.copy()
    delta[:, 0] *= -1.0
    return delta, maximum_basis_error


def mirrored_target(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    basis = source["Basis"]
    source_name = str(recipe["source"])
    if source_name not in source:
        raise RuntimeError(f"Missing mirrored source key: {source_name}")
    delta, error = mirrored_delta(basis, source[source_name])
    gain = float(recipe.get("gain", 1.0))
    axis_scale = np.asarray(recipe.get("axisScale", [1.0, 1.0, 1.0]), dtype=np.float64)
    if axis_scale.shape != (3,):
        raise RuntimeError(f"Invalid mirrored axisScale for {recipe['target']}: {axis_scale}")
    return basis + gain * delta * axis_scale[None, :], {
        "mirrorBasisMaximumError": error,
        "gain": gain,
        "axisScale": axis_scale.tolist(),
    }


def flatten_side_target(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    basis = source["Basis"]
    anchor_name = str(recipe.get("anchor", recipe["target"]))
    if anchor_name not in source:
        raise RuntimeError(f"Missing side-flatten anchor key: {anchor_name}")
    anchor_delta = np.linalg.norm(source[anchor_name] - basis, axis=1)
    x = basis[:, 0]
    negative_energy = float(np.sum(np.square(anchor_delta[x < 0.0])))
    positive_energy = float(np.sum(np.square(anchor_delta[x >= 0.0])))
    select_negative = negative_energy >= positive_energy
    side = x < 0.0 if select_negative else x >= 0.0
    side_x = basis[side, 0]
    side_z = basis[side, 2]
    if np.count_nonzero(side) < 3:
        raise RuntimeError(f"Too few vertices for side flattening: {recipe['target']}")
    coefficients = np.polyfit(side_x, side_z, deg=2)
    fitted = np.polyval(coefficients, side_x)
    target_slope = float(recipe.get("targetSlope", 0.0))
    vertical_shift = float(recipe.get("verticalShift", 0.0))
    strength = float(recipe.get("strength", 1.0))
    center_x = float(np.mean(side_x))
    target_centerline = float(np.mean(fitted)) + vertical_shift + target_slope * (side_x - center_x)
    target = basis.copy()
    target[side, 2] += strength * (target_centerline - fitted)
    return target, {
        "selectedObjectXSide": "negative" if select_negative else "positive",
        "negativeEnergy": negative_energy,
        "positiveEnergy": positive_energy,
        "fittedQuadratic": coefficients.tolist(),
        "targetSlope": target_slope,
        "verticalShift": vertical_shift,
        "strength": strength,
    }


def same_topology_restore_target(
    basis: np.ndarray,
    recipe: dict,
) -> tuple[np.ndarray, dict]:
    """Load one proven key from a pinned historical blend with identical topology."""
    source_path = Path(recipe["sourceBlend"]).resolve()
    actual_hash = SHAPE.sha256_file(source_path)
    expected_hash = str(recipe["sourceBlendSha256"])
    if actual_hash.lower() != expected_hash.lower():
        raise RuntimeError(
            f"Pinned same-topology restore source mismatch for {recipe['target']}: {actual_hash}"
        )
    source_object_name = str(recipe["sourceObject"])
    with bpy.data.libraries.load(str(source_path), link=False) as (data_from, data_to):
        if source_object_name not in data_from.objects:
            raise RuntimeError(
                f"Same-topology restore object is missing for {recipe['target']}: {source_object_name}"
            )
        data_to.objects = [source_object_name]
    source_object = data_to.objects[0]
    if source_object is None or source_object.type != "MESH" or source_object.data.shape_keys is None:
        raise RuntimeError(f"Invalid same-topology restore carrier for {recipe['target']}")
    source_key_name = str(recipe.get("sourceKey", recipe["target"]))
    source_key = source_object.data.shape_keys.key_blocks.get(source_key_name)
    if source_key is None:
        raise RuntimeError(
            f"Same-topology restore key is missing for {recipe['target']}: {source_key_name}"
        )
    coordinates = COMMON.key_coordinates(source_key).copy()
    if coordinates.shape != basis.shape:
        raise RuntimeError(
            f"Same-topology restore vertex count differs for {recipe['target']}: "
            f"expected {len(basis)}, actual {len(coordinates)}"
        )
    appended_object_name = source_object.name
    bpy.data.objects.remove(source_object, do_unlink=True)
    return coordinates, {
        "sourceBlend": str(source_path),
        "sourceBlendSha256": actual_hash,
        "sourceObject": source_object_name,
        "appendedObject": appended_object_name,
        "sourceKey": source_key_name,
    }


def spatial_scale_target(source: dict[str, np.ndarray], recipe: dict) -> tuple[np.ndarray, dict]:
    """Scale finished key coordinates around a local 3D pivot with smooth falloff."""
    source_name = str(recipe["source"])
    if source_name not in source:
        raise RuntimeError(f"Spatial-scale source is missing: {source_name}")
    basis = source["Basis"]
    coordinates = source[source_name].copy()
    center = np.asarray(recipe["center"], dtype=np.float64)
    scale = np.asarray(recipe["scale"], dtype=np.float64)
    radii = np.asarray(recipe["radii"], dtype=np.float64)
    if center.shape != (3,) or scale.shape != (3,) or radii.shape != (3,):
        raise RuntimeError(f"Spatial-scale vectors must contain three values: {recipe['target']}")
    if np.any(radii <= 0.0) or np.any(scale <= 0.0):
        raise RuntimeError(f"Spatial-scale radii and scale must be positive: {recipe['target']}")
    exponent = float(recipe.get("falloffExponent", 4.0))
    if exponent < 1.0:
        raise RuntimeError(f"Spatial-scale falloff exponent must be >= 1: {recipe['target']}")
    normalized = np.abs((basis - center) / radii)
    weights = np.exp(-np.sum(np.power(normalized, exponent), axis=1))
    delta_threshold = float(recipe.get("deltaThreshold", 1.0e-8))
    changed = np.linalg.norm(coordinates - basis, axis=1) > delta_threshold
    if bool(recipe.get("changedOnly", True)):
        weights = np.where(changed, weights, 0.0)
    transformed = center + (coordinates - center) * scale
    target = coordinates + weights[:, None] * (transformed - coordinates)
    active = weights > 1.0e-6
    return target, {
        "source": source_name,
        "center": center.tolist(),
        "scale": scale.tolist(),
        "radii": radii.tolist(),
        "falloffExponent": exponent,
        "changedOnly": bool(recipe.get("changedOnly", True)),
        "weightedVertices": int(np.count_nonzero(active)),
        "maximumWeight": float(weights.max()),
    }


def derive_targets(
    face_before: dict[str, np.ndarray],
    mayuge_before: dict[str, np.ndarray],
    job: dict,
) -> tuple[dict[str, dict[str, np.ndarray]], list[dict]]:
    targets: dict[str, dict[str, np.ndarray]] = {"face": {}, "mayuge": {}}
    details: list[dict] = []
    repairs = job["repairs"]
    for group, source in (("face", face_before), ("mayuge", mayuge_before)):
        for recipe in repairs.get(f"{group}Linear", []):
            target = source["Basis"] + formula_delta(source, recipe)
            targets[group][recipe["target"]] = target
            details.append({"target": recipe["target"], "group": group, "method": "linear", "recipe": recipe})
        for recipe in repairs.get(f"{group}OneSideLinear", []):
            target, side_detail = one_side_target(source, recipe)
            targets[group][recipe["target"]] = target
            details.append({"target": recipe["target"], "group": group, "method": "one-side-linear", "recipe": recipe, **side_detail})

    for recipe in repairs.get("mayugeMirrored", []):
        target_name = str(recipe["target"])
        if target_name in targets["mayuge"]:
            raise RuntimeError(f"Repair target is duplicated: {target_name}")
        target, mirror_detail = mirrored_target(mayuge_before, recipe)
        targets["mayuge"][target_name] = target
        details.append(
            {
                "target": target_name,
                "group": "mayuge",
                "method": "mirrored-delta",
                "recipe": recipe,
                **mirror_detail,
            }
        )

    for recipe in repairs.get("mayugeFlattenSide", []):
        target_name = str(recipe["target"])
        if target_name in targets["mayuge"]:
            raise RuntimeError(f"Repair target is duplicated: {target_name}")
        target, flatten_detail = flatten_side_target(mayuge_before, recipe)
        targets["mayuge"][target_name] = target
        details.append(
            {
                "target": target_name,
                "group": "mayuge",
                "method": "single-side-centerline-flatten",
                "recipe": recipe,
                **flatten_detail,
            }
        )

    for recipe in repairs.get("faceSpatialScales", []):
        target_name = str(recipe["target"])
        if target_name in targets["face"]:
            raise RuntimeError(f"Repair target is duplicated: {target_name}")
        target, spatial_detail = spatial_scale_target(face_before, recipe)
        targets["face"][target_name] = target
        details.append(
            {
                "target": target_name,
                "group": "face",
                "method": "local-finished-coordinate-scale",
                "recipe": recipe,
                **spatial_detail,
            }
        )

    sources = {"face": face_before, "mayuge": mayuge_before}
    for recipe in repairs.get("sameTopologyRestores", []):
        group = str(recipe["group"])
        if group not in sources:
            raise RuntimeError(f"Invalid same-topology restore group: {group}")
        target_name = str(recipe["target"])
        if target_name in targets[group]:
            raise RuntimeError(f"Repair target is duplicated: {target_name}")
        target, restore_detail = same_topology_restore_target(sources[group]["Basis"], recipe)
        targets[group][target_name] = target
        details.append(
            {
                "target": target_name,
                "group": group,
                "method": "same-topology-restore",
                "recipe": recipe,
                **restore_detail,
            }
        )

    names = list(targets["face"]) + list(targets["mayuge"])
    if len(names) != len(set(names)):
        raise RuntimeError("Repair targets are duplicated")
    expected = set(job["repairKeys"])
    if set(names) != expected:
        raise RuntimeError(f"Repair set mismatch: missing={sorted(expected-set(names))}, extra={sorted(set(names)-expected)}")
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
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unexpected generic H02 repair job schema: {job.get('schema')}")
    revision = str(job["revision"])
    build_status = str(job["buildStatus"])
    receipt = str(job["receiptNamespace"])
    if not re.fullmatch(r"[a-z0-9_]+", receipt):
        raise RuntimeError(f"Invalid receiptNamespace: {receipt}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_path = Path(job["tutorialBlend"]).resolve()
    human_review_path = Path(job["humanReviewReport"]).resolve()
    triage_path = Path(job["machineTriageReport"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"Builder must open the pinned source candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite repair output: {path}")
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
        actual = SHAPE.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}
    for recipe in job["repairs"].get("sameTopologyRestores", []):
        path = Path(recipe["sourceBlend"]).resolve()
        expected = str(recipe["sourceBlendSha256"])
        actual = SHAPE.sha256_file(path)
        if actual.lower() != expected.lower():
            raise RuntimeError(
                f"Pinned same-topology restore source mismatch for {recipe['target']}: {actual}"
            )
        inputs[f"sameTopologyRestore:{recipe['target']}"] = {
            "path": str(path),
            "sha256": actual,
        }

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("Source carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("Source armature is missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]) or len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("Carrier topology changed")

    authority = read_json(authority_path)
    if [key.name for key in face.data.shape_keys.key_blocks] != SHAPE.expected_names(authority, {"eye_face", "kuti_face"}):
        raise RuntimeError("Face Shape Key order differs from authority")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != SHAPE.expected_names(authority, {"mayuge"}):
        raise RuntimeError("Mayuge Shape Key order differs from authority")

    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != int(job["expectedBoneCount"]) or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"Source armature mismatch: {rig_before}")
    materials_before = [slot.material.name for slot in face.material_slots if slot.material]
    face_before = SHAPE.key_map(face)
    mayuge_before = SHAPE.key_map(mayuge)
    targets, derivation_details = derive_targets(face_before, mayuge_before, job)

    for name, coordinates in targets["face"].items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)
    for name, coordinates in targets["mayuge"].items():
        COMMON.set_key_coordinates(mayuge.data.shape_keys.key_blocks[name], coordinates)

    face_after = SHAPE.key_map(face)
    mayuge_after = SHAPE.key_map(mayuge)
    target_names = set(targets["face"]) | set(targets["mayuge"])
    changed_unrelated = []
    for before, after in ((face_before, face_after), (mayuge_before, mayuge_after)):
        for name, coordinates in before.items():
            if name == "Basis" or name in target_names:
                continue
            if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(after[name]):
                changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"Changed unrelated Shape Keys: {changed_unrelated}")

    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = build_status
    scene[f"{receipt}_revision"] = revision
    scene[f"{receipt}_job"] = str(job_path)
    scene[f"{receipt}_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene[f"{receipt}_changed_keys"] = json.dumps(sorted(target_names), ensure_ascii=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)

    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    materials_after = [slot.material.name for slot in bpy.data.objects[job["faceCarrierObject"]].material_slots if slot.material]
    if rig_after != rig_before or materials_after != materials_before:
        raise RuntimeError("Repair changed the armature or face material slots")

    repair_rows = []
    for group, before in (("face", face_before), ("mayuge", mayuge_before)):
        for name, target in targets[group].items():
            repair_rows.append({"group": group, **repair_stats(name, target, before["Basis"])})
    payload = {
        "schema": "kkchara.headmod.h02-review-repairs-build-report.v1",
        "revision": revision,
        "status": build_status,
        "qualification": "BLENDER_CANDIDATE_PENDING_FRESH_OPEN_AND_ALL92_VISUAL_REVIEW_NOT_SB3_ACCEPTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": SHAPE.sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "materials": materials_after,
        "mandatoryReviewRule": job["mandatoryReviewRule"],
        "mandatoryReviewCount": len(job["mandatoryReviewKeys"]),
        "repairCount": len(job["repairKeys"]),
        "retainedKeys": job["retainedKeys"],
        "derivationDetails": derivation_details,
        "repairs": sorted(repair_rows, key=lambda item: item["name"]),
        "changedTargetCount": len(target_names),
        "unrelatedAuthorityShapeKeyCount": 92 - len(target_names),
        "unrelatedShapeKeysPreserved": True,
        "pendingGates": ["FRESH_OPEN_RECOMPUTATION", "ALL_92_RERENDER_AND_PRIORITY_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(report_path, payload)
    print(json.dumps({"status": build_status, "output": str(output), "changedKeys": sorted(target_names)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
