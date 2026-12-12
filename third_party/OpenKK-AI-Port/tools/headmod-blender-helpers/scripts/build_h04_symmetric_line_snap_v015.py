"""Redistribute only the official seam over the complete target seam by normalized arc length."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature
from audit_h04_official_neck_splice_v005 import group_indices
from build_h04_boundary_snap_smooth_v014 import graph_distances
from build_h04_official_neck_splice_v005 import (
    add_seam_group,
    nearest_point_on_segments,
    number_stats,
    shape_key_names,
    shape_key_payload_hash,
)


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


def ordered_boundary_chain(obj: bpy.types.Object, indices: set[int]) -> list[int]:
    edge_faces = Counter()
    for polygon in obj.data.polygons:
        for edge in polygon.edge_keys:
            edge_faces[tuple(sorted(edge))] += 1
    adjacency = {index: set() for index in indices}
    for edge in obj.data.edges:
        a, b = edge.vertices
        key = tuple(sorted((a, b)))
        if a in indices and b in indices and edge_faces[key] == 1:
            adjacency[a].add(b)
            adjacency[b].add(a)
    endpoints = [index for index, neighbours in adjacency.items() if len(neighbours) == 1]
    if len(endpoints) != 2 or any(len(neighbours) > 2 for neighbours in adjacency.values()):
        raise RuntimeError("Expected one unbranched open seam chain")
    chain = [endpoints[0]]
    previous = None
    current = endpoints[0]
    while current != endpoints[1]:
        candidates = adjacency[current] - ({previous} if previous is not None else set())
        if len(candidates) != 1:
            raise RuntimeError("Boundary chain walk became ambiguous")
        next_index = next(iter(candidates))
        chain.append(next_index)
        previous, current = current, next_index
    if len(chain) != len(indices):
        raise RuntimeError("Boundary group contains disconnected vertices")
    return chain


def cumulative_lengths(points: list[Vector]) -> tuple[list[float], float]:
    cumulative = [0.0]
    for start, end in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + float((end - start).length))
    return cumulative, cumulative[-1]


def sample_polyline(points: list[Vector], cumulative: list[float], total: float, parameter: float) -> Vector:
    distance = max(0.0, min(1.0, parameter)) * total
    for index in range(len(points) - 1):
        if distance <= cumulative[index + 1] or index == len(points) - 2:
            span = cumulative[index + 1] - cumulative[index]
            factor = 0.0 if span <= 1.0e-20 else (distance - cumulative[index]) / span
            return points[index].lerp(points[index + 1], factor)
    return points[-1].copy()


def segments(points: list[Vector]):
    return list(zip(points, points[1:]))


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != "kkchara.headmod.h04-symmetric-line-snap-job.v15":
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned cut-only v013 input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("Pinned cut-only v013 hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v015 output or report")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    target_payload = shape_key_payload_hash(target)
    target_names = shape_key_names(target)
    mayuge_names = shape_key_names(mayuge)
    armature_before = armature_signature(armature)
    donor_before = [vertex.co.copy() for vertex in donor.data.vertices]

    target_indices = group_indices(target, job["targetSeamVertexGroup"])
    donor_indices = group_indices(donor, job["officialSeamVertexGroup"])
    target_chain = ordered_boundary_chain(target, target_indices)
    donor_chain = ordered_boundary_chain(donor, donor_indices)
    target_points = [target.matrix_world @ target.data.vertices[index].co for index in target_chain]
    donor_points = [donor.matrix_world @ donor.data.vertices[index].co for index in donor_chain]
    direct_endpoint_cost = float((donor_points[0] - target_points[0]).length + (donor_points[-1] - target_points[-1]).length)
    reversed_endpoint_cost = float((donor_points[0] - target_points[-1]).length + (donor_points[-1] - target_points[0]).length)
    if reversed_endpoint_cost < direct_endpoint_cost:
        target_chain.reverse()
        target_points.reverse()
    target_cumulative, target_total = cumulative_lengths(target_points)
    donor_cumulative, donor_total = cumulative_lengths(donor_points)
    if target_total <= 0.0 or donor_total <= 0.0:
        raise RuntimeError("Degenerate seam chain length")

    mapped_world = {}
    seam_displacements = {}
    for position, index in enumerate(donor_chain):
        parameter = donor_cumulative[position] / donor_total
        mapped = sample_polyline(target_points, target_cumulative, target_total, parameter)
        mapped_world[index] = mapped
        seam_displacements[index] = mapped - donor_points[position]

    transition_rings = int(job["transitionRings"])
    graph_distance = graph_distances(donor, donor_indices, transition_rings)
    tree = KDTree(len(donor_indices))
    donor_world = [donor.matrix_world @ vertex.co for vertex in donor.data.vertices]
    for index in donor_indices:
        tree.insert(donor_world[index], index)
    tree.balance()
    inverse = donor.matrix_world.inverted()
    moved = set()
    for index, distance in enumerate(graph_distance):
        if distance < 0 or distance > transition_rings:
            continue
        if distance == 0:
            displacement = seam_displacements[index]
            weight = 1.0
        else:
            _point, nearest_seam, _distance = tree.find(donor_world[index])
            displacement = seam_displacements[nearest_seam]
            weight = (transition_rings + 1 - distance) / (transition_rings + 1)
        donor.data.vertices[index].co = inverse @ (donor_world[index] + displacement * weight)
        moved.add(index)
    donor.data.update()
    for polygon in donor.data.polygons:
        polygon.use_smooth = True
    bpy.context.view_layer.update()

    target_segments = segments(target_points)
    donor_snapped_points = [donor.matrix_world @ donor.data.vertices[index].co for index in donor_chain]
    donor_segments = segments(donor_snapped_points)
    forward_distances = [nearest_point_on_segments(point, target_segments)[1] for point in donor_snapped_points]
    reverse_distances = [nearest_point_on_segments(point, donor_segments)[1] for point in target_points]
    tolerance = float(job["maximumOfficialToTargetDistance"])
    if max(forward_distances, default=math.inf) > tolerance:
        raise RuntimeError(f"Official seam left the target seam: {max(forward_distances)}")
    preserved = [index for index in range(len(donor.data.vertices)) if index not in moved]
    preserved_drift = max(
        ((donor.data.vertices[index].co - donor_before[index]).length for index in preserved),
        default=0.0,
    )
    if preserved_drift != 0.0:
        raise RuntimeError(f"Official lower neck changed outside the transition: {preserved_drift}")
    add_seam_group(donor, job["transitionVertexGroup"], sorted(moved))
    add_seam_group(donor, job["preservedLowerNeckVertexGroup"], preserved)
    donor["h04_role"] = "OFFICIAL_LOWER_NECK_SYMMETRIC_ARC_LENGTH_LINE_SNAP"
    donor["h04_transition_rings"] = transition_rings
    bpy.context.scene["h04_symmetric_line_snap_status"] = job["buildStatus"]
    bpy.context.scene["h04_symmetric_line_snap_job"] = str(job_path)
    if shape_key_payload_hash(target) != target_payload:
        raise RuntimeError("Target model changed during official-only line snap")
    if shape_key_names(target) != target_names or shape_key_names(mayuge) != mayuge_names:
        raise RuntimeError("Target Shape Key set changed during official-only line snap")
    if armature_signature(armature) != armature_before:
        raise RuntimeError("Source armature changed during official-only line snap")

    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H04 v015 save failed: {result}")
    payload = {
        "schema": "kkchara.headmod.h04-symmetric-line-snap-build-report.v15",
        "status": job["buildStatus"],
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "method": "official-only open-chain endpoint alignment and normalized arc-length redistribution over the complete target seam; two-ring feather",
        "target": {
            "verticesMoved": 0,
            "seamVertices": len(target_chain),
            "totalShapeKeys": len(target_names) + len(mayuge_names),
            "shapeKeyPayloadSha256": target_payload,
        },
        "officialLowerNeck": {
            "seamVertices": len(donor_chain),
            "transitionRings": transition_rings,
            "movedVertices": len(moved),
            "preservedLowerNeckVertices": len(preserved),
            "preservedLowerNeckMaximumDriftLocal": preserved_drift,
            "officialToTargetSeamDistanceWorld": number_stats(forward_distances),
            "targetToOfficialSeamDistanceWorld": number_stats(reverse_distances),
            "smoothShading": True,
        },
        "sourceArmatureSignature": armature_before,
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "targetVerticesMoved": 0,
        "officialSeamVerticesMoved": len(donor_chain),
        "lowerNeckPreserved": len(preserved),
        "officialToTargetMax": max(forward_distances),
        "targetToOfficialMax": max(reverse_distances),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
