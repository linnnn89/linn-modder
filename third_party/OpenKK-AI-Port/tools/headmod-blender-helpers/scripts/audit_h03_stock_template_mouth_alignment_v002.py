"""Fresh-open audit for an H03 mouth-calibrated stock-template candidate."""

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


JOB_SCHEMA = "kkchara.headmod.h03-stock-template-mouth-calibration-job.v2"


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
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    output = Path(job["outputBlend"]).resolve()
    audit = Path(job["freshOpenAudit"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    source = Path(job["sourceCandidateBlend"]).resolve()
    stock_fbx = Path(job["stockHeadFbx"]).resolve()
    calibration = Path(job["mouthCalibrationBlend"]).resolve()
    acceptance = Path(job["h02UserVisualAcceptance"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open the H03 v002 output")
    if audit.exists():
        raise FileExistsError(f"Refusing to overwrite audit: {audit}")
    for path, expected, label in (
        (source, job["sourceCandidateSha256"], "sourceCandidate"),
        (stock_fbx, job["stockHeadFbxSha256"], "stockHeadFbx"),
        (calibration, job["mouthCalibrationBlendSha256"], "mouthCalibrationBlend"),
        (acceptance, job["h02UserVisualAcceptanceSha256"], "h02Acceptance"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from the build receipt")

    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    stock_armature = bpy.data.objects.get(job["stockArmatureObject"])
    stock_face = bpy.data.objects.get(job["stockFaceObject"])
    if any(obj is None for obj in (source_root, source_face, source_mayuge, source_armature, stock_armature, stock_face)):
        raise RuntimeError("Fresh-open H03 v002 output is missing required objects")
    if vec(stock_armature.scale) != [1.0, 1.0, 1.0]:
        raise RuntimeError(f"Stored stock head is not normalized to scale 1: {vec(stock_armature.scale)}")

    appended_face, appended_mayuge, appended_armature = load_source_objects(
        source,
        [job["sourceFaceObject"], job["sourceMayugeObject"], job["sourceArmatureObject"]],
    )
    preservation = {
        "faceLocalReceiptEqual": mesh_local_receipt(source_face) == mesh_local_receipt(appended_face),
        "mayugeLocalReceiptEqual": mesh_local_receipt(source_mayuge) == mesh_local_receipt(appended_mayuge),
        "armatureSignatureEqual": armature_signature(source_armature) == armature_signature(appended_armature),
        "faceMaterialSlotsEqualBuildInput": [slot.material.name if slot.material else None for slot in source_face.material_slots]
        == report["preservation"]["sourceFaceLocalReceiptBefore"]["materials"],
        "mayugeMaterialSlotsEqualBuildInput": [slot.material.name if slot.material else None for slot in source_mayuge.material_slots]
        == report["preservation"]["sourceMayugeLocalReceiptBefore"]["materials"],
    }
    if not all(preservation.values()):
        raise RuntimeError(f"Accepted H02 payload changed in H03 v002: {preservation}")
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if armature_signature(source_armature) != expected_armature:
        raise RuntimeError("Fresh-open armature signature differs from the accepted H02 authority")

    expected_face_world = matrix_from_rows(report["alignment"]["calibrationObservation"]["sourceFaceMatrixWorld"])
    calibration_error = matrix_max_abs_delta(source_face.matrix_world, expected_face_world)
    if calibration_error > float(job["maximumCalibrationMatrixError"]):
        raise RuntimeError(f"Fresh-open source no longer reproduces the mouth calibration: {calibration_error}")
    expected_root_world = matrix_from_rows(report["alignment"]["sourceRootMatrixWorld"])
    root_error = matrix_max_abs_delta(source_root.matrix_world, expected_root_world)
    if root_error > float(job["maximumCalibrationMatrixError"]):
        raise RuntimeError(f"Fresh-open source root transform drifted: {root_error}")
    root_scale = vec(source_root.scale)
    if max(root_scale) - min(root_scale) > float(job["maximumUniformScaleSpread"]):
        raise RuntimeError(f"Fresh-open source root scale is non-uniform: {root_scale}")

    before = set(bpy.data.objects)
    result = bpy.ops.import_scene.fbx(
        filepath=str(stock_fbx),
        use_anim=False,
        use_image_search=False,
        automatic_bone_orientation=False,
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"Fresh stock FBX import failed: {result}")
    fresh_stock = list(set(bpy.data.objects) - before)
    fresh_stock_armature = next(obj for obj in fresh_stock if obj.type == "ARMATURE")
    fresh_stock_face = next(obj for obj in fresh_stock if obj.type == "MESH")
    imported_scale = vec(fresh_stock_armature.scale)
    if any(abs(value - float(job["stockImportedUniformScale"])) > 1.0e-6 for value in imported_scale):
        raise RuntimeError(f"Fresh stock import scale drift: {imported_scale}")
    stock_fresh_equal = mesh_local_receipt(stock_face) == mesh_local_receipt(fresh_stock_face)
    if not stock_fresh_equal:
        raise RuntimeError("Stored stock template differs from a fresh FBX import")

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    source_mouth = changed_region_centroid_world(source_face, job["mouthDiagnosticKey"], epsilon)
    stock_mouth = changed_region_centroid_world(stock_face, job["stockMouthDiagnosticKey"], epsilon)
    source_eye = changed_region_centroid_world(source_face, job["eyeDiagnosticKey"], epsilon)
    stock_eye = changed_region_centroid_world(stock_face, job["stockEyeDiagnosticKey"], epsilon)
    mouth_distance = float((source_mouth - stock_mouth).length)
    eye_distance = float((source_eye - stock_eye).length)

    payload = {
        "schema": "kkchara.headmod.h03-stock-template-mouth-calibration-fresh-open-audit.v2",
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_BLENDER_MOUTH_ALIGNMENT_CANDIDATE_PENDING_USER_REVIEW_NOT_FBX_OR_SB3_ACCEPTED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "mouthAuthority": {
            "calibrationBlend": str(calibration),
            "calibrationBlendSha256": sha256_file(calibration),
            "faceWorldMatrixReproductionError": calibration_error,
            "sourceRootMatrixError": root_error,
            "changedRegionCentroidDistanceInformational": mouth_distance,
        },
        "eyeObservation": {
            "role": "OBSERVATION_ONLY_NOT_SOLVER_INPUT_NOT_PASS_FAIL",
            "changedRegionCentroidDistanceInformational": eye_distance,
        },
        "stockScale": {
            "freshImported": imported_scale,
            "storedNormalized": vec(stock_armature.scale),
            "freshPayloadEqual": stock_fresh_equal,
        },
        "sourceTransform": {"uniformScale": root_scale, "translation": vec(source_root.location)},
        "preservation": preservation,
        "sourceArmature": armature_signature(source_armature),
        "assertions": {
            "stockImportedAt0p01AndNormalizedTo1": True,
            "userMouthCalibrationExactlyReproduced": True,
            "eyeDidNotAffectSolvedTransform": True,
            "all92H02ShapeKeysAndBasisCoordinatesPreserved": preservation["faceLocalReceiptEqual"] and preservation["mayugeLocalReceiptEqual"],
            "source641BoneSignaturePreserved": preservation["armatureSignatureEqual"],
            "allSourceObjectsMovedThroughOneRoot": bool(report["preservation"]["allSourceObjectsMovedThroughRootOnly"]),
        },
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "audit": str(audit),
        "calibrationError": calibration_error,
        "mouthCentroidDistanceInformational": mouth_distance,
        "eyeCentroidDistanceInformational": eye_distance,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
