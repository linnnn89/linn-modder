"""Rebuild f20 from the workbook's real two-layer recipe.

The mouth layer is 0.1 * A on the current tutorial-group carrier.  The tongue
layer is copied only on tongue-material vertices from the topology-identical
legacy `kuti_face.f00_sabisi_op_0` source.  This deliberately replaces the
older `pero`-derived finished-expression shortcut.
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


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
JOB_SCHEMA = "kkchara.headmod.h02-f20-recipe-job.v12"
RECIPE_REVISION = "F20_MOUTH_A_PLUS_SABISI_TONGUE_V012"
BUILD_STATUS = "CANDIDATE_H02_V012_F20_TRUE_LAYER_RECIPE_READY_FOR_FORMAL_RENDER_NOT_USER_ACCEPTED_NOT_SB3_ACCEPTED"
TARGET_KEY = "kuti_face.f20_0"


def load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v012_common")
TONGUE = load_module(SCRIPT_DIRECTORY / "build_h02_tongue_space_v004.py", "h02_v012_tongue")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v012_base")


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


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = COMMON.read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("recipeRevision") != RECIPE_REVISION:
        raise RuntimeError(f"Unexpected V012 job: {job.get('schema')} / {job.get('recipeRevision')}")

    source_path = Path(job["sourceBlend"]).resolve()
    donor_path = Path(job["legacyRecipeDonorBlend"]).resolve()
    output_path = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_path):
        raise RuntimeError(f"Open blend mismatch: {bpy.data.filepath} != {source_path}")
    if output_path.exists() or report_path.exists():
        raise RuntimeError(f"Refusing to overwrite V012 output: {output_path} / {report_path}")
    if sha256_file(source_path) != job["sourceBlendSha256"]:
        raise RuntimeError("V012 source blend hash mismatch")
    if sha256_file(donor_path) != job["legacyRecipeDonorSha256"]:
        raise RuntimeError("V012 legacy recipe donor hash mismatch")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError("V012 face carrier is missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V012 armature is missing")
    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V012 source armature mismatch: {rig_before}")

    keys = face.data.shape_keys.key_blocks
    required = ("Basis", TARGET_KEY, job["mouthAKey"])
    missing = [name for name in required if keys.get(name) is None]
    if missing:
        raise RuntimeError(f"V012 source keys are missing: {missing}")
    source_coordinates = {key.name: COMMON.key_coordinates(key) for key in keys}
    source_hashes = {name: COMMON.coordinate_sha256(values) for name, values in source_coordinates.items()}
    basis = source_coordinates["Basis"]

    with bpy.data.libraries.load(str(donor_path), link=False) as (data_from, data_to):
        if job["legacyRecipeDonorObject"] not in data_from.objects:
            raise RuntimeError(f"V012 donor object is missing: {job['legacyRecipeDonorObject']}")
        data_to.objects = [job["legacyRecipeDonorObject"]]
    donor = data_to.objects[0]
    if donor is None or donor.type != "MESH" or donor.data.shape_keys is None:
        raise RuntimeError("V012 loaded donor is invalid")
    donor_keys = donor.data.shape_keys.key_blocks
    if donor_keys.get("Basis") is None or donor_keys.get(job["sabisiTongueSourceKey"]) is None:
        raise RuntimeError("V012 donor Basis/sabisi key is missing")
    donor_basis = COMMON.key_coordinates(donor_keys["Basis"])
    donor_sabisi = COMMON.key_coordinates(donor_keys[job["sabisiTongueSourceKey"]])
    if COMMON.coordinate_sha256(donor_basis) != COMMON.coordinate_sha256(basis):
        raise RuntimeError("V012 donor and target Basis coordinates are not identical")

    topology = TONGUE.tongue_topology(face, job["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V012 tongue is not a single connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    if len(tongue) != int(job["expectedTongueVertices"]):
        raise RuntimeError(f"V012 unexpected tongue vertex count: {len(tongue)}")
    teeth = np.unique(
        np.concatenate(
            [
                COMMON.material_vertices(face, job["lowerTeethMaterialName"]),
                COMMON.material_vertices(face, job["upperTeethMaterialName"]),
            ]
        )
    )

    mouth_a = source_coordinates[job["mouthAKey"]] - basis
    target = basis + float(job["mouthAWeight"]) * mouth_a
    target[tongue] = donor_sabisi[tongue]
    # Retain the already-corrected inward teeth from V011; the workbook recipe
    # changes the mouth surface and tongue, not the teeth placement.
    target[teeth] = source_coordinates[TARGET_KEY][teeth]
    COMMON.set_key_coordinates(keys[TARGET_KEY], target)

    final_coordinates = {key.name: COMMON.key_coordinates(key) for key in keys}
    changed_others = [
        name
        for name in source_coordinates
        if name != TARGET_KEY and COMMON.coordinate_sha256(final_coordinates[name]) != source_hashes[name]
    ]
    if changed_others:
        raise RuntimeError(f"V012 changed unrelated Shape Keys: {changed_others}")
    if not np.allclose(final_coordinates[TARGET_KEY], target, rtol=0.0, atol=1e-7):
        raise RuntimeError("V012 f20 write-back mismatch")

    partition = TONGUE.tongue_axis_partition(basis, topology["vertices"], job)
    spatial = TONGUE.spatial_stats(basis, target, topology, partition)
    for obj in bpy.data.objects:
        shape_keys = getattr(getattr(obj, "data", None), "shape_keys", None)
        if shape_keys is not None:
            for key in shape_keys.key_blocks:
                key.value = 0.0
    bpy.data.objects.remove(donor, do_unlink=True)

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_f20_recipe_revision"] = RECIPE_REVISION
    scene["h02_f20_mouth_a_weight"] = float(job["mouthAWeight"])
    scene["h02_f20_tongue_source"] = job["sabisiTongueSourceKey"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output_path), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V012 f20 rebuild changed the armature")

    payload = {
        "schema": "kkchara.headmod.h02-f20-recipe-build-report.v12",
        "status": BUILD_STATUS,
        "qualification": "F20_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "recipeRevision": RECIPE_REVISION,
        "sourceBlend": str(source_path),
        "sourceBlendSha256": job["sourceBlendSha256"],
        "legacyRecipeDonorBlend": str(donor_path),
        "legacyRecipeDonorSha256": job["legacyRecipeDonorSha256"],
        "basisCoordinateSha256": COMMON.coordinate_sha256(basis),
        "mouthLayer": {"key": job["mouthAKey"], "weight": float(job["mouthAWeight"])},
        "tongueLayer": {
            "sourceKey": job["sabisiTongueSourceKey"],
            "vertexCount": int(len(tongue)),
            "coordinateSha256": COMMON.coordinate_sha256(donor_sabisi[tongue]),
            "method": "exact topology-identical source tongue layer; no pero-derived finished-expression reuse",
        },
        "f20OutputCoordinateSha256": COMMON.coordinate_sha256(target),
        "f20Spatial": spatial,
        "teethVertexCount": int(len(teeth)),
        "allOtherShapeKeysPreserved": True,
        "armature": rig_after,
        "outputBlend": str(output_path),
        "outputBlendSha256": sha256_file(output_path),
        "outputBytes": output_path.stat().st_size,
        "pendingGates": ["USER_BLENDER_VISUAL_ACCEPTANCE", "FRESH_SB3_IMPORT", "MAKER_RUNTIME"],
    }
    COMMON.write_json(report_path, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
