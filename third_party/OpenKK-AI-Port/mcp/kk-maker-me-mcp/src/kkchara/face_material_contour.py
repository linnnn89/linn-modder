from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .face_raster import MaskComparison, compare_masks, validate_mask

VIEW_ORDER = ("front", "profile", "three-quarter")


def _largest_connected_component(mask: np.ndarray) -> np.ndarray:
    values = validate_mask(mask)
    visited = np.zeros_like(values)
    largest: list[tuple[int, int]] = []
    for seed_y, seed_x in zip(*np.nonzero(values), strict=True):
        if visited[seed_y, seed_x]:
            continue
        component: list[tuple[int, int]] = []
        stack = [(int(seed_y), int(seed_x))]
        while stack:
            y, x = stack.pop()
            if visited[y, x] or not values[y, x]:
                continue
            visited[y, x] = True
            component.append((y, x))
            for offset_y, offset_x in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                next_y = y + offset_y
                next_x = x + offset_x
                if 0 <= next_y < values.shape[0] and 0 <= next_x < values.shape[1]:
                    stack.append((next_y, next_x))
        if len(component) > len(largest):
            largest = component
    if not largest:
        raise ValueError("material render contains no connected face component")
    result = np.zeros_like(values)
    rows, columns = zip(*largest, strict=True)
    result[np.asarray(rows), np.asarray(columns)] = True
    return result


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    values = validate_mask(mask)
    background = ~values
    exterior = np.zeros_like(values)
    stack: list[tuple[int, int]] = []
    for x in range(values.shape[1]):
        if background[0, x]:
            stack.append((0, x))
        if background[-1, x]:
            stack.append((values.shape[0] - 1, x))
    for y in range(values.shape[0]):
        if background[y, 0]:
            stack.append((y, 0))
        if background[y, -1]:
            stack.append((y, values.shape[1] - 1))
    while stack:
        y, x = stack.pop()
        if exterior[y, x] or not background[y, x]:
            continue
        exterior[y, x] = True
        if y:
            stack.append((y - 1, x))
        if y + 1 < values.shape[0]:
            stack.append((y + 1, x))
        if x:
            stack.append((y, x - 1))
        if x + 1 < values.shape[1]:
            stack.append((y, x + 1))
    return values | (background & ~exterior)


def load_material_face_mask(path: Path | str, *, alpha_threshold: int = 16) -> np.ndarray:
    """Load the visible material-slot shell and reduce it to one filled outer face mask."""
    if not 0 <= alpha_threshold <= 255:
        raise ValueError("Alpha threshold must be inside 0..255")
    alpha = np.asarray(Image.open(path).convert("RGBA").getchannel("A"), dtype=np.uint8)
    return _fill_holes(_largest_connected_component(alpha >= alpha_threshold))


def visible_eye_anchor_from_face_render(
    path: Path | str,
    *,
    alpha_threshold: int = 16,
) -> list[float]:
    """Find the visible eye-hole center in a final source face-material render."""
    alpha = np.asarray(Image.open(path).convert("RGBA").getchannel("A"), dtype=np.uint8)
    shell = _largest_connected_component(alpha >= alpha_threshold)
    holes = _fill_holes(shell) & ~shell
    x0, y0, x1, y1 = _bounds(shell)
    height = max(1, y1 - y0)
    visited = np.zeros_like(holes)
    components: list[list[tuple[int, int]]] = []
    for seed_y, seed_x in zip(*np.nonzero(holes), strict=True):
        if visited[seed_y, seed_x]:
            continue
        component: list[tuple[int, int]] = []
        stack = [(int(seed_y), int(seed_x))]
        while stack:
            y, x = stack.pop()
            if visited[y, x] or not holes[y, x]:
                continue
            visited[y, x] = True
            component.append((y, x))
            for offset_y, offset_x in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                next_y = y + offset_y
                next_x = x + offset_x
                if 0 <= next_y < holes.shape[0] and 0 <= next_x < holes.shape[1]:
                    stack.append((next_y, next_x))
        if component:
            components.append(component)
    candidates = []
    minimum_area = max(12, int(np.count_nonzero(shell) * 0.001))
    for component in components:
        rows = np.asarray([point[0] for point in component])
        columns = np.asarray([point[1] for point in component])
        center_y = float((rows.min() + rows.max()) * 0.5)
        relative_y = (center_y - y0) / height
        if len(component) >= minimum_area and 0.25 <= relative_y <= 0.72:
            candidates.append(
                {
                    "area": len(component),
                    "center": [
                        float((columns.min() + columns.max()) * 0.5),
                        center_y,
                    ],
                }
            )
    if not candidates:
        raise ValueError("source face material render does not contain a supported visible eye hole")
    selected = sorted(candidates, key=lambda item: int(item["area"]), reverse=True)[:2]
    return [
        float(np.mean([item["center"][axis] for item in selected]))
        for axis in range(2)
    ]


