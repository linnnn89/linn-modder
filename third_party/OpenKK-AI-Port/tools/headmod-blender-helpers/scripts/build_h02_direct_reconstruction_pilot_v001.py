"""Build an H02 pilot by transferring tutorial Key-Basis fields across topology.

Candidate Shape Keys provide region membership only. Their displacement vectors
never contribute to the reconstructed coordinates. This emits a Blender review
candidate and does not claim visual, SB3, or in-game acceptance.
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


JOB_SCHEMA = "kkchara.headmod.h02-direct-reconstruction-pilot-job.v1"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
REVIEW = load_module(SCRIPT_DIRECTORY / "build_h02_review_repairs_v001.py", "h02_direct_review")
COMMON = REVIEW.COMMON
SHAPE = REVIEW.SHAPE
BASE = REVIEW.BASE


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


def canonical_axes(coordinates: np.ndarray, specification: list[dict]) -> np.ndarray:
    if len(specification) != 3:
        raise RuntimeError(f"Canonical axis specification must contain three entries: {specification}")
    result = np.empty_like(coordinates, dtype=np.float64)
    seen = set()
    for canonical_index, item in enumerate(specification):
        local_index = int(item["index"])
        sign = float(item["sign"])
        if local_index not in {0, 1, 2} or sign not in {-1.0, 1.0} or local_index in seen:
            raise RuntimeError(f"Invalid canonical axis specification: {specification}")
        seen.add(local_index)
        result[:, canonical_index] = coordinates[:, local_index] * sign
    return result


def local_from_canonical(vectors: np.ndarray, specification: list[dict]) -> np.ndarray:
    result = np.empty_like(vectors, dtype=np.float64)
    for canonical_index, item in enumerate(specification):
        result[:, int(item["index"])] = vectors[:, canonical_index] * float(item["sign"])
    return result


def vertex_material_mask(obj: bpy.types.Object, allowed: list[str]) -> np.ndarray:
    allowed_set = set(allowed)
    def authority_name(name: str) -> str:
        match = re.fullmatch(r"(.+)\.\d{3}", name)
        return match.group(1) if match and match.group(1) in allowed_set else name

    available = {authority_name(slot.material.name) for slot in obj.material_slots if slot.material}
    missing = allowed_set - available
    if missing:
        raise RuntimeError(f"Allowed materials are missing on {obj.name}: {sorted(missing)}")
    result = np.zeros(len(obj.data.vertices), dtype=bool)
    for polygon in obj.data.polygons:
        slot = obj.material_slots[polygon.material_index] if polygon.material_index < len(obj.material_slots) else None
        if slot and slot.material and authority_name(slot.material.name) in allowed_set:
            result[np.asarray(polygon.vertices, dtype=np.int64)] = True
    return result


def side_mask(points: np.ndarray, mode: str) -> np.ndarray:
    if mode == "full":
        return np.ones(len(points), dtype=bool)
    if mode == "positive":
        return points[:, 0] > 0.0
    if mode == "negative":
        return points[:, 0] < 0.0
    raise RuntimeError(f"Unsupported sideMode: {mode}")


def idw_field(
    source_points: np.ndarray,
    source_vectors: np.ndarray,
    query_points: np.ndarray,
    neighbors: int,
    power: float,
    axis_weights: np.ndarray,
    chunk_size: int = 256,
) -> np.ndarray:
    if len(source_points) == 0 or len(query_points) == 0:
        raise RuntimeError("IDW field needs nonempty source and query points")
    neighbors = min(max(1, int(neighbors)), len(source_points))
    output = np.empty((len(query_points), 3), dtype=np.float64)
    for start in range(0, len(query_points), chunk_size):
        query = query_points[start : start + chunk_size]
        difference = (query[:, None, :] - source_points[None, :, :]) * axis_weights[None, None, :]
        distance_squared = np.einsum("qsi,qsi->qs", difference, difference)
        nearest = np.argpartition(distance_squared, neighbors - 1, axis=1)[:, :neighbors]
        nearest_distance = np.take_along_axis(distance_squared, nearest, axis=1)
        nearest_vectors = source_vectors[nearest]
        exact = nearest_distance < 1e-14
        weights = 1.0 / np.power(nearest_distance + 1e-12, power * 0.5)
        if np.any(exact):
            rows = np.any(exact, axis=1)
            weights[rows] = exact[rows].astype(np.float64)
        weights /= np.sum(weights, axis=1, keepdims=True)
        output[start : start + len(query)] = np.sum(nearest_vectors * weights[:, :, None], axis=1)
    return output


def append_tutorial_object(path: Path, name: str) -> bpy.types.Object:
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        if name not in data_from.objects:
            raise RuntimeError(f"Tutorial object is missing: {name}")
        data_to.objects = [name]
    obj = data_to.objects[0]
    if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
        raise RuntimeError(f"Unable to append tutorial Shape Key object: {name}")
    return obj


def derive_one(
    candidate_obj: bpy.types.Object,
    tutorial_obj: bpy.types.Object,
    recipe: dict,
    source_axes: list[dict],
    candidate_axes: list[dict],
) -> tuple[np.ndarray, dict]:
    target_name = recipe["target"]
    region_name = recipe.get("candidateRegionMaskKey", target_name)
    tutorial_keys = tutorial_obj.data.shape_keys.key_blocks
    candidate_keys = candidate_obj.data.shape_keys.key_blocks
    if tutorial_keys.get(target_name) is None or candidate_keys.get(region_name) is None:
        raise RuntimeError(f"Required tutorial target or candidate region key is missing: {target_name}, {region_name}")

    tutorial_basis = np.asarray([vertex.co[:] for vertex in tutorial_keys[0].data], dtype=np.float64)
    tutorial_target = np.asarray([vertex.co[:] for vertex in tutorial_keys[target_name].data], dtype=np.float64)
    tutorial_delta = tutorial_target - tutorial_basis
    candidate_basis = np.asarray([vertex.co[:] for vertex in candidate_keys[0].data], dtype=np.float64)
    region_coordinates = np.asarray([vertex.co[:] for vertex in candidate_keys[region_name].data], dtype=np.float64)
    region_delta_length = np.linalg.norm(region_coordinates - candidate_basis, axis=1)

    tutorial_points = canonical_axes(tutorial_basis, source_axes)
    tutorial_vectors = canonical_axes(tutorial_delta, source_axes)
    candidate_points = canonical_axes(candidate_basis, candidate_axes)

    tutorial_material = vertex_material_mask(tutorial_obj, recipe["tutorialAllowedMaterials"])
    candidate_material = vertex_material_mask(candidate_obj, recipe["candidateAllowedMaterials"])
    mode = recipe.get("sideMode", "full")
    epsilon = float(recipe.get("changeEpsilon", 1e-8))
    tutorial_active = (np.linalg.norm(tutorial_delta, axis=1) > epsilon) & tutorial_material & side_mask(tutorial_points, mode)
    candidate_active = (region_delta_length > epsilon) & candidate_material & side_mask(candidate_points, mode)
    if np.count_nonzero(tutorial_active) < 8 or np.count_nonzero(candidate_active) < 8:
        raise RuntimeError(f"Insufficient direct-reconstruction support for {target_name}")

    tutorial_active_points = tutorial_points[tutorial_active]
    candidate_active_points = candidate_points[candidate_active]
    tutorial_min = tutorial_active_points.min(axis=0)
    tutorial_max = tutorial_active_points.max(axis=0)
    candidate_min = candidate_active_points.min(axis=0)
    candidate_max = candidate_active_points.max(axis=0)
    tutorial_span = np.maximum(tutorial_max - tutorial_min, 1e-8)
    candidate_span = np.maximum(candidate_max - candidate_min, 1e-8)

    margin = float(recipe.get("supportMargin", 0.08))
    lower = tutorial_min - tutorial_span * margin
    upper = tutorial_max + tutorial_span * margin
    in_support_bounds = np.all((tutorial_points >= lower[None, :]) & (tutorial_points <= upper[None, :]), axis=1)
    tutorial_support = tutorial_material & side_mask(tutorial_points, mode) & in_support_bounds
    support_points = (tutorial_points[tutorial_support] - tutorial_min[None, :]) / tutorial_span[None, :]
    support_vectors = tutorial_vectors[tutorial_support] / tutorial_span[None, :]
    query_points = (candidate_active_points - candidate_min[None, :]) / candidate_span[None, :]
    axis_weights = np.asarray(recipe.get("matchAxisWeights", [1.0, 1.0, 0.35]), dtype=np.float64)
    gain = np.asarray(recipe.get("displacementGain", [1.0, 1.0, 1.0]), dtype=np.float64)
    if axis_weights.shape != (3,) or gain.shape != (3,) or np.any(axis_weights <= 0.0):
        raise RuntimeError(f"Invalid direct-reconstruction vector parameters for {target_name}")
    normalized_field = idw_field(
        support_points,
        support_vectors,
        query_points,
        int(recipe.get("neighbors", 16)),
        float(recipe.get("distancePower", 2.0)),
        axis_weights,
    )
    canonical_candidate_delta = normalized_field * candidate_span[None, :] * gain[None, :]
    maximum_normalized = float(recipe.get("maximumNormalizedDisplacement", 0.75))
    normalized_length = np.linalg.norm(canonical_candidate_delta / candidate_span[None, :], axis=1)
    clamp = np.minimum(1.0, maximum_normalized / np.maximum(normalized_length, 1e-12))
    canonical_candidate_delta *= clamp[:, None]

    target = candidate_basis.copy()
    target[candidate_active] += local_from_canonical(canonical_candidate_delta, candidate_axes)
    final_lengths = np.linalg.norm(target - candidate_basis, axis=1)
    source_side_energy = {
        "negative": float(np.sum(np.square(np.linalg.norm(tutorial_delta[tutorial_points[:, 0] < 0.0], axis=1)))),
        "positive": float(np.sum(np.square(np.linalg.norm(tutorial_delta[tutorial_points[:, 0] > 0.0], axis=1)))),
    }
    return target, {
        "target": target_name,
        "method": "tutorial-key-basis-feature-local-idw",
        "candidateRegionMaskKey": region_name,
        "candidateDisplacementVectorsUsed": False,
        "sideMode": mode,
        "tutorialChangedVertices": int(np.count_nonzero(tutorial_active)),
        "tutorialSupportVertices": int(np.count_nonzero(tutorial_support)),
        "candidateRegionVertices": int(np.count_nonzero(candidate_active)),
        "candidateChangedVertices": int(np.count_nonzero(final_lengths > epsilon)),
        "tutorialFeatureSpanCanonical": [float(value) for value in tutorial_span],
        "candidateFeatureSpanCanonical": [float(value) for value in candidate_span],
        "sourceSideEnergy": source_side_energy,
        "maximumDelta": float(final_lengths.max(initial=0.0)),
        "rmsChangedDelta": float(np.sqrt(np.mean(np.square(final_lengths[final_lengths > epsilon])))),
        "recipe": recipe,
    }


def derive_targets(candidate_obj: bpy.types.Object, tutorial_obj: bpy.types.Object, job: dict) -> tuple[dict[str, np.ndarray], list[dict]]:
    targets = {}
    details = []
    for recipe in job["directReconstructions"]:
        name = recipe["target"]
        if name in targets:
            raise RuntimeError(f"Duplicate direct-reconstruction target: {name}")
        target, detail = derive_one(
            candidate_obj,
            tutorial_obj,
            recipe,
            job["tutorialCanonicalAxes"],
            job["candidateCanonicalAxes"],
        )
        targets[name] = target
        details.append(detail)
    if set(targets) != set(job["repairKeys"]):
        raise RuntimeError(f"Direct-reconstruction set differs from repairKeys: {sorted(targets)}")
    return targets, details


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unexpected direct-reconstruction job schema: {job.get('schema')}")
    receipt = str(job["receiptNamespace"])
    if not re.fullmatch(r"[a-z0-9_]+", receipt):
        raise RuntimeError(f"Invalid receipt namespace: {receipt}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    tutorial = Path(job["tutorialBlend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    human_review = Path(job["humanReviewReport"]).resolve()
    triage = Path(job["machineTriageReport"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"Builder must open the pinned source candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite direct-reconstruction output: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "tutorialBlendSha256": (tutorial, job["tutorialBlendSha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "humanReviewSha256": (human_review, job["humanReviewSha256"]),
        "machineTriageSha256": (triage, job["machineTriageSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = SHAPE.sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH" or armature is None:
        raise RuntimeError("Source carriers or armature are missing")
    if len(face.data.vertices) != int(job["expectedFaceCarrierVertices"]) or len(mayuge.data.vertices) != int(job["expectedMayugeCarrierVertices"]):
        raise RuntimeError("Source carrier topology changed")

    authority = read_json(authority_path)
    if [key.name for key in face.data.shape_keys.key_blocks] != SHAPE.expected_names(authority, {"eye_face", "kuti_face"}):
        raise RuntimeError("Face Shape Key order differs from authority")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != SHAPE.expected_names(authority, {"mayuge"}):
        raise RuntimeError("Mayuge Shape Key order differs from authority")
    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != int(job["expectedBoneCount"]) or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"Source armature mismatch: {rig_before}")

    face_before = SHAPE.key_map(face)
    mayuge_before = SHAPE.key_map(mayuge)
    materials_before = [slot.material.name for slot in face.material_slots if slot.material]
    tutorial_obj = append_tutorial_object(tutorial, job["tutorialFaceObject"])
    targets, details = derive_targets(face, tutorial_obj, job)
    tutorial_mesh = tutorial_obj.data
    bpy.data.objects.remove(tutorial_obj, do_unlink=True)
    if tutorial_mesh.users == 0:
        bpy.data.meshes.remove(tutorial_mesh)

    for name, coordinates in targets.items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)
    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    face_after = SHAPE.key_map(face)
    changed_unrelated = []
    for name, coordinates in face_before.items():
        if name == "Basis" or name in targets:
            continue
        if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(face_after[name]):
            changed_unrelated.append(name)
    for name, coordinates in mayuge_before.items():
        if COMMON.coordinate_sha256(coordinates) != COMMON.coordinate_sha256(SHAPE.key_map(mayuge)[name]):
            changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"Changed unrelated Shape Keys: {changed_unrelated}")

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = job["buildStatus"]
    scene[f"{receipt}_revision"] = job["revision"]
    scene[f"{receipt}_job"] = str(job_path)
    scene[f"{receipt}_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene[f"{receipt}_direct_keys"] = json.dumps(sorted(targets), ensure_ascii=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)

    face_saved = bpy.data.objects[job["faceCarrierObject"]]
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    materials_after = [slot.material.name for slot in face_saved.material_slots if slot.material]
    if rig_after != rig_before or materials_after != materials_before:
        raise RuntimeError("Direct reconstruction changed the armature or face materials")

    payload = {
        "schema": "kkchara.headmod.h02-direct-reconstruction-pilot-build-report.v1",
        "revision": job["revision"],
        "status": job["buildStatus"],
        "qualification": "BLENDER_DIRECT_RECONSTRUCTION_PILOT_PENDING_FRESH_OPEN_AND_VISUAL_REVIEW_NOT_SB3_ACCEPTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": SHAPE.sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "materials": materials_after,
        "reconstructionCount": len(targets),
        "reconstructedKeys": sorted(targets),
        "derivations": details,
        "candidateDisplacementVectorsUsed": False,
        "unrelatedAuthorityShapeKeyCount": 92 - len(targets),
        "unrelatedShapeKeysPreserved": True,
        "pendingGates": ["FRESH_OPEN_RECOMPUTATION", "FOUR_KEY_VISUAL_COMPARISON", "ALL_92_RERENDER_AND_PRIORITY_TRIAGE", "USER_VISUAL_REVIEW", "FRESH_SB3_FBX_IMPORT"],
    }
    write_json(report_path, payload)
    print(json.dumps({"status": job["buildStatus"], "output": str(output), "keys": sorted(targets)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
