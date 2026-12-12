"""Build H03 from an accepted H02 source and a user-authored mouth calibration.

The calibration Blend is read only.  Its face-carrier world matrix is reproduced
through the accepted H02 source root so that child transforms, Shape Keys, and the
armature remain unchanged.  Eye placement is measured for review but never feeds
the transform.
"""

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

from build_h03_stock_template_alignment_v001 import (
    armature_signature,
    changed_region_centroid_world,
    distance,
    mat,
    move_to_collection,
    object_mesh_receipt,
    sha256_file,
    vec,
)


SCHEMA = "kkchara.headmod.h03-stock-template-mouth-calibration-job.v2"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def matrix_max_abs_delta(left: Matrix, right: Matrix) -> float:
    return max(abs(float(left[row][column] - right[row][column])) for row in range(4) for column in range(4))


def require_hash(path: Path, expected: str, label: str) -> None:
    actual = sha256_file(path)
    if actual != expected.lower():
        raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")

    calibration = Path(job["mouthCalibrationBlend"]).resolve()
    source = Path(job["sourceCandidateBlend"]).resolve()
    stock_fbx = Path(job["stockHeadFbx"]).resolve()
    acceptance = Path(job["h02UserVisualAcceptance"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report = Path(job["buildReport"]).resolve()
    for path, expected, label in (
        (calibration, job["mouthCalibrationBlendSha256"], "mouthCalibrationBlend"),
        (source, job["sourceCandidateSha256"], "sourceCandidate"),
        (stock_fbx, job["stockHeadFbxSha256"], "stockHeadFbx"),
        (acceptance, job["h02UserVisualAcceptanceSha256"], "h02UserVisualAcceptance"),
    ):
        require_hash(path, str(expected), label)
    if Path(bpy.data.filepath).resolve() != calibration:
        raise RuntimeError(f"Builder must start from the pinned mouth calibration Blend: {bpy.data.filepath}")
    if output.exists() or report.exists():
        raise FileExistsError("Refusing to overwrite an H03 v002 output or build report")

    calibration_face = bpy.data.objects.get(job["sourceFaceObject"])
    calibration_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    calibration_root = bpy.data.objects.get(job["sourceRootObject"])
    if calibration_face is None or calibration_face.type != "MESH":
        raise RuntimeError("Calibration face carrier is missing")
    if calibration_armature is None or calibration_armature.type != "ARMATURE" or calibration_root is None:
        raise RuntimeError("Calibration source hierarchy is incomplete")
    calibration_face_world = calibration_face.matrix_world.copy()
    calibration_face_receipt = object_mesh_receipt(calibration_face)
    calibration_armature_receipt = armature_signature(calibration_armature)
    calibration_observation = {
        "sourceRootMatrixWorld": mat(calibration_root.matrix_world),
        "sourceArmatureMatrixWorld": mat(calibration_armature.matrix_world),
        "sourceFaceMatrixWorld": mat(calibration_face_world),
        "sourceFaceLocalLocation": vec(calibration_face.location),
        "sourceFaceLocalScale": vec(calibration_face.scale),
    }

    result = bpy.ops.wm.open_mainfile(filepath=str(source))
    if result != {"FINISHED"} or Path(bpy.data.filepath).resolve() != source:
        raise RuntimeError(f"Could not open accepted H02 source: {result}")

    scene = bpy.context.scene
    source_objects = sorted(list(scene.objects), key=lambda obj: obj.name)
    source_names = [obj.name for obj in source_objects]
    if source_names != sorted(job["expectedSourceObjectNames"]):
        raise RuntimeError(f"H02 source object inventory drift: {source_names}")
    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    if source_root is None or source_root.type != "EMPTY" or source_face is None or source_face.type != "MESH":
        raise RuntimeError("Accepted H02 source root or face carrier is missing")
    if source_mayuge is None or source_mayuge.type != "MESH" or source_armature is None or source_armature.type != "ARMATURE":
        raise RuntimeError("Accepted H02 mayuge carrier or armature is missing")
    if any(abs(float(value)) > 1.0e-8 for value in source_root.location) or any(
        abs(float(value)) > 1.0e-8 for value in source_root.rotation_euler
    ) or any(abs(float(value) - 1.0) > 1.0e-8 for value in source_root.scale):
        raise RuntimeError("Accepted H02 source root is not neutral")

    source_face_before = object_mesh_receipt(source_face)
    source_mayuge_before = object_mesh_receipt(source_mayuge)
    source_armature_before = armature_signature(source_armature)
    if calibration_face_receipt != source_face_before:
        raise RuntimeError("User calibration changed face-local mesh, materials, or Shape Keys")
    if calibration_armature_receipt != source_armature_before:
        raise RuntimeError("User calibration changed the accepted armature signature")
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if source_armature_before != expected_armature:
        raise RuntimeError(f"Accepted H02 armature signature drift: {source_armature_before}")

    source_face_world_before = source_face.matrix_world.copy()
    delta = calibration_face_world @ source_face_world_before.inverted()
    source_root.matrix_world = delta @ source_root.matrix_world
    bpy.context.view_layer.update()
    calibration_error = matrix_max_abs_delta(source_face.matrix_world, calibration_face_world)
    if calibration_error > float(job["maximumCalibrationMatrixError"]):
        raise RuntimeError(f"Could not reproduce mouth calibration transform: {calibration_error}")
    root_scale = vec(source_root.scale)
    if max(root_scale) - min(root_scale) > float(job["maximumUniformScaleSpread"]):
        raise RuntimeError(f"Mouth calibration produced non-uniform source scale: {root_scale}")
    if any(abs(float(value)) > float(job["maximumRootRotationRadians"]) for value in source_root.rotation_euler):
        raise RuntimeError(f"Mouth calibration unexpectedly rotates the source root: {vec(source_root.rotation_euler)}")

    before = set(bpy.data.objects)
    import_result = bpy.ops.import_scene.fbx(
        filepath=str(stock_fbx),
        use_anim=False,
        use_image_search=False,
        automatic_bone_orientation=False,
    )
    if import_result != {"FINISHED"}:
        raise RuntimeError(f"Stock FBX import failed: {import_result}")
    imported = sorted(set(bpy.data.objects) - before, key=lambda obj: obj.name)
    imported_inventory = {obj.name: obj.type for obj in imported}
    if imported_inventory != job["expectedStockImportedObjects"]:
        raise RuntimeError(f"Stock FBX object inventory drift: {imported_inventory}")
    stock_armature = next(obj for obj in imported if obj.name == job["stockImportedArmatureObject"])
    stock_face = next(obj for obj in imported if obj.name == job["stockImportedFaceObject"])
    imported_scale = vec(stock_armature.scale)
    expected_imported_scale = float(job["stockImportedUniformScale"])
    if any(abs(value - expected_imported_scale) > 1.0e-6 for value in imported_scale):
        raise RuntimeError(f"Stock armature did not import at scale 0.01: {imported_scale}")
    if len(stock_face.data.vertices) != int(job["expectedStockFaceVertices"]):
        raise RuntimeError("Stock face vertex count drift")
    if stock_face.data.shape_keys is None or len(stock_face.data.shape_keys.key_blocks) != int(
        job["expectedStockShapeKeyCountIncludingBasis"]
    ):
        raise RuntimeError("Stock face Shape Key count drift")
    stock_armature.scale = (1.0, 1.0, 1.0)
    stock_armature.name = job["stockArmatureObject"]
    stock_face.name = job["stockFaceObject"]
    stock_face.data.name = job["stockFaceData"]
    stock_face.display_type = "WIRE"
    stock_face.show_in_front = True
    stock_armature.display_type = "WIRE"
    stock_armature.hide_render = True
    bpy.context.view_layer.update()

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    source_mouth = changed_region_centroid_world(source_face, job["mouthDiagnosticKey"], epsilon)
    stock_mouth = changed_region_centroid_world(stock_face, job["stockMouthDiagnosticKey"], epsilon)
    source_eye = changed_region_centroid_world(source_face, job["eyeDiagnosticKey"], epsilon)
    stock_eye = changed_region_centroid_world(stock_face, job["stockEyeDiagnosticKey"], epsilon)

    source_collection = bpy.data.collections.new("H03_SOURCE_HEAD_MOUTH_ALIGNED")
    stock_collection = bpy.data.collections.new("H03_STOCK_HEAD_TEMPLATE_SCALE_ONE")
    scene.collection.children.link(source_collection)
    scene.collection.children.link(stock_collection)
    move_to_collection(source_objects, source_collection)
    move_to_collection(imported, stock_collection)
    source_root["h03_alignment_role"] = "SOURCE_HEAD_USER_MOUTH_CALIBRATION_AUTHORITY"
    source_root["h03_mouth_calibration_blend"] = str(calibration)
    source_root["h03_mouth_calibration_sha256"] = sha256_file(calibration)
    source_root["h03_eye_alignment_role"] = "OBSERVATION_ONLY"
    stock_armature["h03_alignment_role"] = "STOCK_HEAD_SCALE_0P01_TO_1P0"
    scene["h03_alignment_status"] = job["buildStatus"]
    scene["h03_alignment_job"] = str(job_path)

    if object_mesh_receipt(source_face) != source_face_before or object_mesh_receipt(source_mayuge) != source_mayuge_before:
        raise RuntimeError("H03 changed accepted H02 local mesh or Shape Key coordinates")
    if armature_signature(source_armature) != source_armature_before:
        raise RuntimeError("H03 changed the accepted H02 armature signature")

    output.parent.mkdir(parents=True, exist_ok=True)
    save_result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if save_result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H03 save failed: {save_result}")

    payload = {
        "schema": "kkchara.headmod.h03-stock-template-mouth-calibration-build-report.v2",
        "status": job["buildStatus"],
        "qualification": "BLENDER_MOUTH_ALIGNMENT_CANDIDATE_PENDING_USER_REVIEW_NOT_FBX_OR_SB3_ACCEPTED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputs": {
            "mouthCalibrationBlend": {"path": str(calibration), "sha256": sha256_file(calibration)},
            "sourceCandidateBlend": {"path": str(source), "sha256": sha256_file(source)},
            "stockHeadFbx": {"path": str(stock_fbx), "sha256": sha256_file(stock_fbx)},
            "h02UserVisualAcceptance": {"path": str(acceptance), "sha256": sha256_file(acceptance)},
        },
        "supersedesRejectedAttempt": job["supersedesRejectedAttempt"],
        "stockScaleNormalization": {
            "rootObject": stock_armature.name,
            "importedScale": imported_scale,
            "normalizedScale": vec(stock_armature.scale),
            "uniformGain": float(1.0 / expected_imported_scale),
        },
        "alignment": {
            "method": "exact user-authored mouth calibration reproduced on one source root; eyes observation only",
            "authority": ["mouth"],
            "eyeRole": "OBSERVATION_ONLY_NOT_SOLVER_INPUT_NOT_PASS_FAIL",
            "calibrationObservation": calibration_observation,
            "acceptedH02FaceMatrixWorldBefore": mat(source_face_world_before),
            "sourceRootMatrixWorld": mat(source_root.matrix_world),
            "sourceRootUniformScale": root_scale[0],
            "sourceRootTranslation": vec(source_root.location),
            "calibrationFaceMatrixReproductionError": calibration_error,
            "sourceMouthDiagnostic": vec(source_mouth),
            "stockMouthDiagnostic": vec(stock_mouth),
            "mouthChangedRegionCentroidDistanceInformational": distance(source_mouth, stock_mouth),
            "sourceEyeDiagnostic": vec(source_eye),
            "stockEyeDiagnostic": vec(stock_eye),
            "eyeChangedRegionCentroidDistanceInformational": distance(source_eye, stock_eye),
        },
        "preservation": {
            "sourceFaceLocalReceiptBefore": source_face_before,
            "sourceMayugeLocalReceiptBefore": source_mayuge_before,
            "allSourceCarrierLocalCoordinatesAndShapeKeysUnchanged": True,
            "sourceArmatureSignature": source_armature_before,
            "sourceObjectCount": len(source_objects),
            "allSourceObjectsMovedThroughRootOnly": True,
        },
        "stockFace": object_mesh_receipt(stock_face),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "output": str(output),
        "sourceRootScale": root_scale,
        "sourceRootTranslation": vec(source_root.location),
        "calibrationError": calibration_error,
        "mouthCentroidDistanceInformational": payload["alignment"]["mouthChangedRegionCentroidDistanceInformational"],
        "eyeCentroidDistanceInformational": payload["alignment"]["eyeChangedRegionCentroidDistanceInformational"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
