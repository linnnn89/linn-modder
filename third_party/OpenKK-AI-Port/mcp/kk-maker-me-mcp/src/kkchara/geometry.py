from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class MeshData:
    vertices: np.ndarray
    triangles: np.ndarray


def load_points(path: str | Path) -> np.ndarray:
    return load_mesh(path).vertices


def load_mesh(path: str | Path) -> MeshData:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    suffix = source.suffix.casefold()
    if suffix == ".ply":
        mesh = _load_ply(source)
    elif suffix == ".obj":
        mesh = _load_obj(source)
    else:
        raise ValueError(f"unsupported mesh format: {source.suffix}")
    if mesh.vertices.ndim != 2 or mesh.vertices.shape[1] != 3 or mesh.vertices.shape[0] == 0:
        raise ValueError("mesh must contain at least one XYZ vertex")
    if not np.all(np.isfinite(mesh.vertices)):
        raise ValueError("mesh contains a non-finite vertex")
    if mesh.triangles.ndim != 2 or mesh.triangles.shape[1] != 3:
        raise ValueError("mesh triangles must be an [n, 3] array")
    if mesh.triangles.size and (
        int(np.min(mesh.triangles)) < 0 or int(np.max(mesh.triangles)) >= mesh.vertices.shape[0]
    ):
        raise ValueError("mesh contains a face index outside the vertex array")
    return mesh


def boundary_loops(mesh: MeshData) -> list[np.ndarray]:
    """Return ordered vertex indices for every manifold open boundary loop."""
    edge_counts: dict[tuple[int, int], int] = {}
    for triangle in mesh.triangles:
        a, b, c = (int(value) for value in triangle)
        for first, second in ((a, b), (b, c), (c, a)):
            edge = (first, second) if first < second else (second, first)
            edge_counts[edge] = edge_counts.get(edge, 0) + 1

    adjacency: dict[int, list[int]] = {}
    for (first, second), count in edge_counts.items():
        if count != 1:
            continue
        adjacency.setdefault(first, []).append(second)
        adjacency.setdefault(second, []).append(first)
    invalid = sorted(vertex for vertex, neighbors in adjacency.items() if len(neighbors) != 2)
    if invalid:
        preview = ", ".join(str(value) for value in invalid[:8])
        raise ValueError(f"mesh boundary is non-manifold at vertices: {preview}")

    remaining = set(adjacency)
    loops: list[np.ndarray] = []
    while remaining:
        start = min(remaining)
        loop = [start]
        previous: int | None = None
        current = start
        while True:
            candidates = sorted(neighbor for neighbor in adjacency[current] if neighbor != previous)
            if previous is None:
                next_vertex = candidates[0]
            elif len(candidates) == 1:
                next_vertex = candidates[0]
            else:
                raise ValueError("mesh boundary traversal encountered an ambiguous branch")
            if next_vertex == start:
                break
            if next_vertex in loop:
                raise ValueError("mesh boundary closes on a vertex other than its start")
            loop.append(next_vertex)
            previous, current = current, next_vertex
        if len(loop) < 3:
            raise ValueError("mesh boundary loop has fewer than three vertices")
        remaining.difference_update(loop)
        loops.append(np.asarray(loop, dtype=np.int64))
    return sorted(loops, key=lambda item: (-item.size, int(np.min(item))))


def connected_vertex_components(mesh: MeshData) -> list[np.ndarray]:
    adjacency: list[set[int]] = [set() for _ in range(mesh.vertices.shape[0])]
    for triangle in mesh.triangles:
        a, b, c = (int(value) for value in triangle)
        adjacency[a].update((b, c))
        adjacency[b].update((a, c))
        adjacency[c].update((a, b))
    remaining = set(range(mesh.vertices.shape[0]))
    components = []
    while remaining:
        start = min(remaining)
        stack = [start]
        component = []
        remaining.remove(start)
        while stack:
            current = stack.pop()
            component.append(current)
            new_vertices = adjacency[current].intersection(remaining)
            remaining.difference_update(new_vertices)
            stack.extend(new_vertices)
        components.append(np.asarray(sorted(component), dtype=np.int64))
    return sorted(components, key=lambda item: (-item.size, int(item[0])))


