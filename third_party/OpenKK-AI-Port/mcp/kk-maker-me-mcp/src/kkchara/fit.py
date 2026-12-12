from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .constants import BODY_SLIDERS, FACE_SLIDERS

FIT_SCHEMA = "kkchara.fit.v1"
RESPONSE_SCHEMA = "kkchara.response.v1"
RUNTIME_CAPTURE_SCHEMA = "kkchara.runtime-capture.v1"


def _validate_values(values: Sequence[float], names: Sequence[str], field: str) -> list[float]:
    result = [float(value) for value in values]
    if len(result) != len(names):
        raise ValueError(f"{field} must contain {len(names)} values, got {len(result)}")
    if not all(math.isfinite(value) for value in result):
        raise ValueError(f"{field} contains a non-finite value")
    return result


@dataclass(slots=True)
class FitResult:
    face: list[float]
    body: list[float]
    metadata: dict[str, Any]

    def __post_init__(self) -> None:
        self.face = _validate_values(self.face, FACE_SLIDERS, "face")
        self.body = _validate_values(self.body, BODY_SLIDERS, "body")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FitResult:
        schema = data.get("schema")
        if schema != FIT_SCHEMA:
            raise ValueError(f"unsupported fit schema: {schema!r}")
        return cls(face=data["face"], body=data["body"], metadata=dict(data.get("metadata", {})))

    @classmethod
    def load(cls, path: str | Path) -> FitResult:
        with Path(path).open("r", encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))

    @classmethod
    def from_capture(cls, path: str | Path) -> FitResult:
        source = Path(path).resolve()
        with source.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("schema") != RUNTIME_CAPTURE_SCHEMA:
            raise ValueError(f"unsupported runtime capture schema: {data.get('schema')!r}")
        metadata = {
            "source": "runtime capture",
            "source_capture": str(source),
            "character": data.get("character"),
            "captured_at_utc": data.get("capturedAtUtc"),
        }
        return cls(face=data["face"], body=data["body"], metadata=metadata)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": FIT_SCHEMA,
            "face": self.face,
            "body": self.body,
            "face_by_name": dict(zip(FACE_SLIDERS, self.face, strict=True)),
            "body_by_name": dict(zip(BODY_SLIDERS, self.body, strict=True)),
            "metadata": self.metadata,
        }

    def save(self, path: str | Path) -> None:
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, ensure_ascii=False, indent=2)
            handle.write("\n")

    def range_violations(self) -> list[dict[str, Any]]:
        violations: list[dict[str, Any]] = []
        for domain, names, values in (
            ("face", FACE_SLIDERS, self.face),
            ("body", BODY_SLIDERS, self.body),
        ):
            for index, (name, value) in enumerate(zip(names, values, strict=True)):
                if value < 0.0 or value > 1.0:
                    violations.append({"domain": domain, "index": index, "name": name, "value": value})
        return violations


def compare_fit_capture(
    fit_path: str | Path,
    capture_path: str | Path,
    *,
    tolerance: float = 1e-7,
) -> dict[str, Any]:
    if tolerance < 0.0 or not math.isfinite(tolerance):
        raise ValueError("tolerance must be a finite non-negative value")
    fit_source = Path(fit_path).resolve()
    capture_source = Path(capture_path).resolve()
    expected = FitResult.load(fit_source)
    actual = FitResult.from_capture(capture_source)
    domains: dict[str, dict[str, Any]] = {}
    valid = True
    for name, names, expected_values, actual_values in (
        ("face", FACE_SLIDERS, expected.face, actual.face),
        ("body", BODY_SLIDERS, expected.body, actual.body),
    ):
        differences = [
            abs(expected_value - actual_value)
            for expected_value, actual_value in zip(expected_values, actual_values, strict=True)
        ]
        maximum_index = max(range(len(differences)), key=differences.__getitem__)
        violations = [
            {
                "index": index,
                "name": names[index],
                "expected": expected_values[index],
                "actual": actual_values[index],
                "absolute_error": difference,
            }
            for index, difference in enumerate(differences)
            if difference > tolerance
        ]
        domains[name] = {
            "maximum_absolute_error": differences[maximum_index],
            "maximum_error_index": maximum_index,
            "maximum_error_name": names[maximum_index],
            "over_tolerance_count": len(violations),
            "over_tolerance": violations,
        }
        valid = valid and not violations
    return {
        "schema": "kkchara.fit-capture-comparison.v1",
        "valid": valid,
        "fit": str(fit_source),
        "capture": str(capture_source),
        "tolerance": tolerance,
        "domains": domains,
    }


