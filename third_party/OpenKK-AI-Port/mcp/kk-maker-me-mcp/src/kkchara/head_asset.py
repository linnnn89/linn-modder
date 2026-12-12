from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .geometry import MeshData, load_mesh

SKINNING_SCHEMA = "kkchara.skinning.v1"
_HEX_FIELD = r'(?ms)^(?P<prefix>\s*{field}: ")(?P<body>.*?)(?P<suffix>"\s*)$'


@dataclass(frozen=True)
class UnityMeshAsset:
    text: str
    vertex_count: int
    payload: bytes
    payload_body: str
    vertices: np.ndarray
    normals: np.ndarray
    tangents: np.ndarray
    triangles: np.ndarray
    index_payload: bytes
    index_body: str


@dataclass(frozen=True)
class UnityBlendShapeData:
    records: tuple[tuple[int, np.ndarray], ...]
    frames: tuple[tuple[int, int], ...]
    channels: tuple[tuple[str, int, int], ...]


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest().upper()


def _field_match(text: str, field: str) -> re.Match[str]:
    match = re.search(_HEX_FIELD.format(field=re.escape(field)), text)
    if match is None:
        raise ValueError(f"Unity Mesh asset is missing {field}")
    return match


def _decode_hex(body: str, field: str) -> bytes:
    encoded = re.sub(r"[^0-9a-fA-F]", "", body)
    if len(encoded) % 2:
        raise ValueError(f"{field} contains an odd number of hexadecimal digits")
    try:
        return bytes.fromhex(encoded)
    except ValueError as exc:
        raise ValueError(f"{field} is not valid hexadecimal data") from exc


def _replace_hex_body(body: str, payload: bytes) -> str:
    encoded = payload.hex()
    result: list[str] = []
    offset = 0
    for character in body:
        if character in "0123456789abcdefABCDEF":
            if offset >= len(encoded):
                raise ValueError("replacement payload is shorter than the serialized field")
            result.append(encoded[offset])
            offset += 1
        else:
            result.append(character)
    if offset != len(encoded):
        raise ValueError("replacement payload length differs from the serialized field")
    return "".join(result)


_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?"
_SHAPE_VERTEX_PATTERN = re.compile(
    rf"(?m)^(?P<prefix>\s*- vertex: \{{x: )(?P<x>{_NUMBER})(?P<xy>, y: )"
    rf"(?P<y>{_NUMBER})(?P<yz>, z: )(?P<z>{_NUMBER})(?P<suffix>\}}\s*$\n"
    rf"\s+normal: \{{x: {_NUMBER}, y: {_NUMBER}, z: {_NUMBER}\}}\s*$\n"
    rf"\s+tangent: \{{x: {_NUMBER}, y: {_NUMBER}, z: {_NUMBER}\}}\s*$\n"
    rf"\s+index: (?P<index>\d+)\s*$)"
)


def _blend_shape_section(text: str) -> str:
    start = text.index("  m_Shapes:")
    end = text.index("  m_BindPose:", start)
    return text[start:end]


def _parse_blend_shapes(text: str, vertex_count: int) -> UnityBlendShapeData:
    section = _blend_shape_section(text)
    records: list[tuple[int, np.ndarray]] = []
    for match in _SHAPE_VERTEX_PATTERN.finditer(section):
        index = int(match.group("index"))
        if index < 0 or index >= vertex_count:
            raise ValueError("blend shape references a vertex outside m_VertexCount")
        delta = np.asarray(
            [float(match.group("x")), float(match.group("y")), float(match.group("z"))],
            dtype=np.float64,
        )
        if np.any(~np.isfinite(delta)):
            raise ValueError("blend shape contains a non-finite vertex delta")
        records.append((index, delta))

    frames = tuple(
        (int(match.group(1)), int(match.group(2)))
        for match in re.finditer(
            r"(?m)^\s*- firstVertex: (\d+)\s*$\n\s+vertexCount: (\d+)\s*$",
            section,
        )
    )
    channels = tuple(
        (match.group(1).strip(), int(match.group(2)), int(match.group(3)))
        for match in re.finditer(
            r"(?m)^\s*- name: (.*?)\s*$\n"
            r"\s+nameHash: \d+\s*$\n"
            r"\s+frameIndex: (\d+)\s*$\n"
            r"\s+frameCount: (\d+)\s*$",
            section,
        )
    )
    for first, count in frames:
        if first < 0 or count < 0 or first + count > len(records):
            raise ValueError("blend shape frame references records outside the vertex array")
    for _name, first, count in channels:
        if first < 0 or count < 0 or first + count > len(frames):
            raise ValueError("blend shape channel references frames outside the shape array")
    return UnityBlendShapeData(tuple(records), frames, channels)


def load_unity_blend_shapes(path: str | Path) -> dict[str, np.ndarray]:
    """Return dense local-space deltas for every single-frame Koikatu face channel."""
    asset = load_unity_mesh_asset(path)
    data = _parse_blend_shapes(asset.text, asset.vertex_count)
    result: dict[str, np.ndarray] = {}
    for name, frame_index, frame_count in data.channels:
        if frame_count != 1:
            raise ValueError(f"blend shape channel {name!r} has {frame_count} frames")
        first, count = data.frames[frame_index]
        dense = np.zeros((asset.vertex_count, 3), dtype=np.float64)
        for index, delta in data.records[first : first + count]:
            dense[index] = delta
        result[name] = dense
    return result


def _require_mesh_vertex_layout(text: str, vertex_count: int, data_size: int) -> None:
    section_match = re.search(
        r"(?ms)^\s*m_Channels:\s*\n(?P<body>.*?)^\s*m_DataSize:\s*(?P<size>\d+)\s*$",
        text,
    )
    if section_match is None:
        raise ValueError("Unity Mesh asset has no readable vertex-channel table")
    channels = []
    for match in re.finditer(
        r"(?ms)^\s*- stream: (\d+)\s*\n\s*offset: (\d+)\s*\n\s*format: (\d+)\s*\n\s*dimension: (\d+)\s*$",
        section_match.group("body"),
    ):
        channels.append(tuple(int(match.group(index)) for index in range(1, 5)))
    if len(channels) != 8:
        raise ValueError("Unity Mesh asset must contain the known eight-channel Koikatu layout")
    if channels[0] != (0, 0, 0, 3) or channels[1] != (0, 12, 0, 3):
        raise ValueError("Unity Mesh asset position/normal channels do not match the Koikatu contract")
    if channels[2] != (0, 0, 0, 0) or channels[7] != (0, 24, 0, 4):
        raise ValueError("Unity Mesh asset tangent channels do not match the Koikatu contract")
    uv_count = 0
    for channel in channels[3:7]:
        if channel == (0, 0, 0, 0):
            continue
        if channel != (1, uv_count * 8, 0, 2):
            raise ValueError("Unity Mesh asset UV channels are not a contiguous float2 stream")
        uv_count += 1
    if uv_count < 1 or any(channel != (0, 0, 0, 0) for channel in channels[3 + uv_count : 7]):
        raise ValueError("Unity Mesh asset UV channel contract is invalid")
    expected_size = math.ceil((vertex_count * 40) / 16) * 16 + vertex_count * uv_count * 8
    if data_size != expected_size:
        raise ValueError(f"vertex payload size {data_size} does not match expected size {expected_size}")


