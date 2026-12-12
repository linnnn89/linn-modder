"""Rebuild H02 f20-f24 as layered mouth recipes plus independent tongue deformation."""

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


JOB_SCHEMA = "kkchara.headmod.h02-tutorial-job.v2"
RECIPE_REVISION = "MOUTH_TONGUE_LAYERED_RECIPES_V005"
BUILD_STATUS = "CANDIDATE_H02_V005_MOUTH_TONGUE_LAYERED_PENDING_FORMAL_RENDER_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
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
    values = np.asarray(coordinates, dtype="<f4")
    return hashlib.sha256(values.tobytes(order="C")).hexdigest()


def delta_stats(basis: np.ndarray, target: np.ndarray) -> dict:
    magnitudes = np.linalg.norm(target - basis, axis=1)
    changed = magnitudes > 1e-8
    return {
        "changedVertices": int(changed.sum()),
        "maximumDelta": float(magnitudes.max()),
        "rmsChangedDelta": float(np.sqrt(np.mean(np.square(magnitudes[changed])))) if changed.any() else 0.0,
        "coordinateSha256": coordinate_sha256(target),
    }


def derive_targets(face: bpy.types.Object, tongue_helpers, config: dict) -> tuple[dict, dict]:
    keys = face.data.shape_keys.key_blocks
    basis = key_coordinates(keys[0])

    def delta(name: str) -> np.ndarray:
        key = keys.get(name)
        if key is None:
            raise RuntimeError(f"V005 source component is missing: {name}")
        return key_coordinates(key) - basis

    a = delta("kuti_face.fa_0")
    u = delta("kuti_face.fu_0")
    e = delta("kuti_face.fe_0")
    o = delta("kuti_face.fo_0")
    happy = delta("kuti_face.f02_happy_cl_0")
    source_f2122 = delta("kuti_face.f2122_licksuck_cl_0")
    n_close = source_f2122 / float(config["sourceF2122NCloseCoefficient"])
    mouth_narrow = delta("kuti_face.f00_def_cl_0") / float(config["sourceDefCloseMouthNarrowCoefficient"])
    source_f22 = delta("kuti_face.f22_suck_op_0")
    kuwae = (
        source_f22 - float(config["sourceF22OCoefficient"]) * o
    ) / float(config["sourceF22KuwaeCoefficient"])
    internal_narrow = kuwae - float(config["sourceKuwaeUCoefficient"]) * u

    topology = tongue_helpers.tongue_topology(face, config["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V005 source tongue is not a single connected component")
    tongue_vertices = np.asarray(topology["vertices"], dtype=np.int64)

    source_f20 = key_coordinates(keys["kuti_face.f20_0"])
    source_f24 = key_coordinates(keys["kuti_face.f24_optongue_op_0"])

    targets = {}
    target = basis + 0.1 * a
    target[tongue_vertices] = source_f20[tongue_vertices]
    targets["kuti_face.f20_0"] = target

    targets["kuti_face.f21_lick_op_0"] = basis + 0.5 * e + 0.5 * o
    targets["kuti_face.f2122_licksuck_cl_0"] = basis + 0.7 * happy + 0.5 * n_close

    target = basis + a + 0.2 * o
    target[tongue_vertices] += internal_narrow[tongue_vertices]
    targets["kuti_face.f22_suck_op_0"] = target

    targets["kuti_face.f23_kiss_0"] = basis + 0.4 * u + 0.2 * o + 0.5 * mouth_narrow

    target = basis + 1.4 * a
    target[tongue_vertices] = source_f24[tongue_vertices]
    targets["kuti_face.f24_optongue_op_0"] = target

    component_report = {
        "basisSha256": coordinate_sha256(basis),
        "components": {
            "mouth_a": delta_stats(np.zeros_like(a), a),
            "mouth_u": delta_stats(np.zeros_like(u), u),
            "mouth_e": delta_stats(np.zeros_like(e), e),
            "mouth_o": delta_stats(np.zeros_like(o), o),
            "mouth_happy": delta_stats(np.zeros_like(happy), happy),
            "mouth_sad_n_close": delta_stats(np.zeros_like(n_close), n_close),
            "mouth_kime_narrow": delta_stats(np.zeros_like(mouth_narrow), mouth_narrow),
            "tongue_kuwae_internal": delta_stats(np.zeros_like(internal_narrow), internal_narrow),
        },
        "formulas": {
            "kuti_face.f20_0": "0.1 * mouth_a + anchored f20 tongue layer",
            "kuti_face.f21_lick_op_0": "0.5 * mouth_e + 0.5 * mouth_o",
            "kuti_face.f2122_licksuck_cl_0": "0.7 * mouth_happy + 0.5 * mouth_sad",
            "kuti_face.f22_suck_op_0": "mouth_a + 0.2 * mouth_o + full internal kuwae tongue layer",
            "kuti_face.f23_kiss_0": "0.4 * mouth_u + 0.2 * mouth_o + 0.5 * mouth_kime",
            "kuti_face.f24_optongue_op_0": "1.4 * mouth_a + anchored f24 tongue layer",
        },
        "tongueTopology": {
            "materialName": config["tongueMaterialName"],
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
        },
    }
    return targets, component_report


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("recipeRevision") != RECIPE_REVISION:
        raise RuntimeError(f"Unexpected H02 V005 job: {job.get('schema')} / {job.get('recipeRevision')}")
    source = Path(job["sourceCandidateBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"V005 builder must open the pinned v004 candidate: {bpy.data.filepath}")
    if output.exists() or report_path.exists():
        raise RuntimeError(f"Refusing to overwrite V005 output/report: {output} / {report_path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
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
            raise RuntimeError(f"Pinned V005 input hash mismatch for {label}: {actual}")
        input_report[label] = {"path": str(path), "sha256": actual}

    authority = read_json(Path(job["authorityDefinition"]).resolve())
    expected_face_names = [
        entry["name"] for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}
    ]
    expected_mayuge_names = [entry["name"] for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V005 face/mayuge carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V005 armature is missing")
    if [key.name for key in face.data.shape_keys.key_blocks] != ["Basis"] + expected_face_names:
        raise RuntimeError("V005 source face Shape Key order changed")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != ["Basis"] + expected_mayuge_names:
        raise RuntimeError("V005 source mayuge Shape Key order changed")

    base_helpers = load_module("build_h02_tutorial_groups.py", "h02_v005_base_helpers")
    tongue_helpers = load_module("build_h02_tongue_space_v004.py", "h02_v005_tongue_helpers")
    rig_before = base_helpers.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V005 source armature mismatch: {rig_before}")

    source_coordinates = {
        key.name: key_coordinates(key) for key in face.data.shape_keys.key_blocks
    }
    source_hashes = {name: coordinate_sha256(values) for name, values in source_coordinates.items()}
    targets, recipe_report = derive_targets(face, tongue_helpers, job["mouthTongueRecipe"])
    if list(targets) != RELATED_KEYS or job["mouthTongueRecipe"]["relatedKeys"] != RELATED_KEYS:
        raise RuntimeError("V005 related-key order mismatch")
    for name, coordinates in targets.items():
        set_key_coordinates(face.data.shape_keys.key_blocks[name], coordinates)

    final_coordinates = {key.name: key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    untouched = [name for name in source_coordinates if name not in RELATED_KEYS]
    changed_untouched = [
        name for name in untouched if coordinate_sha256(final_coordinates[name]) != source_hashes[name]
    ]
    if changed_untouched:
        raise RuntimeError(f"V005 changed unrelated Shape Keys: {changed_untouched}")

    basis = final_coordinates["Basis"]
    topology = tongue_helpers.tongue_topology(face, job["mouthTongueRecipe"]["tongueMaterialName"])
    partition = tongue_helpers.tongue_axis_partition(basis, topology["vertices"], job["mouthTongueRecipe"])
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
        if stats["rootMaxDelta"] > float(job["mouthTongueRecipe"]["maxRootDelta"]):
            raise RuntimeError(f"V005 exposed tongue root escaped Basis on {name}: {stats['rootMaxDelta']}")
    for name in ("kuti_face.f21_lick_op_0", "kuti_face.f22_suck_op_0", "kuti_face.f23_kiss_0"):
        stats = next(item["tongueSpatial"] for item in key_reports if item["name"] == name)
        if stats["minimumY"] < float(job["mouthTongueRecipe"]["internalTongueMinimumYLowerBound"]):
            raise RuntimeError(f"V005 internal tongue escaped the mouth on {name}: {stats['minimumY']}")

    scene = bpy.context.scene
    scene["h02_tutorial_schema"] = JOB_SCHEMA
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_mouth_tongue_recipe_revision"] = RECIPE_REVISION
    scene["h02_source_candidate"] = str(source)
    scene["h02_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_authority_sha256"] = job["authoritySha256"]
    scene["h02_group_counts"] = "eye_face=24;kuti_face=51;mayuge=17"
    values = authority["values"]
    scene["h02_eye_open_target_gain"] = float(values["eyeOpenTargetGain"])
    scene["h02_eye_close_subtract"] = float(values["eyeCloseSubtract"])
    scene["h02_tutorial_rounded_close_subtract"] = float(values["tutorialRoundedCloseSubtract"])
    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    rig_after = base_helpers.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V005 mouth/tongue rebuild changed the armature")
    payload = {
        "schema": "kkchara.headmod.h02-mouth-tongue-build-report.v5",
        "status": BUILD_STATUS,
        "qualification": "MOUTH_TONGUE_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": input_report,
        "outputBlend": str(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "relatedKeys": RELATED_KEYS,
        "recipe": recipe_report,
        "keyReports": key_reports,
        "untouchedShapeKeyCount": len(untouched),
        "untouchedShapeKeysPreserved": True,
    }
    write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
