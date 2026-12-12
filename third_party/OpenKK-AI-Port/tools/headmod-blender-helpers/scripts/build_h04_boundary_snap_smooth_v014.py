"""Snap only the official cut boundary to the target boundary and feather two rings."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import deque
from pathlib import Path

import bpy
from mathutils.kdtree import KDTree

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature
from audit_h04_official_neck_splice_v005 import group_indices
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


def boundary_segments(obj: bpy.types.Object, indices: set[int]):
    edge_faces = {}
    for polygon in obj.data.polygons:
        for edge in polygon.edge_keys:
            key = tuple(sorted(edge))
            edge_faces[key] = edge_faces.get(key, 0) + 1
    return [
        (
            obj.matrix_world @ obj.data.vertices[edge.vertices[0]].co,
            obj.matrix_world @ obj.data.vertices[edge.vertices[1]].co,
        )
        for edge in obj.data.edges
        if edge.vertices[0] in indices
        and edge.vertices[1] in indices
        and edge_faces.get(tuple(sorted(edge.vertices)), 0) == 1
    ]


def graph_distances(obj: bpy.types.Object, seeds: set[int], maximum: int) -> list[int]:
    adjacency = [set() for _ in obj.data.vertices]
    for edge in obj.data.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    distances = [-1] * len(adjacency)
    queue = deque()
    for index in seeds:
        distances[index] = 0
        queue.append(index)
    while queue:
        current = queue.popleft()
        if distances[current] >= maximum:
            continue
        for neighbour in adjacency[current]:
            if distances[neighbour] < 0:
                distances[neighbour] = distances[current] + 1
                queue.append(neighbour)
    return distances


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != "kkchara.headmod.h04-boundary-snap-smooth-job.v14":
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned cut-only v013 input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("Pinned cut-only v013 hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v014 output or report")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    target_payload_before = shape_key_payload_hash(target)
    target_names = shape_key_names(target)
    mayuge_names = shape_key_names(mayuge)
    armature_before = armature_signature(armature)
    donor_before = [vertex.co.copy() for vertex in donor.data.vertices]
    target_seam = group_indices(target, job["targetSeamVertexGroup"])
    donor_seam = group_indices(donor, job["officialSeamVertexGroup"])
    segments = boundary_segments(target, target_seam)
    if not segments or not donor_seam:
        raise RuntimeError("Cut-only seam groups do not define usable boundaries")

    donor_world = [donor.matrix_world @ vertex.co for vertex in donor.data.vertices]
    seam_displacements = {}
    pre_distances = []
    for index in donor_seam:
        nearest, distance = nearest_point_on_segments(donor_world[index], segments)
        seam_displacements[index] = nearest - donor_world[index]
        pre_distances.append(distance)
    tree = KDTree(len(donor_seam))
    for index in donor_seam:
        tree.insert(donor_world[index], index)
    tree.balance()
    transition_rings = int(job["transitionRings"])
    distances = graph_distances(donor, donor_seam, transition_rings)
    inverse = donor.matrix_world.inverted()
    moved_indices = []
    for index, graph_distance in enumerate(distances):
        if graph_distance < 0 or graph_distance > transition_rings:
            continue
        if graph_distance == 0:
            displacement = seam_displacements[index]
            weight = 1.0
        else:
            _point, nearest_seam, _distance = tree.find(donor_world[index])
            displacement = seam_displacements[nearest_seam]
            weight = (transition_rings + 1 - graph_distance) / (transition_rings + 1)
        moved_world = donor_world[index] + displacement * weight
        donor.data.vertices[index].co = inverse @ moved_world
        moved_indices.append(index)
    donor.data.update()
    for polygon in donor.data.polygons:
        polygon.use_smooth = True
    bpy.context.view_layer.update()

    post_distances = []
    for index in donor_seam:
        _nearest, distance = nearest_point_on_segments(
            donor.matrix_world @ donor.data.vertices[index].co,
            segments,
        )
        post_distances.append(distance)
    tolerance = float(job["maximumSeamDistance"])
    if max(post_distances, default=math.inf) > tolerance:
        raise RuntimeError(f"Boundary snap exceeded tolerance: {max(post_distances)}")
    moved_set = set(moved_indices)
    preserved_indices = [index for index in range(len(donor.data.vertices)) if index not in moved_set]
    preserved_max_drift = max(
        ((donor.data.vertices[index].co - donor_before[index]).length for index in preserved_indices),
        default=0.0,
    )
    if preserved_max_drift != 0.0:
        raise RuntimeError(f"Lower official neck changed outside transition rings: {preserved_max_drift}")
    add_seam_group(donor, job["transitionVertexGroup"], sorted(moved_set))
    add_seam_group(donor, job["preservedLowerNeckVertexGroup"], preserved_indices)
    donor["h04_role"] = "OFFICIAL_LOWER_NECK_BOUNDARY_SNAPPED_TWO_RING_FEATHER"
    donor["h04_transition_rings"] = transition_rings
    bpy.context.scene["h04_boundary_snap_status"] = job["buildStatus"]
    bpy.context.scene["h04_boundary_snap_job"] = str(job_path)
    if shape_key_payload_hash(target) != target_payload_before:
        raise RuntimeError("Target face Shape Key payload changed during boundary snap")
    if shape_key_names(target) != target_names or shape_key_names(mayuge) != mayuge_names:
        raise RuntimeError("Target Shape Key names/order changed during boundary snap")
    if armature_signature(armature) != armature_before:
        raise RuntimeError("Source armature changed during boundary snap")

    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H04 v014 save failed: {result}")
    payload = {
        "schema": "kkchara.headmod.h04-boundary-snap-smooth-build-report.v14",
        "status": job["buildStatus"],
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "method": "official seam vertices snap to nearest target seam segment; two graph rings receive linearly faded displacement; smooth shading only",
        "target": {
            "seamVertices": len(target_seam),
            "totalShapeKeys": len(target_names) + len(mayuge_names),
            "shapeKeyPayloadSha256": target_payload_before,
        },
        "officialLowerNeck": {
            "vertices": len(donor.data.vertices),
            "polygons": len(donor.data.polygons),
            "seamVertices": len(donor_seam),
            "transitionRings": transition_rings,
            "movedVertices": len(moved_set),
            "preservedLowerNeckVertices": len(preserved_indices),
            "preservedLowerNeckMaximumDriftLocal": preserved_max_drift,
            "preSnapSeamDistanceWorld": number_stats(pre_distances),
            "postSnapSeamDistanceWorld": number_stats(post_distances),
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
    print(json.dumps({"status": payload["status"], "seamMoved": len(donor_seam), "transitionMoved": len(moved_set), "lowerNeckPreserved": len(preserved_indices), "seamMax": max(post_distances)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
