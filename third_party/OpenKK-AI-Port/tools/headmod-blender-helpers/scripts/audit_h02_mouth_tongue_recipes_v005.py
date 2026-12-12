"""Fresh-open recipe and structure audit for the H02 V005 mouth/tongue candidate."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import bpy
import numpy as np


RECIPE_REVISION = "MOUTH_TONGUE_LAYERED_RECIPES_V005"
EXPECTED_BUILD_STATUS = "CANDIDATE_H02_V005_MOUTH_TONGUE_LAYERED_PENDING_FORMAL_RENDER_FRESH_OPEN_AUDIT_AND_USER_REVIEW"
AUDIT_STATUS = "CANDIDATE_H02_V005_MOUTH_TONGUE_LAYERED_FORMAL_RENDER_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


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


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("recipeRevision") != RECIPE_REVISION:
        raise RuntimeError(f"Unexpected V005 recipe revision: {job.get('recipeRevision')}")
    scene = bpy.context.scene
    if scene.get("h02_tutorial_status") != EXPECTED_BUILD_STATUS:
        raise RuntimeError(f"Unexpected V005 stored status: {scene.get('h02_tutorial_status')}")
    if scene.get("h02_mouth_tongue_recipe_revision") != RECIPE_REVISION:
        raise RuntimeError("V005 stored recipe revision is missing")

    builder = load_module("build_h02_mouth_tongue_recipes_v005.py", "h02_v005_builder_helpers")
    tongue_helpers = load_module("build_h02_tongue_space_v004.py", "h02_v005_tongue_helpers")
    base_audit = load_module("audit_h02_tutorial_groups.py", "h02_v005_base_audit")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    if face is None or face.type != "MESH" or face.data.shape_keys is None:
        raise RuntimeError("V005 face carrier is missing after fresh open")
    source_path = Path(job["sourceCandidateBlend"]).resolve()
    with bpy.data.libraries.load(str(source_path), link=False) as (data_from, data_to):
        if job["faceCarrierObject"] not in data_from.objects:
            raise RuntimeError("Pinned v004 source face carrier is missing")
        data_to.objects = [job["faceCarrierObject"]]
    source_face = data_to.objects[0]
    if source_face is None or source_face.data.shape_keys is None:
        raise RuntimeError("Unable to load pinned v004 source face carrier")

    targets, recipe_report = builder.derive_targets(
        source_face,
        tongue_helpers,
        job["mouthTongueRecipe"],
    )
    source_keys = source_face.data.shape_keys.key_blocks
    current_keys = face.data.shape_keys.key_blocks
    source_names = [key.name for key in source_keys]
    current_names = [key.name for key in current_keys]
    if current_names != source_names:
        raise RuntimeError("V005 fresh-open Shape Key names/order differ from v004 source")

    comparisons = []
    for name in builder.RELATED_KEYS:
        actual = builder.key_coordinates(current_keys[name])
        expected = targets[name]
        difference = np.linalg.norm(actual - expected, axis=1)
        maximum = float(difference.max())
        if maximum > 1e-7:
            raise RuntimeError(f"V005 recipe mismatch after fresh open on {name}: {maximum}")
        comparisons.append({
            "name": name,
            "maximumRecipeCoordinateError": maximum,
            "coordinateSha256": builder.coordinate_sha256(actual),
        })

    unrelated = [name for name in current_names if name not in builder.RELATED_KEYS]
    changed_unrelated = []
    for name in unrelated:
        source_hash = builder.coordinate_sha256(builder.key_coordinates(source_keys[name]))
        current_hash = builder.coordinate_sha256(builder.key_coordinates(current_keys[name]))
        if source_hash != current_hash:
            changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V005 changed unrelated Shape Keys after fresh open: {changed_unrelated}")

    basis = builder.key_coordinates(current_keys[0])
    topology = tongue_helpers.tongue_topology(face, job["mouthTongueRecipe"]["tongueMaterialName"])
    partition = tongue_helpers.tongue_axis_partition(basis, topology["vertices"], job["mouthTongueRecipe"])
    tongue_reports = []
    for name in builder.RELATED_KEYS:
        stats = tongue_helpers.spatial_stats(
            basis,
            builder.key_coordinates(current_keys[name]),
            topology,
            partition,
        )
        if name in {"kuti_face.f20_0", "kuti_face.f24_optongue_op_0"}:
            if stats["rootMaxDelta"] > float(job["mouthTongueRecipe"]["maxRootDelta"]):
                raise RuntimeError(f"V005 exposed tongue root escaped Basis on {name}: {stats['rootMaxDelta']}")
        if name in {"kuti_face.f21_lick_op_0", "kuti_face.f22_suck_op_0", "kuti_face.f23_kiss_0"}:
            if stats["minimumY"] < float(job["mouthTongueRecipe"]["internalTongueMinimumYLowerBound"]):
                raise RuntimeError(f"V005 internal tongue escaped the mouth on {name}: {stats['minimumY']}")
        tongue_reports.append({"name": name, "stats": stats})

    formal_render_report = Path(job["candidateFormalRenderReport"]).resolve()
    if not formal_render_report.is_file():
        raise RuntimeError(f"V005 candidate formal-render report is missing: {formal_render_report}")
    rendered = read_json(formal_render_report)
    if rendered.get("keys") != builder.RELATED_KEYS or len(rendered.get("renders", [])) != 12:
        raise RuntimeError("V005 candidate formal-render report does not cover all six keys front/profile")

    v005_report = {
        "recipeRevision": RECIPE_REVISION,
        "relatedKeys": builder.RELATED_KEYS,
        "recipe": recipe_report,
        "comparisons": comparisons,
        "unrelatedShapeKeyCount": len(unrelated),
        "unrelatedShapeKeysPreserved": True,
        "tongueTopology": {
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
        },
        "tongueSpatial": tongue_reports,
        "formalRenderReport": str(formal_render_report),
        "assertions": {
            "workbookLayeredRecipesReconstructed": True,
            "mouthAndTongueLayersSeparated": True,
            "exposedTongueRootsAnchored": True,
            "internalTongueKeysRemainInternal": True,
            "allOtherShapeKeysPreserved": True,
            "frontAndProfileFormalCandidateRendersPresent": True,
        },
    }

    base_audit.EXPECTED_BUILD_STATUS = EXPECTED_BUILD_STATUS
    base_audit.AUDIT_STATUS = AUDIT_STATUS
    original_write_json = base_audit.write_json

    def write_json_with_v005(path: Path, payload: dict) -> None:
        payload["mouthTongueV005"] = v005_report
        payload["pendingGates"] = [
            "USER_BLENDER_FORMAL_FRONT_PROFILE_ACCEPTANCE",
            "FRESH_SB3_FBX_IMPORT",
            "GAME_RUNTIME_ACCEPTANCE",
        ]
        original_write_json(path, payload)

    base_audit.write_json = write_json_with_v005
    base_audit.main()


if __name__ == "__main__":
    main()
