from __future__ import annotations

from copy import deepcopy
from typing import Any

import numpy as np

SIDES = ("left", "right")
BOUNDARIES = ("upper", "lower")


def _curve(cage: dict[str, Any], side: str, boundary: str) -> np.ndarray:
    try:
        points = np.asarray(cage["curves"][side][boundary], dtype=np.float64)
        bins = int(cage["bins"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("eye cage has an invalid curve contract") from exc
    if points.shape != (bins, 2) or bins < 5 or not np.isfinite(points).all():
        raise ValueError("eye cage curves must be finite [bins, 2] arrays")
    return points


def validate_eye_cage(cage: dict[str, Any]) -> dict[str, Any]:
    try:
        image_size = tuple(int(value) for value in cage["imageSize"])
        axis = float(cage["symmetryAxisX"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("eye cage is missing its image contract") from exc
    if len(image_size) != 2 or min(image_size) < 2:
        raise ValueError("eye cage image size is invalid")
    if not 0.0 <= axis <= 1.0:
        raise ValueError("eye cage symmetry axis is invalid")
    for side in SIDES:
        for boundary in BOUNDARIES:
            points = _curve(cage, side, boundary)
            if np.any(points < 0.0) or np.any(points > 1.0):
                raise ValueError("eye cage curve leaves normalized image bounds")
    return cage


def regularize_eye_cage(
    cage: dict[str, Any],
    *,
    iterations: int = 4,
    strength: float = 0.72,
) -> dict[str, Any]:
    """Remove texture-scale lash spikes while retaining placement and corners."""
    validate_eye_cage(cage)
    if iterations < 0:
        raise ValueError("eye cage smoothing iterations must not be negative")
    if not 0.0 <= strength <= 1.0:
        raise ValueError("eye cage smoothing strength must stay inside 0..1")
    result = deepcopy(cage)
    for side in SIDES:
        upper = _curve(cage, side, "upper").copy()
        lower = _curve(cage, side, "lower").copy()
        for points in (upper, lower):
            values = points[:, 1].copy()
            for _ in range(iterations):
                median = values.copy()
                median[1:-1] = np.median(
                    np.stack((values[:-2], values[1:-1], values[2:])),
                    axis=0,
                )
                laplacian = median.copy()
                laplacian[1:-1] = (
                    0.25 * median[:-2] + 0.5 * median[1:-1] + 0.25 * median[2:]
                )
                values[1:-1] = (1.0 - strength) * values[1:-1] + strength * laplacian[1:-1]
            points[:, 1] = values
        # Structural eye corners are shared by the upper and lower rims.  The
        # visible source mask may contain separate lash tips there.
        for index in (0, len(upper) - 1):
            corner_y = float((upper[index, 1] + lower[index, 1]) * 0.5)
            upper[index, 1] = corner_y
            lower[index, 1] = corner_y
        minimum_gap = 1.0 / max(int(cage["imageSize"][1]) - 1, 1)
        midpoint = (upper[:, 1] + lower[:, 1]) * 0.5
        half_gap = np.maximum((lower[:, 1] - upper[:, 1]) * 0.5, minimum_gap * 0.5)
        half_gap[[0, -1]] = 0.0
        upper[:, 1] = midpoint - half_gap
        lower[:, 1] = midpoint + half_gap
        result["curves"][side]["upper"] = upper.tolist()
        result["curves"][side]["lower"] = lower.tolist()
    return validate_eye_cage(result)


def cage_control_arrays(
    current: dict[str, Any],
    target: dict[str, Any],
    side: str,
) -> tuple[np.ndarray, np.ndarray]:
    validate_eye_cage(current)
    validate_eye_cage(target)
    if side not in SIDES:
        raise ValueError("eye cage side must be left or right")
    if current["imageSize"] != target["imageSize"] or current["bins"] != target["bins"]:
        raise ValueError("current and target eye cages must share one sampling contract")
    source = np.concatenate([_curve(current, side, boundary) for boundary in BOUNDARIES], axis=0)
    destination = np.concatenate([_curve(target, side, boundary) for boundary in BOUNDARIES], axis=0)
    return source, destination


def world_to_eye_image(points: np.ndarray, camera: dict[str, Any]) -> np.ndarray:
    values = np.asarray(points, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3 or not np.isfinite(values).all():
        raise ValueError("eye points must be a finite [n, 3] array")
    center = np.asarray(camera["center"], dtype=np.float64)
    scale = float(camera["orthoScale"])
    if center.shape != (3,) or not np.isfinite(center).all() or not np.isfinite(scale) or scale <= 0.0:
        raise ValueError("eye camera contract is invalid")
    return np.column_stack(
        (
            0.5 + (values[:, 0] - center[0]) / scale,
            0.5 - (values[:, 2] - center[2]) / scale,
        )
    )


def eye_image_to_world(image_points: np.ndarray, depth: np.ndarray, camera: dict[str, Any]) -> np.ndarray:
    points = np.asarray(image_points, dtype=np.float64)
    locked_depth = np.asarray(depth, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 2 or locked_depth.shape != (len(points),):
        raise ValueError("eye image points and locked depth have incompatible shapes")
    center = np.asarray(camera["center"], dtype=np.float64)
    scale = float(camera["orthoScale"])
    return np.column_stack(
        (
            center[0] + (points[:, 0] - 0.5) * scale,
            locked_depth,
            center[2] + (0.5 - points[:, 1]) * scale,
        )
    )


def eye_cage_affine(
    current_cage: dict[str, Any],
    target_cage: dict[str, Any],
    side: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the positive axis-aligned transform that maps one eye cage box to another."""
    source, destination = cage_control_arrays(current_cage, target_cage, side)
    source_min = source.min(axis=0)
    source_max = source.max(axis=0)
    target_min = destination.min(axis=0)
    target_max = destination.max(axis=0)
    source_extent = source_max - source_min
    target_extent = target_max - target_min
    if np.any(source_extent <= 1e-12) or np.any(target_extent <= 1e-12):
        raise ValueError("eye cage affine bounds must have positive extents")
    scale = target_extent / source_extent
    source_center = (source_min + source_max) * 0.5
    target_center = (target_min + target_max) * 0.5
    return source_center, target_center, scale


def warp_eye_points_topology_safe(
    points: np.ndarray,
    camera: dict[str, Any],
    current_cage: dict[str, Any],
    target_cage: dict[str, Any],
    *,
    mode: str,
    residual_strength: float = 0.35,
    full_influence_distance: float = 0.012,
    zero_influence_distance: float = 0.085,
    kernel_radius: float = 0.025,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Apply a positive affine expansion followed by a bounded vertical residual.

    The large width/height correction is isolated in an orientation-preserving
    affine transform.  The optional carrier residual only restores eyelid arc
    character; sclera rims intentionally use the affine stage alone.
    """
    if mode not in {"rim", "carrier"}:
        raise ValueError("eye warp mode must be rim or carrier")
    if not 0.0 <= residual_strength <= 1.0:
        raise ValueError("eye warp residual strength must stay inside 0..1")
    if not 0.0 <= full_influence_distance < zero_influence_distance:
        raise ValueError("eye warp influence distances are invalid")
    if kernel_radius <= 0.0 or not np.isfinite(kernel_radius):
        raise ValueError("eye warp kernel radius must be positive and finite")
    values = np.asarray(points, dtype=np.float64)
    image_points = world_to_eye_image(values, camera)
    warped = image_points.copy()
    influences = np.zeros(len(values), dtype=np.float64)
    affine_scales: dict[str, list[float]] = {}
    axis = float(current_cage["symmetryAxisX"])
    for side, selected in (
        ("left", image_points[:, 0] < axis),
        ("right", image_points[:, 0] >= axis),
    ):
        if not np.any(selected):
            continue
        source, destination = cage_control_arrays(current_cage, target_cage, side)
        source_center, target_center, scale = eye_cage_affine(current_cage, target_cage, side)
        current_points = image_points[selected]
        affine_points = target_center + (current_points - source_center) * scale
        affine_controls = target_center + (source - source_center) * scale
        residual = destination - affine_controls
        distances = np.linalg.norm(current_points[:, np.newaxis, :] - source[np.newaxis, :, :], axis=2)
        nearest = distances.min(axis=1)
        if mode == "rim" or residual_strength == 0.0:
            influence = np.zeros(len(current_points), dtype=np.float64)
            correction = np.zeros_like(affine_points)
        else:
            weights = 1.0 / (distances**2 + kernel_radius**2)
            interpolated = (weights @ residual) / np.maximum(weights.sum(axis=1, keepdims=True), 1e-12)
            t = np.clip(
                (nearest - full_influence_distance)
                / (zero_influence_distance - full_influence_distance),
                0.0,
                1.0,
            )
            influence = 1.0 - (t * t * (3.0 - 2.0 * t))
            # X is already matched exactly by the affine cage bounds.  Keeping
            # the residual vertical avoids local lateral foldovers at corners.
            interpolated[:, 0] = 0.0
            correction = interpolated * (residual_strength * influence[:, np.newaxis])
        warped[selected] = affine_points + correction
        influences[selected] = influence
        affine_scales[side] = scale.tolist()
    result = eye_image_to_world(warped, values[:, 1], camera)
    displacement = result - values
    if not np.array_equal(result[:, 1], values[:, 1]):
        raise RuntimeError("eye warp changed protected depth coordinates")
    return result, {
        "mode": mode,
        "method": "positive_bbox_affine_plus_vertical_residual",
        "residualStrength": 0.0 if mode == "rim" else residual_strength,
        "affineScaleBySide": affine_scales,
        "movedVertices": int(np.count_nonzero(np.linalg.norm(displacement[:, (0, 2)], axis=1) > 1e-9)),
        "maximumDisplacementMeters": float(np.max(np.linalg.norm(displacement, axis=1))),
        "p95DisplacementMeters": float(np.quantile(np.linalg.norm(displacement, axis=1), 0.95)),
        "maximumDepthDisplacementMeters": float(np.max(np.abs(displacement[:, 1]))),
        "residualInfluenceMinimum": float(influences.min()),
        "residualInfluenceMedian": float(np.median(influences)),
        "residualInfluenceMaximum": float(influences.max()),
    }


def warp_eye_points(
    points: np.ndarray,
    camera: dict[str, Any],
    current_cage: dict[str, Any],
    target_cage: dict[str, Any],
    *,
    mode: str,
    full_influence_distance: float = 0.012,
    zero_influence_distance: float = 0.085,
    kernel_radius: float = 0.008,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Warp only image X/Z while preserving every input depth coordinate."""
    if mode not in {"rim", "carrier"}:
        raise ValueError("eye warp mode must be rim or carrier")
    if not 0.0 <= full_influence_distance < zero_influence_distance:
        raise ValueError("eye warp influence distances are invalid")
    if kernel_radius <= 0.0 or not np.isfinite(kernel_radius):
        raise ValueError("eye warp kernel radius must be positive and finite")
    values = np.asarray(points, dtype=np.float64)
    image_points = world_to_eye_image(values, camera)
    warped = image_points.copy()
    influences = np.zeros(len(values), dtype=np.float64)
    axis = float(current_cage["symmetryAxisX"])
    for side, selected in (
        ("left", image_points[:, 0] < axis),
        ("right", image_points[:, 0] >= axis),
    ):
        if not np.any(selected):
            continue
        source, destination = cage_control_arrays(current_cage, target_cage, side)
        delta = destination - source
        current_points = image_points[selected]
        distances = np.linalg.norm(current_points[:, np.newaxis, :] - source[np.newaxis, :, :], axis=2)
        weights = 1.0 / (distances**2 + kernel_radius**2)
        interpolated = (weights @ delta) / np.maximum(weights.sum(axis=1, keepdims=True), 1e-12)
        nearest = distances.min(axis=1)
        if mode == "rim":
            influence = np.ones(len(current_points), dtype=np.float64)
        else:
            t = np.clip(
                (nearest - full_influence_distance)
                / (zero_influence_distance - full_influence_distance),
                0.0,
                1.0,
            )
            influence = 1.0 - (t * t * (3.0 - 2.0 * t))
        warped[selected] += interpolated * influence[:, np.newaxis]
        influences[selected] = influence
    result = eye_image_to_world(warped, values[:, 1], camera)
    displacement = result - values
    if not np.array_equal(result[:, 1], values[:, 1]):
        raise RuntimeError("eye warp changed protected depth coordinates")
    return result, {
        "mode": mode,
        "movedVertices": int(np.count_nonzero(np.linalg.norm(displacement[:, (0, 2)], axis=1) > 1e-9)),
        "maximumDisplacementMeters": float(np.max(np.linalg.norm(displacement, axis=1))),
        "p95DisplacementMeters": float(np.quantile(np.linalg.norm(displacement, axis=1), 0.95)),
        "maximumDepthDisplacementMeters": float(np.max(np.abs(displacement[:, 1]))),
        "influenceMinimum": float(influences.min()),
        "influenceMedian": float(np.median(influences)),
        "influenceMaximum": float(influences.max()),
    }


def mesh_deformation_quality(
    baseline: np.ndarray,
    deformed: np.ndarray,
    triangles: np.ndarray,
) -> dict[str, Any]:
    source = np.asarray(baseline, dtype=np.float64)
    target = np.asarray(deformed, dtype=np.float64)
    faces = np.asarray(triangles, dtype=np.int64)
    if source.shape != target.shape or source.ndim != 2 or source.shape[1] != 3:
        raise ValueError("mesh deformation points are incompatible")
    if faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError("mesh deformation triangles must be [n, 3]")
    source_edges = np.concatenate((faces[:, (0, 1)], faces[:, (1, 2)], faces[:, (2, 0)]), axis=0)
    source_edges = np.sort(source_edges, axis=1)
    edges = np.unique(source_edges, axis=0)
    source_normals = np.cross(
        source[faces[:, 1]] - source[faces[:, 0]],
        source[faces[:, 2]] - source[faces[:, 0]],
    )
    target_normals = np.cross(
        target[faces[:, 1]] - target[faces[:, 0]],
        target[faces[:, 2]] - target[faces[:, 0]],
    )
    source_area = np.linalg.norm(source_normals, axis=1)
    target_area = np.linalg.norm(target_normals, axis=1)
    valid = source_area > 1e-12
    dot = np.sum(source_normals[valid] * target_normals[valid], axis=1)
    source_length = np.linalg.norm(source[edges[:, 1]] - source[edges[:, 0]], axis=1)
    target_length = np.linalg.norm(target[edges[:, 1]] - target[edges[:, 0]], axis=1)
    ratio = target_length / np.maximum(source_length, 1e-12)
    return {
        "triangles": int(len(faces)),
        "flippedTriangles": int(np.count_nonzero(dot <= 0.0)),
        "degenerateTrianglesBefore": int(np.count_nonzero(~valid)),
        "degenerateTrianglesAfter": int(np.count_nonzero(target_area <= 1e-12)),
        "edgeLengthRatio": {
            "minimum": float(np.min(ratio)),
            "p05": float(np.quantile(ratio, 0.05)),
            "median": float(np.median(ratio)),
            "p95": float(np.quantile(ratio, 0.95)),
            "maximum": float(np.max(ratio)),
        },
    }