def solve_response_model(
    response: dict[str, Any],
    target_features: Sequence[float],
    *,
    lower: float = 0.0,
    upper: float = 1.0,
    regularization: float = 1e-4,
    iterations: int = 5000,
    active_slider_names: Sequence[str] | None = None,
) -> tuple[list[float], dict[str, Any]]:
    """Solve a bounded linearized slider response model with projected gradient descent."""

    # Imported here to keep the public response module free from an import cycle at module load time.
    from .response import validate_response_data

    validated = validate_response_data(response)
    names = validated["names"]
    baseline_values = validated["baseline_values"]
    baseline_features = validated["baseline_features"]
    sample_features = validated["sample_features"]
    target = np.asarray(target_features, dtype=np.float64)
    if target.shape != baseline_features.shape:
        raise ValueError("target feature count does not match response model")

    denominators = validated["deltas"]

    jacobian = ((sample_features - baseline_features) / denominators[:, None]).T
    if active_slider_names is None:
        active_mask = np.ones(len(names), dtype=bool)
    else:
        requested = set(active_slider_names)
        unknown = sorted(requested.difference(names))
        if unknown:
            raise ValueError(f"active sliders are not present in the response: {unknown}")
        active_mask = np.asarray([name in requested for name in names], dtype=bool)
        if not np.any(active_mask):
            raise ValueError("at least one active slider is required")
        jacobian[:, ~active_mask] = 0.0
    desired_delta = target - baseline_features
    weights = validated["feature_weights"]

    weighted_jacobian = weights[:, None] * jacobian
    weighted_delta = weights * desired_delta
    hessian = weighted_jacobian.T @ weighted_jacobian
    gradient_offset = weighted_jacobian.T @ weighted_delta
    if regularization > 0:
        hessian = hessian + regularization * np.eye(len(names))

    # Slider delta is solved around the captured baseline, then projected to legal card bounds.
    slider_delta = np.zeros(len(names), dtype=np.float64)
    spectral_norm = float(np.linalg.norm(hessian, ord=2))
    step = 1.0 / max(spectral_norm, 1e-12)
    low_delta = lower - baseline_values
    high_delta = upper - baseline_values
    low_delta[~active_mask] = 0.0
    high_delta[~active_mask] = 0.0

    completed_iterations = 0
    for completed_iterations in range(1, iterations + 1):
        previous = slider_delta.copy()
        gradient = hessian @ slider_delta - gradient_offset
        slider_delta = np.clip(slider_delta - step * gradient, low_delta, high_delta)
        if float(np.max(np.abs(slider_delta - previous))) < 1e-10:
            break

    solved = baseline_values + slider_delta
    predicted = baseline_features + jacobian @ slider_delta
    residual = target - predicted
    baseline_residual = target - baseline_features
    baseline_rmse = float(np.sqrt(np.mean(baseline_residual**2)))
    rmse = float(np.sqrt(np.mean(residual**2)))
    at_bound = (solved <= lower + 1e-8) | (solved >= upper - 1e-8)
    saturated = np.flatnonzero(at_bound & (np.abs(slider_delta) > 1e-8))
    responsive = np.max(np.abs(jacobian), axis=0) > 1e-12
    feature_groups = []
    descriptor = response.get("feature_descriptor", {})
    sources = descriptor.get("sources", []) if isinstance(descriptor, dict) else []
    if isinstance(sources, list) and sources:
        offset = 0
        for source in sources:
            count = int(source.get("feature_count", 0))
            end = offset + count
            if count <= 0 or end > target.size:
                feature_groups = []
                break
            group_baseline = baseline_residual[offset:end]
            group_residual = residual[offset:end]
            group_baseline_rmse = float(np.sqrt(np.mean(group_baseline**2)))
            group_rmse = float(np.sqrt(np.mean(group_residual**2)))
            source_descriptor = source.get("descriptor", {})
            feature_groups.append(
                {
                    "kind": source_descriptor.get("kind"),
                    "path": source.get("path"),
                    "feature_count": count,
                    "baseline_rmse": group_baseline_rmse,
                    "rmse": group_rmse,
                    "rmse_improvement": group_baseline_rmse - group_rmse,
                    "relative_rmse_reduction": (
                        (group_baseline_rmse - group_rmse) / group_baseline_rmse
                        if group_baseline_rmse > 1e-12
                        else 0.0
                    ),
                    "max_abs_error": float(np.max(np.abs(group_residual))),
                }
            )
            offset = end
        if offset != target.size:
            feature_groups = []
    metrics = {
        "baseline_rmse": baseline_rmse,
        "rmse": rmse,
        "rmse_improvement": baseline_rmse - rmse,
        "relative_rmse_reduction": (baseline_rmse - rmse) / baseline_rmse if baseline_rmse > 1e-12 else 0.0,
        "max_abs_error": float(np.max(np.abs(residual))),
        "iterations": completed_iterations,
        "saturated_parameters": int(saturated.size),
        "saturated_parameter_names": [names[index] for index in saturated.tolist()],
        "active_parameter_names": [name for name, active in zip(names, active_mask, strict=True) if active],
        "responsive_parameter_names": [
            name for name, is_responsive in zip(names, responsive, strict=True) if is_responsive
        ],
        "lower_bound": lower,
        "upper_bound": upper,
        "regularization": regularization,
        "feature_groups": feature_groups,
    }
    return solved.tolist(), metrics
