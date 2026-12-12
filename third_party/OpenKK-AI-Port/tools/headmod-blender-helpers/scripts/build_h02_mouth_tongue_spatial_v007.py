"""Finalize the H02 mouth/tongue spatial pass after V006 formal-view review."""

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


JOB_SCHEMA = "kkchara.headmod.h02-mouth-tongue-spatial-job.v7"
CALIBRATION_REVISION = "MOUTH_TONGUE_SPATIAL_CALIBRATION_V007"
BUILD_STATUS = "CANDIDATE_H02_V007_MOUTH_TONGUE_SPATIAL_PENDING_FORMAL_RENDER_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
RELATED_KEYS = [
    "kuti_face.f20_0",
    "kuti_face.f21_lick_op_0",
    "kuti_face.f2122_licksuck_cl_0",
    "kuti_face.f22_suck_op_0",
    "kuti_face.f23_kiss_0",
    "kuti_face.f24_optongue_op_0",
]


def load_module(filename: str, module_name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def key_coordinates(key_block) -> np.ndarray:
    values = np.empty(len(key_block.data) * 3, dtype=np.float64)
    key_block.data.foreach_get("co", values)
    return values.reshape((-1, 3))


def set_key_coordinates(key_block, coordinates: np.ndarray) -> None:
    key_block.data.foreach_set("co", np.asarray(coordinates, dtype=np.float32).reshape(-1))


def coordinate_sha256(coordinates: np.ndarray) -> str:
    return hashlib.sha256(np.asarray(coordinates, dtype="<f4").tobytes(order="C")).hexdigest()


def delta_stats(basis: np.ndarray, target: np.ndarray) -> dict:
    magnitudes = np.linalg.norm(target - basis, axis=1)
    changed = magnitudes > 1e-8
    return {
        "changedVertices": int(changed.sum()),
        "maximumDelta": float(magnitudes.max()),
        "rmsChangedDelta": float(np.sqrt(np.mean(np.square(magnitudes[changed])))) if changed.any() else 0.0,
        "coordinateSha256": coordinate_sha256(target),
    }


def material_vertices(obj: bpy.types.Object, material_name: str) -> np.ndarray:
    material_index = next(
        (index for index, slot in enumerate(obj.material_slots) if slot.material and slot.material.name == material_name),
        None,
    )
    if material_index is None:
        raise RuntimeError(f"Required material is missing: {material_name}")
    vertices = sorted(
        {vertex for polygon in obj.data.polygons if polygon.material_index == material_index for vertex in polygon.vertices}
    )
    if not vertices:
        raise RuntimeError(f"Material has no vertices: {material_name}")
    return np.asarray(vertices, dtype=np.int64)


def derive_targets(face: bpy.types.Object, tongue_helpers, config: dict) -> tuple[dict, dict]:
    keys = face.data.shape_keys.key_blocks
    basis = key_coordinates(keys["Basis"])
    source = {name: key_coordinates(keys[name]) for name in RELATED_KEYS}
    topology = tongue_helpers.tongue_topology(face, config["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V007 source tongue is not a single connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    partition = tongue_helpers.tongue_axis_partition(basis, topology["vertices"], config)
    factors = np.asarray(partition["factors"], dtype=np.float64)
    teeth = np.unique(
        np.concatenate(
            [material_vertices(face, config["lowerTeethMaterialName"]), material_vertices(face, config["upperTeethMaterialName"])]
        )
    )

    targets = {name: values.copy() for name, values in source.items()}

    # V006 pucker was directionally correct but slightly too narrow/tall.  Reduce only
    # its semantic amplitude, retaining the recipe-derived direction.
    name = "kuti_face.f23_kiss_0"
    targets[name] = basis + float(config["f23V006Gain"]) * (source[name] - basis)
    targets[name][tongue] = basis[tongue]

    # V006 proved continuity but overextended f24.  Compress only its forward axis and
    # add a tip-weighted downward bend; the root remains exactly anchored to Basis.
    name = "kuti_face.f24_optongue_op_0"
    tongue_delta = source[name][tongue] - basis[tongue]
    tongue_delta[:, 1] *= float(config["f24V006ForwardScale"])
    tongue_delta[:, 2] += float(config["f24AdditionalTipDownOffset"]) * factors
    targets[name][tongue] = basis[tongue] + tongue_delta

    # These six expressions do not show teeth in the tutorial formal reference.  Move
    # the tooth shells behind the mouth cavity without deleting geometry or materials.
    teeth_offset = np.asarray([0.0, float(config["teethBasisInwardOffset"]), 0.0])
    for name in RELATED_KEYS:
        targets[name][teeth] = basis[teeth] + teeth_offset

    report = {
        "revision": CALIBRATION_REVISION,
        "sourceCalibrationRevision": "MOUTH_TONGUE_SPATIAL_CALIBRATION_V006",
        "principle": "formal-view convergence after video/workbook recipe reconstruction",
        "parameters": {key: value for key, value in config.items() if key != "relatedKeys"},
        "tongueTopology": {
            "materialName": config["tongueMaterialName"],
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
            "rootVertexCount": int(len(partition["rootLocalIndices"])),
            "tipVertexCount": int(len(partition["tipLocalIndices"])),
        },
        "teethVertexCount": int(len(teeth)),
        "sourceKeyHashes": {name: coordinate_sha256(values) for name, values in source.items()},
    }
    return targets, report


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("calibrationRevision") != CALIBRATION_REVISION:
        raise RuntimeError(f"Unexpected H02 V007 job: {job.get('schema')} / {job.get('calibrationRevision')}")
    source_path = Path(job["sourceBlend"]).resolve()
    output_path = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_path):
        raise RuntimeError(f"V007 builder must open the pinned V006 candidate: {bpy.data.filepath}")
    if output_path.exists() or report_path.exists():
        raise RuntimeError(f"Refusing to overwrite V007 output/report: {output_path} / {report_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceBlendSha256": (source_path, job["sourceBlendSha256"]),
        "acceptedH01Sha256": (Path(job["acceptedH01Blend"]).resolve(), job["acceptedH01Sha256"]),
        "authoritySha256": (Path(job["authorityDefinition"]).resolve(), job["authoritySha256"]),
        "tutorialBlendSha256": (Path(job["tutorialBlend"]).resolve(), job["tutorialBlendSha256"]),
        "tutorialVideoSha256": (Path(job["tutorialVideo"]).resolve(), job["tutorialVideoSha256"]),
        "recipeWorkbookSha256": (Path(job["recipeWorkbook"]).resolve(), job["recipeWorkbookSha256"]),
    }
    input_report = {}
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned V007 input hash mismatch for {label}: {actual}")
        input_report[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V007 face/mayuge carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V007 armature is missing")

    base_helpers = load_module("build_h02_tutorial_groups.py", "h02_v007_base_helpers")
    tongue_helpers = load_module("build_h02_tongue_space_v004.py", "h02_v007_tongue_helpers")
    rig_before = base_helpers.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V007 source armature mismatch: {rig_before}")

    source_coordinates = {key.name: key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    source_hashes = {name: coordinate_sha256(values) for name, values in source_coordinates.items()}
    targets, calibration_report = derive_targets(face, tongue_helpers, job["spatialCalibration"])
    if list(targets) != RELATED_KEYS or job["spatialCalibration"]["relatedKeys"] != RELATED_KEYS:
        raise RuntimeError("V007 related-key order mismatch")
    for name, coordinates in targets.items():
        set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)

    final_coordinates = {key.name: key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    untouched = [name for name in source_coordinates if name not in RELATED_KEYS]
    changed_untouched = [name for name in untouched if coordinate_sha256(final_coordinates[name]) != source_hashes[name]]
    if changed_untouched:
        raise RuntimeError(f"V007 changed unrelated Shape Keys: {changed_untouched}")

    basis = final_coordinates["Basis"]
    topology = tongue_helpers.tongue_topology(face, job["spatialCalibration"]["tongueMaterialName"])
    partition = tongue_helpers.tongue_axis_partition(basis, topology["vertices"], job["spatialCalibration"])
    key_reports = []
    for name in RELATED_KEYS:
        stats = tongue_helpers.spatial_stats(basis, final_coordinates[name], topology, partition)
        key_reports.append({
            "name": name,
            "sourceCoordinateSha256": source_hashes[name],
            "output": delta_stats(basis, final_coordinates[name]),
            "tongueSpatial": stats,
        })
    for name in ("kuti_face.f20_0", "kuti_face.f24_optongue_op_0"):
        stats = next(item["tongueSpatial"] for item in key_reports if item["name"] == name)
        if stats["rootMaxDelta"] > float(job["spatialCalibration"]["maxRootDelta"]):
            raise RuntimeError(f"V007 exposed tongue root escaped Basis on {name}: {stats['rootMaxDelta']}")
        if stats["tipMeanDelta"] < float(job["spatialCalibration"]["minimumExposedTipMeanDelta"]):
            raise RuntimeError(f"V007 exposed tongue tip is too weak on {name}: {stats['tipMeanDelta']}")
    f22_stats = next(item["tongueSpatial"] for item in key_reports if item["name"] == "kuti_face.f22_suck_op_0")
    if f22_stats["minimumY"] < float(job["spatialCalibration"]["internalTongueMinimumYLowerBound"]):
        raise RuntimeError(f"V007 f22 tongue escaped the mouth: {f22_stats['minimumY']}")

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_mouth_tongue_recipe_revision"] = "MOUTH_TONGUE_LAYERED_RECIPES_V005"
    scene["h02_mouth_tongue_spatial_revision"] = CALIBRATION_REVISION
    scene["h02_source_candidate"] = str(source_path)
    scene["h02_source_candidate_sha256"] = job["sourceBlendSha256"]
    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    bpy.ops.wm.save_as_mainfile(filepath=str(output_path), compress=True, check_existing=False)
    rig_after = base_helpers.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V007 mouth/tongue calibration changed the armature")
    payload = {
        "schema": "kkchara.headmod.h02-mouth-tongue-spatial-build-report.v7",
        "status": BUILD_STATUS,
        "qualification": "MOUTH_TONGUE_SPATIAL_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": input_report,
        "outputBlend": str(output_path),
        "outputBytes": output_path.stat().st_size,
        "armature": rig_after,
        "relatedKeys": RELATED_KEYS,
        "calibration": calibration_report,
        "keyReports": key_reports,
        "untouchedShapeKeyCount": len(untouched),
        "untouchedShapeKeysPreserved": True,
    }
    write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
