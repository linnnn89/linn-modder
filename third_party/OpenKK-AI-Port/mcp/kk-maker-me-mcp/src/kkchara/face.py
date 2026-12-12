from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .fit import RESPONSE_SCHEMA
from .geometry import MeshData, boundary_loops, connected_vertex_components, load_mesh
from .response import TARGET_SCHEMA, validate_response_data

AXIS_INDEX = {"x": 0, "y": 1, "z": 2}


def face_semantic_feature_names() -> list[str]:
    return [
        "eye_spacing",
        "eye_negative_width",
        "eye_negative_height",
        "eye_positive_width",
        "eye_positive_height",
        "eye_to_chin_height",
        "eye_to_nose_height",
        "nose_projection_from_eye",
        "mouth_width",
        "mouth_height",
        "nose_to_mouth_height",
        "mouth_to_chin_height",
        "mouth_projection_from_eye",
    ]


def _axes(up_axis: str, lateral_axis: str, depth_axis: str) -> tuple[int, int, int]:
    try:
        result = (AXIS_INDEX[up_axis], AXIS_INDEX[lateral_axis], AXIS_INDEX[depth_axis])
    except KeyError as exc:
        raise ValueError("axes must be x, y, or z") from exc
    if len(set(result)) != 3:
        raise ValueError("up, lateral, and depth axes must be distinct")
    return result


def _stats(points: np.ndarray, indices: np.ndarray) -> dict[str, Any]:
    selected = points[indices]
    return {
        "indices": indices,
        "count": int(indices.size),
        "center": np.mean(selected, axis=0),
        "minimum": np.min(selected, axis=0),
        "maximum": np.max(selected, axis=0),
    }


