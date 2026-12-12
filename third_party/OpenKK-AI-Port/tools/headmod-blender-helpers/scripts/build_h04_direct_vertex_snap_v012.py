"""Snap every static official donor vertex to the nearest target-head surface point."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import bpy
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature, mesh_local_receipt
from build_h04_official_neck_splice_v005 import number_stats, shape_key_names, shape_key_payload_hash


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


def target_bvh(target: bpy.types.Object) -> BVHTree:
    basis = target.data.shape_keys.key_blocks[0]
    points = [target.matrix_world @ datum.co for datum in basis.data]
    return BVHTree.FromPolygons(
        points,
        [tuple(polygon.vertices) for polygon in target.data.polygons],
        all_triangles=False,
    )


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != "kkchara.headmod.h04-direct-vertex-snap-job.v12":
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned H04 v010 input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("Pinned H04 v010 input hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v012 output or report")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["officialDonorObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    target_names_before = shape_key_names(target)
    mayuge_names_before = shape_key_names(mayuge)
    target_payload_before = shape_key_payload_hash(target)
    mayuge_receipt_before = mesh_local_receipt(mayuge)
    armature_before = armature_signature(armature)
    if len(target_names_before) + len(mayuge_names_before) != 92:
        raise RuntimeError("Target expression set is not 92 Shape Keys")
    if donor.data.shape_keys is not None:
        raise RuntimeError("Official donor must already be static before direct snapping")

    bvh = target_bvh(target)
    inverse = donor.matrix_world.inverted()
    pre_distances = []
    for vertex in donor.data.vertices:
        world = donor.matrix_world @ vertex.co
        nearest, _normal, _face, distance = bvh.find_nearest(world)
        if nearest is None:
            raise RuntimeError(f"No target surface point found for donor vertex {vertex.index}")
        pre_distances.append(float(distance))
        vertex.co = inverse @ nearest
    donor.data.update()
    bpy.context.view_layer.update()

    post_distances = []
    for vertex in donor.data.vertices:
        world = donor.matrix_world @ vertex.co
        nearest, _normal, _face, distance = bvh.find_nearest(world)
        if nearest is None:
            raise RuntimeError(f"Post-snap target lookup failed for donor vertex {vertex.index}")
        post_distances.append(float(distance))
    tolerance = float(job["maximumSurfaceDistance"])
    if max(post_distances, default=float("inf")) > tolerance:
        raise RuntimeError(f"Direct vertex snap exceeded tolerance: {max(post_distances)}")
    if shape_key_names(target) != target_names_before or shape_key_names(mayuge) != mayuge_names_before:
        raise RuntimeError("Target Shape Key names/order changed")
    if shape_key_payload_hash(target) != target_payload_before:
        raise RuntimeError("Target face Shape Key payload changed")
    if mesh_local_receipt(mayuge) != mayuge_receipt_before:
        raise RuntimeError("Target brow payload changed")
    if armature_signature(armature) != armature_before:
        raise RuntimeError("Source armature changed")

    bpy.context.scene["h04_direct_vertex_snap_status"] = job["buildStatus"]
    bpy.context.scene["h04_direct_vertex_snap_job"] = str(job_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H04 v012 save failed: {result}")
    payload = {
        "schema": "kkchara.headmod.h04-direct-vertex-snap-build-report.v12",
        "status": job["buildStatus"],
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "method": "each static official donor vertex -> nearest point on target Basis surface",
        "target": {
            "faceShapeKeys": len(target_names_before),
            "browShapeKeys": len(mayuge_names_before),
            "totalShapeKeys": len(target_names_before) + len(mayuge_names_before),
            "shapeKeyPayloadSha256": target_payload_before,
        },
        "officialDonor": {
            "vertices": len(donor.data.vertices),
            "polygons": len(donor.data.polygons),
            "shapeKeyDataBlock": None,
            "preSnapDistanceWorld": number_stats(pre_distances),
            "postSnapDistanceWorld": number_stats(post_distances),
        },
        "sourceArmatureSignature": armature_before,
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "donorVertices": len(donor.data.vertices), "postSnapMax": max(post_distances)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
