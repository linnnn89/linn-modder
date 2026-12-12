"""Fresh-open audit for an H04 target-head and static official-neck splice."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature, load_source_objects, mesh_local_receipt
from build_h04_official_neck_splice_v005 import shape_key_names


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def shape_key_payload_hash(obj: bpy.types.Object) -> str:
    keys = obj.data.shape_keys
    if keys is None:
        return hashlib.sha256(b"NO_SHAPE_KEYS").hexdigest()
    digest = hashlib.sha256()
    for block in keys.key_blocks:
        digest.update(block.name.encode("utf-8"))
        for datum in block.data:
            coordinate = datum.co
            digest.update(struct.pack("<3f", float(coordinate.x), float(coordinate.y), float(coordinate.z)))
    return digest.hexdigest()


def group_indices(obj: bpy.types.Object, group_name: str) -> set[int]:
    group = obj.vertex_groups.get(group_name)
    if group is None:
        raise RuntimeError(f"Missing seam group: {obj.name}/{group_name}")
    return {
        vertex.index
        for vertex in obj.data.vertices
        if any(item.group == group.index and item.weight > 0.5 for item in vertex.groups)
    }


def nearest_point_distance(point: Vector, segments: list[tuple[Vector, Vector]]) -> float:
    best = math.inf
    for start, end in segments:
        delta = end - start
        denominator = float(delta.length_squared)
        if denominator <= 1.0e-20:
            candidate = start
        else:
            factor = max(0.0, min(1.0, float((point - start).dot(delta) / denominator)))
            candidate = start + factor * delta
        best = min(best, float((point - candidate).length))
    return best


def number_stats(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "min": None, "mean": None, "max": None}
    return {
        "count": len(values),
        "min": min(values),
        "mean": sum(values) / len(values),
        "max": max(values),
    }


def isolated_vertex_count(obj: bpy.types.Object) -> int:
    linked = [0] * len(obj.data.vertices)
    for edge in obj.data.edges:
        linked[edge.vertices[0]] += 1
        linked[edge.vertices[1]] += 1
    return sum(count == 0 for count in linked)


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if not str(job.get("schema", "")).startswith("kkchara.headmod.h04-official-neck-splice-job.v"):
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    accepted = Path(job["acceptedH03Blend"]).resolve()
    acceptance = Path(job["acceptedH03Receipt"]).resolve()
    inspection = Path(job["inputInspection"]).resolve()
    video = Path(job["videoAuthority"]["path"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open the requested H04 output")
    if audit_path.exists():
        raise FileExistsError(f"Refusing to overwrite audit: {audit_path}")
    for path, expected, label in (
        (accepted, job["acceptedH03BlendSha256"], "acceptedH03Blend"),
        (acceptance, job["acceptedH03ReceiptSha256"], "acceptedH03Receipt"),
        (inspection, job["inputInspectionSha256"], "inputInspection"),
        (video, job["videoAuthority"]["sha256"], "videoAuthority"),
    ):
        if sha256_file(path) != str(expected).lower():
            raise RuntimeError(f"Pinned {label} SHA-256 mismatch")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from the build report")

    target = bpy.data.objects.get(job["targetFaceObject"])
    mayuge = bpy.data.objects.get(job["targetMayugeObject"])
    donor = bpy.data.objects.get(job["outputOfficialNeckObject"])
    source_armature = bpy.data.objects.get(job["sourceArmatureObject"])
    stock_armature = bpy.data.objects.get(job["stockArmatureObject"])
    if any(obj is None for obj in (target, mayuge, donor, source_armature, stock_armature)):
        raise RuntimeError("Fresh-open H04 objects are missing")
    if bpy.data.objects.get(job["stockFaceObject"]) is not None:
        raise RuntimeError("Uncropped official face object name still exists")
    if donor.parent != stock_armature:
        raise RuntimeError("Official donor no longer belongs to the official armature")

    accepted_target, accepted_mayuge, _ = load_source_objects(
        accepted,
        [job["targetFaceObject"], job["targetMayugeObject"], job["sourceArmatureObject"]],
    )
    target_names = shape_key_names(target)
    mayuge_names = shape_key_names(mayuge)
    if target_names != shape_key_names(accepted_target):
        raise RuntimeError("Target face Shape Key names/order differ from accepted H03")
    if mayuge_names != shape_key_names(accepted_mayuge):
        raise RuntimeError("Target brow Shape Key names/order differ from accepted H03")
    if len(target_names) != int(job["expectedTargetFaceShapeKeyCount"]):
        raise RuntimeError("Fresh-open target face Shape Key count failed")
    if len(mayuge_names) != int(job["expectedTargetMayugeShapeKeyCount"]):
        raise RuntimeError("Fresh-open target brow Shape Key count failed")
    if len(target_names) + len(mayuge_names) != 92:
        raise RuntimeError("Fresh-open target total is not 92 Shape Keys")
    if donor.data.shape_keys is not None:
        raise RuntimeError("Fresh-open official donor still has Shape Keys")
    if mesh_local_receipt(mayuge) != mesh_local_receipt(accepted_mayuge):
        raise RuntimeError("Fresh-open target brow payload changed")
    expected_armature = {
        "boneCount": int(job["expectedSourceBoneCount"]),
        "sha256": str(job["expectedSourceArmatureSha256"]).lower(),
    }
    if armature_signature(source_armature) != expected_armature:
        raise RuntimeError("Fresh-open source armature signature drift")

    if len(target.data.vertices) != int(report["target"]["verticesAfter"]):
        raise RuntimeError("Fresh-open target vertex count differs from build report")
    if len(target.data.polygons) != int(report["target"]["polygonsAfter"]):
        raise RuntimeError("Fresh-open target polygon count differs from build report")
    if len(donor.data.vertices) != int(report["officialDonor"]["verticesAfter"]):
        raise RuntimeError("Fresh-open donor vertex count differs from build report")
    if len(donor.data.polygons) != int(report["officialDonor"]["polygonsAfter"]):
        raise RuntimeError("Fresh-open donor polygon count differs from build report")
    if shape_key_payload_hash(target) != report["target"]["survivingShapeKeyPayloadSha256Expected"]:
        raise RuntimeError("Fresh-open surviving target Shape Key payload hash failed")

    target_indices = group_indices(target, job["targetSeamVertexGroup"])
    donor_indices = group_indices(donor, job["officialSeamVertexGroup"])
    edge_face_counts = {}
    for polygon in target.data.polygons:
        for edge in polygon.edge_keys:
            key = tuple(sorted(edge))
            edge_face_counts[key] = edge_face_counts.get(key, 0) + 1
    target_segments = [
        (target.matrix_world @ target.data.vertices[edge.vertices[0]].co,
         target.matrix_world @ target.data.vertices[edge.vertices[1]].co)
        for edge in target.data.edges
        if edge.vertices[0] in target_indices
        and edge.vertices[1] in target_indices
        and edge_face_counts.get(tuple(sorted(edge.vertices)), 0) == 1
    ]
    if not target_segments:
        raise RuntimeError("Fresh-open target seam has no boundary segments")
    seam_distances = [
        nearest_point_distance(donor.matrix_world @ donor.data.vertices[index].co, target_segments)
        for index in donor_indices
    ]
    maximum_allowed = float(job["snap"]["maximumFrontierDistanceAfterSnap"])
    if max(seam_distances, default=math.inf) > maximum_allowed:
        raise RuntimeError(f"Fresh-open donor seam distance failed: {max(seam_distances)}")

    target_isolated = isolated_vertex_count(target)
    donor_isolated = isolated_vertex_count(donor)
    if target_isolated or donor_isolated:
        raise RuntimeError(f"Fresh-open isolated vertices detected: target={target_isolated}, donor={donor_isolated}")
    donor_materials = [slot.material.name if slot.material else None for slot in donor.material_slots]
    donor_uv = [layer.name for layer in donor.data.uv_layers]
    if donor_materials != report["officialDonor"]["materialsPreservedForCurrentVisualGate"]:
        raise RuntimeError("Fresh-open donor materials drifted")
    if donor_uv != report["officialDonor"]["uvLayersPreservedForCurrentVisualGate"]:
        raise RuntimeError("Fresh-open donor UV layers drifted")

    payload = {
        "schema": job.get("auditReportSchema", "kkchara.headmod.h04-official-neck-splice-fresh-open-audit.v5"),
        "status": job["auditStatus"],
        "qualification": "FRESH_OPEN_H04_OFFICIAL_NECK_SPLICE_CANDIDATE_PENDING_USER_VISUAL_REVIEW_NO_FBX_OR_SB3",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "target": {
            "object": target.name,
            "vertices": len(target.data.vertices),
            "polygons": len(target.data.polygons),
            "faceShapeKeys": len(target_names),
            "browShapeKeys": len(mayuge_names),
            "totalShapeKeys": len(target_names) + len(mayuge_names),
            "shapeKeyNamesAndOrderEqualAcceptedH03": True,
            "survivingShapeKeyPayloadSha256": shape_key_payload_hash(target),
            "seamVertexCount": len(target_indices),
            "isolatedVertexCount": target_isolated,
        },
        "officialDonor": {
            "object": donor.name,
            "parent": donor.parent.name if donor.parent else None,
            "vertices": len(donor.data.vertices),
            "polygons": len(donor.data.polygons),
            "shapeKeyDataBlock": None,
            "nonBasisShapeKeyCount": 0,
            "seamVertexCount": len(donor_indices),
            "isolatedVertexCount": donor_isolated,
            "materials": donor_materials,
            "uvLayers": donor_uv,
        },
        "seam": {
            "targetBoundarySegmentCount": len(target_segments),
            "donorFrontierToTargetFrontierDistanceWorld": number_stats(seam_distances),
            "maximumAllowed": maximum_allowed,
        },
        "preservation": {
            "targetFaceShapeKeysPreserved": True,
            "targetBrowPayloadEqualAcceptedH03": True,
            "source641BoneSignaturePreserved": True,
            "officialDonorAllShapeKeysRemoved": True,
            "officialDonorMaterialsAndUvDeferredNotRemoved": True,
        },
        "assertions": {
            "targetNeckDeleted": report["target"]["verticesDeleted"] > 0,
            "officialHeadCroppedToNeckWedge": report["officialDonor"]["verticesDeleted"] > 0,
            "officialAndTargetObjectsRemainSeparatePerVideo": True,
            "donorFrontierSnappedWithinTolerance": True,
            "noIsolatedVertices": True,
            "targetTotal92ShapeKeys": True,
            "officialDonorZeroShapeKeys": True,
        },
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "audit": str(audit_path),
        "targetShapeKeys": payload["target"]["totalShapeKeys"],
        "officialDonorShapeKeys": 0,
        "seamMax": payload["seam"]["donorFrontierToTargetFrontierDistanceWorld"]["max"],
        "targetIsolated": target_isolated,
        "donorIsolated": donor_isolated,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