def load_unity_mesh_asset(path: str | Path) -> UnityMeshAsset:
    source = Path(path).resolve()
    text = source.read_text(encoding="utf-8")
    count_matches = re.findall(r"^\s*m_VertexCount:\s*(\d+)\s*$", text, flags=re.MULTILINE)
    if len(count_matches) != 1:
        raise ValueError("Unity Mesh asset must declare exactly one m_VertexCount")
    vertex_count = int(count_matches[0])
    size_matches = re.findall(r"^\s*m_DataSize:\s*(\d+)\s*$", text, flags=re.MULTILINE)
    if len(size_matches) != 1:
        raise ValueError("Unity Mesh asset must declare exactly one m_DataSize")
    data_size = int(size_matches[0])
    _require_mesh_vertex_layout(text, vertex_count, data_size)

    payload_match = _field_match(text, "_typelessdata")
    payload_body = payload_match.group("body")
    payload = _decode_hex(payload_body, "_typelessdata")
    if len(payload) != data_size:
        raise ValueError("_typelessdata byte count does not match m_DataSize")
    vertices = np.asarray(
        [struct.unpack_from("<3f", payload, index * 40) for index in range(vertex_count)], dtype=np.float64
    )
    normals = np.asarray(
        [struct.unpack_from("<3f", payload, index * 40 + 12) for index in range(vertex_count)],
        dtype=np.float64,
    )
    tangents = np.asarray(
        [struct.unpack_from("<4f", payload, index * 40 + 24) for index in range(vertex_count)],
        dtype=np.float64,
    )

    index_match = _field_match(text, "m_IndexBuffer")
    index_body = index_match.group("body")
    index_payload = _decode_hex(index_body, "m_IndexBuffer")
    index_counts = [
        int(value) for value in re.findall(r"^[ \t]*(?:-[ \t]*)?indexCount:[ \t]*(\d+)[ \t]*$", text, re.MULTILINE)
    ]
    if not index_counts or sum(index_counts) * 2 != len(index_payload):
        raise ValueError("m_IndexBuffer byte count does not match the submesh index counts")
    indices = np.frombuffer(index_payload, dtype="<u2").astype(np.int64)
    if indices.size % 3:
        raise ValueError("m_IndexBuffer is not a triangle list")
    triangles = indices.reshape(-1, 3)
    if int(np.max(triangles)) >= vertex_count:
        raise ValueError("m_IndexBuffer references a vertex outside m_VertexCount")
    return UnityMeshAsset(
        text=text,
        vertex_count=vertex_count,
        payload=payload,
        payload_body=payload_body,
        vertices=vertices,
        normals=normals,
        tangents=tangents,
        triangles=triangles,
        index_payload=index_payload,
        index_body=index_body,
    )


def _load_skinning(path: str | Path, vertex_count: int) -> dict[str, np.ndarray]:
    source = Path(path).resolve()
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != SKINNING_SCHEMA:
        raise ValueError(f"skinning schema must be {SKINNING_SCHEMA}")
    local = np.asarray(document.get("localVertices"), dtype=np.float64)
    if local.size != vertex_count * 3:
        raise ValueError("skinning localVertices count does not match the mesh")
    local = local.reshape(vertex_count, 3)
    runtime = np.asarray(document.get("runtimeVertices"), dtype=np.float64)
    if runtime.size != vertex_count * 3:
        raise ValueError("skinning runtimeVertices count does not match the mesh")
    runtime = runtime.reshape(vertex_count, 3)
    jacobians = np.asarray(document.get("localJacobians"), dtype=np.float64)
    if jacobians.size != vertex_count * 9:
        raise ValueError("skinning localJacobians count does not match the mesh")
    jacobians = jacobians.reshape(vertex_count, 3, 3)
    matrices = np.asarray([bone.get("rootMatrix") for bone in document.get("bones", [])], dtype=np.float64)
    if matrices.ndim != 2 or matrices.shape[1] != 16 or matrices.shape[0] == 0:
        raise ValueError("skinning bones must contain non-empty 4x4 rootMatrix arrays")
    matrices = matrices.reshape(-1, 4, 4)
    weights = document.get("weights", [])
    if len(weights) != vertex_count:
        raise ValueError("skinning weight count does not match the mesh")
    values = np.asarray([entry.get("weights") for entry in weights], dtype=np.float64)
    indices = np.asarray([entry.get("boneIndices") for entry in weights], dtype=np.int64)
    if values.shape != (vertex_count, 4) or indices.shape != (vertex_count, 4):
        raise ValueError("each skinning weight must contain four values and four bone indices")
    if (
        np.any(~np.isfinite(local))
        or np.any(~np.isfinite(runtime))
        or np.any(~np.isfinite(jacobians))
        or np.any(~np.isfinite(matrices))
        or np.any(~np.isfinite(values))
    ):
        raise ValueError("skinning data contains non-finite values")
    if np.any(values < 0.0) or np.any(indices < 0) or np.any(indices >= matrices.shape[0]):
        raise ValueError("skinning data contains an invalid weight or bone index")
    sums = np.sum(values, axis=1)
    if float(np.max(np.abs(sums - 1.0))) > 2e-4:
        raise ValueError("skinning weights do not sum to one")
    weighted = np.sum(values[:, :, np.newaxis, np.newaxis] * matrices[indices], axis=1)
    return {"local": local, "runtime": runtime, "jacobians": jacobians, "weighted": weighted}


def _skin_points(points: np.ndarray, matrices: np.ndarray) -> np.ndarray:
    return np.einsum("nij,nj->ni", matrices[:, :3, :3], points) + matrices[:, :3, 3]


def _mesh_adjacency(triangles: np.ndarray, vertex_count: int) -> list[set[int]]:
    adjacency = [set() for _ in range(vertex_count)]
    for triangle in triangles:
        first, second, third = (int(value) for value in triangle)
        adjacency[first].update((second, third))
        adjacency[second].update((first, third))
        adjacency[third].update((first, second))
    return adjacency


def _component_sizes(adjacency: list[set[int]]) -> np.ndarray:
    sizes = np.zeros(len(adjacency), dtype=np.int64)
    remaining = set(range(len(adjacency)))
    while remaining:
        start = remaining.pop()
        stack = [start]
        component = [start]
        while stack:
            current = stack.pop()
            neighbors = adjacency[current].intersection(remaining)
            remaining.difference_update(neighbors)
            stack.extend(neighbors)
            component.extend(neighbors)
        sizes[component] = len(component)
    return sizes


def _canonical_triangles(triangles: np.ndarray) -> set[tuple[int, int, int]]:
    return {tuple(sorted(int(value) for value in triangle)) for triangle in triangles}


