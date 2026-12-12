"""Build H03 v004 with independent-axis scaling and visible anchor constraints.

The accepted H03 v002 placement is the immutable input.  X and Y are frozen.
Only world Z scale plus Z translation may change, and the scale is solved so
the visible mouth and eyelid anchor errors against the official head are equal
and opposite while the source chin clears the official chin.

No neck vertices are selected, deleted, joined, or otherwise edited here.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from build_h03_mouth_pivot_chin_clearance_v003 import semantic_chin
from build_h03_stock_template_alignment_v001 import (
    armature_signature,
    mat,
    object_mesh_receipt,
    sha256_file,
    vec,
)


SCHEMA = "kkchara.headmod.h03-independent-axis-chin-clearance-job.v4"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def top_changed_basis_centroid_world(obj, key_name: str, epsilon: float, percent: float) -> Vector:
    keys = obj.data.shape_keys.key_blocks
    basis = keys["Basis"]
    key = keys[key_name]
    rows = []
    for base, target in zip(basis.data, key.data, strict=True):
        magnitude = float((target.co - base.co).length)
        if magnitude > epsilon:
            rows.append((magnitude, obj.matrix_world @ base.co))
    if not rows:
        raise RuntimeError(f"Shape Key has no changed vertices: {obj.name}/{key_name}")
    rows.sort(key=lambda row: row[0], reverse=True)
    count = max(1, int(math.ceil(len(rows) * percent / 100.0)))
    return sum((point for _, point in rows[:count]), Vector()) / count


def axis_scale_matrix(z_gain: float) -> Matrix:
    return Matrix.Diagonal((1.0, 1.0, z_gain, 1.0))


def translation_matrix(z_offset: float) -> Matrix:
    return Matrix.Translation(Vector((0.0, 0.0, z_offset)))


def planar_drift(before: Vector, after: Vector) -> float:
    return max(abs(float(after.x - before.x)), abs(float(after.y - before.y)))


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")

    source_blend = Path(job["acceptedMouthAlignmentBlend"]).resolve()
    acceptance = Path(job["acceptedMouthAlignmentReceipt"]).resolve()
    inspection = Path(job["visibleAnchorInspection"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != source_blend:
        raise RuntimeError("Builder did not open the accepted H03 v002 Blend")
    for path, expected, label in (
        (source_blend, job["acceptedMouthAlignmentBlendSha256"], "acceptedMouthAlignmentBlend"),
        (acceptance, job["acceptedMouthAlignmentReceiptSha256"], "acceptedMouthAlignmentReceipt"),
        (inspection, job["visibleAnchorInspectionSha256"], "visibleAnchorInspection"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    if output.exists() or report.exists():
        raise FileExistsError("Refusing to overwrite H03 v004 output or report")

    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    stock_face = bpy.data.objects.get(job["stockFaceObject"])
    stock_armature = bpy.data.objects.get(job["stockArmatureObject"])
    if any(obj is None for obj in (source_root, source_face, source_mayuge, source_armature, stock_face, stock_armature)):
        raise RuntimeError("Required H03 objects are missing")
    if vec(stock_armature.scale) != [1.0, 1.0, 1.0]:
        raise RuntimeError("Official stock root is no longer normalized to 1.0")

    face_receipt = object_mesh_receipt(source_face)
    mayuge_receipt = object_mesh_receipt(source_mayuge)
    armature_receipt = armature_signature(source_armature)
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if armature_receipt != expected_armature:
        raise RuntimeError(f"Accepted source armature signature drift: {armature_receipt}")

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    anchor_percent = float(job["visibleAnchorTopDisplacementPercent"])
    source_mouth_before = top_changed_basis_centroid_world(
        source_face, job["mouthDiagnosticKey"], epsilon, anchor_percent
    )
    source_eye_before = top_changed_basis_centroid_world(
        source_face, job["eyeDiagnosticKey"], epsilon, anchor_percent
    )
    stock_mouth = top_changed_basis_centroid_world(
        stock_face, job["stockMouthDiagnosticKey"], epsilon, anchor_percent
    )
    stock_eye = top_changed_basis_centroid_world(
        stock_face, job["stockEyeDiagnosticKey"], epsilon, anchor_percent
    )
    source_chin_before = semantic_chin(
        source_face,
        source_mouth_before,
        job["sourceSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )
    stock_chin = semantic_chin(
        stock_face,
        stock_mouth,
        job["stockSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )

    target_clearance = float(job["minimumSourceChinBelowStock"])
    target_chin_z = float(stock_chin["point"].z - target_clearance)
    denominator = float(source_mouth_before.z + source_eye_before.z - 2.0 * source_chin_before["point"].z)
    if denominator <= 1.0e-8:
        raise RuntimeError("Source visible-anchor span above the chin is degenerate")
    z_gain = float((stock_mouth.z + stock_eye.z - 2.0 * target_chin_z) / denominator)
    gain_min, gain_max = [float(value) for value in job["allowedZGainRange"]]
    if not gain_min <= z_gain <= gain_max:
        raise RuntimeError(f"Solved Z gain is outside the allowed range: {z_gain}")
    z_offset = float(target_chin_z - z_gain * source_chin_before["point"].z)

    root_before = source_root.matrix_world.copy()
    root_scale_before = vec(source_root.scale)
    source_root.matrix_world = translation_matrix(z_offset) @ axis_scale_matrix(z_gain) @ root_before
    bpy.context.view_layer.update()

    source_mouth_after = top_changed_basis_centroid_world(
        source_face, job["mouthDiagnosticKey"], epsilon, anchor_percent
    )
    source_eye_after = top_changed_basis_centroid_world(
        source_face, job["eyeDiagnosticKey"], epsilon, anchor_percent
    )
    source_chin_after = semantic_chin(
        source_face,
        source_mouth_after,
        job["sourceSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )
    clearance = float(stock_chin["point"].z - source_chin_after["point"].z)
    mouth_z_error = float(source_mouth_after.z - stock_mouth.z)
    eye_z_error = float(source_eye_after.z - stock_eye.z)
    balanced_error = abs(abs(mouth_z_error) - abs(eye_z_error))
    frozen_axis_drift = max(
        planar_drift(source_mouth_before, source_mouth_after),
        planar_drift(source_eye_before, source_eye_after),
    )
    if clearance + 1.0e-7 < target_clearance:
        raise RuntimeError(f"Source chin did not clear the stock chin: {clearance}")
    if max(abs(mouth_z_error), abs(eye_z_error)) > float(job["maximumVisibleAnchorZError"]):
        raise RuntimeError(f"Visible anchor error exceeded limit: mouth={mouth_z_error}, eye={eye_z_error}")
    if balanced_error > float(job["maximumBalancedAnchorErrorDelta"]):
        raise RuntimeError(f"Visible anchor errors are not balanced: {balanced_error}")
    if frozen_axis_drift > float(job["maximumFrozenAxisAnchorDrift"]):
        raise RuntimeError(f"X/Y anchor drift exceeded limit: {frozen_axis_drift}")

    root_scale_after = vec(source_root.scale)
    if abs(root_scale_after[0] - root_scale_before[0]) > 1.0e-6 or abs(root_scale_after[1] - root_scale_before[1]) > 1.0e-6:
        raise RuntimeError(f"Frozen X/Y root scale changed: before={root_scale_before}, after={root_scale_after}")
    if object_mesh_receipt(source_face) != face_receipt or object_mesh_receipt(source_mayuge) != mayuge_receipt:
        raise RuntimeError("Independent-axis placement changed local mesh or Shape Key coordinates")
    if armature_signature(source_armature) != armature_receipt:
        raise RuntimeError("Independent-axis placement changed the source armature signature")

    source_root["h03_pre_neck_scale_role"] = "INDEPENDENT_AXIS_Z_SCALE_BALANCED_VISIBLE_MOUTH_EYE_ANCHORS"
    source_root["h03_pre_neck_z_gain"] = z_gain
    source_root["h03_pre_neck_z_offset"] = z_offset
    source_root["h03_pre_neck_chin_clearance"] = clearance
    source_root["h03_visible_anchor_percent"] = anchor_percent
    bpy.context.scene["h03_pre_neck_status"] = job["buildStatus"]
    bpy.context.scene["h03_pre_neck_job"] = str(job_path)

    output.parent.mkdir(parents=True, exist_ok=True)
    save_result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if save_result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H03 v004 save failed: {save_result}")

    payload = {
        "schema": "kkchara.headmod.h03-independent-axis-chin-clearance-build-report.v4",
        "status": job["buildStatus"],
        "qualification": "BLENDER_INDEPENDENT_AXIS_PRE_NECK_CANDIDATE_PENDING_FRESH_OPEN_AND_USER_REVIEW_NO_NECK_GEOMETRY_CHANGED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputs": {
            "acceptedMouthAlignmentBlend": {"path": str(source_blend), "sha256": sha256_file(source_blend)},
            "acceptedMouthAlignmentReceipt": {"path": str(acceptance), "sha256": sha256_file(acceptance)},
            "visibleAnchorInspection": {"path": str(inspection), "sha256": sha256_file(inspection)},
        },
        "method": {
            "name": "independent-axis source-root placement; X/Y frozen, Z solved from visible mouth/eye anchors and chin clearance",
            "videoAuthority": job["videoAuthority"],
            "visibleAnchorTopDisplacementPercent": anchor_percent,
            "frozenAxisGains": {"x": 1.0, "y": 1.0},
            "zGain": z_gain,
            "zOffset": z_offset,
            "sourceRootMatrixBefore": mat(root_before),
            "sourceRootMatrixAfter": mat(source_root.matrix_world),
            "sourceRootScaleBefore": root_scale_before,
            "sourceRootScaleAfter": root_scale_after,
            "sourceRootTranslationAfter": vec(source_root.location),
            "sourceMouthBefore": vec(source_mouth_before),
            "sourceMouthAfter": vec(source_mouth_after),
            "stockMouth": vec(stock_mouth),
            "sourceEyeBefore": vec(source_eye_before),
            "sourceEyeAfter": vec(source_eye_after),
            "stockEye": vec(stock_eye),
            "mouthZError": mouth_z_error,
            "eyeZError": eye_z_error,
            "balancedAnchorErrorDelta": balanced_error,
            "frozenXYAnchorDrift": frozen_axis_drift,
            "sourceChinBefore": vec(source_chin_before["point"]),
            "sourceChinAfter": vec(source_chin_after["point"]),
            "stockChin": vec(stock_chin["point"]),
            "requestedMinimumClearance": target_clearance,
            "measuredClearance": clearance,
        },
        "preservation": {
            "sourceFaceLocalReceiptBefore": face_receipt,
            "sourceMayugeLocalReceiptBefore": mayuge_receipt,
            "sourceArmatureSignature": armature_receipt,
            "all92ShapeKeysAndBasisCoordinatesUnchanged": True,
            "allPlacementAppliedThroughSourceRootOnly": True,
            "neckVerticesSelected": 0,
            "neckVerticesDeleted": 0,
            "meshesJoined": 0,
        },
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "neckGeometryMutationAllowed": False,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "output": str(output),
        "zGain": z_gain,
        "rootScaleAfter": root_scale_after,
        "mouthZError": mouth_z_error,
        "eyeZError": eye_z_error,
        "clearance": clearance,
        "frozenXYAnchorDrift": frozen_axis_drift,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
