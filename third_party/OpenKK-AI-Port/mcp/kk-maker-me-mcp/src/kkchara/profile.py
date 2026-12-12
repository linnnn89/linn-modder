from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .fit import RESPONSE_SCHEMA
from .geometry import load_points
from .response import TARGET_SCHEMA, validate_response_data

AXIS_INDEX = {"x": 0, "y": 1, "z": 2}
def _axis_indices(up_axis: str, lateral_axis: str, depth_axis: str) -> tuple[int, int, int]:
    try:
        indices = (AXIS_INDEX[up_axis], AXIS_INDEX[lateral_axis], AXIS_INDEX[depth_axis])
    except KeyError as exc:
        raise ValueError("axes must be x, y, or z") from exc
    if len(set(indices)) != 3:
        raise ValueError("up, lateral, and depth axes must be distinct")
    return indices


def profile_feature_names(slices: int) -> list[str]:
    if slices < 3:
        raise ValueError("profile requires at least three slices")
    names = ["global_width", "global_height", "global_depth"]
    for index in range(slices):
        names.extend((f"slice_{index:02d}_width", f"slice_{index:02d}_front", f"slice_{index:02d}_depth"))
    return names


def axis_profile(
    points: np.ndarray,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int = -1,
    slices: int = 11,
    bandwidth: float = 0.055,
    trim_quantile: float = 0.01,
) -> np.ndarray:
    values = np.asarray(points, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3 or values.shape[0] < 20:
        raise ValueError("profile input must contain at least 20 XYZ points")
    if not np.all(np.isfinite(values)):
        raise ValueError("profile input contains a non-finite point")
    if front_sign not in {-1, 1}:
        raise ValueError("front_sign must be -1 or 1")
    if not 0.0 <= trim_quantile < 0.25:
        raise ValueError("trim_quantile must be in [0, 0.25)")
    if not 0.01 <= bandwidth <= 0.25:
        raise ValueError("bandwidth must be in [0.01, 0.25]")
    up, lateral, depth = _axis_indices(up_axis, lateral_axis, depth_axis)
    profile_feature_names(slices)

    lower = np.quantile(values, trim_quantile, axis=0)
    upper = np.quantile(values, 1.0 - trim_quantile, axis=0)
    dimensions = upper - lower
    height = float(dimensions[up])
    if height <= 1e-9:
        raise ValueError("profile has zero vertical extent")
    normalized_height = (values[:, up] - lower[up]) / height
    depth_center = float((lower[depth] + upper[depth]) / 2.0)

    features = [float(dimensions[lateral]), height, float(dimensions[depth])]
    centers = np.linspace(bandwidth, 1.0 - bandwidth, slices)
    minimum_points = max(12, int(values.shape[0] * 0.001))
    for center in centers:
        distance = np.abs(normalized_height - center)
        selected = values[distance <= bandwidth]
        if selected.shape[0] < minimum_points:
            order = np.argsort(distance)[:minimum_points]
            selected = values[order]
        lateral_low, lateral_high = np.quantile(selected[:, lateral], [trim_quantile, 1.0 - trim_quantile])
        depth_low, depth_high = np.quantile(selected[:, depth], [trim_quantile, 1.0 - trim_quantile])
        width = float(lateral_high - lateral_low)
        if front_sign < 0:
            front = float(depth_center - depth_low)
        else:
            front = float(depth_high - depth_center)
        # A symmetric width is more stable across source/target handedness than left/right extents.
        features.extend((width, max(front, 0.0), float(depth_high - depth_low)))

    return np.asarray(features, dtype=np.float64)


def project_response_profile(
    response_path: str | Path,
    output_path: str | Path,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int = -1,
    slices: int = 11,
    bandwidth: float = 0.055,
) -> dict[str, Any]:
    source = Path(response_path).resolve()
    with source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    if validated["baseline_features"].size % 3:
        raise ValueError("raw response feature count must be divisible by three")

    arguments = {
        "up_axis": up_axis,
        "lateral_axis": lateral_axis,
        "depth_axis": depth_axis,
        "front_sign": front_sign,
        "slices": slices,
        "bandwidth": bandwidth,
    }
    baseline = axis_profile(validated["baseline_features"].reshape(-1, 3), **arguments)
    samples = np.stack(
        [axis_profile(sample.reshape(-1, 3), **arguments) for sample in validated["sample_features"]]
    )
    names = profile_feature_names(slices)
    projected = {
        "schema": RESPONSE_SCHEMA,
        "domain": validated["domain"],
        "slider_names": validated["names"],
        "baseline_values": validated["baseline_values"].tolist(),
        "sample_values": validated["sample_values"].tolist(),
        "baseline_features": baseline.tolist(),
        "sample_features": samples.tolist(),
        "feature_weights": ([2.0, 2.0, 2.0] + [1.0] * (len(names) - 3)),
        "feature_descriptor": {
            "kind": "axis-profile",
            "feature_names": names,
            "source_response": str(source),
            **arguments,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(projected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "domain": validated["domain"], "feature_count": len(names)}


def create_mesh_profile_target(
    mesh_path: str | Path,
    output_path: str | Path,
    *,
    up_axis: str,
    lateral_axis: str,
    depth_axis: str,
    front_sign: int = -1,
    slices: int = 11,
    bandwidth: float = 0.055,
    scale: float = 1.0,
) -> dict[str, Any]:
    source = Path(mesh_path).resolve()
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be a positive finite value")
    points = load_points(source) * scale
    arguments = {
        "up_axis": up_axis,
        "lateral_axis": lateral_axis,
        "depth_axis": depth_axis,
        "front_sign": front_sign,
        "slices": slices,
        "bandwidth": bandwidth,
    }
    features = axis_profile(points, **arguments)
    target = {
        "schema": TARGET_SCHEMA,
        "features": features.tolist(),
        "feature_names": profile_feature_names(slices),
        "metadata": {
            "source_mesh": str(source),
            "point_count": int(points.shape[0]),
            "source_to_target_scale": scale,
            **arguments,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "point_count": int(points.shape[0]), "feature_count": features.size}