def _triangulate(indices: list[int], triangles: list[tuple[int, int, int]]) -> None:
    if len(indices) < 3:
        raise ValueError("mesh face has fewer than three vertices")
    for index in range(1, len(indices) - 1):
        triangles.append((indices[0], indices[index], indices[index + 1]))


def _load_ply(path: Path) -> MeshData:
    with path.open("rb") as handle:
        header_lines: list[str] = []
        while True:
            line = handle.readline()
            if not line:
                raise ValueError("PLY header is incomplete")
            decoded = line.decode("ascii").strip()
            header_lines.append(decoded)
            if decoded == "end_header":
                break
        if header_lines[0] != "ply":
            raise ValueError("file is not a PLY document")
        format_lines = [line for line in header_lines if line.startswith("format ")]
        if format_lines != ["format binary_little_endian 1.0"]:
            raise ValueError("only binary_little_endian PLY 1.0 is supported")
        vertex_lines = [line for line in header_lines if line.startswith("element vertex ")]
        if len(vertex_lines) != 1:
            raise ValueError("PLY must declare exactly one vertex element")
        vertex_count = int(vertex_lines[0].split()[2])

        vertex_start = header_lines.index(vertex_lines[0]) + 1
        property_lines = []
        for line in header_lines[vertex_start:]:
            if line.startswith("element ") or line == "end_header":
                break
            if line.startswith("property "):
                property_lines.append(line)
        if property_lines != ["property float x", "property float y", "property float z"]:
            raise ValueError("PLY vertex data must contain only float x/y/z properties")

        payload = handle.read(vertex_count * 12)
        if len(payload) != vertex_count * 12:
            raise ValueError("PLY vertex payload is truncated")
        vertices = np.frombuffer(payload, dtype="<f4").reshape(vertex_count, 3).astype(np.float64)

        face_lines = [line for line in header_lines if line.startswith("element face ")]
        if not face_lines:
            return MeshData(vertices, np.empty((0, 3), dtype=np.int64))
        if len(face_lines) != 1:
            raise ValueError("PLY must declare at most one face element")
        face_count = int(face_lines[0].split()[2])
        face_start = header_lines.index(face_lines[0]) + 1
        face_properties = []
        for line in header_lines[face_start:]:
            if line.startswith("element ") or line == "end_header":
                break
            if line.startswith("property "):
                face_properties.append(line)
        if face_properties != ["property list uchar int vertex_indices"]:
            raise ValueError("PLY faces must use a uchar/int vertex_indices list")

        triangles: list[tuple[int, int, int]] = []
        for _ in range(face_count):
            count_data = handle.read(1)
            if len(count_data) != 1:
                raise ValueError("PLY face payload is truncated")
            index_count = count_data[0]
            index_data = handle.read(index_count * 4)
            if len(index_data) != index_count * 4:
                raise ValueError("PLY face payload is truncated")
            indices = list(struct.unpack(f"<{index_count}i", index_data))
            _triangulate(indices, triangles)
        return MeshData(vertices, np.asarray(triangles, dtype=np.int64).reshape(-1, 3))


def _load_obj(path: Path) -> MeshData:
    vertices = []
    triangles: list[tuple[int, int, int]] = []
    with path.open("r", encoding="utf-8", errors="strict") as handle:
        for line in handle:
            if line.startswith("v "):
                fields = line.split()
                if len(fields) < 4:
                    raise ValueError("OBJ vertex line has fewer than three components")
                vertices.append([float(fields[1]), float(fields[2]), float(fields[3])])
            elif line.startswith("f "):
                fields = line.split()[1:]
                indices = []
                for field in fields:
                    vertex_field = field.split("/", 1)[0]
                    if not vertex_field:
                        raise ValueError("OBJ face is missing a vertex index")
                    raw_index = int(vertex_field)
                    index = raw_index - 1 if raw_index > 0 else len(vertices) + raw_index
                    indices.append(index)
                _triangulate(indices, triangles)
    return MeshData(
        np.asarray(vertices, dtype=np.float64),
        np.asarray(triangles, dtype=np.int64).reshape(-1, 3),
    )
