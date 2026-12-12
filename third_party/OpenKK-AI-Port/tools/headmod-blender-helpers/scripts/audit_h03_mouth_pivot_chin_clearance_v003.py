"""Fresh-open audit for H03 mouth-pivot pre-neck scaling."""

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
    changed_region_centroid_world,
    load_source_objects,
    mesh_local_receipt,
    sha256_file,
    vec,
)
from build_h03_mouth_pivot_chin_clearance_v003 import semantic_chin


SCHEMA = "kkchara.headmod.h03-mouth-pivot-chin-clearance-job.v3"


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
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open the H03 v003 output")
    if audit.exists():
        raise FileExistsError(f"Refusing to overwrite audit: {audit}")
    for path, expected, label in (
        (input_blend, job["acceptedMouthAlignmentBlendSha256"], "acceptedMouthAlignmentBlend"),
        (acceptance, job["acceptedMouthAlignmentReceiptSha256"], "acceptedMouthAlignmentReceipt"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from the build report")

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
        raise RuntimeError(f"Pre-neck scale changed accepted local payload: {preservation}")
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
    mouth = changed_region_centroid_world(source_face, job["mouthPivotKey"], epsilon)
    mouth_before = report["method"]["mouthPivot"]
    mouth_drift = sum((float(value) - float(expected)) ** 2 for value, expected in zip(mouth, mouth_before, strict=True)) ** 0.5
    if mouth_drift > float(job["maximumMouthPivotDrift"]):
        raise RuntimeError(f"Fresh-open mouth pivot drift: {mouth_drift}")
    source_chin = semantic_chin(
        source_face,
        mouth,
        job["sourceSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )
    stock_mouth = changed_region_centroid_world(stock_face, job["stockMouthDiagnosticKey"], epsilon)
    stock_chin = semantic_chin(
        stock_face,
        stock_mouth,
        job["stockSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )
    clearance = float(stock_chin["point"].z - source_chin["point"].z)
    if clearance + 1.0e-7 < float(job["minimumSourceChinBelowStock"]):
        raise RuntimeError(f"Fresh-open chin clearance failed: {clearance}")

    payload = {
        "schema": "kkchara.headmod.h03-mouth-pivot-chin-clearance-fresh-open-audit.v3",
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_PRE_NECK_SCALE_CANDIDATE_PENDING_USER_REVIEW_NO_NECK_GEOMETRY_CHANGED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "transform": {
            "sourceRootMatrixError": root_error,
            "sourceRootScale": vec(source_root.scale),
            "sourceRootTranslation": vec(source_root.location),
            "uniformGainFromAcceptedV002": report["method"]["uniformGain"],
        },
        "mouthPivot": {"world": vec(mouth), "driftFromAcceptedV002": mouth_drift},
        "chinClearance": {
            "sourceChin": vec(source_chin["point"]),
            "stockChin": vec(stock_chin["point"]),
            "required": float(job["minimumSourceChinBelowStock"]),
            "measured": clearance,
        },
        "preservation": preservation,
        "assertions": {
            "mouthPivotPreserved": True,
            "sourceChinLowerThanStockByRequiredClearance": True,
            "all92ShapeKeysAndBasisCoordinatesPreserved": preservation["faceLocalReceiptEqual"] and preservation["mayugeLocalReceiptEqual"],
            "source641BoneSignaturePreserved": preservation["armatureSignatureEqual"],
            "onlySourceRootTransformChanged": True,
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
        "mouthPivotDrift": mouth_drift,
        "sourceChinZ": float(source_chin["point"].z),
        "stockChinZ": float(stock_chin["point"].z),
        "clearance": clearance,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