def _topology_vertex_mapping(
    asset: UnityMeshAsset,
    runtime_mesh: MeshData,
    runtime_local_vertices: np.ndarray,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Map serialized Mesh vertices to runtime vertices without assuming Unity kept their order."""
    vertex_count = asset.vertex_count
    if runtime_mesh.vertices.shape[0] != vertex_count or runtime_local_vertices.shape != (vertex_count, 3):
        raise ValueError("topology mapping inputs do not share one vertex count")
    if asset.triangles.shape[0] != runtime_mesh.triangles.shape[0]:
        raise ValueError("runtime face triangle count does not match the Mesh asset")

    exact_order = np.array_equal(asset.triangles, runtime_mesh.triangles)
    if exact_order:
        mapping = np.arange(vertex_count, dtype=np.int64)
        component_sizes = _component_sizes(_mesh_adjacency(asset.triangles, vertex_count))
        return mapping, {
            "exact_index_order": True,
            "component_sizes": sorted(set(int(value) for value in component_sizes), reverse=True),
            "direct_adjacency_match_count": vertex_count,
            "moved_vertex_count": 0,
            "mapping_sha256": _sha256_bytes(mapping.astype("<i4").tobytes()),
        }

    asset_adjacency = _mesh_adjacency(asset.triangles, vertex_count)
    runtime_adjacency = _mesh_adjacency(runtime_mesh.triangles, vertex_count)
    asset_components = _component_sizes(asset_adjacency)
    runtime_components = _component_sizes(runtime_adjacency)
    if sorted(asset_components.tolist()) != sorted(runtime_components.tolist()):
        raise ValueError("runtime face connected components do not match the Mesh asset")

    asset_labels: list[Any] = [
        (int(asset_components[index]), len(asset_adjacency[index])) for index in range(vertex_count)
    ]
    runtime_labels: list[Any] = [
        (int(runtime_components[index]), len(runtime_adjacency[index])) for index in range(vertex_count)
    ]
    previous_class_count = 0
    for _ in range(vertex_count):
        asset_signatures = [
            (asset_labels[index], tuple(sorted(asset_labels[neighbor] for neighbor in asset_adjacency[index])))
            for index in range(vertex_count)
        ]
        runtime_signatures = [
            (runtime_labels[index], tuple(sorted(runtime_labels[neighbor] for neighbor in runtime_adjacency[index])))
            for index in range(vertex_count)
        ]
        signatures = sorted(set(asset_signatures + runtime_signatures), key=repr)
        identifiers = {signature: index for index, signature in enumerate(signatures)}
        asset_labels = [identifiers[signature] for signature in asset_signatures]
        runtime_labels = [identifiers[signature] for signature in runtime_signatures]
        class_count = len(signatures)
        if class_count == previous_class_count:
            break
        previous_class_count = class_count
    else:
        raise ValueError("topology color refinement did not stabilize")

    asset_classes: dict[int, list[int]] = defaultdict(list)
    runtime_classes: dict[int, list[int]] = defaultdict(list)
    for index, label in enumerate(asset_labels):
        asset_classes[label].append(index)
    for index, label in enumerate(runtime_labels):
        runtime_classes[label].append(index)
    asset_class_sizes = {label: len(indices) for label, indices in asset_classes.items()}
    runtime_class_sizes = {label: len(indices) for label, indices in runtime_classes.items()}
    if asset_class_sizes != runtime_class_sizes:
        raise ValueError("runtime face topology colors do not match the Mesh asset")

    mapping = np.full(vertex_count, -1, dtype=np.int64)
    pair_labels = sorted(label for label, indices in asset_classes.items() if len(indices) == 2)
    variable_for_label = {label: index for index, label in enumerate(pair_labels)}
    variable_domains = [{0, 1} for _ in pair_labels]
    pair_constraints: dict[tuple[int, int], set[tuple[int, int]]] = {}

    def mapped_vertex(vertex: int, choice: int = 0) -> int:
        label = asset_labels[vertex]
        asset_indices = sorted(asset_classes[label])
        runtime_indices = sorted(runtime_classes[label])
        return runtime_indices[asset_indices.index(vertex) ^ choice]

    def add_pair_constraint(first: int, second: int, allowed: set[tuple[int, int]]) -> None:
        if first > second:
            first, second = second, first
            allowed = {(right, left) for left, right in allowed}
        key = (first, second)
        possible = {(0, 0), (0, 1), (1, 0), (1, 1)}
        pair_constraints[key] = pair_constraints.get(key, possible).intersection(allowed)

    for label, asset_indices in asset_classes.items():
        if len(asset_indices) == 1:
            mapping[asset_indices[0]] = runtime_classes[label][0]
        elif len(asset_indices) > 2:
            remaining = set(runtime_classes[label])
            for asset_index in sorted(
                asset_indices,
                key=lambda index: min(
                    np.linalg.norm(runtime_local_vertices[candidate] - asset.vertices[index]) for candidate in remaining
                ),
            ):
                runtime_index = min(
                    remaining,
                    key=lambda candidate: float(
                        np.linalg.norm(runtime_local_vertices[candidate] - asset.vertices[asset_index])
                    ),
                )
                mapping[asset_index] = runtime_index
                remaining.remove(runtime_index)

    for first, neighbors in enumerate(asset_adjacency):
        for second in neighbors:
            if second <= first:
                continue
            first_variable = variable_for_label.get(asset_labels[first])
            second_variable = variable_for_label.get(asset_labels[second])
            if first_variable is None and second_variable is None:
                continue
            if first_variable is not None and second_variable is None:
                variable_domains[first_variable].intersection_update(
                    choice
                    for choice in (0, 1)
                    if mapped_vertex(second) in runtime_adjacency[mapped_vertex(first, choice)]
                )
            elif first_variable is None and second_variable is not None:
                variable_domains[second_variable].intersection_update(
                    choice
                    for choice in (0, 1)
                    if mapped_vertex(second, choice) in runtime_adjacency[mapped_vertex(first)]
                )
            elif first_variable == second_variable:
                variable_domains[first_variable].intersection_update(
                    choice
                    for choice in (0, 1)
                    if mapped_vertex(second, choice) in runtime_adjacency[mapped_vertex(first, choice)]
                )
            else:
                allowed = {
                    (first_choice, second_choice)
                    for first_choice in (0, 1)
                    for second_choice in (0, 1)
                    if mapped_vertex(second, second_choice) in runtime_adjacency[mapped_vertex(first, first_choice)]
                }
                add_pair_constraint(first_variable, second_variable, allowed)

    changed = True
    while changed:
        changed = False
        for (first, second), allowed in pair_constraints.items():
            first_domain = {
                left
                for left in variable_domains[first]
                if any((left, right) in allowed for right in variable_domains[second])
            }
            second_domain = {
                right
                for right in variable_domains[second]
                if any((left, right) in allowed for left in variable_domains[first])
            }
            if first_domain != variable_domains[first]:
                variable_domains[first] = first_domain
                changed = True
            if second_domain != variable_domains[second]:
                variable_domains[second] = second_domain
                changed = True
    if any(not domain for domain in variable_domains):
        raise ValueError("runtime face topology has no consistent vertex mapping")

    parity_neighbors: list[list[tuple[int, int]]] = [[] for _ in pair_labels]
    for (first, second), allowed in pair_constraints.items():
        if allowed == {(0, 0), (1, 1)}:
            parity = 0
        elif allowed == {(0, 1), (1, 0)}:
            parity = 1
        elif allowed == {(0, 0), (0, 1), (1, 0), (1, 1)}:
            continue
        else:
            raise ValueError("runtime face topology produced a non-binary symmetry constraint")
        parity_neighbors[first].append((second, parity))
        parity_neighbors[second].append((first, parity))

    unresolved = set(range(len(pair_labels)))
    choices: dict[int, int] = {}
    while unresolved:
        start = min(unresolved)
        relative = {start: 0}
        stack = [start]
        while stack:
            current = stack.pop()
            for neighbor, parity in parity_neighbors[current]:
                expected = relative[current] ^ parity
                if neighbor in relative and relative[neighbor] != expected:
                    raise ValueError("runtime face topology contains inconsistent symmetry constraints")
                if neighbor not in relative:
                    relative[neighbor] = expected
                    stack.append(neighbor)
        unresolved.difference_update(relative)
        candidates = []
        for anchor in (0, 1):
            assignment = {variable: anchor ^ value for variable, value in relative.items()}
            if any(choice not in variable_domains[variable] for variable, choice in assignment.items()):
                continue
            cost = 0.0
            for variable, choice in assignment.items():
                label = pair_labels[variable]
                asset_indices = sorted(asset_classes[label])
                runtime_indices = sorted(runtime_classes[label])
                cost += sum(
                    float(
                        np.linalg.norm(
                            asset.vertices[asset_index] - runtime_local_vertices[runtime_indices[position ^ choice]]
                        )
                    )
                    for position, asset_index in enumerate(asset_indices)
                )
            candidates.append((cost, assignment))
        if not candidates:
            raise ValueError("runtime face symmetry has no mapping allowed by its edge constraints")
        choices.update(min(candidates, key=lambda item: item[0])[1])

    for variable, choice in choices.items():
        label = pair_labels[variable]
        asset_indices = sorted(asset_classes[label])
        runtime_indices = sorted(runtime_classes[label])
        for position, asset_index in enumerate(asset_indices):
            mapping[asset_index] = runtime_indices[position ^ choice]

    if np.any(mapping < 0) or np.unique(mapping).size != vertex_count:
        raise ValueError("runtime face topology mapping is not bijective")
    mapped_triangles = mapping[asset.triangles]
    if _canonical_triangles(mapped_triangles) != _canonical_triangles(runtime_mesh.triangles):
        raise ValueError("runtime face topology is not isomorphic to the Mesh asset")
    direct_adjacency_matches = sum(asset_adjacency[index] == runtime_adjacency[index] for index in range(vertex_count))
    return mapping, {
        "exact_index_order": False,
        "component_sizes": sorted(set(int(value) for value in asset_components), reverse=True),
        "topology_color_class_count": len(asset_classes),
        "symmetric_pair_class_count": len(pair_labels),
        "direct_adjacency_match_count": direct_adjacency_matches,
        "moved_vertex_count": int(np.count_nonzero(mapping != np.arange(vertex_count))),
        "mapping_sha256": _sha256_bytes(mapping.astype("<i4").tobytes()),
    }


def _surface_contract(
    response_path: str | Path, target_path: str | Path, vertex_count: int
) -> tuple[np.ndarray, np.ndarray]:
    response = json.loads(Path(response_path).resolve().read_text(encoding="utf-8"))
    descriptor = response.get("feature_descriptor", {})
    if descriptor.get("kind") != "fixed-face-surface":
        raise ValueError("response must be a fixed-face-surface projection")
    if descriptor.get("source_vertex_count") != vertex_count:
        raise ValueError("surface response vertex count does not match the Mesh asset")
    indices = np.asarray(descriptor.get("vertex_indices"), dtype=np.int64)
    if indices.ndim != 1 or indices.size == 0 or np.unique(indices).size != indices.size:
        raise ValueError("surface response vertex_indices must be a non-empty unique array")
    if int(np.min(indices)) < 0 or int(np.max(indices)) >= vertex_count:
        raise ValueError("surface response contains an out-of-range vertex index")

    target = json.loads(Path(target_path).resolve().read_text(encoding="utf-8"))
    features = np.asarray(target.get("features"), dtype=np.float64)
    if features.size != indices.size * 3 or np.any(~np.isfinite(features)):
        raise ValueError("surface target must contain finite XYZ coordinates for every selected vertex")
    expected_names = [f"face_surface_vertex_{index:04d}_{axis}" for index in indices for axis in "xyz"]
    if target.get("feature_names") != expected_names:
        raise ValueError("surface target feature names do not match response vertex_indices")
    return indices, features.reshape(-1, 3)


def _recalculate_normals(vertices: np.ndarray, triangles: np.ndarray, old_normals: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(vertices)
    first = vertices[triangles[:, 0]]
    second = vertices[triangles[:, 1]]
    third = vertices[triangles[:, 2]]
    face_normals = np.cross(second - first, third - first)
    for corner in range(3):
        np.add.at(normals, triangles[:, corner], face_normals)
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 1e-12
    normals[valid] /= lengths[valid, np.newaxis]
    normals[~valid] = old_normals[~valid]
    orientation = np.median(np.sum(normals[valid] * old_normals[valid], axis=1))
    if orientation < 0.0:
        normals[valid] *= -1.0
    return normals


def _orthogonalize_tangents(tangents: np.ndarray, normals: np.ndarray) -> np.ndarray:
    result = tangents.copy()
    direction = result[:, :3] - np.sum(result[:, :3] * normals, axis=1)[:, np.newaxis] * normals
    lengths = np.linalg.norm(direction, axis=1)
    valid = lengths > 1e-12
    result[valid, :3] = direction[valid] / lengths[valid, np.newaxis]
    return result


def _deformation_gradients(
    baseline: np.ndarray,
    deformed: np.ndarray,
    triangles: np.ndarray,
    baseline_normals: np.ndarray,
    deformed_normals: np.ndarray,
) -> tuple[np.ndarray, dict[str, Any]]:
    adjacency = _mesh_adjacency(triangles, baseline.shape[0])
    gradients = np.repeat(np.eye(3, dtype=np.float64)[np.newaxis, :, :], baseline.shape[0], axis=0)
    conditions = []
    fallback_count = 0
    for index, neighbors_set in enumerate(adjacency):
        neighbors = np.asarray(sorted(neighbors_set), dtype=np.int64)
        if neighbors.size < 2:
            fallback_count += 1
            continue
        source_edges = baseline[neighbors] - baseline[index]
        target_edges = deformed[neighbors] - deformed[index]
        edge_lengths = np.linalg.norm(source_edges, axis=1)
        scale = float(np.median(edge_lengths[edge_lengths > 1e-12])) if np.any(edge_lengths > 1e-12) else 0.0
        if scale <= 1e-12:
            fallback_count += 1
            continue
        source_system = np.vstack((source_edges, baseline_normals[index] * scale))
        target_system = np.vstack((target_edges, deformed_normals[index] * scale))
        condition = float(np.linalg.cond(source_system))
        if not math.isfinite(condition) or condition > 1e5:
            fallback_count += 1
            continue
        mapping, _residuals, rank, _singular = np.linalg.lstsq(source_system, target_system, rcond=None)
        if rank < 3 or np.any(~np.isfinite(mapping)):
            fallback_count += 1
            continue
        gradients[index] = mapping
        conditions.append(condition)
    return gradients, {
        "fallback_vertex_count": fallback_count,
        "condition_p95": float(np.quantile(conditions, 0.95)) if conditions else None,
        "condition_maximum": float(np.max(conditions)) if conditions else None,
    }


def _format_shape_float(value: float) -> str:
    if abs(value) < 5e-13:
        return "0"
    return f"{value:.9g}"


def _transform_blend_shape_deltas(
    text: str,
    baseline: np.ndarray,
    deformed: np.ndarray,
    triangles: np.ndarray,
    baseline_normals: np.ndarray,
    deformed_normals: np.ndarray,
) -> tuple[str, dict[str, Any]]:
    before = _parse_blend_shapes(text, baseline.shape[0])
    if not before.records:
        return text, {
            "record_count": 0,
            "channel_count": len(before.channels),
            "modified_record_count": 0,
            "delta_length_ratio_p95": None,
            "gradient": {"fallback_vertex_count": 0, "condition_p95": None, "condition_maximum": None},
        }
    gradients, gradient_report = _deformation_gradients(
        baseline,
        deformed,
        triangles,
        baseline_normals,
        deformed_normals,
    )
    ratios = []
    modified_count = 0

    def replacement(match: re.Match[str]) -> str:
        nonlocal modified_count
        index = int(match.group("index"))
        original = np.asarray(
            [float(match.group("x")), float(match.group("y")), float(match.group("z"))],
            dtype=np.float64,
        )
        transformed = original @ gradients[index]
        original_length = float(np.linalg.norm(original))
        if original_length > 1e-12:
            ratios.append(float(np.linalg.norm(transformed)) / original_length)
        if float(np.linalg.norm(transformed - original)) > 1e-12:
            modified_count += 1
        return (
            match.group("prefix")
            + _format_shape_float(float(transformed[0]))
            + match.group("xy")
            + _format_shape_float(float(transformed[1]))
            + match.group("yz")
            + _format_shape_float(float(transformed[2]))
            + match.group("suffix")
        )

    start = text.index("  m_Shapes:")
    end = text.index("  m_BindPose:", start)
    transformed_section = _SHAPE_VERTEX_PATTERN.sub(replacement, text[start:end])
    updated = text[:start] + transformed_section + text[end:]
    after = _parse_blend_shapes(updated, baseline.shape[0])
    contract_preserved = (
        tuple(index for index, _delta in before.records)
        == tuple(index for index, _delta in after.records)
        and before.frames == after.frames
        and before.channels == after.channels
    )
    if not contract_preserved:
        raise RuntimeError("Head Type build changed the blend-shape channel/frame/index contract")
    return updated, {
        "record_count": len(before.records),
        "channel_count": len(before.channels),
        "modified_record_count": modified_count,
        "delta_length_ratio_p95": float(np.quantile(ratios, 0.95)) if ratios else None,
        "delta_length_ratio_maximum": float(np.max(ratios)) if ratios else None,
        "gradient": gradient_report,
        "contract_preserved": contract_preserved,
    }


def _replace_blend_shape_vertex_deltas(
    text: str,
    vertex_count: int,
    dense_by_channel: dict[str, np.ndarray],
) -> tuple[str, dict[str, Any]]:
    before = _parse_blend_shapes(text, vertex_count)
    expected_names = [name for name, _frame_index, _frame_count in before.channels]
    if set(dense_by_channel) != set(expected_names):
        raise ValueError("replacement blend-shape channel names do not match the Unity Mesh asset")
    replacement_records: list[np.ndarray | None] = [None] * len(before.records)
    ratios = []
    modified_count = 0
    for name, frame_index, frame_count in before.channels:
        if frame_count != 1:
            raise ValueError("runtime-warp expression replacement requires one frame per channel")
        dense = np.asarray(dense_by_channel[name], dtype=np.float64)
        if dense.shape != (vertex_count, 3) or np.any(~np.isfinite(dense)):
            raise ValueError("replacement blend-shape deltas must be finite [vertex_count, 3] arrays")
        first, count = before.frames[frame_index]
        for record_index in range(first, first + count):
            vertex_index, original = before.records[record_index]
            replacement = dense[vertex_index]
            replacement_records[record_index] = replacement
            original_length = float(np.linalg.norm(original))
            if original_length > 1e-12:
                ratios.append(float(np.linalg.norm(replacement)) / original_length)
            if float(np.linalg.norm(replacement - original)) > 1e-12:
                modified_count += 1
    if any(value is None for value in replacement_records):
        raise ValueError("Unity Mesh blend-shape records are not fully covered by channel frames")
    offset = 0

    def replacement(match: re.Match[str]) -> str:
        nonlocal offset
        value = replacement_records[offset]
        offset += 1
        assert value is not None
        return (
            match.group("prefix")
            + _format_shape_float(float(value[0]))
            + match.group("xy")
            + _format_shape_float(float(value[1]))
            + match.group("yz")
            + _format_shape_float(float(value[2]))
            + match.group("suffix")
        )

    start = text.index("  m_Shapes:")
    end = text.index("  m_BindPose:", start)
    transformed_section = _SHAPE_VERTEX_PATTERN.sub(replacement, text[start:end])
    if offset != len(replacement_records):
        raise RuntimeError("serialized blend-shape record count changed during replacement")
    updated = text[:start] + transformed_section + text[end:]
    after = _parse_blend_shapes(updated, vertex_count)
    contract_preserved = (
        tuple(index for index, _delta in before.records)
        == tuple(index for index, _delta in after.records)
        and before.frames == after.frames
        and before.channels == after.channels
    )
    if not contract_preserved:
        raise RuntimeError("Unity Mesh blend-shape channel/frame/index contract changed")
    return updated, {
        "mode": "runtime-warp-reprojection",
        "record_count": len(before.records),
        "channel_count": len(before.channels),
        "modified_record_count": modified_count,
        "delta_length_ratio_p95": float(np.quantile(ratios, 0.95)) if ratios else None,
        "delta_length_ratio_maximum": float(np.max(ratios)) if ratios else None,
        "contract_preserved": contract_preserved,
    }


def _replace_blend_shape_vertex_deltas_dense(
    text: str,
    vertex_count: int,
    dense_by_channel: dict[str, np.ndarray],
) -> tuple[str, dict[str, Any]]:
    before = _parse_blend_shapes(text, vertex_count)
    expected_names = [name for name, _frame_index, _frame_count in before.channels]
    if set(dense_by_channel) != set(expected_names):
        raise ValueError("dense blend-shape channel names do not match the Unity Mesh asset")
    frame_names: list[str | None] = [None] * len(before.frames)
    for name, frame_index, frame_count in before.channels:
        if frame_count != 1 or frame_names[frame_index] is not None:
            raise ValueError("dense blend-shape replacement requires one unique frame per channel")
        frame_names[frame_index] = name
    if any(name is None for name in frame_names):
        raise ValueError("Unity Mesh contains a blend-shape frame without a channel")
    lines = ["  m_Shapes:", "    vertices:"]
    ratios = []
    original_shapes = load_unity_blend_shapes_from_text(text, vertex_count)
    for name in frame_names:
        assert name is not None
        dense = np.asarray(dense_by_channel[name], dtype=np.float64)
        if dense.shape != (vertex_count, 3) or np.any(~np.isfinite(dense)):
            raise ValueError("dense blend-shape deltas must be finite [vertex_count, 3] arrays")
        original = original_shapes[name]
        original_lengths = np.linalg.norm(original, axis=1)
        replacement_lengths = np.linalg.norm(dense, axis=1)
        selected = original_lengths > 1e-12
        ratios.extend((replacement_lengths[selected] / original_lengths[selected]).tolist())
        for index, value in enumerate(dense):
            lines.extend(
                (
                    "    - vertex: "
                    f"{{x: {_format_shape_float(float(value[0]))}, "
                    f"y: {_format_shape_float(float(value[1]))}, "
                    f"z: {_format_shape_float(float(value[2]))}}}",
                    "      normal: {x: 0, y: 0, z: 0}",
                    "      tangent: {x: 0, y: 0, z: 0}",
                    f"      index: {index}",
                )
            )
    lines.append("    shapes:")
    for frame_index in range(len(frame_names)):
        lines.extend(
            (
                f"    - firstVertex: {frame_index * vertex_count}",
                f"      vertexCount: {vertex_count}",
                "      hasNormals: 0",
                "      hasTangents: 0",
            )
        )
    start = text.index("  m_Shapes:")
    end = text.index("  m_BindPose:", start)
    original_section = text[start:end]
    channels_start = original_section.index("    channels:")
    transformed_section = "\n".join(lines) + "\n" + original_section[channels_start:]
    updated = text[:start] + transformed_section + text[end:]
    after = _parse_blend_shapes(updated, vertex_count)
    contract_preserved = (
        before.channels == after.channels
        and len(before.frames) == len(after.frames)
        and all(count == vertex_count for _first, count in after.frames)
    )
    if not contract_preserved:
        raise RuntimeError("dense Unity Mesh blend-shape channel/frame contract changed")
    return updated, {
        "mode": "runtime-warp-reprojection-dense",
        "record_count_before": len(before.records),
        "record_count_after": len(after.records),
        "channel_count": len(before.channels),
        "modified_record_count": len(after.records),
        "delta_length_ratio_p95": float(np.quantile(ratios, 0.95)) if ratios else None,
        "delta_length_ratio_maximum": float(np.max(ratios)) if ratios else None,
        "channel_frame_contract_preserved": contract_preserved,
        "record_index_contract_preserved": False,
        "contract_preserved": contract_preserved,
    }


def load_unity_blend_shapes_from_text(text: str, vertex_count: int) -> dict[str, np.ndarray]:
    data = _parse_blend_shapes(text, vertex_count)
    result: dict[str, np.ndarray] = {}
    for name, frame_index, frame_count in data.channels:
        if frame_count != 1:
            raise ValueError(f"blend shape channel {name!r} has {frame_count} frames")
        first, count = data.frames[frame_index]
        dense = np.zeros((vertex_count, 3), dtype=np.float64)
        for index, delta in data.records[first : first + count]:
            dense[index] = delta
        result[name] = dense
    return result


def _selected_edges(triangles: np.ndarray, indices: np.ndarray, vertex_count: int) -> np.ndarray:
    selected = np.zeros(vertex_count, dtype=bool)
    selected[indices] = True
    edges = np.concatenate(
        (
            triangles[:, [0, 1]],
            triangles[:, [1, 2]],
            triangles[:, [2, 0]],
        )
    )
    edges = edges[selected[edges[:, 0]] & selected[edges[:, 1]]]
    edges.sort(axis=1)
    edges = np.unique(edges, axis=0)
    inverse = np.full(vertex_count, -1, dtype=np.int64)
    inverse[indices] = np.arange(indices.size)
    return inverse[edges]


def _smooth_displacements(
    raw: np.ndarray,
    edges: np.ndarray,
    smoothness: float,
    *,
    maximum_iterations: int = 500,
    tolerance: float = 1e-10,
) -> tuple[np.ndarray, dict[str, float | int]]:
    if not math.isfinite(smoothness) or smoothness < 0.0:
        raise ValueError("smoothness must be finite and non-negative")
    if smoothness == 0.0:
        return raw.copy(), {"iterations": 0, "relative_residual": 0.0}
    degree = np.bincount(edges.reshape(-1), minlength=raw.shape[0]).astype(np.float64)

    def multiply(values: np.ndarray) -> np.ndarray:
        result = values + smoothness * degree[:, np.newaxis] * values
        np.add.at(result, edges[:, 0], -smoothness * values[edges[:, 1]])
        np.add.at(result, edges[:, 1], -smoothness * values[edges[:, 0]])
        return result

    solution = np.zeros_like(raw)
    residual = raw.copy()
    direction = residual.copy()
    squared = float(np.sum(residual * residual))
    initial = max(squared, 1e-30)
    iterations = 0
    for iterations in range(1, maximum_iterations + 1):
        multiplied = multiply(direction)
        denominator = float(np.sum(direction * multiplied))
        if denominator <= 1e-30:
            raise ValueError("displacement smoothing system is not positive definite")
        alpha = squared / denominator
        solution += alpha * direction
        residual -= alpha * multiplied
        updated = float(np.sum(residual * residual))
        if updated <= tolerance * tolerance * initial:
            squared = updated
            break
        direction = residual + (updated / squared) * direction
        squared = updated
    relative_residual = math.sqrt(squared / initial)
    if relative_residual > tolerance * 10.0:
        raise ValueError("displacement smoothing did not converge")
    return solution, {"iterations": iterations, "relative_residual": relative_residual}


def _deformation_quality(
    baseline: np.ndarray,
    deformed: np.ndarray,
    triangles: np.ndarray,
    edges: np.ndarray,
    indices: np.ndarray,
    displacement: np.ndarray,
) -> dict[str, Any]:
    selected_mask = np.zeros(baseline.shape[0], dtype=bool)
    selected_mask[indices] = True
    faces = triangles[np.all(selected_mask[triangles], axis=1)]
    baseline_normals = np.cross(
        baseline[faces[:, 1]] - baseline[faces[:, 0]],
        baseline[faces[:, 2]] - baseline[faces[:, 0]],
    )
    deformed_normals = np.cross(
        deformed[faces[:, 1]] - deformed[faces[:, 0]],
        deformed[faces[:, 2]] - deformed[faces[:, 0]],
    )
    baseline_area = np.linalg.norm(baseline_normals, axis=1)
    deformed_area = np.linalg.norm(deformed_normals, axis=1)
    valid_faces = baseline_area > 1e-12
    normal_dot = np.sum(baseline_normals[valid_faces] * deformed_normals[valid_faces], axis=1)
    baseline_length = np.linalg.norm(baseline[indices[edges[:, 0]]] - baseline[indices[edges[:, 1]]], axis=1)
    deformed_length = np.linalg.norm(deformed[indices[edges[:, 0]]] - deformed[indices[edges[:, 1]]], axis=1)
    ratio = deformed_length / np.maximum(baseline_length, 1e-12)
    roughness = np.linalg.norm(displacement[edges[:, 0]] - displacement[edges[:, 1]], axis=1)
    return {
        "selected_triangle_count": int(faces.shape[0]),
        "baseline_degenerate_triangle_count": int(np.count_nonzero(~valid_faces)),
        "deformed_degenerate_triangle_count": int(np.count_nonzero(valid_faces & (deformed_area <= 1e-12))),
        "flipped_triangle_count": int(np.count_nonzero(normal_dot <= 0.0)),
        "edge_length_ratio": {
            "minimum": float(np.min(ratio)),
            "p05": float(np.quantile(ratio, 0.05)),
            "median": float(np.median(ratio)),
            "p95": float(np.quantile(ratio, 0.95)),
            "maximum": float(np.max(ratio)),
        },
        "displacement_edge_roughness": {
            "median": float(np.median(roughness)),
            "p95": float(np.quantile(roughness, 0.95)),
            "maximum": float(np.max(roughness)),
        },
    }


def _update_aabbs(text: str, vertices: np.ndarray) -> str:
    lower = np.min(vertices, axis=0)
    upper = np.max(vertices, axis=0)
    center = (lower + upper) / 2.0
    extent = (upper - lower) / 2.0
    pattern = re.compile(
        r"(?m)(?P<label>^\s+(?:localAABB|m_LocalAABB):\s*$\n)"
        r"(?P<indent>\s+)m_Center: \{x: [^}]+\}\s*$\n"
        r"\s+m_Extent: \{x: [^}]+\}\s*$"
    )

    def replacement(match: re.Match[str]) -> str:
        indent = match.group("indent")
        return (
            match.group("label")
            + f"{indent}m_Center: {{x: {center[0]:.9g}, y: {center[1]:.9g}, z: {center[2]:.9g}}}\n"
            + f"{indent}m_Extent: {{x: {extent[0]:.9g}, y: {extent[1]:.9g}, z: {extent[2]:.9g}}}"
        )

    updated, count = pattern.subn(replacement, text)
    if count != 2:
        raise ValueError(f"expected two local AABB blocks in Mesh asset, found {count}")
    return updated


def _write_obj(path: Path, mesh: MeshData) -> None:
    lines = ["# KKChara predicted Head Type runtime mesh"]
    lines.extend(f"v {point[0]:.10g} {point[1]:.10g} {point[2]:.10g}" for point in mesh.vertices)
    lines.extend(f"f {face[0] + 1} {face[1] + 1} {face[2] + 1}" for face in mesh.triangles)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_head_type_asset(
    template_asset_path: str | Path,
    runtime_mesh_path: str | Path,
    surface_response_path: str | Path,
    surface_target_path: str | Path,
    skinning_path: str | Path,
    output_path: str | Path,
    *,
    preview_obj_path: str | Path | None = None,
    report_path: str | Path | None = None,
    maximum_skinning_error: float = 0.001,
    smoothness: float = 10.0,
    transform_blend_shapes: bool = True,
) -> dict[str, Any]:
    asset_source = Path(template_asset_path).resolve()
    asset = load_unity_mesh_asset(asset_source)
    runtime_source = Path(runtime_mesh_path).resolve()
    runtime_mesh = load_mesh(runtime_source)
    if runtime_mesh.vertices.shape[0] != asset.vertex_count:
        raise ValueError("runtime face vertex count does not match the Mesh asset")
    indices, target_points = _surface_contract(surface_response_path, surface_target_path, asset.vertex_count)
    skinning = _load_skinning(skinning_path, asset.vertex_count)
    asset_to_runtime, topology_mapping = _topology_vertex_mapping(asset, runtime_mesh, skinning["local"])
    local_vertex_delta = np.linalg.norm(asset.vertices - skinning["local"][asset_to_runtime], axis=1)
    skinning_error = np.linalg.norm(skinning["runtime"] - runtime_mesh.vertices, axis=1)
    if float(np.max(skinning_error)) > maximum_skinning_error:
        raise ValueError("captured runtime vertices do not reproduce the baked runtime face")

    raw_runtime_delta = target_points - runtime_mesh.vertices[indices]
    selected_edges = _selected_edges(runtime_mesh.triangles, indices, asset.vertex_count)
    runtime_delta, smoothing = _smooth_displacements(raw_runtime_delta, selected_edges, smoothness)
    local_delta = np.zeros_like(skinning["local"])
    conditions = []
    for target_offset, vertex_index in enumerate(indices):
        linear = skinning["jacobians"][vertex_index]
        condition = float(np.linalg.cond(linear))
        if not math.isfinite(condition) or condition > 1e5:
            raise ValueError(f"skinning transform is singular at vertex {vertex_index}")
        conditions.append(condition)
        local_delta[vertex_index] = np.linalg.solve(linear, runtime_delta[target_offset])
    modified_vertices = asset.vertices + local_delta[asset_to_runtime]
    modified_normals = _recalculate_normals(modified_vertices, asset.triangles, asset.normals)
    modified_tangents = _orthogonalize_tangents(asset.tangents, modified_normals)

    payload = bytearray(asset.payload)
    for index in range(asset.vertex_count):
        struct.pack_into("<3f", payload, index * 40, *modified_vertices[index])
        struct.pack_into("<3f", payload, index * 40 + 12, *modified_normals[index])
        struct.pack_into("<4f", payload, index * 40 + 24, *modified_tangents[index])
    payload_match = _field_match(asset.text, "_typelessdata")
    replacement_body = _replace_hex_body(payload_match.group("body"), bytes(payload))
    modified_text = (
        asset.text[: payload_match.start("body")] + replacement_body + asset.text[payload_match.end("body") :]
    )
    modified_text = _update_aabbs(modified_text, modified_vertices)
    if transform_blend_shapes:
        modified_text, blend_shape_transform = _transform_blend_shape_deltas(
            modified_text,
            asset.vertices,
            modified_vertices,
            asset.triangles,
            asset.normals,
            modified_normals,
        )
        blend_shape_transform["mode"] = "deformation-gradient"
    else:
        original_shapes = _parse_blend_shapes(asset.text, asset.vertex_count)
        blend_shape_transform = {
            "mode": "preserved-native",
            "record_count": len(original_shapes.records),
            "channel_count": len(original_shapes.channels),
            "modified_record_count": 0,
            "delta_length_ratio_p95": 1.0 if original_shapes.records else None,
            "delta_length_ratio_maximum": 1.0 if original_shapes.records else None,
            "gradient": {
                "fallback_vertex_count": 0,
                "condition_p95": None,
                "condition_maximum": None,
            },
            "contract_preserved": True,
        }

    destination = Path(output_path).resolve()
    if destination == asset_source:
        raise ValueError("output Mesh asset must not overwrite the KMT template")
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(modified_text, encoding="utf-8")

    predicted_modified = runtime_mesh.vertices + np.einsum("nij,nj->ni", skinning["jacobians"], local_delta)
    target_error = np.linalg.norm(predicted_modified[indices] - target_points, axis=1)
    quality = _deformation_quality(
        runtime_mesh.vertices,
        predicted_modified,
        runtime_mesh.triangles,
        selected_edges,
        indices,
        runtime_delta,
    )
    if preview_obj_path is not None:
        _write_obj(Path(preview_obj_path).resolve(), MeshData(predicted_modified, runtime_mesh.triangles))

    output_asset = load_unity_mesh_asset(destination)
    input_shape_section = _blend_shape_section(asset.text)
    output_shape_section = _blend_shape_section(output_asset.text)
    report: dict[str, Any] = {
        "schema": "kkchara.head-type-build.v1",
        "template_asset": str(asset_source),
        "template_sha256": _sha256_bytes(asset_source.read_bytes()),
        "output_asset": str(destination),
        "output_sha256": _sha256_bytes(destination.read_bytes()),
        "runtime_mesh": str(runtime_source),
        "surface_response": str(Path(surface_response_path).resolve()),
        "surface_target": str(Path(surface_target_path).resolve()),
        "skinning": str(Path(skinning_path).resolve()),
        "vertex_count": asset.vertex_count,
        "triangle_count": int(asset.triangles.shape[0]),
        "selected_vertex_count": int(indices.size),
        "topology_mapping": topology_mapping,
        "blend_shape_section_preserved": input_shape_section == output_shape_section,
        "blend_shape_input_sha256": _sha256_bytes(input_shape_section.encode("utf-8")),
        "blend_shape_output_sha256": _sha256_bytes(output_shape_section.encode("utf-8")),
        "blend_shape_contract_preserved": bool(blend_shape_transform.get("contract_preserved", True)),
        "blend_shape_transform": blend_shape_transform,
        "index_buffer_preserved": asset.index_payload == output_asset.index_payload,
        "template_to_runtime_local_difference": {
            "maximum": float(np.max(local_vertex_delta)),
            "p95": float(np.quantile(local_vertex_delta, 0.95)),
        },
        "runtime_manifest_reproduction_error": {
            "maximum": float(np.max(skinning_error)),
            "p95": float(np.quantile(skinning_error, 0.95)),
        },
        "runtime_displacement": {
            "median": float(np.median(np.linalg.norm(runtime_delta, axis=1))),
            "p95": float(np.quantile(np.linalg.norm(runtime_delta, axis=1), 0.95)),
            "maximum": float(np.max(np.linalg.norm(runtime_delta, axis=1))),
        },
        "raw_runtime_displacement": {
            "median": float(np.median(np.linalg.norm(raw_runtime_delta, axis=1))),
            "p95": float(np.quantile(np.linalg.norm(raw_runtime_delta, axis=1), 0.95)),
            "maximum": float(np.max(np.linalg.norm(raw_runtime_delta, axis=1))),
        },
        "smoothing": {"strength": smoothness, **smoothing},
        "deformation_quality": quality,
        "skinning_condition": {
            "maximum": float(np.max(conditions)),
            "p95": float(np.quantile(conditions, 0.95)),
        },
        "predicted_target_error": {
            "maximum": float(np.max(target_error)),
            "p95": float(np.quantile(target_error, 0.95)),
            "rmse": float(np.sqrt(np.mean(np.square(target_error)))),
        },
        "preview_obj": str(Path(preview_obj_path).resolve()) if preview_obj_path is not None else None,
    }
    if not report["blend_shape_contract_preserved"] or not report["index_buffer_preserved"]:
        raise RuntimeError("Head Type build changed blend-shape contract or index data")
    if report_path is not None:
        report_destination = Path(report_path).resolve()
        report_destination.parent.mkdir(parents=True, exist_ok=True)
        report_destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if quality["flipped_triangle_count"] or quality["deformed_degenerate_triangle_count"]:
        raise RuntimeError("Head Type build introduced flipped or degenerate face triangles")
    return report


def build_unity_mesh_asset_from_runtime_delta(
    template_asset_path: str | Path,
    runtime_baseline_path: str | Path,
    runtime_target_path: str | Path,
    output_path: str | Path,
    *,
    report_path: str | Path | None = None,
    transform_blend_shapes: bool = True,
    expression_runtime_warp: Callable[[str, np.ndarray], np.ndarray] | None = None,
    maximum_mapping_condition: float = 1e4,
    maximum_target_error: float = 1e-6,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Back-project a same-topology runtime delta into a serialized Unity Mesh asset."""
    asset_source = Path(template_asset_path).resolve()
    asset = load_unity_mesh_asset(asset_source)
    runtime_source = Path(runtime_baseline_path).resolve()
    target_source = Path(runtime_target_path).resolve()
    runtime = load_mesh(runtime_source)
    target = load_mesh(target_source)
    if runtime.vertices.shape != asset.vertices.shape or target.vertices.shape != asset.vertices.shape:
        raise ValueError("runtime baseline/target vertex counts do not match the Unity Mesh asset")
    if not np.array_equal(asset.triangles, runtime.triangles):
        raise ValueError("runtime baseline triangle order does not match the Unity Mesh asset")
    if not np.array_equal(asset.triangles, target.triangles):
        raise ValueError("runtime target triangle order does not match the Unity Mesh asset")
    affine_source = np.column_stack((asset.vertices, np.ones(asset.vertex_count, dtype=np.float64)))
    affine_coefficients, _residuals, affine_rank, _singular = np.linalg.lstsq(
        affine_source,
        runtime.vertices,
        rcond=None,
    )
    if affine_rank != 4:
        raise RuntimeError("Unity-to-runtime global affine mapping is rank deficient")
    affine_linear = affine_coefficients[:3]
    affine_prediction = affine_source @ affine_coefficients
    affine_error = np.linalg.norm(affine_prediction - runtime.vertices, axis=1)
    gradients = np.repeat(affine_linear[np.newaxis, :, :], asset.vertex_count, axis=0)
    gradient_report = {
        "mode": "global-affine-runtime-delta-backprojection",
        "fallback_vertex_count": 0,
        "baselineFitRmse": float(np.sqrt(np.mean(np.square(affine_error)))),
        "baselineFitP95": float(np.quantile(affine_error, 0.95)),
        "baselineFitMaximum": float(np.max(affine_error)),
        "linear": affine_linear.tolist(),
        "translation": affine_coefficients[3].tolist(),
    }
    conditions = np.asarray([np.linalg.cond(value) for value in gradients], dtype=np.float64)
    if np.any(~np.isfinite(conditions)) or float(np.max(conditions)) > maximum_mapping_condition:
        raise RuntimeError("Unity-to-runtime deformation mapping is singular or poorly conditioned")
    runtime_delta = target.vertices - runtime.vertices
    local_delta = np.asarray(
        [np.linalg.solve(gradients[index].T, runtime_delta[index]) for index in range(asset.vertex_count)],
        dtype=np.float64,
    )
    modified_vertices = asset.vertices + local_delta
    modified_normals = _recalculate_normals(modified_vertices, asset.triangles, asset.normals)
    modified_tangents = _orthogonalize_tangents(asset.tangents, modified_normals)
    payload = bytearray(asset.payload)
    for index in range(asset.vertex_count):
        struct.pack_into("<3f", payload, index * 40, *modified_vertices[index])
        struct.pack_into("<3f", payload, index * 40 + 12, *modified_normals[index])
        struct.pack_into("<4f", payload, index * 40 + 24, *modified_tangents[index])
    payload_match = _field_match(asset.text, "_typelessdata")
    replacement_body = _replace_hex_body(payload_match.group("body"), bytes(payload))
    modified_text = (
        asset.text[: payload_match.start("body")] + replacement_body + asset.text[payload_match.end("body") :]
    )
    modified_text = _update_aabbs(modified_text, modified_vertices)
    expected_runtime_shapes: dict[str, np.ndarray] = {}
    if expression_runtime_warp is not None:
        original_shapes = load_unity_blend_shapes(asset_source)
        inverse_affine = np.linalg.inv(affine_linear)
        replacement_shapes = {}
        for name, original_delta in original_shapes.items():
            runtime_expression = runtime.vertices + original_delta @ affine_linear
            warped_expression = np.asarray(expression_runtime_warp(name, runtime_expression), dtype=np.float64)
            if warped_expression.shape != runtime_expression.shape or np.any(~np.isfinite(warped_expression)):
                raise ValueError("expression runtime warp returned an invalid vertex array")
            expected_runtime_shapes[name] = warped_expression
            replacement_shapes[name] = (warped_expression - target.vertices) @ inverse_affine
        modified_text, blend_shape_transform = _replace_blend_shape_vertex_deltas_dense(
            modified_text,
            asset.vertex_count,
            replacement_shapes,
        )
    elif transform_blend_shapes:
        modified_text, blend_shape_transform = _transform_blend_shape_deltas(
            modified_text,
            asset.vertices,
            modified_vertices,
            asset.triangles,
            asset.normals,
            modified_normals,
        )
        blend_shape_transform["mode"] = "neutral-deformation-gradient"
    else:
        shapes = _parse_blend_shapes(asset.text, asset.vertex_count)
        blend_shape_transform = {
            "mode": "preserved-native",
            "record_count": len(shapes.records),
            "channel_count": len(shapes.channels),
            "modified_record_count": 0,
            "contract_preserved": True,
        }
    destination = Path(output_path).resolve()
    if destination == asset_source:
        raise ValueError("output Mesh asset must not overwrite its Unity template")
    if destination.exists() and not overwrite:
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(modified_text, encoding="utf-8")
    temporary.replace(destination)
    output_asset = load_unity_mesh_asset(destination)
    reopened_local_delta = output_asset.vertices - asset.vertices
    predicted_target = runtime.vertices + np.einsum("ni,nij->nj", reopened_local_delta, gradients)
    target_error = np.linalg.norm(predicted_target - target.vertices, axis=1)
    if float(np.max(target_error)) > maximum_target_error:
        raise RuntimeError("serialized Unity Mesh asset does not reproduce the requested runtime target")
    indices = np.arange(asset.vertex_count, dtype=np.int64)
    edges = _selected_edges(asset.triangles, indices, asset.vertex_count)
    asset_quality = _deformation_quality(
        asset.vertices,
        output_asset.vertices,
        asset.triangles,
        edges,
        indices,
        reopened_local_delta,
    )
    runtime_quality = _deformation_quality(
        runtime.vertices,
        target.vertices,
        asset.triangles,
        edges,
        indices,
        runtime_delta,
    )
    original_shapes = load_unity_blend_shapes(asset_source)
    output_shapes = load_unity_blend_shapes(destination)
    if original_shapes.keys() != output_shapes.keys():
        raise RuntimeError("Unity Mesh expression channel names changed")
    expression_quality = {}
    expression_runtime_quality = {}
    expression_runtime_interpolation_quality = {}
    expression_target_errors = {}
    unsafe_expressions = []
    interpolation_orientation_mismatches = []
    unsafe_local_expressions = []
    for name in original_shapes:
        baseline_shape = asset.vertices + original_shapes[name]
        output_shape = output_asset.vertices + output_shapes[name]
        quality = _deformation_quality(
            baseline_shape,
            output_shape,
            asset.triangles,
            edges,
            indices,
            output_shape - baseline_shape,
        )
        expression_quality[name] = quality
        if name in expected_runtime_shapes:
            predicted_expression = target.vertices + output_shapes[name] @ affine_linear
            errors = np.linalg.norm(predicted_expression - expected_runtime_shapes[name], axis=1)
            expression_target_errors[name] = {
                "rmse": float(np.sqrt(np.mean(np.square(errors)))),
                "p95": float(np.quantile(errors, 0.95)),
                "maximum": float(np.max(errors)),
            }
            if float(np.max(errors)) > maximum_target_error:
                unsafe_expressions.append(name)
            runtime_baseline_shape = runtime.vertices + original_shapes[name] @ affine_linear
            runtime_shape_quality = _deformation_quality(
                runtime_baseline_shape,
                expected_runtime_shapes[name],
                asset.triangles,
                edges,
                indices,
                expected_runtime_shapes[name] - runtime_baseline_shape,
            )
            expression_runtime_quality[name] = runtime_shape_quality
            if (
                runtime_shape_quality["flipped_triangle_count"]
                or runtime_shape_quality["deformed_degenerate_triangle_count"]
            ):
                unsafe_expressions.append(name)
            interpolation_quality = {}
            for weight in (0.25, 0.5, 0.75, 1.0):
                baseline_sample = runtime.vertices + weight * (original_shapes[name] @ affine_linear)
                output_sample = target.vertices + weight * (output_shapes[name] @ affine_linear)
                sample_quality = _deformation_quality(
                    baseline_sample,
                    output_sample,
                    asset.triangles,
                    edges,
                    indices,
                    output_sample - baseline_sample,
                )
                interpolation_quality[f"{weight:.2f}"] = sample_quality
                if sample_quality["flipped_triangle_count"]:
                    interpolation_orientation_mismatches.append(
                        {"channel": name, "weight": weight, "count": sample_quality["flipped_triangle_count"]}
                    )
                if sample_quality["deformed_degenerate_triangle_count"]:
                    unsafe_expressions.append(name)
            expression_runtime_interpolation_quality[name] = interpolation_quality
        elif quality["flipped_triangle_count"] or quality["deformed_degenerate_triangle_count"]:
            unsafe_expressions.append(name)
        if quality["flipped_triangle_count"] or quality["deformed_degenerate_triangle_count"]:
            unsafe_local_expressions.append(name)
    unsafe_expressions = sorted(set(unsafe_expressions))
    stream_zero_size = math.ceil((asset.vertex_count * 40) / 16) * 16
    report: dict[str, Any] = {
        "schema": "kkchara.unity-mesh-runtime-delta-build.v1",
        "templateAsset": str(asset_source),
        "templateSha256": _sha256_bytes(asset_source.read_bytes()),
        "runtimeBaseline": str(runtime_source),
        "runtimeBaselineSha256": _sha256_bytes(runtime_source.read_bytes()),
        "runtimeTarget": str(target_source),
        "runtimeTargetSha256": _sha256_bytes(target_source.read_bytes()),
        "outputAsset": str(destination),
        "outputSha256": _sha256_bytes(destination.read_bytes()),
        "vertexCount": asset.vertex_count,
        "triangleCount": int(asset.triangles.shape[0]),
        "indexBufferPreserved": asset.index_payload == output_asset.index_payload,
        "secondaryVertexStreamPreserved": (
            asset.payload[stream_zero_size:] == output_asset.payload[stream_zero_size:]
        ),
        "blendShapeContractPreserved": bool(blend_shape_transform.get("contract_preserved", True)),
        "blendShapeTransform": blend_shape_transform,
        "mapping": {
            **gradient_report,
            "conditionP95": float(np.quantile(conditions, 0.95)),
            "conditionMaximum": float(np.max(conditions)),
        },
        "runtimeTargetError": {
            "rmse": float(np.sqrt(np.mean(np.square(target_error)))),
            "p95": float(np.quantile(target_error, 0.95)),
            "maximum": float(np.max(target_error)),
        },
        "assetQuality": asset_quality,
        "runtimeQuality": runtime_quality,
        "expressionChannelCount": len(expression_quality),
        "expressionQuality": expression_quality,
        "expressionRuntimeQuality": expression_runtime_quality,
        "expressionRuntimeInterpolationQuality": expression_runtime_interpolation_quality,
        "expressionRuntimeTargetError": expression_target_errors,
        "interpolationOrientationMismatches": interpolation_orientation_mismatches,
        "unsafeExpressions": unsafe_expressions,
        "unsafeLocalExpressions": sorted(set(unsafe_local_expressions)),
        "valid": (
            asset.index_payload == output_asset.index_payload
            and asset.payload[stream_zero_size:] == output_asset.payload[stream_zero_size:]
            and bool(blend_shape_transform.get("contract_preserved", True))
            and not asset_quality["flipped_triangle_count"]
            and not asset_quality["deformed_degenerate_triangle_count"]
            and not runtime_quality["flipped_triangle_count"]
            and not runtime_quality["deformed_degenerate_triangle_count"]
            and not unsafe_expressions
        ),
    }
    if report_path is not None:
        report_destination = Path(report_path).resolve()
        report_destination.parent.mkdir(parents=True, exist_ok=True)
        report_destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not report["valid"]:
        raise RuntimeError("Unity Mesh runtime-delta build failed a topology or preservation contract")
    return report