def _bounds(mask: np.ndarray) -> tuple[int, int, int, int]:
    rows, columns = np.nonzero(validate_mask(mask))
    return int(columns.min()), int(rows.min()), int(columns.max()), int(rows.max())


def _validate_anchor(anchor: Sequence[float], shape: tuple[int, int]) -> tuple[float, float]:
    values = tuple(float(value) for value in anchor)
    if len(values) != 2 or not all(math.isfinite(value) for value in values):
        raise ValueError("face contour anchor must contain two finite image coordinates")
    if not (-shape[1] <= values[0] <= shape[1] * 2 and -shape[0] <= values[1] <= shape[0] * 2):
        raise ValueError("face contour anchor is outside the supported image neighborhood")
    return values


def _edge_at_row(mask: np.ndarray, row: float, edge: str, radius: int) -> float:
    center = int(round(row))
    for distance in range(radius + 1):
        offsets = (0,) if distance == 0 else (-distance, distance)
        samples = []
        for offset in offsets:
            y = center + offset
            if not 0 <= y < mask.shape[0]:
                continue
            columns = np.nonzero(mask[y])[0]
            if len(columns):
                samples.append(float(columns.max() if edge == "maximum" else columns.min()))
        if samples:
            return float(np.median(samples))
    raise ValueError("face contour has no visible pixels near a required sample row")


def build_head_contour_contract(
    target_masks: Mapping[str, np.ndarray],
    target_anchors: Mapping[str, Sequence[float]],
    *,
    bins: int = 27,
    row_search_radius: int = 10,
) -> dict[str, Any]:
    """Define eye-centered rows for a material-rendered front-half/head-front objective."""
    if bins < 11:
        raise ValueError("head contour fitting requires at least eleven vertical samples")
    if row_search_radius < 0:
        raise ValueError("row search radius must not be negative")
    missing = [view for view in VIEW_ORDER if view not in target_masks or view not in target_anchors]
    if missing:
        raise ValueError("head contour target is missing views: " + ", ".join(missing))
    contract_views: dict[str, Any] = {}
    image_shape: tuple[int, int] | None = None
    for view in VIEW_ORDER:
        mask = validate_mask(target_masks[view])
        if image_shape is None:
            image_shape = mask.shape
        elif mask.shape != image_shape:
            raise ValueError("all head contour renders must use one image contract")
        anchor_x, anchor_y = _validate_anchor(target_anchors[view], mask.shape)
        x0, y0, x1, y1 = _bounds(mask)
        height = max(1, y1 - y0)
        positions = np.linspace(0.04, 0.96, bins)
        rows = y0 + positions * height
        contract_views[view] = {
            "edge": "maximum" if view == "front" else "minimum",
            "rowOffsetsFromEye": [float(row - anchor_y) for row in rows],
            "verticalPositions": positions.tolist(),
            "targetBounds": [x0, y0, x1, y1],
            "targetAnchor": [anchor_x, anchor_y],
        }
    assert image_shape is not None
    return {
        "schema": "kkchara.face-material-contour-contract.v1",
        "views": contract_views,
        "viewOrder": list(VIEW_ORDER),
        "imageSize": [image_shape[1], image_shape[0]],
        "bins": bins,
        "rowSearchRadius": row_search_radius,
        "normalizer": float(np.hypot(*image_shape)),
        "alignment": "per-view projected bilateral eye center; translation only; world scale preserved",
        "frontDomain": "positive-X half-face outer edge",
        "profileDomain": "front-most facial edge only; rear opening ignored",
    }


def _feature_weight(view: str, position: float) -> float:
    if view == "front":
        # Ears overlap the face outline around the eye band. Keep that interval diagnostic-only.
        return 0.18 if 0.37 <= position <= 0.66 else 1.0
    if view == "profile":
        # Nose and mouth are frozen in this stage, so their local front edge cannot drive the skull solve.
        return 0.28 if 0.39 <= position <= 0.79 else 1.2
    return 0.16 if 0.38 <= position <= 0.78 else 0.48


