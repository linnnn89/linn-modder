"""Calibrate the true f20 recipe in 3D without reusing the old pero tongue."""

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
JOB_SCHEMA = "kkchara.headmod.h02-f20-spatial-job.v13"
REVISION = "F20_SABISI_ROOT_ANCHORED_TIP_FRAMED_V013"
STATUS = "CANDIDATE_H02_V013_F20_TRUE_RECIPE_SPATIALLY_CALIBRATED_READY_FOR_FORMAL_RENDER_NOT_USER_ACCEPTED_NOT_SB3_ACCEPTED"
TARGET_KEY = "kuti_face.f20_0"


def load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v013_common")
TONGUE = load_module(SCRIPT_DIRECTORY / "build_h02_tongue_space_v004.py", "h02_v013_tongue")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v013_base")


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
    job_path = Path(parse_args().job).resolve()
    job = COMMON.read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("revision") != REVISION:
        raise RuntimeError(f"Unexpected V013 job: {job.get('schema')} / {job.get('revision')}")
    source_path = Path(job["sourceBlend"]).resolve()
    output_path = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source_path):
        raise RuntimeError("V013 open blend mismatch")
    if output_path.exists() or report_path.exists():
        raise RuntimeError("Refusing to overwrite V013 output")
    if sha256_file(source_path) != job["sourceBlendSha256"]:
        raise RuntimeError("V013 source blend hash mismatch")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError("V013 face carrier is missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V013 armature is missing")
    rig_before = BASE.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V013 armature mismatch: {rig_before}")

    keys = face.data.shape_keys.key_blocks
    source_coordinates = {key.name: COMMON.key_coordinates(key) for key in keys}
    source_hashes = {name: COMMON.coordinate_sha256(values) for name, values in source_coordinates.items()}
    basis = source_coordinates["Basis"]
    mouth_a = source_coordinates[job["mouthAKey"]] - basis
    source_f20 = source_coordinates[TARGET_KEY]

    topology = TONGUE.tongue_topology(face, job["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V013 tongue is not one connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    if len(tongue) != int(job["expectedTongueVertices"]):
        raise RuntimeError(f"V013 unexpected tongue vertex count: {len(tongue)}")
    partition = TONGUE.tongue_axis_partition(basis, topology["vertices"], job)
    factors = np.asarray(partition["factors"], dtype=np.float64)
    tip_factors = np.power(factors, float(job["tipFalloffPower"]))
    teeth = np.unique(
        np.concatenate(
            [
                COMMON.material_vertices(face, job["lowerTeethMaterialName"]),
                COMMON.material_vertices(face, job["upperTeethMaterialName"]),
            ]
        )
    )

    target = basis + float(job["mouthAWeight"]) * mouth_a
    sabisi_delta = source_f20[tongue] - basis[tongue]
    target[tongue] = basis[tongue] + sabisi_delta * factors[:, None]
    target[tongue, 1] += float(job["tipForwardOffset"]) * tip_factors
    target[tongue, 2] += float(job["tipUpOffset"]) * tip_factors
    target[teeth] = source_f20[teeth]
    COMMON.set_key_coordinates(keys[TARGET_KEY], target)

    final_coordinates = {key.name: COMMON.key_coordinates(key) for key in keys}
    changed_others = [
        name
        for name in source_coordinates
        if name != TARGET_KEY and COMMON.coordinate_sha256(final_coordinates[name]) != source_hashes[name]
    ]
    if changed_others:
        raise RuntimeError(f"V013 changed unrelated Shape Keys: {changed_others}")
    if not np.allclose(final_coordinates[TARGET_KEY], target, rtol=0.0, atol=1e-7):
        raise RuntimeError("V013 f20 write-back mismatch")

    spatial = TONGUE.spatial_stats(basis, target, topology, partition)
    if spatial["rootMaxDelta"] > float(job["maxRootDelta"]):
        raise RuntimeError(f"V013 tongue root escaped Basis: {spatial['rootMaxDelta']}")
    for obj in bpy.data.objects:
        shape_keys = getattr(getattr(obj, "data", None), "shape_keys", None)
        if shape_keys is not None:
            for key in shape_keys.key_blocks:
                key.value = 0.0

    scene = bpy.context.scene
    scene["h02_tutorial_status"] = STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_f20_recipe_revision"] = REVISION
    scene["h02_f20_mouth_a_weight"] = float(job["mouthAWeight"])
    scene["h02_f20_tip_forward_offset"] = float(job["tipForwardOffset"])
    scene["h02_f20_tip_up_offset"] = float(job["tipUpOffset"])

    bpy.ops.wm.save_as_mainfile(filepath=str(output_path), compress=True, check_existing=False)
    rig_after = BASE.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("V013 changed the armature")
    payload = {
        "schema": "kkchara.headmod.h02-f20-spatial-build-report.v13",
        "status": STATUS,
        "qualification": "F20_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "revision": REVISION,
        "sourceBlend": str(source_path),
        "sourceBlendSha256": job["sourceBlendSha256"],
        "principle": "0.1*A plus true sabisi tongue source, then source-topology aperture and tip framing",
        "parameters": {
            "mouthAWeight": float(job["mouthAWeight"]),
            "tipForwardOffset": float(job["tipForwardOffset"]),
            "tipUpOffset": float(job["tipUpOffset"]),
            "tipFalloffPower": float(job["tipFalloffPower"]),
        },
        "f20OutputCoordinateSha256": COMMON.coordinate_sha256(target),
        "f20Spatial": spatial,
        "allOtherShapeKeysPreserved": True,
        "armature": rig_after,
        "outputBlend": str(output_path),
        "outputBlendSha256": sha256_file(output_path),
        "outputBytes": output_path.stat().st_size,
        "pendingGates": ["USER_BLENDER_VISUAL_ACCEPTANCE", "FRESH_SB3_IMPORT", "MAKER_RUNTIME"],
    }
    COMMON.write_json(report_path, payload)
    print(json.dumps({"status": STATUS, "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
