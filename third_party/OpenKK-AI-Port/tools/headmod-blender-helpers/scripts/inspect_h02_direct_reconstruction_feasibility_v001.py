"""Inspect mesh structure needed by direct cross-topology Shape Key reconstruction.

Run inside Blender with the blend to inspect already open. The script is read-only
and prints a compact JSON document between stable marker lines.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def connected_components(obj: bpy.types.Object) -> list[list[int]]:
    parent = list(range(len(obj.data.vertices)))

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    def union(left: int, right: int) -> None:
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for edge in obj.data.edges:
        union(int(edge.vertices[0]), int(edge.vertices[1]))

    groups: dict[int, list[int]] = {}
    for index in range(len(parent)):
        groups.setdefault(find(index), []).append(index)
    return sorted(groups.values(), key=len, reverse=True)


def connected_components_subset(obj: bpy.types.Object, allowed: set[int]) -> list[list[int]]:
    parent = {index: index for index in allowed}

    def find(value: int) -> int:
        while parent[value] != value:
            parent[value] = parent[parent[value]]
            value = parent[value]
        return value

    for edge in obj.data.edges:
        left, right = int(edge.vertices[0]), int(edge.vertices[1])
        if left in parent and right in parent:
            left_root, right_root = find(left), find(right)
            if left_root != right_root:
                parent[right_root] = left_root
    groups: dict[int, list[int]] = {}
    for index in allowed:
        groups.setdefault(find(index), []).append(index)
    return sorted(groups.values(), key=len, reverse=True)


def bounds(obj: bpy.types.Object, indices: list[int]) -> dict[str, list[float]]:
    coordinates = [obj.data.vertices[index].co for index in indices]
    return {
        "minimum": [float(min(co[axis] for co in coordinates)) for axis in range(3)],
        "maximum": [float(max(co[axis] for co in coordinates)) for axis in range(3)],
    }


def material_counts(obj: bpy.types.Object) -> dict[str, int]:
    names = [slot.material.name if slot.material else f"<empty:{index}>" for index, slot in enumerate(obj.material_slots)]
    counts = {name: 0 for name in names}
    for polygon in obj.data.polygons:
        if polygon.material_index < len(names):
            counts[names[polygon.material_index]] += 1
    return counts


def material_vertex_summary(obj: bpy.types.Object) -> dict[str, dict]:
    assignments = vertex_materials(obj)
    names = sorted({name for vertex_names in assignments for name in vertex_names})
    result = {}
    for name in names:
        indices = [index for index, vertex_names in enumerate(assignments) if name in vertex_names]
        components = connected_components_subset(obj, set(indices))
        result[name] = {
            "vertices": len(indices),
            "bounds": bounds(obj, indices) if indices else None,
            "componentCount": len(components),
            "largestComponents": [
                {"vertices": len(component), "bounds": bounds(obj, component)} for component in components[:12]
            ],
        }
    return result


def shape_key_summary(obj: bpy.types.Object) -> dict:
    if obj.data.shape_keys is None:
        return {"count": 0, "groups": {}}
    keys = obj.data.shape_keys.key_blocks
    groups: dict[str, int] = {}
    for key in keys[1:]:
        prefix = key.name.split(".", 1)[0] if "." in key.name else "other"
        groups[prefix] = groups.get(prefix, 0) + 1
    return {"count": len(keys) - 1, "groups": groups}


def requested_keys() -> list[str]:
    if "--" not in sys.argv:
        return []
    args = sys.argv[sys.argv.index("--") + 1 :]
    if "--keys" not in args:
        return []
    index = args.index("--keys") + 1
    return [value for value in args[index].split(",") if value]


def vertex_materials(obj: bpy.types.Object) -> list[set[str]]:
    names = [slot.material.name if slot.material else f"<empty:{index}>" for index, slot in enumerate(obj.material_slots)]
    assignments = [set() for _ in obj.data.vertices]
    for polygon in obj.data.polygons:
        name = names[polygon.material_index] if polygon.material_index < len(names) else "<invalid>"
        for vertex_index in polygon.vertices:
            assignments[vertex_index].add(name)
    return assignments


def requested_key_summaries(obj: bpy.types.Object, names: list[str]) -> list[dict]:
    if obj.data.shape_keys is None:
        return []
    keys = obj.data.shape_keys.key_blocks
    basis = np.asarray([vertex.co[:] for vertex in keys[0].data], dtype=np.float64)
    assignments = vertex_materials(obj)
    summaries = []
    for name in names:
        key = keys.get(name)
        if key is None:
            continue
        coordinates = np.asarray([vertex.co[:] for vertex in key.data], dtype=np.float64)
        lengths = np.linalg.norm(coordinates - basis, axis=1)
        changed = np.flatnonzero(lengths > 1e-8)
        material_changed: dict[str, int] = {}
        for vertex_index in changed:
            for material in assignments[int(vertex_index)] or {"<unassigned>"}:
                material_changed[material] = material_changed.get(material, 0) + 1
        summaries.append(
            {
                "name": name,
                "changedVertices": int(len(changed)),
                "maximumDelta": float(lengths.max(initial=0.0)),
                "rmsChangedDelta": float(np.sqrt(np.mean(lengths[changed] ** 2))) if len(changed) else 0.0,
                "changedBounds": bounds(obj, [int(index) for index in changed]) if len(changed) else None,
                "changedVerticesByMaterial": dict(sorted(material_changed.items())),
                "sides": {
                    label: {
                        "changedVertices": int(len(side_indices)),
                        "rmsChangedDelta": float(np.sqrt(np.mean(lengths[side_indices] ** 2))) if len(side_indices) else 0.0,
                        "maximumDelta": float(lengths[side_indices].max(initial=0.0)),
                    }
                    for label, side_indices in (
                        ("negativeX", changed[basis[changed, 0] < 0.0]),
                        ("positiveX", changed[basis[changed, 0] > 0.0]),
                    )
                },
            }
        )
    return summaries


def object_summary(obj: bpy.types.Object, names: list[str]) -> dict:
    components = connected_components(obj)
    return {
        "name": obj.name,
        "vertices": len(obj.data.vertices),
        "edges": len(obj.data.edges),
        "polygons": len(obj.data.polygons),
        "materials": material_counts(obj),
        "materialVertices": material_vertex_summary(obj),
        "shapeKeys": shape_key_summary(obj),
        "requestedKeys": requested_key_summaries(obj, names),
        "componentCount": len(components),
        "largestComponents": [
            {"vertices": len(component), "bounds": bounds(obj, component)}
            for component in components[:20]
        ],
    }


blend_path = Path(bpy.data.filepath)
names = requested_keys()
report = {
    "schema": "kkchara.headmod.h02-direct-reconstruction-feasibility.v1",
    "blend": str(blend_path),
    "blendSha256": sha256(blend_path),
    "requestedKeys": names,
    "objects": [object_summary(obj, names) for obj in bpy.data.objects if obj.type == "MESH" and obj.data.shape_keys],
}
print("H02_DIRECT_RECONSTRUCTION_FEASIBILITY_JSON_BEGIN")
print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
print("H02_DIRECT_RECONSTRUCTION_FEASIBILITY_JSON_END")
