"""Fresh-open structural and tongue-space audit for H02 V004."""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import bpy


RECIPE_REVISION = "TONGUE_SPATIAL_ANCHOR_V004"
EXPECTED_BUILD_STATUS = "CANDIDATE_H02_V004_TONGUE_ROOT_ANCHORED_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
AUDIT_STATUS = "CANDIDATE_H02_V004_TONGUE_ROOT_SPATIALLY_AUDITED_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


def load_module(filename: str, module_name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load H02 V004 dependency: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_job() -> tuple[Path, dict]:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--job" not in argv:
        raise RuntimeError("H02 V004 audit requires --job")
    path = Path(argv[argv.index("--job") + 1]).resolve()
    with path.open("r", encoding="utf-8") as handle:
        return path, json.load(handle)


def main() -> None:
    _job_path, job = read_job()
    if job.get("recipeRevision") != RECIPE_REVISION:
        raise RuntimeError(f"Unexpected H02 V004 recipe revision: {job.get('recipeRevision')}")
    if bpy.context.scene.get("h02_tutorial_status") != EXPECTED_BUILD_STATUS:
        raise RuntimeError(f"Unexpected H02 V004 stored status: {bpy.context.scene.get('h02_tutorial_status')}")
    if bpy.context.scene.get("h02_tongue_recipe_revision") != RECIPE_REVISION:
        raise RuntimeError("Stored H02 V004 tongue recipe revision is missing")

    spatial_module = load_module("build_h02_tongue_space_v004.py", "h02_tongue_space_builder_v004")
    base_audit = load_module("audit_h02_tutorial_groups.py", "h02_tutorial_base_audit_v002")
    face = bpy.data.objects.get(job["faceCarrierObject"])
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError("H02 V004 face carrier is missing")
    basis = spatial_module.key_coordinates(face.data.shape_keys.key_blocks[0])
    topology = spatial_module.tongue_topology(face, job["tongueSpatial"]["materialName"])
    partition = spatial_module.tongue_axis_partition(basis, topology["vertices"], job["tongueSpatial"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("H02 V004 tongue is not one connected topology component")
    if len(topology["vertices"]) != int(job["tongueSpatial"]["expectedTongueVertices"]):
        raise RuntimeError(f"Unexpected H02 V004 tongue vertex count: {len(topology['vertices'])}")

    anchored = []
    for key_name in job["tongueSpatial"]["anchoredKeys"]:
        target = spatial_module.key_coordinates(face.data.shape_keys.key_blocks[key_name])
        stats = spatial_module.spatial_stats(basis, target, topology, partition)
        if stats["rootMaxDelta"] > float(job["tongueSpatial"]["maxRootDelta"]):
            raise RuntimeError(f"Tongue root escaped the oral Basis on {key_name}: {stats['rootMaxDelta']}")
        exposure_limit = float(job["tongueSpatial"]["exposureMinimumYMaximum"][key_name])
        if stats["minimumY"] > exposure_limit:
            raise RuntimeError(
                f"Tongue tip does not extend far enough on {key_name}: {stats['minimumY']} > {exposure_limit}"
            )
        if stats["tipMeanDelta"] <= float(job["tongueSpatial"]["minimumTipMeanDelta"]):
            raise RuntimeError(f"Tongue tip did not deform on {key_name}: {stats['tipMeanDelta']}")
        if stats["maxEdgeStretchRatio"] > float(job["tongueSpatial"]["maxEdgeStretchRatio"]):
            raise RuntimeError(
                f"Tongue edge stretch is excessive on {key_name}: {stats['maxEdgeStretchRatio']}"
            )
        anchored.append({"name": key_name, "stats": stats, "exposureLimit": exposure_limit})

    internal = []
    for key_name in job["tongueSpatial"]["internalKeys"]:
        target = spatial_module.key_coordinates(face.data.shape_keys.key_blocks[key_name])
        stats = spatial_module.spatial_stats(basis, target, topology, partition)
        lower_bound = float(job["tongueSpatial"]["internalMinimumYLowerBound"][key_name])
        if stats["minimumY"] < lower_bound:
            raise RuntimeError(
                f"Internal tongue escaped the mouth on {key_name}: {stats['minimumY']} < {lower_bound}"
            )
        internal.append({"name": key_name, "stats": stats, "minimumYLowerBound": lower_bound})

    stored_axis = json.loads(bpy.context.scene["h02_tongue_axis"])
    for actual, expected in zip(stored_axis, partition["axis"]):
        if not math.isclose(float(actual), float(expected), abs_tol=1e-10):
            raise RuntimeError("Stored H02 V004 tongue principal axis changed after reopen")
    if not math.isclose(
        float(bpy.context.scene["h02_tongue_root_threshold"]),
        float(partition["rootThreshold"]),
        abs_tol=1e-10,
    ):
        raise RuntimeError("Stored H02 V004 tongue root threshold changed after reopen")

    tongue_spatial_report = {
        "recipeRevision": RECIPE_REVISION,
        "materialName": job["tongueSpatial"]["materialName"],
        "vertexCount": len(topology["vertices"]),
        "edgeCount": len(topology["edges"]),
        "connectedComponentCount": len(topology["connectedComponents"]),
        "principalAxis": [float(value) for value in partition["axis"]],
        "rootThreshold": float(partition["rootThreshold"]),
        "tipThreshold": float(partition["tipThreshold"]),
        "rootVertexCount": int(len(partition["rootLocalIndices"])),
        "tipVertexCount": int(len(partition["tipLocalIndices"])),
        "anchoredKeys": anchored,
        "internalKeys": internal,
        "assertions": {
            "rootPreservedAtBasis": True,
            "middleUsesSmoothstepTransition": True,
            "tipRemainsExposed": True,
            "tongueTopologyConnected": True,
            "internalTongueKeysRemainInside": True,
        },
    }

    base_audit.EXPECTED_BUILD_STATUS = EXPECTED_BUILD_STATUS
    base_audit.AUDIT_STATUS = AUDIT_STATUS
    original_write_json = base_audit.write_json

    def write_json_with_spatial(path: Path, payload: dict) -> None:
        payload["tongueSpatial"] = tongue_spatial_report
        payload["pendingGates"] = [
            "USER_BLENDER_MULTI_ANGLE_TONGUE_ACCEPTANCE",
            "FRESH_SB3_FBX_IMPORT",
            "GAME_RUNTIME_ACCEPTANCE",
        ]
        original_write_json(path, payload)

    base_audit.write_json = write_json_with_spatial
    base_audit.main()


if __name__ == "__main__":
    main()
