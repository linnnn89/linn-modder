from __future__ import annotations

"""R006 LOCAL_ROOT FBX-axis-neutral orientation overlay.

R003/R005 intentionally put ordinary-accessory renderer hosts at Blender
identity.  Blender's ``-Z forward / Y up`` FBX boundary serialises that host as
an X=-90 degree FBX node.  SB3Utility keeps the node matrix separate from the
raw WorkspaceMesh, while the accessory P4 mesh replacement consumes only the
WorkspaceMesh.  The result is a correctly placed renderer frame containing
geometry which lies down by 90 degrees.

R006 changes only the in-memory export-preparation copy for LOCAL_ROOT routes.
The renderer host is set to the inverse of Blender's declared FBX axis matrix;
the existing matrix-safe canonicalisation bakes the inverse change into copied
mesh data and therefore preserves accepted world geometry.  Frozen source
objects, scale, weights and bindposes are not edited.  Clothing and
ACCESSORY_CLOTHES retain the immutable predecessor behaviour.
"""

import json
import sys
from pathlib import Path

from bpy_extras.io_utils import axis_conversion
from mathutils import Matrix


TOOL_ROOT = Path(__file__).resolve().parent
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

import export_p3_fbx_v004_r003 as r003


evidence_core = r003.evidence_core
LOCAL_ACCESSORY_ROUTES = {
    "ACCESSORY_STATIC",
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
}
ORIENTATION_STATUS_R006 = "PASS_P3_LOCAL_ACCESSORY_FBX_AXIS_NEUTRAL_ORIENTATION_V004_R006"
DESIRED_REST_STATUS_R006 = (
    "PASS_P3_LOCAL_ACCESSORY_POST_FBX_AXIS_DESIRED_REST_WORLD_V004_R006"
)
ORIENTATION_SCHEMA_R006 = "kkchara.p3-local-accessory-fbx-axis-neutral-orientation.v1"
ORIENTATION_FILE_R006 = "local-accessory-fbx-axis-neutral-orientation-v004-r006.json"
MATRIX_CONVERSION_R006 = (
    "BLENDER_EXPORT_AXIS_MATRIX_TIMES_AXIS_NEUTRAL_STAGING_HOST_"
    "THEN_TRANSPOSE_TO_SB3_SLIMDX_ROW_VECTOR_WORLD"
)


def _matrix_rows(matrix: Matrix) -> list[list[float]]:
    return [[float(matrix[row][column]) for column in range(4)] for row in range(4)]


def _matrix_delta(left: Matrix, right: Matrix) -> float:
    return max(
        abs(float(left[row][column]) - float(right[row][column]))
        for row in range(4)
        for column in range(4)
    )


def _export_axis_matrix(job) -> Matrix:
    settings = job["export"]
    r003.r002.require(settings["axisForward"] == "-Z", "R006 requires the contracted -Z FBX forward axis")
    r003.r002.require(settings["axisUp"] == "Y", "R006 requires the contracted Y FBX up axis")
    r003.r002.require(settings["bakeSpaceTransform"] is False, "R006 forbids bake-space compensation")
    return axis_conversion(
        to_forward=settings["axisForward"],
        to_up=settings["axisUp"],
    ).to_4x4()


def _axis_neutral_host() -> Matrix:
    # This is derived from the declared exporter basis.  It is deliberately not
    # a project-specific Euler correction and it never touches the frozen source.
    return axis_conversion(to_forward="-Z", to_up="Y").to_4x4().inverted()


_predecessor_canonical_renderer_world_matrix = (
    evidence_core.legacy.canonical_renderer_world_matrix
)


def _canonical_renderer_world_matrix_r006(slot, rig):
    if slot.get("route") in LOCAL_ACCESSORY_ROUTES:
        target = _axis_neutral_host()
        scale = target.to_scale()
        r003.r002.require(
            max(abs(abs(float(value)) - 1.0) for value in scale)
            <= evidence_core.legacy.GEOMETRY_TOLERANCE,
            "R006 axis-neutral accessory host is not unit scale",
        )
        return target
    return _predecessor_canonical_renderer_world_matrix(slot, rig)


def _orientation_path(job, slot) -> Path:
    return evidence_core.paths_for(job, slot)["root"] / "evidence" / ORIENTATION_FILE_R006


def _replace_json(path: Path, payload: dict) -> None:
    replacement = path.with_name(path.name + ".r006.tmp")
    r003.r002.require(not replacement.exists(), f"fail-if-exists: {replacement}")
    evidence_core.write_json(replacement, payload)
    replacement.replace(path)


