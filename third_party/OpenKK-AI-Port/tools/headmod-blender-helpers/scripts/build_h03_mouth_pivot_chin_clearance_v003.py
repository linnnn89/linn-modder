"""Uniformly enlarge an accepted H03 head around its mouth pivot for neck overlap.

This stage changes only the source root transform.  It does not select, delete,
cut, join, or otherwise modify neck geometry.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from build_h03_stock_template_alignment_v001 import (
    armature_signature,
    changed_region_centroid_world,
    distance,
    mat,
    object_mesh_receipt,
    sha256_file,
    vec,
)


SCHEMA = "kkchara.headmod.h03-mouth-pivot-chin-clearance-job.v3"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def material_vertex_indices(obj, tokens: list[str]) -> set[int]:
    folded = [token.casefold() for token in tokens]
    indices: set[int] = set()
    for polygon in obj.data.polygons:
        material = obj.material_slots[polygon.material_index].material if polygon.material_index < len(obj.material_slots) else None
        name = material.name.casefold() if material else ""
        if any(token in name for token in folded):
            indices.update(int(index) for index in polygon.vertices)
    return indices


def semantic_chin(obj, mouth: Vector, material_tokens: list[str], center_fraction: float, anterior_margin: float) -> dict:
    indices = material_vertex_indices(obj, material_tokens)
    if not indices:
        raise RuntimeError(f"No skin vertices found on {obj.name} for {material_tokens}")
    coordinates = obj.data.shape_keys.key_blocks["Basis"].data if obj.data.shape_keys else obj.data.vertices
    points = [obj.matrix_world @ coordinates[index].co for index in sorted(indices)]
    x_min = min(point.x for point in points)
    x_max = max(point.x for point in points)
    center_half_width = max(0.008, (x_max - x_min) * center_fraction)
    candidates = [
        point for point in points
        if abs(point.x) <= center_half_width and point.y <= mouth.y + anterior_margin and point.z < mouth.z
    ]
    if not candidates:
        raise RuntimeError(f"No semantic chin candidates found on {obj.name}")
    chin = min(candidates, key=lambda point: point.z)
    return {
        "point": chin,
        "candidateCount": len(candidates),
        "centerHalfWidth": center_half_width,
        "maximumAnteriorY": float(mouth.y + anterior_margin),
    }


def translation_matrix(value: Vector) -> Matrix:
    return Matrix.Translation(value)


def uniform_scale_matrix(gain: float) -> Matrix:
    return Matrix.Diagonal((gain, gain, gain, 1.0))


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    source_blend = Path(job["acceptedMouthAlignmentBlend"]).resolve()
    acceptance = Path(job["acceptedMouthAlignmentReceipt"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != source_blend:
        raise RuntimeError("Builder did not open the accepted H03 mouth-alignment Blend")
    for path, expected, label in (
        (source_blend, job["acceptedMouthAlignmentBlendSha256"], "acceptedMouthAlignmentBlend"),
        (acceptance, job["acceptedMouthAlignmentReceiptSha256"], "acceptedMouthAlignmentReceipt"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    if output.exists() or report.exists():
        raise FileExistsError("Refusing to overwrite an H03 v003 output or report")

    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    stock_face = bpy.data.objects.get(job["stockFaceObject"])
    stock_armature = bpy.data.objects.get(job["stockArmatureObject"])
    if any(obj is None for obj in (source_root, source_face, source_mayuge, source_armature, stock_face, stock_armature)):
        raise RuntimeError("Required accepted H03 objects are missing")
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
    mouth_before = changed_region_centroid_world(source_face, job["mouthPivotKey"], epsilon)
    source_chin_before = semantic_chin(
        source_face,
        mouth_before,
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
    denominator = float(mouth_before.z - source_chin_before["point"].z)
    if denominator <= 1.0e-8:
        raise RuntimeError("Source mouth-to-chin vertical span is degenerate")
    target_clearance = float(job["minimumSourceChinBelowStock"])
    required_gain = float((mouth_before.z - (stock_chin["point"].z - target_clearance)) / denominator)
    gain = max(1.0, required_gain)
    gain_min, gain_max = [float(value) for value in job["allowedUniformGainRange"]]
    if not gain_min <= gain <= gain_max:
        raise RuntimeError(f"Required mouth-pivot scale gain is outside the allowed range: {gain}")

    root_before = source_root.matrix_world.copy()
    source_root.matrix_world = (
        translation_matrix(mouth_before)
        @ uniform_scale_matrix(gain)
        @ translation_matrix(-mouth_before)
        @ root_before
    )
    bpy.context.view_layer.update()
    mouth_after = changed_region_centroid_world(source_face, job["mouthPivotKey"], epsilon)
    mouth_drift = distance(mouth_before, mouth_after)
    if mouth_drift > float(job["maximumMouthPivotDrift"]):
        raise RuntimeError(f"Mouth pivot moved during source scaling: {mouth_drift}")
    source_chin_after = semantic_chin(
        source_face,
        mouth_after,
        job["sourceSkinMaterialTokens"],
        float(job["chinCenterFraction"]),
        float(job["chinAnteriorMargin"]),
    )
    clearance = float(stock_chin["point"].z - source_chin_after["point"].z)
    if clearance + 1.0e-7 < target_clearance:
        raise RuntimeError(f"Source chin did not clear the stock chin: {clearance}")
    root_scale = vec(source_root.scale)
    if max(root_scale) - min(root_scale) > float(job["maximumUniformScaleSpread"]):
        raise RuntimeError(f"Source root scale became non-uniform: {root_scale}")

    if object_mesh_receipt(source_face) != face_receipt or object_mesh_receipt(source_mayuge) != mayuge_receipt:
        raise RuntimeError("Pre-neck scale changed source local mesh or Shape Key coordinates")
    if armature_signature(source_armature) != armature_receipt:
        raise RuntimeError("Pre-neck scale changed the source armature signature")
    source_root["h03_pre_neck_scale_role"] = "MOUTH_PIVOT_UNIFORM_SCALE_FOR_CHIN_CLEARANCE"
    source_root["h03_pre_neck_uniform_gain"] = gain
    source_root["h03_pre_neck_mouth_pivot"] = vec(mouth_before)
    source_root["h03_pre_neck_chin_clearance"] = clearance
    bpy.context.scene["h03_pre_neck_status"] = job["buildStatus"]
    bpy.context.scene["h03_pre_neck_job"] = str(job_path)

    output.parent.mkdir(parents=True, exist_ok=True)
    save_result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if save_result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H03 v003 save failed: {save_result}")
    payload = {
        "schema": "kkchara.headmod.h03-mouth-pivot-chin-clearance-build-report.v3",
        "status": job["buildStatus"],
        "qualification": "BLENDER_PRE_NECK_SCALE_CANDIDATE_PENDING_FRESH_OPEN_AND_USER_REVIEW_NO_NECK_GEOMETRY_CHANGED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputs": {
            "acceptedMouthAlignmentBlend": {"path": str(source_blend), "sha256": sha256_file(source_blend)},
            "acceptedMouthAlignmentReceipt": {"path": str(acceptance), "sha256": sha256_file(acceptance)},
        },
        "method": {
            "name": "uniform source-root scaling around accepted source mouth pivot",
            "videoAuthority": job["videoAuthority"],
            "mouthPivot": vec(mouth_before),
            "mouthPivotDrift": mouth_drift,
            "sourceChinBefore": vec(source_chin_before["point"]),
            "sourceChinAfter": vec(source_chin_after["point"]),
            "stockChin": vec(stock_chin["point"]),
            "requestedMinimumClearance": target_clearance,
            "measuredClearance": clearance,
            "uniformGain": gain,
            "sourceRootMatrixBefore": mat(root_before),
            "sourceRootMatrixAfter": mat(source_root.matrix_world),
            "sourceRootScaleAfter": root_scale,
            "sourceRootTranslationAfter": vec(source_root.location),
            "chinClassifier": {
                "sourceCandidateCount": source_chin_before["candidateCount"],
                "stockCandidateCount": stock_chin["candidateCount"],
                "centerFraction": float(job["chinCenterFraction"]),
                "anteriorMargin": float(job["chinAnteriorMargin"]),
            },
        },
        "preservation": {
            "sourceFaceLocalReceiptBefore": face_receipt,
            "sourceMayugeLocalReceiptBefore": mayuge_receipt,
            "sourceArmatureSignature": armature_receipt,
            "all92ShapeKeysAndBasisCoordinatesUnchanged": True,
            "allScalingAppliedThroughSourceRootOnly": True,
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
        "uniformGain": gain,
        "mouthPivotDrift": mouth_drift,
        "sourceChinBeforeZ": float(source_chin_before["point"].z),
        "sourceChinAfterZ": float(source_chin_after["point"].z),
        "stockChinZ": float(stock_chin["point"].z),
        "clearance": clearance,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
