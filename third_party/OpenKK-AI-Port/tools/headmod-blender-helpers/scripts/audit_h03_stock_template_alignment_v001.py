"""Fresh-open audit for the H03 stock-template scale and landmark alignment candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector


JOB_SCHEMA = "kkchara.headmod.h03-stock-template-alignment-job.v1"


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


def mesh_local_receipt(obj) -> dict:
    keys = obj.data.shape_keys.key_blocks if obj.data.shape_keys is not None else []
    return {
        "vertexCount": len(obj.data.vertices),
        "polygonCount": len(obj.data.polygons),
        "shapeKeyCountIncludingBasis": len(keys),
        "shapeKeyNames": [key.name for key in keys],
        "shapeKeyCoordinateSha256": {key.name: coordinate_sha256(key) for key in keys},
    }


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


def changed_region_centroid_world(obj, key_name: str, epsilon: float) -> Vector:
    keys = obj.data.shape_keys
    if keys is None or "Basis" not in keys.key_blocks or key_name not in keys.key_blocks:
        raise RuntimeError(f"Alignment key is missing: {obj.name}:{key_name}")
    basis = keys.key_blocks["Basis"]
    key = keys.key_blocks[key_name]
    points = [
        obj.matrix_world @ base.co
        for base, target in zip(basis.data, key.data, strict=True)
        if (target.co - base.co).length > epsilon
    ]
    if not points:
        raise RuntimeError(f"Alignment key has no changed vertices: {obj.name}:{key_name}")
    return sum(points, Vector()) / len(points)


def vec(value) -> list[float]:
    return [float(component) for component in value]


def load_source_objects(source: Path, names: list[str]):
    with bpy.data.libraries.load(str(source), link=False) as (available, loaded):
        missing = sorted(set(names) - set(available.objects))
        if missing:
            raise RuntimeError(f"Pinned H02 source is missing objects: {missing}")
        loaded.objects = names
    objects = loaded.objects
    if any(obj is None for obj in objects):
        raise RuntimeError("Failed to append source audit objects")
    return objects


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    output = Path(job["outputBlend"]).resolve()
    audit = Path(job["freshOpenAudit"]).resolve()
    build_report_path = Path(job["buildReport"]).resolve()
    source = Path(job["sourceCandidateBlend"]).resolve()
    stock_fbx = Path(job["stockHeadFbx"]).resolve()
    acceptance = Path(job["h02UserVisualAcceptance"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open the H03 output")
    if audit.exists():
        raise FileExistsError(f"Refusing to overwrite audit: {audit}")
    for path, expected, label in (
        (source, job["sourceCandidateSha256"], "sourceCandidate"),
        (stock_fbx, job["stockHeadFbxSha256"], "stockHeadFbx"),
        (acceptance, job["h02UserVisualAcceptanceSha256"], "h02Acceptance"),
    ):
        actual = sha256_file(path)
        if actual != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch: {actual}")
    build_report = json.loads(build_report_path.read_text(encoding="utf-8"))
    if sha256_file(output) != build_report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from the build receipt")

    source_root = bpy.data.objects.get(job["sourceRootObject"])
    source_face = bpy.data.objects.get(job["sourceFaceObject"])
    source_mayuge = bpy.data.objects.get(job["sourceMayugeObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    stock_armature = bpy.data.objects.get(job["stockArmatureObject"])
    stock_face = bpy.data.objects.get(job["stockFaceObject"])
    required = [source_root, source_face, source_mayuge, source_armature, stock_armature, stock_face]
    if any(obj is None for obj in required):
        raise RuntimeError("Fresh-open H03 output is missing required objects")
    if vec(stock_armature.scale) != [1.0, 1.0, 1.0]:
        raise RuntimeError(f"Stock head is not normalized to scale 1: {vec(stock_armature.scale)}")
    if len(stock_face.data.vertices) != int(job["expectedStockFaceVertices"]):
        raise RuntimeError("Fresh-open stock face topology drift")

    appended_face, appended_mayuge, appended_armature = load_source_objects(
        source,
        [job["sourceFaceObject"], job["sourceMayugeObject"], job["sourceArmatureObject"]],
    )
    preservation = {
        "faceLocalReceiptEqual": mesh_local_receipt(source_face) == mesh_local_receipt(appended_face),
        "mayugeLocalReceiptEqual": mesh_local_receipt(source_mayuge) == mesh_local_receipt(appended_mayuge),
        "armatureSignatureEqual": armature_signature(source_armature) == armature_signature(appended_armature),
        "faceMaterialSlotsEqualBuildInput": [slot.material.name if slot.material else None for slot in source_face.material_slots]
        == build_report["preservation"]["sourceFaceLocalReceiptBefore"]["materials"],
        "mayugeMaterialSlotsEqualBuildInput": [slot.material.name if slot.material else None for slot in source_mayuge.material_slots]
        == build_report["preservation"]["sourceMayugeLocalReceiptBefore"]["materials"],
    }
    if not all(preservation.values()):
        raise RuntimeError(f"H02 local payload changed during H03 alignment: {preservation}")
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if armature_signature(source_armature) != expected_armature:
        raise RuntimeError("Fresh-open H02 armature signature differs from the pinned authority")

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
        raise RuntimeError("Stored stock template payload differs from a fresh FBX import")

    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    source_mouth = changed_region_centroid_world(source_face, job["mouthAlignmentKey"], epsilon)
    source_eye = changed_region_centroid_world(source_face, job["eyeAlignmentKey"], epsilon)
    stock_mouth = changed_region_centroid_world(stock_face, job["stockMouthAlignmentKey"], epsilon)
    stock_eye = changed_region_centroid_world(stock_face, job["stockEyeAlignmentKey"], epsilon)
    mouth_residual = float((source_mouth - stock_mouth).length)
    eye_residual = float((source_eye - stock_eye).length)
    if mouth_residual > float(job["maximumMouthResidual"]) or eye_residual > float(job["maximumEyeResidual"]):
        raise RuntimeError(f"Fresh-open alignment residual failed: mouth={mouth_residual} eye={eye_residual}")

    source_scale = vec(source_root.scale)
    solved_scale = float(build_report["alignment"]["sourceUniformScale"])
    if any(abs(value - solved_scale) > 1.0e-7 for value in source_scale):
        raise RuntimeError(f"Fresh-open source scale drift: {source_scale}")
    expected_translation = build_report["alignment"]["sourceTranslation"]
    if any(abs(float(value) - float(expected)) > 1.0e-7 for value, expected in zip(source_root.location, expected_translation, strict=True)):
        raise RuntimeError(f"Fresh-open source translation drift: {vec(source_root.location)}")

    payload = {
        "schema": "kkchara.headmod.h03-stock-template-alignment-fresh-open-audit.v1",
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_BLENDER_ALIGNMENT_CANDIDATE_PENDING_USER_REVIEW_NOT_FBX_OR_SB3_ACCEPTED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "stockScale": {"freshImported": imported_scale, "storedNormalized": vec(stock_armature.scale), "freshPayloadEqual": stock_fresh_equal},
        "sourceTransform": {"uniformScale": source_scale, "translation": vec(source_root.location)},
        "landmarks": {"sourceMouth": vec(source_mouth), "stockMouth": vec(stock_mouth), "mouthResidual": mouth_residual, "sourceEye": vec(source_eye), "stockEye": vec(stock_eye), "eyeResidual": eye_residual},
        "preservation": preservation,
        "sourceArmature": armature_signature(source_armature),
        "assertions": {
            "stockImportedAt0p01AndNormalizedTo1": True,
            "mouthPriorityResidualWithinLimit": True,
            "eyeSecondaryResidualWithinLimit": True,
            "all92H02ShapeKeysAndBasisCoordinatesPreserved": preservation["faceLocalReceiptEqual"] and preservation["mayugeLocalReceiptEqual"],
            "source641BoneSignaturePreserved": preservation["armatureSignatureEqual"],
        },
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "audit": str(audit), "mouthResidual": mouth_residual, "eyeResidual": eye_residual}, ensure_ascii=False))


if __name__ == "__main__":
    main()
