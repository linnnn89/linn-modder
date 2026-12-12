from __future__ import annotations

"""R006 evidence adapter for FBX-axis-neutral LOCAL_ROOT accessories.

The R005 evidence/state-group contract remains authoritative for clothing and
for all already-closed P3 domains.  R006 adds one closed authority for ordinary
LOCAL_ROOT accessories: the renderer host used by the staging copy must be the
inverse of the declared FBX axis conversion and the post-axis host must be
identity.  This prevents SB3's mesh-only replacement path from discarding a
residual X=-90 degree ImportedFrame transform.
"""

import json
import math
from pathlib import Path
from typing import Any, Mapping

import p3_fbx_v004_contract_r005 as r005


base = r005.base
LOCAL_ACCESSORY_ROUTES = frozenset(base.LOCAL_ACCESSORY_ROUTES)
ORIENTATION_SCHEMA_R006 = "kkchara.p3-local-accessory-fbx-axis-neutral-orientation.v1"
ORIENTATION_STATUS_R006 = "PASS_P3_LOCAL_ACCESSORY_FBX_AXIS_NEUTRAL_ORIENTATION_V004_R006"
DESIRED_REST_STATUS_R006 = "PASS_P3_LOCAL_ACCESSORY_POST_FBX_AXIS_DESIRED_REST_WORLD_V004_R006"
ORIENTATION_FILE_R006 = "local-accessory-fbx-axis-neutral-orientation-v004-r006.json"
EVIDENCE_STATUS_R006 = "PASS_P3_EXISTING_SLOT_EVIDENCE_CLOSED_R006"
REAL_EVIDENCE_MARKER_R006 = "PASS_P3_R006_EXISTING_EVIDENCE_VALIDATION"
MATRIX_TOLERANCE = 0.0005
GEOMETRY_TOLERANCE = 0.00005
EXPECTED_EXPORT_AXIS_MATRIX = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, -1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]
EXPECTED_AXIS_NEUTRAL_STAGING_HOST = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, -1.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


class _SlotEvidenceCompat(dict):
    """Expose the producer-derived frame root without rewriting legacy jobs.

    The released schema allowed ``frameHierarchyRoot`` to be absent; the
    exporter then records ``rootBone`` as that authority.  R005's evidence
    reader indexed the optional job field directly.  This view supplies the
    already-contracted value while leaving canonical job JSON/hashes intact.
    """

    def __getitem__(self, key: str) -> Any:
        if key == "frameHierarchyRoot" and key not in self:
            return super().__getitem__("rootBone")
        return super().__getitem__(key)


def _finite(value: Any, label: str) -> float:
    base._require(
        isinstance(value, (int, float)) and not isinstance(value, bool),
        f"{label} must be numeric",
    )
    result = float(value)
    base._require(math.isfinite(result), f"{label} must be finite")
    return result


def _matrix(value: Any, label: str) -> list[list[float]]:
    rows = base._array(value, label)
    base._require(len(rows) == 4, f"{label} must have four rows")
    result: list[list[float]] = []
    for row_index, row in enumerate(rows):
        values = base._array(row, f"{label}[{row_index}]")
        base._require(len(values) == 4, f"{label}[{row_index}] must have four values")
        result.append([
            _finite(item, f"{label}[{row_index}][{column_index}]")
            for column_index, item in enumerate(values)
        ])
    return result


def _multiply(left: list[list[float]], right: list[list[float]]) -> list[list[float]]:
    return [
        [sum(left[row][inner] * right[inner][column] for inner in range(4)) for column in range(4)]
        for row in range(4)
    ]


def _identity_delta(matrix: list[list[float]]) -> float:
    return max(
        abs(matrix[row][column] - (1.0 if row == column else 0.0))
        for row in range(4)
        for column in range(4)
    )


def _matrix_delta(left: list[list[float]], right: list[list[float]]) -> float:
    return max(
        abs(left[row][column] - right[row][column])
        for row in range(4)
        for column in range(4)
    )


def _flat_row_vector_identity_delta(value: Any, label: str) -> float:
    values = base._array(value, label)
    base._require(len(values) == 16, f"{label} must contain 16 values")
    expected = [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]
    return max(
        abs(_finite(item, f"{label}[{index}]") - expected[index])
        for index, item in enumerate(values)
    )


def _orientation_path(job: Mapping[str, Any], slot: Mapping[str, Any]) -> Path:
    return (
        Path(str(job["outputRoot"])).resolve()
        / str(slot["id"])
        / "evidence"
        / ORIENTATION_FILE_R006
    )