def extract_head_contour_features(
    masks: Mapping[str, np.ndarray],
    anchors: Mapping[str, Sequence[float]],
    contract: Mapping[str, Any],
) -> tuple[list[str], np.ndarray, np.ndarray, dict[str, Any]]:
    if contract.get("schema") != "kkchara.face-material-contour-contract.v1":
        raise ValueError("unsupported head contour contract")
    expected_size = tuple(int(value) for value in contract["imageSize"])
    normalizer = float(contract["normalizer"])
    if normalizer <= 0.0 or not math.isfinite(normalizer):
        raise ValueError("head contour normalizer must be finite and positive")
    names: list[str] = []
    features: list[float] = []
    weights: list[float] = []
    details: dict[str, Any] = {}
    for view in VIEW_ORDER:
        if view not in masks or view not in anchors:
            raise ValueError(f"head contour candidate is missing {view}")
        mask = validate_mask(masks[view])
        if (mask.shape[1], mask.shape[0]) != expected_size:
            raise ValueError("head contour candidate image contract changed")
        anchor_x, anchor_y = _validate_anchor(anchors[view], mask.shape)
        x0, y0, x1, y1 = _bounds(mask)
        view_contract = contract["views"][view]
        edge = str(view_contract["edge"])
        if edge not in {"minimum", "maximum"}:
            raise ValueError("head contour edge contract is invalid")
        names.extend((f"{view}:top_from_eye", f"{view}:bottom_from_eye"))
        features.extend(((y0 - anchor_y) / normalizer, (y1 - anchor_y) / normalizer))
        vertical_weight = 1.5 if view == "front" else (0.65 if view == "profile" else 0.3)
        weights.extend((vertical_weight, vertical_weight))
        curve = []
        row_offsets = view_contract["rowOffsetsFromEye"]
        positions = view_contract["verticalPositions"]
        for index, (row_offset, position) in enumerate(zip(row_offsets, positions, strict=True)):
            row = anchor_y + float(row_offset)
            boundary = _edge_at_row(mask, row, edge, int(contract["rowSearchRadius"]))
            value = (boundary - anchor_x) / normalizer
            names.append(f"{view}:edge:{index:02d}")
            features.append(value)
            weights.append(_feature_weight(view, float(position)))
            curve.append({"row": row, "edge": boundary, "position": float(position)})
        details[view] = {
            "bounds": [x0, y0, x1, y1],
            "anchor": [anchor_x, anchor_y],
            "edge": edge,
            "curve": curve,
        }
    return names, np.asarray(features), np.asarray(weights), details


def translate_mask(mask: np.ndarray, *, delta_x: float, delta_y: float) -> np.ndarray:
    values = validate_mask(mask)
    dx = int(round(delta_x))
    dy = int(round(delta_y))
    result = np.zeros_like(values)
    source_x0 = max(0, -dx)
    source_x1 = min(values.shape[1], values.shape[1] - dx)
    source_y0 = max(0, -dy)
    source_y1 = min(values.shape[0], values.shape[0] - dy)
    if source_x0 >= source_x1 or source_y0 >= source_y1:
        raise ValueError("face contour alignment translated the complete mask outside the image")
    result[source_y0 + dy : source_y1 + dy, source_x0 + dx : source_x1 + dx] = values[
        source_y0:source_y1, source_x0:source_x1
    ]
    return validate_mask(result)


def aligned_mask_comparison(
    target: np.ndarray,
    candidate: np.ndarray,
    target_anchor: Sequence[float],
    candidate_anchor: Sequence[float],
) -> tuple[MaskComparison, np.ndarray]:
    target_values = validate_mask(target)
    candidate_values = validate_mask(candidate)
    if target_values.shape != candidate_values.shape:
        raise ValueError("head contour masks must have identical dimensions")
    target_x, target_y = _validate_anchor(target_anchor, target_values.shape)
    candidate_x, candidate_y = _validate_anchor(candidate_anchor, candidate_values.shape)
    aligned = translate_mask(
        candidate_values,
        delta_x=target_x - candidate_x,
        delta_y=target_y - candidate_y,
    )
    return compare_masks(target_values, aligned), aligned


