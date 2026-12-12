"""Read-only H04 geometry inventory for the accepted H03 head alignment.

The report separates target and official topology, connected components,
materials, open boundaries, and Shape Key motion.  It deliberately performs no
selection, deletion, snapping, joining, or save operation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, deque
from pathlib import Path

import bpy
from mathutils import Vector


SCHEMA = "kkchara.headmod.h04-neck-splice-inspection-job.v1"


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


def vec(value) -> list[float]:
    return [float(axis) for axis in value]


def bounds(points: list[Vector]) -> dict:
    if not points:
        return {"min": None, "max": None, "size": None, "centroid": None}
    minimum = Vector((min(point[i] for point in points) for i in range(3)))
    maximum = Vector((max(point[i] for point in points) for i in range(3)))
    centroid = sum(points, Vector()) / len(points)
    return {
        "min": vec(minimum),
        "max": vec(maximum),
        "size": vec(maximum - minimum),
        "centroid": vec(centroid),
    }


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    rows = sorted(values)
    index = min(len(rows) - 1, max(0, int(round((len(rows) - 1) * fraction))))
    return float(rows[index])


def component_rows(obj: bpy.types.Object) -> list[dict]:
    mesh = obj.data
    adjacency = [set() for _ in mesh.vertices]
    for edge in mesh.edges:
        a, b = edge.vertices
        adjacency[a].add(b)
        adjacency[b].add(a)

    component_index = [-1] * len(mesh.vertices)
    components: list[list[int]] = []
    for start in range(len(mesh.vertices)):
        if component_index[start] >= 0:
            continue
        component_id = len(components)
        queue = deque([start])
        component_index[start] = component_id
        vertices = []
        while queue:
            current = queue.popleft()
            vertices.append(current)
            for neighbour in adjacency[current]:
                if component_index[neighbour] < 0:
                    component_index[neighbour] = component_id
                    queue.append(neighbour)
        components.append(vertices)

    edge_face_counts = Counter()
    polygons_by_component: dict[int, list] = {index: [] for index in range(len(components))}
    for polygon in mesh.polygons:
        component = component_index[polygon.vertices[0]]
        polygons_by_component[component].append(polygon)
        for edge_key in polygon.edge_keys:
            edge_face_counts[tuple(sorted(edge_key))] += 1

    material_names = [slot.material.name if slot.material else "<EMPTY>" for slot in obj.material_slots]
    matrix = obj.matrix_world
    result = []
    for component_id, vertex_indices in enumerate(components):
        vertex_set = set(vertex_indices)
        polygons = polygons_by_component[component_id]
        material_counts = Counter(
            material_names[polygon.material_index]
            if polygon.material_index < len(material_names)
            else f"<MATERIAL_INDEX_{polygon.material_index}>"
            for polygon in polygons
        )
        boundary_edges = [
            edge
            for edge in mesh.edges
            if edge.vertices[0] in vertex_set
            and edge.vertices[1] in vertex_set
            and edge_face_counts[tuple(sorted(edge.vertices))] == 1
        ]
        local_points = [mesh.vertices[index].co.copy() for index in vertex_indices]
        world_points = [matrix @ point for point in local_points]
        result.append({
            "component": component_id,
            "vertexCount": len(vertex_indices),
            "edgeCount": sum(1 for edge in mesh.edges if edge.vertices[0] in vertex_set and edge.vertices[1] in vertex_set),
            "polygonCount": len(polygons),
            "boundaryEdgeCount": len(boundary_edges),
            "localBounds": bounds(local_points),
            "worldBounds": bounds(world_points),
            "materialsByPolygon": dict(material_counts.most_common()),
            "sampleVertexIndices": vertex_indices[:20],
        })
    result.sort(key=lambda row: row["vertexCount"], reverse=True)
    return result


def shape_key_motion(obj: bpy.types.Object, epsilon: float) -> dict:
    keys = obj.data.shape_keys
    if keys is None:
        return {
            "hasShapeKeys": False,
            "basisPresent": False,
            "nonBasisCount": 0,
            "names": [],
            "movingVertexCount": 0,
        }
    blocks = list(keys.key_blocks)
    basis = blocks[0]
    maximum_motion = [0.0] * len(basis.data)
    for block in blocks[1:]:
        for index, (base, target) in enumerate(zip(basis.data, block.data, strict=True)):
            maximum_motion[index] = max(maximum_motion[index], float((target.co - base.co).length))
    moving = [index for index, magnitude in enumerate(maximum_motion) if magnitude > epsilon]
    static = [index for index, magnitude in enumerate(maximum_motion) if magnitude <= epsilon]
    matrix = obj.matrix_world
    return {
        "hasShapeKeys": True,
        "basisPresent": blocks[0].name == "Basis",
        "nonBasisCount": len(blocks) - 1,
        "names": [block.name for block in blocks[1:]],
        "movingVertexCount": len(moving),
        "staticVertexCount": len(static),
        "movingWorldBounds": bounds([matrix @ basis.data[index].co for index in moving]),
        "staticWorldBounds": bounds([matrix @ basis.data[index].co for index in static]),
        "maximumMotionPercentiles": {
            "p50": percentile(maximum_motion, 0.50),
            "p90": percentile(maximum_motion, 0.90),
            "p99": percentile(maximum_motion, 0.99),
            "max": max(maximum_motion, default=0.0),
        },
    }


def object_row(obj: bpy.types.Object, epsilon: float) -> dict:
    mesh = obj.data
    matrix = obj.matrix_world
    world_points = [matrix @ vertex.co for vertex in mesh.vertices]
    material_names = [slot.material.name if slot.material else "<EMPTY>" for slot in obj.material_slots]
    polygon_material_counts = Counter(
        material_names[polygon.material_index]
        if polygon.material_index < len(material_names)
        else f"<MATERIAL_INDEX_{polygon.material_index}>"
        for polygon in mesh.polygons
    )
    return {
        "name": obj.name,
        "parent": obj.parent.name if obj.parent else None,
        "matrixWorld": [[float(value) for value in row] for row in matrix],
        "mesh": {
            "name": mesh.name,
            "vertexCount": len(mesh.vertices),
            "edgeCount": len(mesh.edges),
            "polygonCount": len(mesh.polygons),
            "worldBounds": bounds(world_points),
            "materials": material_names,
            "materialsByPolygon": dict(polygon_material_counts.most_common()),
            "uvLayers": [layer.name for layer in mesh.uv_layers],
            "vertexGroups": [group.name for group in obj.vertex_groups],
        },
        "components": component_rows(obj),
        "shapeKeys": shape_key_motion(obj, epsilon),
    }


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["acceptedH03Blend"]).resolve()
    acceptance = Path(job["acceptedH03Receipt"]).resolve()
    output = Path(job["inspectionReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Inspector did not open the accepted H03 Blend")
    if sha256_file(input_blend) != str(job["acceptedH03BlendSha256"]).lower():
        raise RuntimeError("Accepted H03 Blend SHA-256 mismatch")
    if sha256_file(acceptance) != str(job["acceptedH03ReceiptSha256"]).lower():
        raise RuntimeError("Accepted H03 receipt SHA-256 mismatch")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite inspection report: {output}")
    target = bpy.data.objects.get(job["targetFaceObject"])
    stock = bpy.data.objects.get(job["stockFaceObject"])
    if target is None or target.type != "MESH":
        raise RuntimeError("Target face mesh is missing")
    if stock is None or stock.type != "MESH":
        raise RuntimeError("Official face mesh is missing")

    payload = {
        "schema": "kkchara.headmod.h04-neck-splice-input-inspection.v1",
        "status": "READ_ONLY_H04_INPUTS_INSPECTED",
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "acceptedH03": {
            "path": str(input_blend),
            "sha256": sha256_file(input_blend),
            "acceptanceReceipt": str(acceptance),
            "acceptanceReceiptSha256": sha256_file(acceptance),
        },
        "targetFace": object_row(target, float(job.get("shapeKeyMotionEpsilon", 1.0e-7))),
        "officialFace": object_row(stock, float(job.get("shapeKeyMotionEpsilon", 1.0e-7))),
        "videoAuthority": job["videoAuthority"],
        "mutationsPerformed": 0,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "output": str(output),
        "targetVertices": payload["targetFace"]["mesh"]["vertexCount"],
        "targetShapeKeys": payload["targetFace"]["shapeKeys"]["nonBasisCount"],
        "officialVertices": payload["officialFace"]["mesh"]["vertexCount"],
        "officialShapeKeys": payload["officialFace"]["shapeKeys"]["nonBasisCount"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
