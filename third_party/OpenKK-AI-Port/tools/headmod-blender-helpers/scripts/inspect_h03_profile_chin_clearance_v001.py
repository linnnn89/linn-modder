"""Read-only profile-contour probe for mouth-pivot head scaling before neck work."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--bins", type=int, default=36)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def changed_centroid(obj, key_name: str, epsilon: float) -> Vector:
    keys = obj.data.shape_keys.key_blocks
    basis = keys["Basis"]
    key = keys[key_name]
    points = [
        obj.matrix_world @ base.co
        for base, target in zip(basis.data, key.data, strict=True)
        if (target.co - base.co).length > epsilon
    ]
    return sum(points, Vector()) / len(points)


def material_vertex_indices(obj, accepted_tokens: list[str]) -> set[int]:
    tokens = [token.casefold() for token in accepted_tokens]
    indices: set[int] = set()
    for polygon in obj.data.polygons:
        material = obj.material_slots[polygon.material_index].material if polygon.material_index < len(obj.material_slots) else None
        name = material.name.casefold() if material else ""
        if any(token in name for token in tokens):
            indices.update(int(index) for index in polygon.vertices)
    return indices


def profile(obj, indices: set[int], mouth: Vector, bin_count: int) -> dict:
    basis = obj.data.shape_keys.key_blocks["Basis"] if obj.data.shape_keys else None
    coordinates = basis.data if basis is not None else obj.data.vertices
    points = [obj.matrix_world @ coordinates[index].co for index in sorted(indices)]
    x_min = min(point.x for point in points)
    x_max = max(point.x for point in points)
    center_half_width = max(0.008, (x_max - x_min) * 0.06)
    center = [point for point in points if abs(point.x) <= center_half_width]
    z_min = min(point.z for point in center)
    z_max = float(mouth.z + 0.025)
    step = (z_max - z_min) / bin_count
    rows = []
    for index in range(bin_count):
        lower = z_min + index * step
        upper = lower + step
        bucket = [point for point in center if lower <= point.z < upper]
        if not bucket:
            continue
        anterior = min(bucket, key=lambda point: point.y)
        rows.append({
            "zCenter": float((lower + upper) * 0.5),
            "anteriorY": float(anterior.y),
            "anteriorPoint": [float(value) for value in anterior],
            "count": len(bucket),
        })
    return {
        "mouthDiagnostic": [float(value) for value in mouth],
        "centerHalfWidth": center_half_width,
        "skinBounds": {
            "minimum": [float(min(point[axis] for point in points)) for axis in range(3)],
            "maximum": [float(max(point[axis] for point in points)) for axis in range(3)],
        },
        "profileBinsBottomToMouth": rows,
    }


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    source = bpy.data.objects[job["sourceFaceObject"]]
    stock = bpy.data.objects[job["stockFaceObject"]]
    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    source_mouth = changed_centroid(source, job["mouthDiagnosticKey"], epsilon)
    stock_mouth = changed_centroid(stock, job["stockMouthDiagnosticKey"], epsilon)
    source_indices = material_vertex_indices(source, ["facea"])
    stock_indices = material_vertex_indices(stock, ["cf_m_face"])
    if not source_indices or not stock_indices:
        raise RuntimeError("Could not identify source or stock skin material vertices")
    result = {
        "schema": "kkchara.headmod.h03-profile-chin-clearance-inspection.v1",
        "status": "READ_ONLY_PROFILE_CONTOUR_INSPECTED_NO_NECK_MUTATION",
        "source": profile(source, source_indices, source_mouth, int(args.bins)),
        "stock": profile(stock, stock_indices, stock_mouth, int(args.bins)),
    }
    print("H03_CHIN_PROFILE " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