def solve_trust_region_response(
    response: Mapping[str, Any],
    target_features: Sequence[float],
    *,
    active_slider_names: Sequence[str],
    trust: float = 0.15,
    lower: float = -1.5,
    upper: float = 2.0,
    regularization: float = 5e-4,
    iterations: int = 5000,
) -> tuple[list[float], dict[str, Any]]:
    """Solve one bounded L2 trust-region step around a captured baseline."""
    from .response import validate_response_data

    if trust <= 0.0 or not math.isfinite(trust):
        raise ValueError("trust must be finite and positive")
    if lower >= upper:
        raise ValueError("lower bound must be smaller than upper bound")
    validated = validate_response_data(dict(response))
    names = validated["names"]
    requested = set(active_slider_names)
    unknown = sorted(requested.difference(names))
    if unknown:
        raise ValueError(f"active sliders are not present in the response: {unknown}")
    active = np.asarray([name in requested for name in names], dtype=bool)
    if not np.any(active):
        raise ValueError("at least one active slider is required")
    baseline_values = validated["baseline_values"]
    baseline_features = validated["baseline_features"]
    target = np.asarray(target_features, dtype=np.float64)
    if target.shape != baseline_features.shape:
        raise ValueError("target feature count does not match response model")
    jacobian = (
        (validated["sample_features"] - baseline_features) / validated["deltas"][:, None]
    ).T
    jacobian[:, ~active] = 0.0
    weights = validated["feature_weights"]
    weighted_jacobian = weights[:, None] * jacobian
    weighted_delta = weights * (target - baseline_features)
    hessian = weighted_jacobian.T @ weighted_jacobian
    gradient_offset = weighted_jacobian.T @ weighted_delta
    if regularization > 0.0:
        hessian += regularization * np.eye(len(names))
    low_delta = np.maximum(lower, baseline_values - trust) - baseline_values
    high_delta = np.minimum(upper, baseline_values + trust) - baseline_values
    low_delta[~active] = 0.0
    high_delta[~active] = 0.0
    delta = np.zeros(len(names), dtype=np.float64)
    step_size = 1.0 / max(float(np.linalg.norm(hessian, ord=2)), 1e-12)
    completed = 0
    for completed in range(1, iterations + 1):
        previous = delta.copy()
        gradient = hessian @ delta - gradient_offset
        delta = np.clip(delta - step_size * gradient, low_delta, high_delta)
        if float(np.max(np.abs(delta - previous))) < 1e-10:
            break
    unconstrained_step_norm = float(np.linalg.norm(delta[active]))
    if unconstrained_step_norm > trust:
        delta[active] *= trust / unconstrained_step_norm
    solved = baseline_values + delta
    predicted = baseline_features + jacobian @ delta
    residual = target - predicted
    baseline_residual = target - baseline_features
    weighted_rmse_before = float(np.sqrt(np.mean((weights * baseline_residual) ** 2)))
    weighted_rmse_after = float(np.sqrt(np.mean((weights * residual) ** 2)))
    step_norm = float(np.linalg.norm(delta[active]))
    trust_bound = np.abs(np.abs(delta) - trust) <= 1e-7
    return solved.tolist(), {
        "iterations": completed,
        "trust": trust,
        "bounds": [lower, upper],
        "regularization": regularization,
        "weightedRmseBefore": weighted_rmse_before,
        "weightedRmseAfter": weighted_rmse_after,
        "relativeWeightedReduction": (
            (weighted_rmse_before - weighted_rmse_after) / weighted_rmse_before
            if weighted_rmse_before > 1e-12
            else 0.0
        ),
        "maximumStep": float(np.max(np.abs(delta))),
        "stepL2Norm": step_norm,
        "unconstrainedStepL2Norm": unconstrained_step_norm,
        "l2TrustBoundary": abs(step_norm - trust) <= 1e-7,
        "activeSliders": [name for name, enabled in zip(names, active, strict=True) if enabled],
        "changedSliders": [
            {"name": name, "before": float(before), "after": float(after), "delta": float(change)}
            for name, before, after, change in zip(names, baseline_values, solved, delta, strict=True)
            if abs(change) > 1e-8
        ],
        "atTrustBoundary": [
            name for name, at_bound, enabled in zip(names, trust_bound, active, strict=True) if at_bound and enabled
        ],
    }