def _export_r006(job, slot):
    r003._export_r003(job, slot)
    if slot.get("route") not in LOCAL_ACCESSORY_ROUTES:
        return

    paths = evidence_core.paths_for(job, slot)
    runtime_path = paths["runtimeParent"]
    scale_path = paths["scaleBoneAudit"]
    r003.r002.require(runtime_path.is_file(), "R006 LOCAL_ROOT runtime authority is missing")
    r003.r002.require(scale_path.is_file(), "R006 LOCAL_ROOT scale audit is missing")
    runtime = json.loads(runtime_path.read_text(encoding="utf-8-sig"))
    scale = json.loads(scale_path.read_text(encoding="utf-8-sig"))
    audit_by_mesh = {
        str(row["importedMeshName"]): row for row in scale["rendererContracts"]
    }
    axis_matrix = _export_axis_matrix(job)
    neutral_host = axis_matrix.inverted()
    identity = Matrix.Identity(4)
    renderer_rows = []
    orientation_rows = []
    for row in runtime["renderers"]:
        imported_name = str(row["importedMeshName"])
        r003.r002.require(imported_name in audit_by_mesh, f"R006 scale audit lacks {imported_name}")
        staging = Matrix(audit_by_mesh[imported_name]["worldMatrix"])
        staging_delta = _matrix_delta(staging, neutral_host)
        r003.r002.require(
            staging_delta <= evidence_core.MATRIX_TOLERANCE,
            f"R006 LOCAL_ROOT staging host is not the FBX-axis-neutral host: {imported_name} delta={staging_delta}",
        )
        post_axis = axis_matrix @ staging
        post_axis_delta = _matrix_delta(post_axis, identity)
        r003.r002.require(
            post_axis_delta <= evidence_core.MATRIX_TOLERANCE,
            f"R006 LOCAL_ROOT post-axis mesh host is not identity: {imported_name} delta={post_axis_delta}",
        )
        updated = dict(row)
        updated["axisNeutralStagingHostWorldMatrixBlenderColumnVector"] = _matrix_rows(staging)
        updated["fbxExportAxisMatrixBlenderColumnVector"] = _matrix_rows(axis_matrix)
        updated["desiredRestWorldMatrixBlenderColumnVector"] = _matrix_rows(post_axis)
        updated["desiredRestWorldMatrixSb3RowVector"] = [
            float(post_axis[column][row_index])
            for row_index in range(4)
            for column in range(4)
        ]
        updated["postFbxAxisHostIdentityMaxDelta"] = post_axis_delta
        renderer_rows.append(updated)
        orientation_rows.append(
            {
                "rendererId": updated["rendererId"],
                "importedMeshName": imported_name,
                "stagingHostMatrix": _matrix_rows(staging),
                "exportAxisMatrix": _matrix_rows(axis_matrix),
                "postFbxAxisHostMatrix": _matrix_rows(post_axis),
                "postFbxAxisHostIdentityMaxDelta": post_axis_delta,
                "sourceToPreparationWorldVertexMaxDelta": float(
                    audit_by_mesh[imported_name]["sourceToPreparationWorldVertexMaxDelta"]
                ),
                "sourceToPreparationWorldBoundsMaxDelta": float(
                    audit_by_mesh[imported_name]["sourceToPreparationWorldBoundsMaxDelta"]
                ),
            }
        )

    runtime.update(
        {
            # Preserve the established desired-rest interface token so the
            # evidence-closure/state-group layer does not need a semantic-free
            # schema bump.  R006's stricter post-axis result is separately
            # pinned below and by the orientation authority.
            "desiredRestStatus": r003.DESIRED_REST_STATUS_R003,
            "axisNeutralDesiredRestStatus": DESIRED_REST_STATUS_R006,
            "desiredRestWorldMatrixAuthority": (
                "POST_FBX_EXPORT_AXIS_RENDERER_HOST_PRESERVES_P3_ACCEPTED_WORLD_GEOMETRY"
            ),
            "desiredRestMatrixConversion": MATRIX_CONVERSION_R006,
            "desiredRestRenderersFingerprint": evidence_core.canonical_sha256(renderer_rows),
            "renderers": renderer_rows,
            "localAccessoryOrientationStatus": ORIENTATION_STATUS_R006,
            "localAccessoryOrientationAuthority": str(_orientation_path(job, slot)),
            "sourceObjectScaleMutated": False,
            "geometryWeightsBindposesMutated": False,
            "producer": str(Path(__file__).resolve()),
            "producerSha256": evidence_core.sha256_file(Path(__file__).resolve()),
        }
    )

    orientation = {
        "schema": ORIENTATION_SCHEMA_R006,
        "status": ORIENTATION_STATUS_R006,
        "release": "KKCharaP3FbxExporterV004-R006",
        "jobContractSha256": evidence_core.canonical_sha256(job),
        "slot": slot["id"],
        "route": slot["route"],
        "policy": "LOCAL_ROOT_FBX_AXIS_NEUTRAL_STAGING_HOST",
        "axisForward": job["export"]["axisForward"],
        "axisUp": job["export"]["axisUp"],
        "bakeSpaceTransform": False,
        "rendererCount": len(orientation_rows),
        "renderers": orientation_rows,
        "sourceObjectScaleMutated": False,
        "sourceFileMutationPerformed": False,
        "geometryWeightsBindposesMutated": False,
        "postFbxScaleCompensation": False,
        "clothingRouteChanged": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
        "producer": str(Path(__file__).resolve()),
        "producerSha256": evidence_core.sha256_file(Path(__file__).resolve()),
    }
    evidence_core.write_json(_orientation_path(job, slot), orientation)
    runtime["localAccessoryOrientationAuthoritySha256"] = evidence_core.sha256_file(
        _orientation_path(job, slot)
    )
    _replace_json(runtime_path, runtime)


def main():
    evidence_core.read_job = r003._read_job_r003
    evidence_core._find_source_anchor = r003._find_source_placement_authority
    evidence_core.legacy.canonical_renderer_world_matrix = (
        _canonical_renderer_world_matrix_r006
    )
    evidence_core.export = _export_r006
    return r003.r002.main()


if __name__ == "__main__":
    raise SystemExit(main())