def _pair_eye_components(
    mesh: MeshData,
    *,
    up: int,
    lateral: int,
    depth: int,
    front_sign: int,
    dedicated_reference: bool,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    components = connected_vertex_components(mesh)
    if len(components) < 2:
        raise ValueError("eye reference does not contain two connected components")
    if dedicated_reference:
        candidates = [_stats(mesh.vertices, indices) for indices in components if indices.size >= 3]
        bounds_points = mesh.vertices
    else:
        skin = components[0]
        skin_points = mesh.vertices[skin]
        lower = np.min(skin_points, axis=0)
        span = np.ptp(skin_points, axis=0)
        if np.any(span <= 1e-9):
            raise ValueError("face skin component has zero extent")
        candidates = []
        for indices in components[1:]:
            if indices.size < 20:
                continue
            item = _stats(mesh.vertices, indices)
            center = item["center"]
            dimensions = item["maximum"] - item["minimum"]
            lateral_offset = abs(float(center[lateral] - (lower[lateral] + span[lateral] / 2.0)))
            front = front_sign * float(center[depth])
            front_min = min(front_sign * float(lower[depth]), front_sign * float(lower[depth] + span[depth]))
            front_normalized = (front - front_min) / span[depth]
            if not (0.12 * span[lateral] <= lateral_offset <= 0.42 * span[lateral]):
                continue
            if not (lower[up] + 0.20 * span[up] <= center[up] <= lower[up] + 0.70 * span[up]):
                continue
            if not (0.12 * span[lateral] <= dimensions[lateral] <= 0.42 * span[lateral]):
                continue
            if not (0.03 * span[up] <= dimensions[up] <= 0.22 * span[up]):
                continue
            if front_normalized < 0.55:
                continue
            item["front_normalized"] = front_normalized
            candidates.append(item)
        bounds_points = skin_points
    if len(candidates) < 2:
        raise ValueError("could not classify a reliable pair of eye components")

    lower = np.min(bounds_points, axis=0)
    span = np.ptp(bounds_points, axis=0)
    lateral_center = float((lower[lateral] + np.max(bounds_points[:, lateral])) / 2.0)
    pairs = []
    for negative in candidates:
        if negative["center"][lateral] >= lateral_center:
            continue
        for positive in candidates:
            if positive["center"][lateral] <= lateral_center:
                continue
            negative_dimensions = negative["maximum"] - negative["minimum"]
            positive_dimensions = positive["maximum"] - positive["minimum"]
            symmetry = (
                abs(float(negative["center"][up] - positive["center"][up])) / span[up]
                + abs(
                    abs(float(negative["center"][lateral] - lateral_center))
                    - abs(float(positive["center"][lateral] - lateral_center))
                )
                / span[lateral]
                + abs(float(negative_dimensions[lateral] - positive_dimensions[lateral])) / span[lateral]
                + abs(float(negative_dimensions[up] - positive_dimensions[up])) / span[up]
            )
            if symmetry > 0.16:
                continue
            width_score = float(negative_dimensions[lateral] + positive_dimensions[lateral]) / span[lateral]
            front_score = float(negative.get("front_normalized", 1.0) + positive.get("front_normalized", 1.0))
            pairs.append((width_score * 3.0 + front_score - symmetry * 2.0, negative, positive, symmetry))
    if not pairs:
        raise ValueError("eye components failed bilateral symmetry checks")
    _score, negative, positive, symmetry = max(pairs, key=lambda item: item[0])
    diagnostics = {
        "dedicated_reference": dedicated_reference,
        "candidate_count": len(candidates),
        "negative_count": negative["count"],
        "positive_count": positive["count"],
        "symmetry_error": symmetry,
    }
    return negative["indices"], positive["indices"], diagnostics


def _classify_mouth(
    mesh: MeshData,
    eye_up: float,
    *,
    up: int,
    lateral: int,
    depth: int,
    front_sign: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    components = connected_vertex_components(mesh)
    skin_points = mesh.vertices[components[0]]
    lower = np.min(skin_points, axis=0)
    upper = np.max(skin_points, axis=0)
    span = upper - lower
    center_lateral = float((lower[lateral] + upper[lateral]) / 2.0)
    front_values = front_sign * skin_points[:, depth]
    front_min = float(np.min(front_values))
    candidates = []
    for indices in components[1:]:
        if indices.size < 20:
            continue
        item = _stats(mesh.vertices, indices)
        center = item["center"]
        dimensions = item["maximum"] - item["minimum"]
        front_normalized = (front_sign * float(center[depth]) - front_min) / span[depth]
        if abs(float(center[lateral]) - center_lateral) > 0.08 * span[lateral]:
            continue
        if not (0.10 * span[up] <= eye_up - center[up] <= 0.45 * span[up]):
            continue
        if not (0.08 * span[lateral] <= dimensions[lateral] <= 0.35 * span[lateral]):
            continue
        if not (0.02 * span[up] <= dimensions[up] <= 0.20 * span[up]):
            continue
        if front_normalized < 0.52:
            continue
        candidates.append(item)
    if not candidates:
        raise ValueError("could not classify a reliable mouth component")
    mouth = np.unique(np.concatenate([item["indices"] for item in candidates]))
    loops = boundary_loops(mesh)
    overlapping_loops = sum(np.intersect1d(loop, mouth, assume_unique=False).size >= loop.size // 2 for loop in loops)
    if overlapping_loops == 0:
        raise ValueError("classified mouth has no supporting open boundary loop")
    return mouth, {
        "component_count": len(candidates),
        "vertex_count": int(mouth.size),
        "supporting_boundary_loops": overlapping_loops,
    }


def _nearest_surface_indices(surface: np.ndarray, reference: np.ndarray) -> tuple[np.ndarray, float]:
    mapped = []
    maximum_distance = 0.0
    for start in range(0, reference.shape[0], 128):
        chunk = reference[start : start + 128]
        distances = np.sum((chunk[:, np.newaxis, :] - surface[np.newaxis, :, :]) ** 2, axis=2)
        indices = np.argmin(distances, axis=1)
        mapped.extend(indices.tolist())
        maximum_distance = max(maximum_distance, float(np.sqrt(np.max(distances[np.arange(indices.size), indices]))))
    return np.unique(np.asarray(mapped, dtype=np.int64)), maximum_distance


def discover_face_landmarks(
    mesh: MeshData,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int,
    eye_reference: MeshData | None = None,
    mouth_reference: MeshData | None = None,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    if front_sign not in {-1, 1}:
        raise ValueError("front_sign must be -1 or 1")
    up, lateral, depth = _axes(up_axis, lateral_axis, depth_axis)
    components = connected_vertex_components(mesh)
    if len(components) < 2 and (eye_reference is None or mouth_reference is None):
        raise ValueError("face mesh lacks detached semantic components")
    skin = components[0]
    skin_points = mesh.vertices[skin]
    skin_span = np.ptp(skin_points, axis=0)
    if eye_reference is None:
        negative_eye, positive_eye, eye_diagnostics = _pair_eye_components(
            mesh,
            up=up,
            lateral=lateral,
            depth=depth,
            front_sign=front_sign,
            dedicated_reference=False,
        )
        eye_mapping_distance = 0.0
    else:
        negative_reference, positive_reference, eye_diagnostics = _pair_eye_components(
            eye_reference,
            up=up,
            lateral=lateral,
            depth=depth,
            front_sign=front_sign,
            dedicated_reference=True,
        )
        negative_eye, negative_distance = _nearest_surface_indices(
            mesh.vertices, eye_reference.vertices[negative_reference]
        )
        positive_eye, positive_distance = _nearest_surface_indices(
            mesh.vertices, eye_reference.vertices[positive_reference]
        )
        eye_mapping_distance = max(negative_distance, positive_distance)
        if eye_mapping_distance > 0.25 * skin_span[lateral]:
            raise ValueError("eye reference is too far from the response face surface")

    eye_up = float(
        (
            np.median(mesh.vertices[negative_eye, up])
            + np.median(mesh.vertices[positive_eye, up])
        )
        / 2.0
    )
    if mouth_reference is None:
        mouth, mouth_diagnostics = _classify_mouth(
            mesh,
            eye_up,
            up=up,
            lateral=lateral,
            depth=depth,
            front_sign=front_sign,
        )
    else:
        mouth, mouth_mapping_distance = _nearest_surface_indices(
            mesh.vertices, mouth_reference.vertices
        )
        if mouth_mapping_distance > 0.25 * skin_span[lateral]:
            raise ValueError("mouth reference is too far from the response face surface")
        mouth_diagnostics = {
            "dedicated_reference": True,
            "reference_vertex_count": int(mouth_reference.vertices.shape[0]),
            "vertex_count": int(mouth.size),
            "mapping_maximum_distance": mouth_mapping_distance,
        }
    mouth_points = mesh.vertices[mouth]
    mouth_up = float(np.median(mouth_points[:, up]))
    mouth_front = float(np.median(front_sign * mouth_points[:, depth]))
    skin_center_lateral = float(np.median(skin_points[:, lateral]))

    nose_candidates = skin[
        (np.abs(skin_points[:, lateral] - skin_center_lateral) <= 0.12 * skin_span[lateral])
        & (skin_points[:, up] >= mouth_up + 0.10 * (eye_up - mouth_up))
        & (skin_points[:, up] <= eye_up - 0.08 * (eye_up - mouth_up))
    ]
    if nose_candidates.size < 12:
        raise ValueError("nose search region contains too few skin vertices")
    nose_front = front_sign * mesh.vertices[nose_candidates, depth]
    nose_tip = int(nose_candidates[int(np.argmax(nose_front))])

    chin_candidates = skin[
        (np.abs(skin_points[:, lateral] - skin_center_lateral) <= 0.25 * skin_span[lateral])
        & (skin_points[:, up] < mouth_up - 0.04 * skin_span[up])
        & (front_sign * skin_points[:, depth] >= mouth_front - 0.25 * skin_span[depth])
    ]
    if chin_candidates.size < 12:
        raise ValueError("chin search region contains too few skin vertices")
    chin_tip = int(chin_candidates[int(np.argmin(mesh.vertices[chin_candidates, up]))])

    def neighborhood(center_index: int, count: int = 12) -> np.ndarray:
        distance = np.linalg.norm(mesh.vertices[skin] - mesh.vertices[center_index], axis=1)
        return skin[np.argsort(distance)[:count]]

    selections = {
        "eye_negative": negative_eye,
        "eye_positive": positive_eye,
        "mouth": mouth,
        "nose": neighborhood(nose_tip),
        "chin": neighborhood(chin_tip),
    }
    try:
        boundary_loop_count: int | None = len(boundary_loops(mesh))
        boundary_loop_error = None
    except ValueError as error:
        boundary_loop_count = None
        boundary_loop_error = str(error)
    diagnostics = {
        "component_count": len(components),
        "boundary_loop_count": boundary_loop_count,
        "boundary_loop_error": boundary_loop_error,
        "skin_vertex_count": int(skin.size),
        "eye": eye_diagnostics,
        "eye_mapping_maximum_distance": eye_mapping_distance,
        "mouth": mouth_diagnostics,
        "selection_counts": {name: int(indices.size) for name, indices in selections.items()},
    }
    return selections, diagnostics


def semantic_face_features(
    points: np.ndarray,
    selections: dict[str, np.ndarray],
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int,
) -> np.ndarray:
    up, lateral, depth = _axes(up_axis, lateral_axis, depth_axis)
    values = np.asarray(points, dtype=np.float64)

    def region(name: str) -> dict[str, float]:
        indices = selections[name]
        selected = values[indices]
        low = np.quantile(selected, 0.02, axis=0)
        high = np.quantile(selected, 0.98, axis=0)
        return {
            "lateral": float(np.median(selected[:, lateral])),
            "up": float(np.median(selected[:, up])),
            "front": float(np.median(front_sign * selected[:, depth])),
            "width": float(high[lateral] - low[lateral]),
            "height": float(high[up] - low[up]),
        }

    negative_eye = region("eye_negative")
    positive_eye = region("eye_positive")
    mouth = region("mouth")
    nose = region("nose")
    chin = region("chin")
    eye_up = (negative_eye["up"] + positive_eye["up"]) / 2.0
    eye_front = (negative_eye["front"] + positive_eye["front"]) / 2.0
    features = np.asarray(
        [
            positive_eye["lateral"] - negative_eye["lateral"],
            negative_eye["width"],
            negative_eye["height"],
            positive_eye["width"],
            positive_eye["height"],
            eye_up - chin["up"],
            eye_up - nose["up"],
            nose["front"] - eye_front,
            mouth["width"],
            mouth["height"],
            nose["up"] - mouth["up"],
            mouth["up"] - chin["up"],
            mouth["front"] - eye_front,
        ],
        dtype=np.float64,
    )
    if np.any(~np.isfinite(features)) or np.any(features[:12] <= 1e-9):
        raise ValueError("face semantic projection produced an invalid distance")
    return features


def project_face_semantics(
    response_path: str | Path,
    topology_mesh_path: str | Path,
    eye_reference_path: str | Path,
    output_path: str | Path,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int,
    maximum_reference_delta: float = 0.005,
) -> dict[str, Any]:
    response_source = Path(response_path).resolve()
    with response_source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    if validated["domain"] != "face" or validated["baseline_features"].size % 3:
        raise ValueError("response must contain raw face XYZ vertices")
    topology_source = Path(topology_mesh_path).resolve()
    topology = load_mesh(topology_source)
    baseline_points = validated["baseline_features"].reshape(-1, 3)
    if topology.vertices.shape != baseline_points.shape:
        raise ValueError("topology mesh vertex count does not match the response")
    reference_delta = float(np.max(np.abs(topology.vertices - baseline_points)))
    if not math.isfinite(maximum_reference_delta) or maximum_reference_delta <= 0.0:
        raise ValueError("maximum_reference_delta must be positive and finite")
    if reference_delta > maximum_reference_delta:
        raise ValueError("topology mesh vertex order does not match the response baseline")
    eye_source = Path(eye_reference_path).resolve()
    selections, diagnostics = discover_face_landmarks(
        topology,
        up_axis=up_axis,
        lateral_axis=lateral_axis,
        depth_axis=depth_axis,
        front_sign=front_sign,
        eye_reference=load_mesh(eye_source),
    )
    arguments = {
        "up_axis": up_axis,
        "lateral_axis": lateral_axis,
        "depth_axis": depth_axis,
        "front_sign": front_sign,
    }
    baseline = semantic_face_features(baseline_points, selections, **arguments)
    samples = np.stack(
        [
            semantic_face_features(sample.reshape(-1, 3), selections, **arguments)
            for sample in validated["sample_features"]
        ]
    )
    names = face_semantic_feature_names()
    projected = {
        "schema": RESPONSE_SCHEMA,
        "domain": "face",
        "slider_names": validated["names"],
        "baseline_values": validated["baseline_values"].tolist(),
        "sample_values": validated["sample_values"].tolist(),
        "baseline_features": baseline.tolist(),
        "sample_features": samples.tolist(),
        "feature_weights": [
            2.0 if name in {"eye_spacing", "eye_to_chin_height", "mouth_width"} else 1.0
            for name in names
        ],
        "feature_descriptor": {
            "kind": "semantic-face-landmarks",
            "feature_names": names,
            "source_response": str(response_source),
            "topology_mesh": str(topology_source),
            "eye_reference": str(eye_source),
            "topology_baseline_maximum_delta": reference_delta,
            "landmark_indices": {name: indices.tolist() for name, indices in selections.items()},
            "diagnostics": diagnostics,
            **arguments,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(projected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "feature_count": len(names), "diagnostics": diagnostics}


def create_face_semantic_target(
    mesh_path: str | Path,
    output_path: str | Path,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int,
    scale: float = 1.0,
    eye_reference_path: str | Path | None = None,
    mouth_reference_path: str | Path | None = None,
) -> dict[str, Any]:
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be positive and finite")
    mesh_source = Path(mesh_path).resolve()
    raw_mesh = load_mesh(mesh_source)
    mesh = MeshData(raw_mesh.vertices * scale, raw_mesh.triangles)
    eye_reference = None
    eye_source = None
    if eye_reference_path is not None:
        eye_source = Path(eye_reference_path).resolve()
        raw_reference = load_mesh(eye_source)
        eye_reference = MeshData(raw_reference.vertices * scale, raw_reference.triangles)
    mouth_reference = None
    mouth_source = None
    if mouth_reference_path is not None:
        mouth_source = Path(mouth_reference_path).resolve()
        raw_reference = load_mesh(mouth_source)
        mouth_reference = MeshData(raw_reference.vertices * scale, raw_reference.triangles)
    selections, diagnostics = discover_face_landmarks(
        mesh,
        up_axis=up_axis,
        lateral_axis=lateral_axis,
        depth_axis=depth_axis,
        front_sign=front_sign,
        eye_reference=eye_reference,
        mouth_reference=mouth_reference,
    )
    arguments = {
        "up_axis": up_axis,
        "lateral_axis": lateral_axis,
        "depth_axis": depth_axis,
        "front_sign": front_sign,
    }
    features = semantic_face_features(mesh.vertices, selections, **arguments)
    names = face_semantic_feature_names()
    target = {
        "schema": TARGET_SCHEMA,
        "features": features.tolist(),
        "feature_names": names,
        "metadata": {
            "kind": "semantic-face-landmarks",
            "source_mesh": str(mesh_source),
            "eye_reference": str(eye_source) if eye_source else None,
            "mouth_reference": str(mouth_source) if mouth_source else None,
            "source_to_target_scale": scale,
            "diagnostics": diagnostics,
            **arguments,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "feature_count": len(names), "diagnostics": diagnostics}


def _surface_feature_names(vertex_indices: np.ndarray) -> list[str]:
    return [
        f"face_surface_vertex_{int(index):04d}_{component}"
        for index in vertex_indices
        for component in ("x", "y", "z")
    ]


def project_face_surface(
    response_path: str | Path,
    topology_mesh_path: str | Path,
    output_path: str | Path,
    *,
    maximum_reference_delta: float = 0.005,
) -> dict[str, Any]:
    response_source = Path(response_path).resolve()
    with response_source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    if validated["domain"] != "face" or validated["baseline_features"].size % 3:
        raise ValueError("response must contain raw face XYZ vertices")
    if not math.isfinite(maximum_reference_delta) or maximum_reference_delta <= 0.0:
        raise ValueError("maximum_reference_delta must be positive and finite")

    topology_source = Path(topology_mesh_path).resolve()
    topology = load_mesh(topology_source)
    baseline_points = validated["baseline_features"].reshape(-1, 3)
    if topology.vertices.shape != baseline_points.shape:
        raise ValueError("topology mesh vertex count does not match the response")
    reference_delta = float(np.max(np.abs(topology.vertices - baseline_points)))
    if reference_delta > maximum_reference_delta:
        raise ValueError("topology mesh vertex order does not match the response baseline")

    components = connected_vertex_components(topology)
    vertex_indices = components[0]
    baseline = baseline_points[vertex_indices].reshape(-1)
    samples = np.stack(
        [sample.reshape(-1, 3)[vertex_indices].reshape(-1) for sample in validated["sample_features"]]
    )
    names = _surface_feature_names(vertex_indices)
    projected = {
        "schema": RESPONSE_SCHEMA,
        "domain": "face",
        "slider_names": validated["names"],
        "baseline_values": validated["baseline_values"].tolist(),
        "sample_values": validated["sample_values"].tolist(),
        "baseline_features": baseline.tolist(),
        "sample_features": samples.tolist(),
        "feature_weights": np.ones(baseline.size, dtype=np.float64).tolist(),
        "feature_descriptor": {
            "kind": "fixed-face-surface",
            "feature_names": names,
            "source_response": str(response_source),
            "topology_mesh": str(topology_source),
            "topology_baseline_maximum_delta": reference_delta,
            "vertex_indices": vertex_indices.tolist(),
            "source_vertex_count": int(baseline_points.shape[0]),
            "selected_vertex_count": int(vertex_indices.size),
            "component_count": len(components),
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(projected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "feature_count": int(baseline.size),
        "selected_vertex_count": int(vertex_indices.size),
        "component_count": len(components),
        "topology_baseline_maximum_delta": reference_delta,
    }


def _axis_transform(
    points: np.ndarray,
    *,
    source_up_axis: str,
    source_lateral_axis: str,
    source_depth_axis: str,
    runtime_up_axis: str,
    runtime_lateral_axis: str,
    runtime_depth_axis: str,
    lateral_sign: int,
    depth_sign: int,
    scale: float,
) -> np.ndarray:
    source_up, source_lateral, source_depth = _axes(
        source_up_axis, source_lateral_axis, source_depth_axis
    )
    runtime_up, runtime_lateral, runtime_depth = _axes(
        runtime_up_axis, runtime_lateral_axis, runtime_depth_axis
    )
    if lateral_sign not in {-1, 1} or depth_sign not in {-1, 1}:
        raise ValueError("lateral_sign and depth_sign must be -1 or 1")
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be positive and finite")
    values = np.asarray(points, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3 or np.any(~np.isfinite(values)):
        raise ValueError("points must be a finite [n, 3] array")
    transformed = np.empty_like(values)
    transformed[:, runtime_up] = values[:, source_up] * scale
    transformed[:, runtime_lateral] = values[:, source_lateral] * scale * lateral_sign
    transformed[:, runtime_depth] = values[:, source_depth] * scale * depth_sign
    return transformed


def _source_bone_position(data: dict[str, Any], armature_name: str, bone_name: str) -> np.ndarray:
    for armature in data.get("armatures", []):
        if armature.get("name") != armature_name:
            continue
        for bone in armature.get("bones", []):
            if bone.get("name") == bone_name:
                position = np.asarray(bone.get("pose_head_world"), dtype=np.float64)
                if position.shape == (3,) and np.all(np.isfinite(position)):
                    return position
                raise ValueError("source head bone has an invalid pose_head_world")
        raise ValueError(f"source head bone was not found: {bone_name}")
    raise ValueError(f"source armature was not found: {armature_name}")


def _runtime_bone_position(data: list[dict[str, Any]], bone_name: str) -> np.ndarray:
    matches = [item for item in data if item.get("name") == bone_name]
    if len(matches) != 1:
        raise ValueError(f"runtime head bone must match exactly once: {bone_name}")
    position = np.asarray(matches[0].get("position"), dtype=np.float64)
    if position.shape != (3,) or np.any(~np.isfinite(position)):
        raise ValueError("runtime head bone has an invalid position")
    return position


def align_source_to_runtime_head(
    points: np.ndarray,
    source_head_position: np.ndarray,
    runtime_head_position: np.ndarray,
    **axis_arguments: Any,
) -> tuple[np.ndarray, np.ndarray]:
    transformed = _axis_transform(points, **axis_arguments)
    transformed_head = _axis_transform(
        np.asarray(source_head_position, dtype=np.float64).reshape(1, 3), **axis_arguments
    )[0]
    runtime_head = np.asarray(runtime_head_position, dtype=np.float64)
    if runtime_head.shape != (3,) or np.any(~np.isfinite(runtime_head)):
        raise ValueError("runtime_head_position must contain three finite values")
    translation = runtime_head - transformed_head
    return transformed + translation, translation


def _nearest_vertices(surface: np.ndarray, reference: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    indices = []
    distances = []
    for start in range(0, reference.shape[0], 128):
        chunk = reference[start : start + 128]
        squared = np.sum((chunk[:, np.newaxis, :] - surface[np.newaxis, :, :]) ** 2, axis=2)
        nearest = np.argmin(squared, axis=1)
        indices.extend(nearest.tolist())
        distances.extend(np.sqrt(squared[np.arange(nearest.size), nearest]).tolist())
    return np.asarray(indices, dtype=np.int64), np.asarray(distances, dtype=np.float64)


def create_face_surface_target(
    response_path: str | Path,
    source_mesh_path: str | Path,
    source_inspection_path: str | Path,
    runtime_bones_path: str | Path,
    output_path: str | Path,
    *,
    source_armature: str = "Armature",
    source_head_bone: str = "Head",
    runtime_head_bone: str = "cf_j_head",
    source_up_axis: str = "z",
    source_lateral_axis: str = "x",
    source_depth_axis: str = "y",
    runtime_up_axis: str = "y",
    runtime_lateral_axis: str = "x",
    runtime_depth_axis: str = "z",
    lateral_sign: int = -1,
    depth_sign: int = -1,
    scale: float = 1.0,
    maximum_p95_distance: float = 0.12,
) -> dict[str, Any]:
    if not math.isfinite(maximum_p95_distance) or maximum_p95_distance <= 0.0:
        raise ValueError("maximum_p95_distance must be positive and finite")
    response_source = Path(response_path).resolve()
    with response_source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    descriptor = response.get("feature_descriptor", {})
    if validated["domain"] != "face" or descriptor.get("kind") != "fixed-face-surface":
        raise ValueError("response must be a fixed face surface projection")
    if validated["feature_names"] is None or validated["baseline_features"].size % 3:
        raise ValueError("fixed face surface response is missing ordered XYZ feature names")
    baseline_points = validated["baseline_features"].reshape(-1, 3)

    source_mesh_source = Path(source_mesh_path).resolve()
    source_mesh = load_mesh(source_mesh_source)
    components = connected_vertex_components(source_mesh)
    source_skin_indices = components[0]
    source_skin = source_mesh.vertices[source_skin_indices]

    inspection_source = Path(source_inspection_path).resolve()
    with inspection_source.open("r", encoding="utf-8") as handle:
        inspection = json.load(handle)
    runtime_bones_source = Path(runtime_bones_path).resolve()
    with runtime_bones_source.open("r", encoding="utf-8") as handle:
        runtime_bones = json.load(handle)
    if not isinstance(runtime_bones, list):
        raise ValueError("runtime bones document must be a JSON array")

    source_head = _source_bone_position(inspection, source_armature, source_head_bone)
    runtime_head = _runtime_bone_position(runtime_bones, runtime_head_bone)
    axis_arguments = {
        "source_up_axis": source_up_axis,
        "source_lateral_axis": source_lateral_axis,
        "source_depth_axis": source_depth_axis,
        "runtime_up_axis": runtime_up_axis,
        "runtime_lateral_axis": runtime_lateral_axis,
        "runtime_depth_axis": runtime_depth_axis,
        "lateral_sign": lateral_sign,
        "depth_sign": depth_sign,
        "scale": scale,
    }
    aligned_source, translation = align_source_to_runtime_head(
        source_skin, source_head, runtime_head, **axis_arguments
    )
    nearest, distances = _nearest_vertices(aligned_source, baseline_points)
    p95_distance = float(np.quantile(distances, 0.95))
    if p95_distance > maximum_p95_distance:
        raise ValueError(
            f"aligned source surface p95 distance {p95_distance:.6g} exceeds {maximum_p95_distance:.6g}"
        )
    target_points = aligned_source[nearest]
    target = {
        "schema": TARGET_SCHEMA,
        "features": target_points.reshape(-1).tolist(),
        "feature_names": validated["feature_names"],
        "metadata": {
            "kind": "nearest-aligned-face-surface",
            "response": str(response_source),
            "source_mesh": str(source_mesh_source),
            "source_inspection": str(inspection_source),
            "runtime_bones": str(runtime_bones_source),
            "source_armature": source_armature,
            "source_head_bone": source_head_bone,
            "runtime_head_bone": runtime_head_bone,
            "source_skin_vertex_count": int(source_skin_indices.size),
            "source_component_count": len(components),
            "nearest_source_skin_indices": nearest.tolist(),
            "alignment_translation": translation.tolist(),
            "distance": {
                "minimum": float(np.min(distances)),
                "median": float(np.median(distances)),
                "p95": p95_distance,
                "maximum": float(np.max(distances)),
            },
            **axis_arguments,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "feature_count": int(target_points.size),
        "selected_runtime_vertex_count": int(target_points.shape[0]),
        "source_skin_vertex_count": int(source_skin_indices.size),
        "alignment_translation": translation.tolist(),
        "distance": target["metadata"]["distance"],
    }
