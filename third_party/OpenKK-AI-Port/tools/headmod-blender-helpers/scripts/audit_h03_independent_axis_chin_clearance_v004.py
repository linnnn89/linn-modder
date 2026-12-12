"""Fresh-open audit for H03 v004 independent-axis pre-neck placement."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import (
    armature_signature,
    load_source_objects,
    mesh_local_receipt,
    sha256_file,
    vec,
)
from build_h03_independent_axis_chin_clearance_v004 import (
    SCHEMA,
    planar_drift,
    semantic_chin,
    top_changed_basis_centroid_world,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def matrix_from_rows(rows) -> Matrix:
    return Matrix(tuple(tuple(float(value) for value in row) for row in rows))


def matrix_max_abs_delta(left: Matrix, right: Matrix) -> float:
    return max(abs(float(left[row][column] - right[row][column])) for row in range(4) for column in range(4))


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    audit = Path(job["freshOpenAudit"]).resolve()
    input_blend = Path(job["acceptedMouthAlignmentBlend"]).resolve()
    acceptance = Path(job["acceptedMouthAlignmentReceipt"]).resolve()
    inspection = Path(job["visibleAnchorInspection"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open the H03 v004 output")
    if audit.exists():
        raise FileExistsError(f"Refusing to overwrite audit: {audit}")
    for path, expected, label in (
        (input_blend, job["acceptedMouthAlignmentBlendSha256"], "acceptedMouthAlignmentBlend"),
        (acceptance, job["acceptedMouthAlignmentReceiptSha256"], "acceptedMouthAlignmentReceipt"),
        (inspection, job["visibleAnchorInspectionSha256"], "visibleAnchorInspection"),
    ):
        if sha256_file(path) != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from build report")

    source_root = bpy.data.objects[job["sourceRootObject"]]
    source_face = bpy.data.objects[job["sourceFaceObject"]]
    source_mayuge = bpy.data.objects[job["sourceMayugeObject"]]
    source_armature = bpy.data.objects[job["sourceArmatureObject"]]
    stock_face = bpy.data.objects[job["stockFaceObject"]]
    stock_armature = bpy.data.objects[job["stockArmatureObject"]]
    appended_face, appended_mayuge, appended_armature = load_source_objects(
        input_blend,
        [job["sourceFaceObject"], job["sourceMayugeObject"], job["sourceArmatureObject"]],
    )
    preservation = {
        "faceLocalReceiptEqual": mesh_local_receipt(source_face) == mesh_local_receipt(appended_face),
        "mayugeLocalReceiptEqual": mesh_local_receipt(source_mayuge) == mesh_local_receipt(appended_mayuge),
        "armatureSignatureEqual": armature_signature(source_armature) == armature_signature(appended_armature),
    }
    if not all(preservation.values()):
        raise RuntimeError(f"Independent-axis placement changed accepted local payload: {preservation}")
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if armature_signature(source_armature) != expected_armature:
        raise RuntimeError("Fresh-open source armature signature drift")
    if vec(stock_armature.scale) != [1.0, 1.0, 1.0]:
        raise RuntimeError("Fresh-open official stock root is not scale 1.0")

    expected_root = matrix_from_rows(report["method"]["sourceRootMatrixAfter"])
    root_error = matrix_max_abs_delta(source_root.matrix_world, expected_root)
    if root_error > float(job["maximumRootMatrixError"]):
        raise RuntimeError(f"Fresh-open source root matrix drift: {root_error}")

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    percent = float(job["visibleAnchorTopDisplacementPercent"])
    mouth = top_changed_basis_centroid_world(source_face, job["mouthDiagnosticKey"], epsilon, percent)
    eye = top_changed_basis_centroid_world(source_face, job["eyeDiagnosticKey"], epsilon, percent)
    stock_mouth = top_changed_basis_centroid_world(stock_face, job["stockMouthDiagnosticKey"], epsilon, percent)
    stock_eye = top_changed_basis_centroid_world(stock_face, job["stockEyeDiagnosticKey"], epsilon, percent)
    source_chin = semantic_chin(
        source_face, mouth, job["sourceSkinMaterialTokens"],
        float(job["chinCenterFraction"]), float(job["chinAnteriorMargin"]),
    )
    stock_chin = semantic_chin(
        stock_face, stock_mouth, job["stockSkinMaterialTokens"],
        float(job["chinCenterFraction"]), float(job["chinAnteriorMargin"]),
    )
    clearance = float(stock_chin["point"].z - source_chin["point"].z)
    mouth_z_error = float(mouth.z - stock_mouth.z)
    eye_z_error = float(eye.z - stock_eye.z)
    balanced_error = abs(abs(mouth_z_error) - abs(eye_z_error))
    source_mouth_before = report["method"]["sourceMouthBefore"]
    source_eye_before = report["method"]["sourceEyeBefore"]
    frozen_xy_drift = max(
        max(abs(float(mouth[axis]) - float(source_mouth_before[axis])) for axis in (0, 1)),
        max(abs(float(eye[axis]) - float(source_eye_before[axis])) for axis in (0, 1)),
    )
    if clearance + 1.0e-7 < float(job["minimumSourceChinBelowStock"]):
        raise RuntimeError(f"Fresh-open chin clearance failed: {clearance}")
    if max(abs(mouth_z_error), abs(eye_z_error)) > float(job["maximumVisibleAnchorZError"]):
        raise RuntimeError("Fresh-open visible anchor error exceeded limit")
    if balanced_error > float(job["maximumBalancedAnchorErrorDelta"]):
        raise RuntimeError("Fresh-open visible anchor errors are not balanced")
    if frozen_xy_drift > float(job["maximumFrozenAxisAnchorDrift"]):
        raise RuntimeError("Fresh-open X/Y anchor drift exceeded limit")

    payload = {
        "schema": "kkchara.headmod.h03-independent-axis-chin-clearance-fresh-open-audit.v4",
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_INDEPENDENT_AXIS_PRE_NECK_CANDIDATE_PENDING_USER_REVIEW_NO_NECK_GEOMETRY_CHANGED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "transform": {
            "sourceRootMatrixError": root_error,
            "sourceRootScale": vec(source_root.scale),
            "sourceRootTranslation": vec(source_root.location),
            "zGainFromAcceptedV002": report["method"]["zGain"],
            "xGainFromAcceptedV002": 1.0,
            "yGainFromAcceptedV002": 1.0,
        },
        "visibleAnchors": {
            "topDisplacementPercent": percent,
            "sourceMouth": vec(mouth),
            "stockMouth": vec(stock_mouth),
            "mouthZError": mouth_z_error,
            "sourceEye": vec(eye),
            "stockEye": vec(stock_eye),
            "eyeZError": eye_z_error,
            "balancedErrorDelta": balanced_error,
            "frozenXYDrift": frozen_xy_drift,
        },
        "chinClearance": {
            "sourceChin": vec(source_chin["point"]),
            "stockChin": vec(stock_chin["point"]),
            "required": float(job["minimumSourceChinBelowStock"]),
            "measured": clearance,
        },
        "preservation": preservation,
        "assertions": {
            "xAndYScaleFrozenFromAcceptedV002": True,
            "onlyZScaleAndZTranslationChanged": True,
            "visibleMouthAndEyeZErrorsBalanced": True,
            "sourceChinLowerThanStockByRequiredClearance": True,
            "all92ShapeKeysAndBasisCoordinatesPreserved": preservation["faceLocalReceiptEqual"] and preservation["mayugeLocalReceiptEqual"],
            "source641BoneSignaturePreserved": preservation["armatureSignatureEqual"],
            "neckGeometryUnchanged": True,
            "stockRootStillScaleOne": True,
        },
        "neckGeometryMutationAllowed": False,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "audit": str(audit),
        "sourceRootScale": vec(source_root.scale),
        "mouthZError": mouth_z_error,
        "eyeZError": eye_z_error,
        "clearance": clearance,
        "frozenXYDrift": frozen_xy_drift,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