def _validate_orientation_authority(
    job: Mapping[str, Any], slot: Mapping[str, Any]
) -> dict[str, Any] | None:
    path = _orientation_path(job, slot)
    if slot["route"] not in LOCAL_ACCESSORY_ROUTES:
        base._require(not path.exists(), "non-local route has an R006 local-accessory orientation authority")
        return None

    base._require(path.is_file(), f"R006 local-accessory orientation authority is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    base._require(document.get("schema") == ORIENTATION_SCHEMA_R006, "R006 orientation schema mismatch")
    base._require(document.get("status") == ORIENTATION_STATUS_R006, "R006 orientation did not pass")
    base._require(document.get("release") == "KKCharaP3FbxExporterV004-R006", "R006 orientation release mismatch")
    base._require(document.get("jobContractSha256") == base.canonical_sha256(job), "R006 orientation job mismatch")
    base._require(document.get("slot") == slot["id"], "R006 orientation slot mismatch")
    base._require(document.get("route") == slot["route"], "R006 orientation route mismatch")
    base._require(document.get("policy") == "LOCAL_ROOT_FBX_AXIS_NEUTRAL_STAGING_HOST", "R006 orientation policy mismatch")
    base._require(document.get("axisForward") == "-Z", "R006 orientation forward axis mismatch")
    base._require(document.get("axisUp") == "Y", "R006 orientation up axis mismatch")
    base._require(document.get("bakeSpaceTransform") is False, "R006 orientation used bake-space compensation")
    for field in (
        "sourceObjectScaleMutated",
        "sourceFileMutationPerformed",
        "geometryWeightsBindposesMutated",
        "postFbxScaleCompensation",
        "clothingRouteChanged",
        "p5Allowed",
        "packageAllowed",
        "deployAllowed",
    ):
        base._require(document.get(field) is False, f"R006 orientation {field} must be false")

    renderers = base._array(document.get("renderers"), "R006 orientation.renderers")
    base._require(len(renderers) == int(document.get("rendererCount", -1)), "R006 renderer count mismatch")
    declared = {str(row["rendererId"]): row for row in slot["renderers"]}
    actual = {str(row.get("rendererId")): row for row in renderers}
    base._require(set(actual) == set(declared), "R006 orientation renderer closure mismatch")
    for renderer_id, row in actual.items():
        base._require(
            row.get("importedMeshName") == declared[renderer_id]["importedMeshName"],
            f"R006 imported mesh mismatch: {renderer_id}",
        )
        staging = _matrix(row.get("stagingHostMatrix"), f"R006.{renderer_id}.staging")
        axis = _matrix(row.get("exportAxisMatrix"), f"R006.{renderer_id}.axis")
        post = _matrix(row.get("postFbxAxisHostMatrix"), f"R006.{renderer_id}.post")
        base._require(
            _matrix_delta(axis, EXPECTED_EXPORT_AXIS_MATRIX) <= MATRIX_TOLERANCE,
            f"R006 FBX export axis matrix is not the contracted -Z/Y conversion: {renderer_id}",
        )
        base._require(
            _matrix_delta(staging, EXPECTED_AXIS_NEUTRAL_STAGING_HOST) <= MATRIX_TOLERANCE,
            f"R006 staging host is not the inverse contracted axis conversion: {renderer_id}",
        )
        calculated = _multiply(axis, staging)
        base._require(
            max(abs(calculated[r][c] - post[r][c]) for r in range(4) for c in range(4))
            <= MATRIX_TOLERANCE,
            f"R006 post-axis matrix is not axis times staging: {renderer_id}",
        )
        delta = _identity_delta(post)
        base._require(delta <= MATRIX_TOLERANCE, f"R006 post-axis host is not identity: {renderer_id}")
        base._require(
            abs(_finite(row.get("postFbxAxisHostIdentityMaxDelta"), "R006.identityDelta") - delta)
            <= MATRIX_TOLERANCE,
            f"R006 recorded identity delta mismatch: {renderer_id}",
        )
        base._require(
            _finite(row.get("sourceToPreparationWorldVertexMaxDelta"), "R006.vertexDelta")
            <= GEOMETRY_TOLERANCE,
            f"R006 world geometry drift: {renderer_id}",
        )
        base._require(
            _finite(row.get("sourceToPreparationWorldBoundsMaxDelta"), "R006.boundsDelta")
            <= GEOMETRY_TOLERANCE,
            f"R006 world bounds drift: {renderer_id}",
        )

    runtime_path = (
        Path(str(job["outputRoot"])).resolve()
        / str(slot["id"])
        / "evidence"
        / "runtime-parent-authority-v004.json"
    )
    base._require(runtime_path.is_file(), "R006 runtime-parent authority is missing")
    runtime = json.loads(runtime_path.read_text(encoding="utf-8-sig"))
    base._require(runtime.get("localAccessoryOrientationStatus") == ORIENTATION_STATUS_R006, "runtime orientation status mismatch")
    base._require(runtime.get("axisNeutralDesiredRestStatus") == DESIRED_REST_STATUS_R006, "runtime desired-rest status mismatch")
    base._require(Path(str(runtime.get("localAccessoryOrientationAuthority"))).resolve() == path, "runtime orientation path mismatch")
    base._require(runtime.get("localAccessoryOrientationAuthoritySha256") == base.sha256_file(path), "runtime orientation hash mismatch")
    runtime_rows = base._array(runtime.get("renderers"), "runtime.renderers")
    base._require(len(runtime_rows) == int(runtime.get("desiredRestRendererCount", -1)), "runtime desired-rest count mismatch")
    runtime_by_id = {str(row.get("rendererId")): row for row in runtime_rows}
    base._require(set(runtime_by_id) == set(declared), "runtime desired-rest renderer closure mismatch")
    for renderer_id, row in runtime_by_id.items():
        base._require(
            row.get("importedMeshName") == declared[renderer_id]["importedMeshName"],
            f"runtime imported mesh mismatch: {renderer_id}",
        )
        desired = _matrix(row.get("desiredRestWorldMatrixBlenderColumnVector"), "runtime.desiredRest")
        base._require(_identity_delta(desired) <= MATRIX_TOLERANCE, "runtime desired rest is not post-axis identity")
        base._require(
            _flat_row_vector_identity_delta(
                row.get("desiredRestWorldMatrixSb3RowVector"),
                f"runtime.{renderer_id}.desiredRestWorldMatrixSb3RowVector",
            )
            <= MATRIX_TOLERANCE,
            f"runtime SB3 desired rest is not post-axis identity: {renderer_id}",
        )

    return {
        "path": str(path),
        "sha256": base.sha256_file(path),
        "status": ORIENTATION_STATUS_R006,
        "postFbxAxisHostIdentity": True,
        "sourceObjectScaleMutated": False,
        "sourceFileMutationPerformed": False,
        "geometryWeightsBindposesMutated": False,
    }


def validate_existing_slot_evidence(
    job: Mapping[str, Any], slot: Mapping[str, Any]
) -> dict[str, Any]:
    compat_slot = _SlotEvidenceCompat(slot)
    predecessor = r005.validate_existing_slot_evidence(job, compat_slot)
    orientation = _validate_orientation_authority(job, compat_slot)
    result = dict(predecessor)
    result["status"] = EVIDENCE_STATUS_R006
    result["localAccessoryAxisNeutralOrientation"] = orientation
    return result


def validate_existing_job_evidence(job: Mapping[str, Any]) -> dict[str, Any]:
    base.validate_job(job, verify_files=True, require_output_absent=False)
    slots = [
        {"slot": slot["id"], **validate_existing_slot_evidence(job, slot)}
        for slot in job["slots"]
    ]
    return base._attach_contract_hash(
        {
            "schema": "kkchara.p3-existing-evidence-validation.v1",
            "status": REAL_EVIDENCE_MARKER_R006,
            "jobContractSha256": base.canonical_sha256(job),
            "slotCount": len(slots),
            "slots": slots,
            "p4Allowed": True,
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        }
    )


ContractError = r005.ContractError
build_batch_authority = r005.build_batch_authority
canonical_sha256 = r005.canonical_sha256
load_and_validate_job = r005.load_and_validate_job
sha256_file = r005.sha256_file
validate_batch_authority = r005.validate_batch_authority
validate_job = r005.validate_job
validate_state_groups = r005.validate_state_groups


__all__ = [
    "ContractError",
    "DESIRED_REST_STATUS_R006",
    "EVIDENCE_STATUS_R006",
    "ORIENTATION_FILE_R006",
    "ORIENTATION_SCHEMA_R006",
    "ORIENTATION_STATUS_R006",
    "REAL_EVIDENCE_MARKER_R006",
    "build_batch_authority",
    "canonical_sha256",
    "load_and_validate_job",
    "sha256_file",
    "validate_batch_authority",
    "validate_existing_job_evidence",
    "validate_existing_slot_evidence",
    "validate_job",
    "validate_state_groups",
]
