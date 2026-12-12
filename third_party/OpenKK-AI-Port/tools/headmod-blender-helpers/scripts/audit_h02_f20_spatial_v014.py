"""Fresh-open audit for the V014 f20 true-recipe spatial correction."""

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
JOB_SCHEMA = "kkchara.headmod.h02-f20-spatial-job.v14"
REVISION = "F20_SABISI_ROOT_ANCHORED_LEVEL_TIP_V014"
AUDIT_STATUS = "CANDIDATE_H02_V014_F20_TRUE_RECIPE_FRESH_OPEN_AUDITED_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"
TARGET_KEY = "kuti_face.f20_0"


def load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = load_module(SCRIPT_DIRECTORY / "build_h02_mouth_tongue_spatial_v006.py", "h02_v014_audit_common")
TONGUE = load_module(SCRIPT_DIRECTORY / "build_h02_tongue_space_v004.py", "h02_v014_audit_tongue")
BASE = load_module(SCRIPT_DIRECTORY / "build_h02_tutorial_groups.py", "h02_v014_audit_base")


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
        raise RuntimeError(f"Unexpected V014 audit job: {job.get('schema')} / {job.get('revision')}")
    source_path = Path(job["sourceBlend"]).resolve()
    output_path = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    render_report_path = Path(job["candidateFormalRenderReport"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output_path):
        raise RuntimeError(f"V014 audit opened wrong blend: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite V014 fresh-open audit: {audit_path}")
    if sha256_file(source_path) != job["sourceBlendSha256"]:
        raise RuntimeError("V014 audit source hash mismatch")
    build_report = COMMON.read_json(report_path)
    output_sha256 = sha256_file(output_path)
    if build_report.get("outputBlendSha256") != output_sha256:
        raise RuntimeError("V014 build report/output hash mismatch")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError("V014 audited face carrier is missing")
    if mayuge is None or mayuge.type != "MESH" or mayuge.data.shape_keys is None:
        raise RuntimeError("V014 audited mayuge carrier is missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V014 audited armature is missing")
    rig = BASE.armature_signature(armature)
    if rig["boneCount"] != 641 or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V014 audited armature mismatch: {rig}")

    final_coordinates = {key.name: COMMON.key_coordinates(key) for key in face.data.shape_keys.key_blocks}
    with bpy.data.libraries.load(str(source_path), link=False) as (data_from, data_to):
        if job["faceCarrierObject"] not in data_from.objects:
            raise RuntimeError("V014 source face carrier is missing")
        data_to.objects = [job["faceCarrierObject"]]
    source_face = data_to.objects[0]
    if source_face is None or source_face.data.shape_keys is None:
        raise RuntimeError("V014 loaded source face is invalid")
    source_coordinates = {
        key.name: COMMON.key_coordinates(key) for key in source_face.data.shape_keys.key_blocks
    }
    if list(source_coordinates) != list(final_coordinates):
        raise RuntimeError("V014 source/final Shape Key order changed")

    basis = source_coordinates["Basis"]
    mouth_a = source_coordinates[job["mouthAKey"]] - basis
    source_f20 = source_coordinates[TARGET_KEY]
    topology = TONGUE.tongue_topology(face, job["tongueMaterialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V014 fresh-open tongue is not one connected component")
    tongue = np.asarray(topology["vertices"], dtype=np.int64)
    if len(tongue) != int(job["expectedTongueVertices"]):
        raise RuntimeError("V014 fresh-open tongue vertex count mismatch")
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
    expected = basis + float(job["mouthAWeight"]) * mouth_a
    sabisi_delta = source_f20[tongue] - basis[tongue]
    expected[tongue] = basis[tongue] + sabisi_delta * factors[:, None]
    expected[tongue, 1] += float(job["tipForwardOffset"]) * tip_factors
    expected[tongue, 2] += float(job["tipUpOffset"]) * tip_factors
    expected[teeth] = source_f20[teeth]
    maximum_recompute_error = float(np.max(np.linalg.norm(final_coordinates[TARGET_KEY] - expected, axis=1)))
    if maximum_recompute_error > 1e-7:
        raise RuntimeError(f"V014 f20 recomputation mismatch: {maximum_recompute_error}")

    changed_others = [
        name
        for name in source_coordinates
        if name != TARGET_KEY
        and COMMON.coordinate_sha256(source_coordinates[name]) != COMMON.coordinate_sha256(final_coordinates[name])
    ]
    if changed_others:
        raise RuntimeError(f"V014 changed unrelated Shape Keys: {changed_others}")
    spatial = TONGUE.spatial_stats(basis, final_coordinates[TARGET_KEY], topology, partition)
    if spatial["rootMaxDelta"] > float(job["maxRootDelta"]):
        raise RuntimeError(f"V014 fresh-open tongue root escaped Basis: {spatial['rootMaxDelta']}")

    group_counts = {
        "eye_face": sum(name.startswith("eye_face.") for name in final_coordinates),
        "kuti_face": sum(name.startswith("kuti_face.") for name in final_coordinates),
        "mayuge": sum(
            key.name.startswith("mayuge.") for key in mayuge.data.shape_keys.key_blocks if key.name != "Basis"
        ),
    }
    game_shape_key_count = sum(group_counts.values())
    if group_counts != job["expectedGroupCounts"] or game_shape_key_count != int(job["expectedGameShapeKeyCount"]):
        raise RuntimeError(f"V014 group/count mismatch: {group_counts} / {game_shape_key_count}")
    nonzero_saved_values = [
        key.name
        for obj in (face, mayuge)
        for key in obj.data.shape_keys.key_blocks
        if abs(float(key.value)) > 1e-8
    ]
    if nonzero_saved_values:
        raise RuntimeError(f"V014 non-neutral saved Shape Key values: {nonzero_saved_values}")

    render_report = COMMON.read_json(render_report_path)
    renders = render_report.get("renders", [])
    missing_renders = [item.get("path") for item in renders if not Path(item.get("path", "")).is_file()]
    if len(renders) != 12 or missing_renders:
        raise RuntimeError(f"V014 formal render evidence incomplete: {len(renders)} / {missing_renders}")
    bpy.data.objects.remove(source_face, do_unlink=True)

    payload = {
        "schema": "kkchara.headmod.h02-f20-spatial-fresh-open-audit.v14",
        "status": AUDIT_STATUS,
        "qualification": "F20_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "revision": REVISION,
        "outputBlend": str(output_path),
        "outputBlendSha256": output_sha256,
        "assertions": {
            "f20RecomputedExactly": True,
            "allOtherShapeKeysPreserved": True,
            "trueSabisiRecipeSourceRetained": True,
            "posteriorTongueRootAnchoredAtBasis": True,
            "frontAndProfileFormalRendersPresent": True,
            "threeGroupsAnd92GameKeysPresent": True,
            "armatureSignaturePreserved": True,
        },
        "maximumF20RecomputeError": maximum_recompute_error,
        "f20CoordinateSha256": COMMON.coordinate_sha256(final_coordinates[TARGET_KEY]),
        "f20Spatial": spatial,
        "tongueTopology": {
            "vertexCount": int(len(tongue)),
            "edgeCount": int(len(topology["edges"])),
            "connectedComponentCount": int(len(topology["connectedComponents"])),
        },
        "unrelatedShapeKeyCount": len(source_coordinates) - 1,
        "unrelatedShapeKeysPreserved": True,
        "gameShapeKeyCount": game_shape_key_count,
        "groupCounts": group_counts,
        "armature": rig,
        "formalRenders": {"candidateCount": len(renders), "report": str(render_report_path)},
        "pendingGates": ["USER_BLENDER_VISUAL_ACCEPTANCE", "FRESH_SB3_IMPORT", "MAKER_RUNTIME"],
    }
    COMMON.write_json(audit_path, payload)
    print(json.dumps({"status": AUDIT_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
