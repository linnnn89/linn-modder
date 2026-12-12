"""Rebuild only kuti_face.f20_0 from the workbook mouth layer and source pero tongue.

The stock workbook recipe is interpreted as two renderer channels: 0.1 * A on
the face carrier, plus the stock tongue-object semantic
``kuti_sita.t00_sabisi_op_0``.  The latter is realized with the source model's
real ``ぺろっ`` deformation (carried by ``kuti_face.f00_pero_cl_0`` in the
H02 ABI donor), never with the unrelated lonely-mouth face key.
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


JOB_SCHEMA = "kkchara.headmod.h02-f20-pero-segmented-job.v15"
REVISION = "F20_WORKBOOK_BASE_PERO_SEGMENTED_V015"
BUILD_STATUS = "CANDIDATE_H02_V015_F20_FORMAL_RENDER_FRESH_OPEN_PENDING_USER_REVIEW_NOT_SB3_ACCEPTED"
TARGET_KEY = "kuti_face.f20_0"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v015_common")
TONGUE = load_module(SCRIPT_DIRECTORY / "build_h02_tongue_space_v004.py", "h02_v015_tongue")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v015_base")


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


def append_face(path: Path, object_name: str):
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        if object_name not in data_from.objects:
            raise RuntimeError(f"Face carrier is missing from donor: {path}")
        data_to.objects = [object_name]
    obj = data_to.objects[0]
    if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
        raise RuntimeError(f"Unable to append donor face carrier: {path}")
    return obj


def derive_target(face, donor, config: dict):
    keys = face.data.shape_keys.key_blocks
    donor_keys = donor.data.shape_keys.key_blocks
    for name in ("Basis", TARGET_KEY, config["mouthAKey"]):
        if keys.get(name) is None:
            raise RuntimeError(f"V015 source key is missing: {name}")
    for name in ("Basis", config["sourcePeroCarrierKey"]):
        if donor_keys.get(name) is None:
            raise RuntimeError(f"V015 semantic donor key is missing: {name}")

    basis = COMMON.key_coordinates(keys["Basis"])
    donor_basis = COMMON.key_coordinates(donor_keys["Basis"])
    if COMMON.coordinate_sha256(donor_basis) != COMMON.coordinate_sha256(basis):
        raise RuntimeError("V015 semantic donor Basis differs from the V011 carrier")

    topology = TONGUE.tongue_topology(face, config["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V015 tongue is not one connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    partition = TONGUE.tongue_axis_partition(basis, topology["vertices"], config)
    factors = np.asarray(partition["factors"], dtype=np.float64)

    mouth_a = COMMON.key_coordinates(keys[config["mouthAKey"]]) - basis
    source_f20 = COMMON.key_coordinates(keys[TARGET_KEY])
    pero = COMMON.key_coordinates(donor_keys[config["sourcePeroCarrierKey"]])
    target = basis + float(config["mouthAWeight"]) * mouth_a

    tongue_delta = (
        float(config["sourcePeroGain"])
        * (pero[tongue] - basis[tongue])
        * factors[:, None]
    )
    tongue_delta[:, 1] *= float(config["forwardScale"])
    tongue_delta[:, 2] += float(config["legacyTipDownOffset"]) * factors
    tongue_delta[:, 2] += float(config["segmentedTipUpOffset"]) * np.power(
        factors, float(config["transitionLiftPower"])
    )
    target[tongue] = basis[tongue] + tongue_delta

    teeth = np.unique(
        np.concatenate(
            [
                COMMON.material_vertices(face, config["lowerTeethMaterialName"]),
                COMMON.material_vertices(face, config["upperTeethMaterialName"]),
            ]
        )
    )
    target[teeth] = source_f20[teeth]
    spatial = TONGUE.spatial_stats(basis, target, topology, partition)
    report = {
        "formula": "0.1 * A face layer + root-anchored source pero tongue; three-stage lift; V011 teeth retained",
        "stockTongueSemantic": config["stockTongueSemantic"],
        "sourcePeroCarrierKey": config["sourcePeroCarrierKey"],
        "mouthAWeight": float(config["mouthAWeight"]),
        "sourcePeroGain": float(config["sourcePeroGain"]),
        "forwardScale": float(config["forwardScale"]),
        "legacyTipDownOffset": float(config["legacyTipDownOffset"]),
        "segmentedTipUpOffset": float(config["segmentedTipUpOffset"]),
        "transitionLiftPower": float(config["transitionLiftPower"]),
        "tongueVertexCount": len(topology["vertices"]),
        "tongueCoordinateSha256": COMMON.coordinate_sha256(target[tongue]),
        "spatial": spatial,
    }
    return target, report


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("revision") != REVISION:
        raise RuntimeError(f"Unexpected V015 job: {job.get('schema')} / {job.get('revision')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    donor_path = Path(job["semanticDonorBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"V015 builder must open the pinned V011 candidate: {bpy.data.filepath}")
    for path in (output, report_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite V015 output: {path}")
    output.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "semanticDonorSha256": (donor_path, job["semanticDonorSha256"]),
        "authoritySha256": (Path(job["authorityDefinition"]).resolve(), job["authoritySha256"]),
        "tutorialBlendSha256": (Path(job["tutorialBlend"]).resolve(), job["tutorialBlendSha256"]),
        "tutorialVideoSha256": (Path(job["tutorialVideo"]).resolve(), job["tutorialVideoSha256"]),
        "recipeWorkbookSha256": (Path(job["recipeWorkbook"]).resolve(), job["recipeWorkbookSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V015 pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V015 source carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V015 source armature is missing")
    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V015 source armature mismatch: {rig_before}")

    keys = face.data.shape_keys.key_blocks
    before = {key.name: COMMON.key_coordinates(key) for key in keys}
    before_hashes = {name: COMMON.coordinate_sha256(values) for name, values in before.items()}
    donor = append_face(donor_path, job["faceCarrierObject"])
    target, recipe = derive_target(face, donor, job["f20Recipe"])
    COMMON.set_key_coordinates(keys[TARGET_KEY], target)

    after = {key.name: COMMON.key_coordinates(key) for key in keys}
    changed_unrelated = [
        name for name in before if name != TARGET_KEY and COMMON.coordinate_sha256(after[name]) != before_hashes[name]
    ]
    if changed_unrelated:
        raise RuntimeError(f"V015 changed unrelated Shape Keys: {changed_unrelated}")
    for obj in (face, mayuge):
        for key in obj.data.shape_keys.key_blocks:
            key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_f20_revision"] = REVISION
    scene["h02_f20_job"] = str(job_path)
    scene["h02_f20_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_f20_semantic_donor_sha256"] = job["semanticDonorSha256"]
    scene["h02_f20_stock_tongue_semantic"] = job["f20Recipe"]["stockTongueSemantic"]
    scene["h02_f20_source_pero_key"] = job["f20Recipe"]["sourcePeroCarrierKey"]

    donor_mesh = donor.data
    bpy.data.objects.remove(donor, do_unlink=True)
    if donor_mesh.users == 0:
        bpy.data.meshes.remove(donor_mesh)
    bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V015 changed the armature")

    payload = {
        "schema": "kkchara.headmod.h02-f20-pero-segmented-build-report.v15",
        "status": BUILD_STATUS,
        "qualification": "F20_BLENDER_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": sha256_file(output),
        "outputBytes": output.stat().st_size,
        "armature": rig_after,
        "targetKey": TARGET_KEY,
        "recipe": recipe,
        "targetCoordinateSha256": COMMON.coordinate_sha256(after[TARGET_KEY]),
        "unrelatedShapeKeyCount": len(before) - 1,
        "unrelatedShapeKeysPreserved": True,
        "pendingGates": ["USER_BLENDER_FORMAL_FRONT_PROFILE_ACCEPTANCE", "FRESH_SB3_FBX_IMPORT", "GAME_RUNTIME_ACCEPTANCE"],
    }
    write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
