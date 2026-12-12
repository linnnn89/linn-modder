"""Build the final H02 mouth/tongue review candidate directly from the V005 recipe file."""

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


JOB_SCHEMA = "kkchara.headmod.h02-mouth-tongue-final-job.v8"
CALIBRATION_REVISION = "MOUTH_TONGUE_RECIPE_AND_SPATIAL_CALIBRATION_V008"
BUILD_STATUS = "CANDIDATE_H02_V008_MOUTH_TONGUE_FORMAL_RENDER_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"
RELATED_KEYS = [
    "kuti_face.f20_0",
    "kuti_face.f21_lick_op_0",
    "kuti_face.f2122_licksuck_cl_0",
    "kuti_face.f22_suck_op_0",
    "kuti_face.f23_kiss_0",
    "kuti_face.f24_optongue_op_0",
]


def load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v008_common")
TONGUE = load_module(SCRIPT_DIRECTORY / "build_h02_tongue_space_v004.py", "h02_v008_tongue")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v008_base")


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def derive_targets(face: bpy.types.Object, config: dict) -> tuple[dict, dict]:
    keys = face.data.shape_keys.key_blocks
    basis = COMMON.key_coordinates(keys["Basis"])
    source = {name: COMMON.key_coordinates(keys[name]) for name in RELATED_KEYS}
    topology = TONGUE.tongue_topology(face, config["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V008 source tongue is not a single connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    partition = TONGUE.tongue_axis_partition(basis, topology["vertices"], config)
    factors = np.asarray(partition["factors"], dtype=np.float64)
    tip_factors = np.power(factors, float(config["f24TipFalloffPower"]))
    teeth = np.unique(
        np.concatenate(
            [
                COMMON.material_vertices(face, config["lowerTeethMaterialName"]),
                COMMON.material_vertices(face, config["upperTeethMaterialName"]),
            ]
        )
    )

    targets: dict[str, np.ndarray] = {}

    name = "kuti_face.f20_0"
    target = source[name].copy()
    tongue_delta = source[name][tongue] - basis[tongue]
    tongue_delta[:, 1] *= float(config["f20ForwardScale"])
    tongue_delta[:, 2] += float(config["f20TipDownOffset"]) * factors
    target[tongue] = basis[tongue] + tongue_delta
    targets[name] = target

    name = "kuti_face.f21_lick_op_0"
    targets[name] = source[name].copy()

    name = "kuti_face.f2122_licksuck_cl_0"
    targets[name] = basis + float(config["f2122SemanticGain"]) * (source[name] - basis)

    name = "kuti_face.f22_suck_op_0"
    targets[name] = basis + float(config["f22OpeningGain"]) * (source[name] - basis)

    name = "kuti_face.f23_kiss_0"
    target = basis + float(config["f23PuckerGain"]) * (source[name] - basis)
    target[tongue] = basis[tongue]
    targets[name] = target

    name = "kuti_face.f24_optongue_op_0"
    target = basis + float(config["f24OpeningGain"]) * (source[name] - basis)
    tongue_delta = source[name][tongue] - basis[tongue]
    tongue_delta[:, 1] *= float(config["f24ForwardScale"])
    tongue_delta[:, 2] += float(config["f24TipDownOffset"]) * tip_factors
    target[tongue] = basis[tongue] + tongue_delta
    targets[name] = target

    teeth_offset = np.asarray([0.0, float(config["teethBasisInwardOffset"]), 0.0])
    for name in RELATED_KEYS:
        targets[name][teeth] = basis[teeth] + teeth_offset

    report = {
        "revision": CALIBRATION_REVISION,
        "sourceRecipeRevision": "MOUTH_TONGUE_LAYERED_RECIPES_V005",
        "principle": "video/workbook recipe plus source-topology strength, cavity, and tongue-space calibration",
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
        "sourceKeyHashes": {name: COMMON.coordinate_sha256(values) for name, values in source.items()},
    }
    return targets, report


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = COMMON.read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("calibrationRevision") != CALIBRATION_REVISION:
        raise RuntimeError(f"Unexpected H02 V008 job: {job.get('schema')} / {job.get('calibrationRevision')}")
    source_path = Path(job["sourceBlend"]).resolve()
    output_path = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_path):
        raise RuntimeError(f"V008 builder must open the pinned V005 candidate: {bpy.data.filepath}")
    if output_path.exists() or report_path.exists():
        raise RuntimeError(f"Refusing to overwrite V008 output/report: {output_path} / {report_path}")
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
            raise RuntimeError(f"Pinned V008 input hash mismatch for {label}: {actual}")
        input_report[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V008 face/mayuge carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V008 armature is missing")
    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V008 source armature mismatch: {rig_before}")

    source_coordinates = {key.name: COMMON.key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    source_hashes = {name: COMMON.coordinate_sha256(values) for name, values in source_coordinates.items()}
    targets, calibration_report = derive_targets(face, job["spatialCalibration"])
    if list(targets) != RELATED_KEYS or job["spatialCalibration"]["relatedKeys"] != RELATED_KEYS:
        raise RuntimeError("V008 related-key order mismatch")
    for name, coordinates in targets.items():
        COMMON.set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)

    final_coordinates = {key.name: COMMON.key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    untouched = [name for name in source_coordinates if name not in RELATED_KEYS]
    changed_untouched = [name for name in untouched if COMMON.coordinate_sha256(final_coordinates[name]) != source_hashes[name]]
    if changed_untouched:
        raise RuntimeError(f"V008 changed unrelated Shape Keys: {changed_untouched}")

    basis = final_coordinates["Basis"]
    topology = TONGUE.tongue_topology(face, job["spatialCalibration"]["tongueMaterialName"])
    partition = TONGUE.tongue_axis_partition(basis, topology["vertices"], job["spatialCalibration"])
    key_reports = []
    for name in RELATED_KEYS:
        stats = TONGUE.spatial_stats(basis, final_coordinates[name], topology, partition)
        key_reports.append({
            "name": name,
            "sourceCoordinateSha256": source_hashes[name],
            "output": COMMON.delta_stats(basis, final_coordinates[name]),
            "tongueSpatial": stats,
        })
    for name in ("kuti_face.f20_0", "kuti_face.f24_optongue_op_0"):
        stats = next(item["tongueSpatial"] for item in key_reports if item["name"] == name)
        if stats["rootMaxDelta"] > float(job["spatialCalibration"]["maxRootDelta"]):
            raise RuntimeError(f"V008 exposed tongue root escaped Basis on {name}: {stats['rootMaxDelta']}")
        if stats["tipMeanDelta"] < float(job["spatialCalibration"]["minimumExposedTipMeanDelta"]):
            raise RuntimeError(f"V008 exposed tongue tip is too weak on {name}: {stats['tipMeanDelta']}")
    f22_stats = next(item["tongueSpatial"] for item in key_reports if item["name"] == "kuti_face.f22_suck_op_0")
    if f22_stats["minimumY"] < float(job["spatialCalibration"]["internalTongueMinimumYLowerBound"]):
        raise RuntimeError(f"V008 f22 tongue escaped the mouth: {f22_stats['minimumY']}")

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
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V008 mouth/tongue calibration changed the armature")
    payload = {
        "schema": "kkchara.headmod.h02-mouth-tongue-final-build-report.v8",
        "status": BUILD_STATUS,
        "qualification": "FORMAL_RENDER_AND_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_IMPORTED",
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
    COMMON.write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
