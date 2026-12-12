"""Create a one-to-one 65-point seam by subdividing only the official boundary."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils.kdtree import KDTree

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature
from audit_h04_official_neck_splice_v005 import group_indices
from build_h04_boundary_snap_smooth_v014 import graph_distances
from build_h04_official_neck_splice_v005 import add_seam_group, number_stats, shape_key_names, shape_key_payload_hash
from build_h04_symmetric_line_snap_v015 import ordered_boundary_chain

JOB_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-job.v16"
BUILD_REPORT_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-build-report.v16"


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


def stats(values: list[float]) -> dict:
    return number_stats(values)


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned cut-only v013 input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("Pinned cut-only v013 hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v016 output or report")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    mirror_modifiers = [
        f"{obj.name}:{modifier.name}"
        for obj in (target, donor)
        for modifier in obj.modifiers
        if modifier.type == "MIRROR"
    ]
    if mirror_modifiers:
        raise RuntimeError(f"Unexpected Mirror modifier on H04 seam objects: {mirror_modifiers}")
    target_payload = shape_key_payload_hash(target)
    target_names = shape_key_names(target)
    mayuge_names = shape_key_names(mayuge)
    armature_before = armature_signature(armature)
    donor_before = [vertex.co.copy() for vertex in donor.data.vertices]
    donor_vertex_count_before = len(donor.data.vertices)
    donor_polygon_count_before = len(donor.data.polygons)

    target_chain = ordered_boundary_chain(target, group_indices(target, job["targetSeamVertexGroup"]))
    donor_chain = ordered_boundary_chain(donor, group_indices(donor, job["officialSeamVertexGroup"]))
    target_world = [target.matrix_world @ target.data.vertices[index].co for index in target_chain]
    donor_world = [donor.matrix_world @ donor.data.vertices[index].co for index in donor_chain]
    direct_cost = float((donor_world[0] - target_world[0]).length + (donor_world[-1] - target_world[-1]).length)
    reversed_cost = float((donor_world[0] - target_world[-1]).length + (donor_world[-1] - target_world[0]).length)
    if reversed_cost < direct_cost:
        target_chain.reverse()
        target_world.reverse()
    official_count = len(donor_chain)
    target_count = len(target_chain)
    if official_count > target_count:
        raise RuntimeError("This v016 exact topology path expects the official seam not to exceed the target seam")
    matched_target_positions = [
        round(position * (target_count - 1) / (official_count - 1))
        for position in range(official_count)
    ]
    if len(set(matched_target_positions)) != official_count:
        raise RuntimeError("Point-to-point target assignment is not injective")

    bm = bmesh.new()
    bm.from_mesh(donor.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    source_layer = bm.verts.layers.int.get("h04_source_vertex_index")
    if source_layer is None:
        source_layer = bm.verts.layers.int.new("h04_source_vertex_index")
    target_layer = bm.verts.layers.int.get("h04_target_seam_position")
    if target_layer is None:
        target_layer = bm.verts.layers.int.new("h04_target_seam_position")
    for vertex in bm.verts:
        vertex[source_layer] = vertex.index
        vertex[target_layer] = -1
    for donor_index, target_position in zip(donor_chain, matched_target_positions, strict=True):
        bm.verts[donor_index][target_layer] = target_position
    for position in range(official_count - 1):
        start_index = donor_chain[position]
        end_index = donor_chain[position + 1]
        target_start = matched_target_positions[position]
        target_end = matched_target_positions[position + 1]
        missing_targets = list(range(target_start + 1, target_end))
        if not missing_targets:
            continue
        start = next(vertex for vertex in bm.verts if vertex[source_layer] == start_index)
        end = next(vertex for vertex in bm.verts if vertex[source_layer] == end_index)
        edge = bm.edges.get((start, end))
        if edge is None:
            raise RuntimeError(f"Official seam edge disappeared: {start_index}-{end_index}")
        original_start = start.co.copy()
        original_delta = end.co - start.co
        denominator = float(original_delta.length_squared)
        result = bmesh.ops.subdivide_edges(
            bm,
            edges=[edge],
            cuts=len(missing_targets),
            use_grid_fill=False,
        )
        new_vertices = [item for item in result["geom_inner"] if isinstance(item, bmesh.types.BMVert)]
        if len(new_vertices) != len(missing_targets):
            raise RuntimeError(
                f"Official seam subdivision returned {len(new_vertices)} vertices for {len(missing_targets)} targets"
            )
        new_vertices.sort(
            key=lambda vertex: 0.0
            if denominator <= 1.0e-20
            else float((vertex.co - original_start).dot(original_delta) / denominator)
        )
        for vertex, target_position in zip(new_vertices, missing_targets, strict=True):
            vertex[source_layer] = -1
            vertex[target_layer] = target_position

    inverse = donor.matrix_world.inverted()
    assignment = [vertex for vertex in bm.verts if vertex[target_layer] >= 0]
    for vertex in assignment:
        vertex.co = inverse @ target_world[vertex[target_layer]]
    bm.verts.index_update()
    bm.verts.ensure_lookup_table()
    seam_indices_after = sorted(vertex.index for vertex in assignment)
    inserted_indices_after = sorted(vertex.index for vertex in assignment if vertex[source_layer] < 0)
    bm.to_mesh(donor.data)
    bm.free()
    donor.data.update()
    if len(seam_indices_after) != target_count:
        raise RuntimeError(f"Exact official seam count failed: {len(seam_indices_after)} != {target_count}")

    source_attribute = donor.data.attributes.get("h04_source_vertex_index")
    if source_attribute is None:
        raise RuntimeError("Official source-index attribute was not preserved through subdivision")
    source_indices = [int(item.value) for item in source_attribute.data]
    graph_distance = graph_distances(donor, set(seam_indices_after), int(job["transitionRings"]))
    original_seam_after = [
        index for index in seam_indices_after if source_indices[index] >= 0
    ]
    displacement_by_vertex = {}
    original_world_by_current = {}
    for index in original_seam_after:
        source_index = source_indices[index]
        original_world = donor.matrix_world @ donor_before[source_index]
        original_world_by_current[index] = original_world
        displacement_by_vertex[index] = donor.matrix_world @ donor.data.vertices[index].co - original_world
    tree = KDTree(len(original_seam_after))
    for index in original_seam_after:
        tree.insert(original_world_by_current[index], index)
    tree.balance()
    transition_rings = int(job["transitionRings"])
    transition_vertices = set(seam_indices_after)
    for index, distance in enumerate(graph_distance):
        if distance <= 0 or distance > transition_rings or source_indices[index] < 0:
            continue
        source_world = donor.matrix_world @ donor_before[source_indices[index]]
        _point, nearest_seam, _distance = tree.find(source_world)
        weight = (transition_rings + 1 - distance) / (transition_rings + 1)
        donor.data.vertices[index].co = inverse @ (
            source_world + displacement_by_vertex[nearest_seam] * weight
        )
        transition_vertices.add(index)
    donor.data.update()
    for polygon in donor.data.polygons:
        polygon.use_smooth = True
    bpy.context.view_layer.update()

    preserved_indices = [
        index
        for index, distance in enumerate(graph_distance)
        if distance < 0 or distance > transition_rings
    ]
    preserved_drift = []
    for index in preserved_indices:
        source_index = source_indices[index]
        if source_index < 0:
            continue
        preserved_drift.append(float((donor.data.vertices[index].co - donor_before[source_index]).length))
    if max(preserved_drift, default=0.0) != 0.0:
        raise RuntimeError(f"Official lower neck changed outside transition rings: {max(preserved_drift)}")
    add_seam_group(donor, job["officialSeamVertexGroup"], seam_indices_after)
    add_seam_group(donor, job["insertedSeamVertexGroup"], inserted_indices_after)
    add_seam_group(donor, job["transitionVertexGroup"], sorted(transition_vertices))
    add_seam_group(donor, job["preservedLowerNeckVertexGroup"], preserved_indices)

    final_chain = ordered_boundary_chain(donor, set(seam_indices_after))
    final_world = [donor.matrix_world @ donor.data.vertices[index].co for index in final_chain]
    direct_final_cost = float((final_world[0] - target_world[0]).length + (final_world[-1] - target_world[-1]).length)
    reversed_final_cost = float((final_world[0] - target_world[-1]).length + (final_world[-1] - target_world[0]).length)
    if reversed_final_cost < direct_final_cost:
        final_chain.reverse()
        final_world.reverse()
    pair_distances = [float((official - target_point).length) for official, target_point in zip(final_world, target_world, strict=True)]
    tolerance = float(job["maximumPairedSeamDistance"])
    if max(pair_distances, default=math.inf) > tolerance:
        raise RuntimeError(f"Exact paired seam exceeded tolerance: {max(pair_distances)}")

    donor["h04_role"] = "OFFICIAL_LOWER_NECK_EXACT_65_POINT_TO_POINT_SEAM"
    donor["h04_original_seam_vertices"] = official_count
    donor["h04_inserted_seam_vertices"] = len(inserted_indices_after)
    donor["h04_final_seam_vertices"] = len(final_chain)
    bpy.context.scene["h04_exact_topology_seam_status"] = job["buildStatus"]
    bpy.context.scene["h04_exact_topology_seam_job"] = str(job_path)
    if shape_key_payload_hash(target) != target_payload:
        raise RuntimeError("Target model changed during official-only exact seam construction")
    if shape_key_names(target) != target_names or shape_key_names(mayuge) != mayuge_names:
        raise RuntimeError("Target Shape Key set changed during official-only exact seam construction")
    if armature_signature(armature) != armature_before:
        raise RuntimeError("Source armature changed during official-only exact seam construction")

    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H04 v016 save failed: {result}")
    payload = {
        "schema": BUILD_REPORT_SCHEMA,
        "status": job["buildStatus"],
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "method": [
            "existing official seam vertices matched point-to-point in chain order",
            "one new official boundary vertex inserted for each unmatched target seam vertex",
            "inserted official vertices snapped point-to-point to the remaining target vertices",
            "two-ring official-only displacement feather; target model unchanged",
        ],
        "target": {
            "verticesMoved": 0,
            "seamVertices": target_count,
            "unmatchedSeamVerticesAfter": 0,
            "totalShapeKeys": len(target_names) + len(mayuge_names),
            "shapeKeyPayloadSha256": target_payload,
        },
        "officialLowerNeck": {
            "verticesBefore": donor_vertex_count_before,
            "verticesAfter": len(donor.data.vertices),
            "polygonsBefore": donor_polygon_count_before,
            "polygonsAfter": len(donor.data.polygons),
            "originalSeamVertices": official_count,
            "insertedSeamVertices": len(inserted_indices_after),
            "finalSeamVertices": len(final_chain),
            "pointToPointMatches": len(final_chain),
            "pointToSurfaceFallbackMatches": 0,
            "unmatchedSeamVerticesAfter": 0,
            "pairedSeamDistanceWorld": stats(pair_distances),
            "transitionRings": transition_rings,
            "transitionVertices": len(transition_vertices),
            "preservedLowerNeckVertices": len(preserved_indices),
            "preservedLowerNeckMaximumDriftLocal": max(preserved_drift, default=0.0),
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
        "originalOfficialSeam": official_count,
        "insertedOfficialSeam": len(inserted_indices_after),
        "finalPairedSeam": len(final_chain),
        "unmatchedTarget": 0,
        "unmatchedOfficial": 0,
        "pairedMax": max(pair_distances),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
