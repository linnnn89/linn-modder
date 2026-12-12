"""Measure H04 cut-frontier Shape Key motion and pre-snap seam distances."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, deque
from pathlib import Path

import bpy
from mathutils import Vector


CANDIDATES = [
    ("A", 0.65, 0.012),
    ("B", 0.75, 0.015),
    ("C", 0.85, 0.018),
    ("D", 0.95, 0.020),
    ("E", 0.75, 0.022),
    ("F", 0.85, 0.025),
]


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def component_ids(mesh: bpy.types.Mesh) -> list[int]:
    adjacency = [set() for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)
    result = [-1] * len(mesh.vertices)
    next_id = 0
    for start in range(len(mesh.vertices)):
        if result[start] >= 0:
            continue
        queue = deque([start])
        result[start] = next_id
        while queue:
            current = queue.popleft()
            for neighbour in adjacency[current]:
                if result[neighbour] < 0:
                    result[neighbour] = next_id
                    queue.append(neighbour)
        next_id += 1
    return result


def subset(mesh, preliminary_keep: list[bool]) -> tuple[set[int], list, set[tuple[int, int]], set[int]]:
    polygons = [polygon for polygon in mesh.polygons if all(preliminary_keep[index] for index in polygon.vertices)]
    used = {index for polygon in polygons for index in polygon.vertices}
    retained_edge_face_count = Counter()
    original_edge_face_count = Counter()
    for polygon in mesh.polygons:
        for edge in polygon.edge_keys:
            original_edge_face_count[tuple(sorted(edge))] += 1
    for polygon in polygons:
        for edge in polygon.edge_keys:
            retained_edge_face_count[tuple(sorted(edge))] += 1
    cut_edges = {
        edge for edge, count in retained_edge_face_count.items()
        if count == 1 and original_edge_face_count[edge] > 1
    }
    frontier = {index for edge in cut_edges for index in edge}
    return used, polygons, cut_edges, frontier


def maximum_shape_motion(obj: bpy.types.Object) -> list[float]:
    keys = obj.data.shape_keys
    if keys is None:
        return [0.0] * len(obj.data.vertices)
    basis = keys.key_blocks[0]
    result = [0.0] * len(basis.data)
    for key in keys.key_blocks[1:]:
        for index, (base, target) in enumerate(zip(basis.data, key.data, strict=True)):
            result[index] = max(result[index], float((target.co - base.co).length))
    return result


def nearest_distance(point: Vector, segments: list[tuple[Vector, Vector]]) -> float:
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


def stats(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "min": None, "mean": None, "max": None}
    return {
        "count": len(values),
        "min": min(values),
        "mean": sum(values) / len(values),
        "max": max(values),
    }


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite report: {output}")
    target = bpy.data.objects[job["targetFaceObject"]]
    stock = bpy.data.objects[job["stockFaceObject"]]
    target_ids = component_ids(target.data)
    stock_ids = component_ids(stock.data)
    target_basis = target.data.shape_keys.key_blocks[0]
    stock_basis = stock.data.shape_keys.key_blocks[0]
    target_world = [target.matrix_world @ item.co for item in target_basis.data]
    stock_world = [stock.matrix_world @ item.co for item in stock_basis.data]
    motion = maximum_shape_motion(target)
    rows = []
    for label, slope, intercept in CANDIDATES:
        line = lambda point, s=slope, i=intercept: s * float(point.y) + i
        target_prelim = [not (target_ids[index] == 1 and float(point.z) < line(point)) for index, point in enumerate(target_world)]
        stock_prelim = [stock_ids[index] == 2 and float(point.z) <= line(point) for index, point in enumerate(stock_world)]
        target_used, _, target_cut_edges, target_frontier = subset(target.data, target_prelim)
        stock_used, _, stock_cut_edges, stock_frontier = subset(stock.data, stock_prelim)
        target_segments = [(target_world[a], target_world[b]) for a, b in target_cut_edges]
        seam_distances = [nearest_distance(stock_world[index], target_segments) for index in stock_frontier]
        frontier_motion = [motion[index] for index in target_frontier]
        deleted_motion = [motion[index] for index in range(len(motion)) if index not in target_used]
        rows.append({
            "candidate": label,
            "slope": slope,
            "intercept": intercept,
            "targetKeptVertices": len(target_used),
            "targetDeletedVertices": len(target_world) - len(target_used),
            "targetCutEdges": len(target_cut_edges),
            "targetFrontierVertices": len(target_frontier),
            "targetFrontierShapeKeyMotionLocal": stats(frontier_motion),
            "targetFrontierMovingOver1e7": sum(value > 1.0e-7 for value in frontier_motion),
            "targetFrontierMovingOver1e3": sum(value > 1.0e-3 for value in frontier_motion),
            "targetDeletedShapeKeyMotionLocal": stats(deleted_motion),
            "officialDonorKeptVertices": len(stock_used),
            "officialDonorCutEdges": len(stock_cut_edges),
            "officialDonorFrontierVertices": len(stock_frontier),
            "preSnapDonorFrontierToTargetCutDistanceWorld": stats(seam_distances),
        })
    payload = {
        "schema": "kkchara.headmod.h04-neck-cut-motion-analysis.v1",
        "status": "H04_NECK_CUT_MOTION_AND_SEAM_ANALYZED_READ_ONLY",
        "blend": bpy.data.filepath,
        "job": str(args.job.resolve()),
        "candidates": rows,
        "mutationsPerformed": 0,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "output": str(output), "candidates": len(rows)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
