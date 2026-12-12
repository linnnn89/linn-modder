"""Build an H03 review candidate by scale-normalizing and landmark-aligning a stock head."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector


SCHEMA = "kkchara.headmod.h03-stock-template-alignment-job.v1"


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().lower()


def coordinate_sha256(key) -> str:
    digest = hashlib.sha256()
    for point in key.data:
        digest.update(struct.pack("<3f", *[float(value) for value in point.co]))
    return digest.hexdigest().lower()


def armature_signature(obj) -> dict:
    def rounded(values):
        return [round(float(value), 8) for value in values]

    bones = []
    for bone in sorted(obj.data.bones, key=lambda item: item.name):
        bones.append(
            {
                "name": bone.name,
                "parent": bone.parent.name if bone.parent else None,
                "headLocal": rounded(bone.head_local),
                "tailLocal": rounded(bone.tail_local),
                "roll": round(float(bone.matrix_local.to_euler().z), 8),
                "matrixLocal": [rounded(row) for row in bone.matrix_local],
            }
        )
    canonical = json.dumps(bones, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {"boneCount": len(bones), "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}


def object_mesh_receipt(obj) -> dict:
    keys = obj.data.shape_keys.key_blocks if obj.data.shape_keys is not None else []
    return {
        "object": obj.name,
        "data": obj.data.name,
        "vertexCount": len(obj.data.vertices),
        "polygonCount": len(obj.data.polygons),
        "shapeKeyCountIncludingBasis": len(keys),
        "shapeKeyNames": [key.name for key in keys],
        "shapeKeyCoordinateSha256": {key.name: coordinate_sha256(key) for key in keys},
        "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
    }


def changed_region_centroid_world(obj, key_name: str, epsilon: float) -> Vector:
    keys = obj.data.shape_keys
    if keys is None or "Basis" not in keys.key_blocks or key_name not in keys.key_blocks:
        raise RuntimeError(f"Required alignment Shape Key is missing: {obj.name}:{key_name}")
    basis = keys.key_blocks["Basis"]
    key = keys.key_blocks[key_name]
    points = [
        obj.matrix_world @ base.co
        for base, target in zip(basis.data, key.data, strict=True)
        if (target.co - base.co).length > epsilon
    ]
    if not points:
        raise RuntimeError(f"Alignment Shape Key has no changed vertices: {obj.name}:{key_name}")
    return sum(points, Vector()) / len(points)


def vec(value: Vector) -> list[float]:
    return [float(component) for component in value]


def mat(value) -> list[list[float]]:
    return [[float(component) for component in row] for row in value]


def distance(left: Vector, right: Vector) -> float:
    return float((left - right).length)


def move_to_collection(objects, collection) -> None:
    for obj in objects:
        if collection not in obj.users_collection:
            collection.objects.link(obj)
        for owner in list(obj.users_collection):
            if owner != collection:
                owner.objects.unlink(obj)


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    stock_fbx = Path(job["stockHeadFbx"]).resolve()
    acceptance = Path(job["h02UserVisualAcceptance"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != source:
        raise RuntimeError(f"Builder opened the wrong H02 source: {bpy.data.filepath}")
    for path, expected, label in (
        (source, job["sourceCandidateSha256"], "sourceCandidate"),
        (stock_fbx, job["stockHeadFbxSha256"], "stockHeadFbx"),
        (acceptance, job["h02UserVisualAcceptanceSha256"], "h02UserVisualAcceptance"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    if output.exists() or report.exists():
        raise FileExistsError("Refusing to overwrite an H03 output or build report")

    scene = bpy.context.scene
    source_objects = sorted(list(scene.objects), key=lambda obj: obj.name)
    source_names = [obj.name for obj in source_objects]
    if source_names != sorted(job["expectedSourceObjectNames"]):
        raise RuntimeError(f"H02 source object inventory drift: {source_names}")
    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    if source_root is None or source_root.type != "EMPTY":
        raise RuntimeError("Source root is missing or is not an Empty")
    if source_face is None or source_face.type != "MESH" or source_mayuge is None or source_mayuge.type != "MESH":
        raise RuntimeError("H02 Shape Key carriers are missing")
    if source_armature is None or source_armature.type != "ARMATURE":
        raise RuntimeError("H02 source armature is missing")
    source_armature_before = armature_signature(source_armature)
    if source_armature_before != {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }:
        raise RuntimeError(f"H02 armature signature drift: {source_armature_before}")
    if any(abs(float(value)) > 1.0e-8 for value in source_root.location):
        raise RuntimeError(f"Source root location is not neutral: {vec(source_root.location)}")
    if any(abs(float(value)) > 1.0e-8 for value in source_root.rotation_euler):
        raise RuntimeError(f"Source root rotation is not neutral: {vec(source_root.rotation_euler)}")
    if any(abs(float(value) - 1.0) > 1.0e-8 for value in source_root.scale):
        raise RuntimeError(f"Source root scale is not one: {vec(source_root.scale)}")

    source_face_before = object_mesh_receipt(source_face)
    source_mayuge_before = object_mesh_receipt(source_mayuge)
    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    source_mouth_before = changed_region_centroid_world(source_face, job["mouthAlignmentKey"], epsilon)
    source_eye_before = changed_region_centroid_world(source_face, job["eyeAlignmentKey"], epsilon)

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
        raise RuntimeError(f"Stock armature did not import at expected scale: {imported_scale}")
    if len(stock_face.data.vertices) != int(job["expectedStockFaceVertices"]):
        raise RuntimeError("Stock face vertex count drift")
    if stock_face.data.shape_keys is None or len(stock_face.data.shape_keys.key_blocks) != int(job["expectedStockShapeKeyCountIncludingBasis"]):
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

    stock_mouth = changed_region_centroid_world(stock_face, job["stockMouthAlignmentKey"], epsilon)
    stock_eye = changed_region_centroid_world(stock_face, job["stockEyeAlignmentKey"], epsilon)
    source_vector = source_eye_before - source_mouth_before
    stock_vector = stock_eye - stock_mouth
    denominator = float(source_vector.dot(source_vector))
    if denominator <= 1.0e-12:
        raise RuntimeError("Source eye-mouth landmark vector is degenerate")
    uniform_scale = float(source_vector.dot(stock_vector) / denominator)
    scale_min, scale_max = [float(value) for value in job["allowedSourceUniformScaleRange"]]
    if not math.isfinite(uniform_scale) or not scale_min <= uniform_scale <= scale_max:
        raise RuntimeError(f"Solved source scale is outside the allowed range: {uniform_scale}")
    translation = stock_mouth - source_mouth_before * uniform_scale
    source_root.scale = (uniform_scale, uniform_scale, uniform_scale)
    source_root.location = translation
    bpy.context.view_layer.update()

    source_mouth_after = changed_region_centroid_world(source_face, job["mouthAlignmentKey"], epsilon)
    source_eye_after = changed_region_centroid_world(source_face, job["eyeAlignmentKey"], epsilon)
    mouth_residual = distance(source_mouth_after, stock_mouth)
    eye_residual = distance(source_eye_after, stock_eye)
    if mouth_residual > float(job["maximumMouthResidual"]):
        raise RuntimeError(f"Mouth-priority alignment residual is too large: {mouth_residual}")
    if eye_residual > float(job["maximumEyeResidual"]):
        raise RuntimeError(f"Eye secondary alignment residual is too large: {eye_residual}")

    source_collection = bpy.data.collections.new("H03_SOURCE_HEAD_ALIGNED")
    stock_collection = bpy.data.collections.new("H03_STOCK_HEAD_TEMPLATE_SCALE_ONE")
    scene.collection.children.link(source_collection)
    scene.collection.children.link(stock_collection)
    move_to_collection(source_objects, source_collection)
    move_to_collection(imported, stock_collection)

    source_root["h03_alignment_role"] = "SOURCE_HEAD_MOUTH_PRIORITY_EYE_SECONDARY"
    source_root["h03_uniform_scale"] = uniform_scale
    source_root["h03_translation"] = vec(translation)
    stock_armature["h03_alignment_role"] = "STOCK_HEAD_SCALE_0P01_TO_1P0"
    stock_armature["h03_imported_scale"] = imported_scale
    stock_armature["h03_normalized_scale"] = vec(stock_armature.scale)
    scene["h03_alignment_status"] = job["buildStatus"]
    scene["h03_alignment_job"] = str(job_path)

    if object_mesh_receipt(source_face) != source_face_before or object_mesh_receipt(source_mayuge) != source_mayuge_before:
        raise RuntimeError("Alignment modified H02 carrier-local mesh or Shape Key coordinates")
    if armature_signature(source_armature) != source_armature_before:
        raise RuntimeError("Alignment modified the H02 armature bone signature")

    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H03 save failed: {result}")

    payload = {
        "schema": "kkchara.headmod.h03-stock-template-alignment-build-report.v1",
        "status": job["buildStatus"],
        "qualification": "BLENDER_ALIGNMENT_CANDIDATE_PENDING_USER_REVIEW_NOT_FBX_OR_SB3_ACCEPTED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputs": {
            "sourceCandidateBlend": {"path": str(source), "sha256": sha256_file(source)},
            "stockHeadFbx": {"path": str(stock_fbx), "sha256": sha256_file(stock_fbx)},
            "h02UserVisualAcceptance": {"path": str(acceptance), "sha256": sha256_file(acceptance)},
        },
        "stockScaleNormalization": {
            "rootObject": stock_armature.name,
            "importedScale": imported_scale,
            "normalizedScale": vec(stock_armature.scale),
            "uniformGain": float(1.0 / expected_imported_scale),
        },
        "alignment": {
            "method": "uniform-scale least-squares on neutral eye-mouth vector; exact mouth-centroid translation",
            "priority": ["mouth", "eyes"],
            "sourceMouthBefore": vec(source_mouth_before),
            "sourceEyeBefore": vec(source_eye_before),
            "stockMouth": vec(stock_mouth),
            "stockEye": vec(stock_eye),
            "sourceUniformScale": uniform_scale,
            "sourceTranslation": vec(translation),
            "sourceRootMatrixWorld": mat(source_root.matrix_world),
            "sourceMouthAfter": vec(source_mouth_after),
            "sourceEyeAfter": vec(source_eye_after),
            "mouthResidual": mouth_residual,
            "eyeResidual": eye_residual,
        },
        "preservation": {
            "sourceFaceLocalReceiptBefore": source_face_before,
            "sourceMayugeLocalReceiptBefore": source_mayuge_before,
            "allSourceCarrierLocalCoordinatesAndShapeKeysUnchanged": True,
            "sourceArmatureSignature": source_armature_before,
            "sourceObjectCount": len(source_objects),
        },
        "stockFace": object_mesh_receipt(stock_face),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "output": str(output), "scale": uniform_scale, "mouthResidual": mouth_residual, "eyeResidual": eye_residual}, ensure_ascii=False))


if __name__ == "__main__":
    main()
