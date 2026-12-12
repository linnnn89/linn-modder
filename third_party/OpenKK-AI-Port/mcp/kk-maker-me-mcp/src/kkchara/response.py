from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .constants import BODY_SLIDERS, FACE_SLIDERS
from .fit import RESPONSE_SCHEMA

TARGET_SCHEMA = "kkchara.target-features.v1"


def validate_response_data(data: dict[str, Any], *, enforce_contract: bool = False) -> dict[str, Any]:
    if data.get("schema") != RESPONSE_SCHEMA:
        raise ValueError(f"unsupported response schema: {data.get('schema')!r}")

    domain = data.get("domain")
    if domain not in {"face", "body", "abmx"}:
        raise ValueError(f"unsupported response domain: {domain!r}")

    names = [str(name) for name in data["slider_names"]]
    if not names or len(set(names)) != len(names):
        raise ValueError("slider_names must be non-empty and unique")

    expected_names = FACE_SLIDERS if domain == "face" else BODY_SLIDERS if domain == "body" else None
    if enforce_contract and expected_names is not None and tuple(names) != expected_names:
        raise ValueError(f"{domain} slider_names do not match the KKChara slider contract")

    baseline_values = np.asarray(data["baseline_values"], dtype=np.float64)
    sample_values = np.asarray(data["sample_values"], dtype=np.float64)
    baseline_features = np.asarray(data["baseline_features"], dtype=np.float64)
    sample_features = np.asarray(data["sample_features"], dtype=np.float64)
    slider_count = len(names)
    feature_count = baseline_features.size

    if baseline_values.shape != (slider_count,):
        raise ValueError("baseline_values length does not match slider_names")
    if sample_values.shape != (slider_count,):
        raise ValueError("sample_values length does not match slider_names")
    if baseline_features.ndim != 1 or feature_count == 0:
        raise ValueError("baseline_features must be a non-empty vector")
    if sample_features.shape != (slider_count, feature_count):
        raise ValueError("sample_features must be [slider_count, feature_count]")
    for field, values in (
        ("baseline_values", baseline_values),
        ("sample_values", sample_values),
        ("baseline_features", baseline_features),
        ("sample_features", sample_features),
    ):
        if not np.all(np.isfinite(values)):
            raise ValueError(f"{field} contains a non-finite value")

    deltas = sample_values - baseline_values
    if np.any(np.abs(deltas) < 1e-9):
        raise ValueError("sample value equals baseline value for at least one slider")

    weights = np.asarray(data.get("feature_weights", np.ones(feature_count)), dtype=np.float64)
    if weights.shape != (feature_count,) or np.any(~np.isfinite(weights)) or np.any(weights < 0):
        raise ValueError("feature_weights must be finite, non-negative, and match feature count")

    descriptor = data.get("feature_descriptor")
    feature_names = None
    if descriptor is not None:
        if not isinstance(descriptor, dict):
            raise ValueError("feature_descriptor must be an object")
        if descriptor.get("components") == "xyz":
            if feature_count % 3:
                raise ValueError("xyz feature count must be divisible by 3")
            declared_vertices = descriptor.get("vertex_count")
            if declared_vertices is not None and int(declared_vertices) != feature_count // 3:
                raise ValueError("feature_descriptor vertex_count does not match the feature vector")
            declared_bones = descriptor.get("bone_count")
            if declared_bones is not None and int(declared_bones) != feature_count // 3:
                raise ValueError("feature_descriptor bone_count does not match the feature vector")
        if "feature_names" in descriptor:
            feature_names = [str(name) for name in descriptor["feature_names"]]
            if len(feature_names) != feature_count:
                raise ValueError("feature_descriptor feature_names does not match the feature vector")

    return {
        "domain": domain,
        "names": names,
        "baseline_values": baseline_values,
        "sample_values": sample_values,
        "baseline_features": baseline_features,
        "sample_features": sample_features,
        "feature_weights": weights,
        "deltas": deltas,
        "feature_names": feature_names,
    }


def validate_target_data(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("schema") != TARGET_SCHEMA:
        raise ValueError(f"unsupported target schema: {data.get('schema')!r}")
    features = np.asarray(data.get("features"), dtype=np.float64)
    if features.ndim != 1 or features.size == 0 or not np.all(np.isfinite(features)):
        raise ValueError("target features must be a non-empty finite vector")
    names = [str(name) for name in data.get("feature_names", [])]
    if len(names) != features.size:
        raise ValueError("target feature_names does not match the feature vector")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("target metadata must be an object")
    return {"features": features, "feature_names": names, "metadata": metadata}


def inspect_response(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    with source.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    validated = validate_response_data(data, enforce_contract=True)
    descriptor = data.get("feature_descriptor", {})
    descriptor_kind = descriptor.get("kind")
    deltas = validated["deltas"]
    derivative = (
        validated["sample_features"] - validated["baseline_features"]
    ) / deltas[:, np.newaxis]
    per_slider_max = np.max(np.abs(derivative), axis=1)
    per_slider_rms = np.sqrt(np.mean(derivative**2, axis=1))
    weakest_indices = np.argsort(per_slider_max)[: min(10, per_slider_max.size)]
    feature_count = int(validated["baseline_features"].size)
    return {
        "schema": "kkchara.response-inspection.v1",
        "path": str(source),
        "size_bytes": source.stat().st_size,
        "domain": validated["domain"],
        "slider_count": len(validated["names"]),
        "feature_count": feature_count,
        "feature_kind": descriptor_kind,
        "vertex_count": feature_count // 3 if descriptor_kind == "baked-mesh-vertices" else None,
        "bone_count": feature_count // 3 if descriptor_kind == "bone-positions" else None,
        "renderer_name": descriptor.get("renderer_name"),
        "renderer_path": descriptor.get("renderer_path"),
        "space": descriptor.get("space"),
        "minimum_abs_sample_delta": float(np.min(np.abs(deltas))),
        "maximum_abs_sample_delta": float(np.max(np.abs(deltas))),
        "maximum_abs_feature_response": float(
            np.max(np.abs(validated["sample_features"] - validated["baseline_features"]))
        ),
        "inactive_sliders": [
            validated["names"][index] for index in np.flatnonzero(per_slider_max < 1e-7).tolist()
        ],
        "weakest_sliders": [
            {
                "name": validated["names"][index],
                "maximum_abs_derivative": float(per_slider_max[index]),
                "rms_derivative": float(per_slider_rms[index]),
            }
            for index in weakest_indices.tolist()
        ],
        "all_finite": bool(
            all(
                math.isfinite(value)
                for value in (
                    float(np.min(deltas)),
                    float(np.max(deltas)),
                    float(np.max(validated["sample_features"])),
                )
            )
        ),
    }


def filter_response_columns(
    response_path: str | Path,
    output_path: str | Path,
    *,
    minimum_relative_strength: float,
) -> dict[str, Any]:
    if not math.isfinite(minimum_relative_strength) or not 0.0 <= minimum_relative_strength <= 1.0:
        raise ValueError("minimum_relative_strength must be finite and in [0, 1]")
    source = Path(response_path).resolve()
    with source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    derivative = (
        validated["sample_features"] - validated["baseline_features"]
    ) / validated["deltas"][:, np.newaxis]
    strengths = np.max(np.abs(derivative), axis=1)
    strongest = float(np.max(strengths))
    threshold = strongest * minimum_relative_strength
    active = strengths >= threshold

    sample_features = validated["sample_features"].copy()
    sample_features[~active] = validated["baseline_features"]
    descriptor = dict(response.get("feature_descriptor", {}))
    descriptor["column_filter"] = {
        "method": "relative-maximum-derivative",
        "minimum_relative_strength": minimum_relative_strength,
        "strongest_derivative": strongest,
        "absolute_threshold": threshold,
        "source_response": str(source),
    }
    filtered = dict(response)
    filtered["sample_features"] = sample_features.tolist()
    filtered["feature_descriptor"] = descriptor
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(filtered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    active_names = [name for name, is_active in zip(validated["names"], active, strict=True) if is_active]
    inactive_names = [name for name, is_active in zip(validated["names"], active, strict=True) if not is_active]
    return {
        "output": str(destination),
        "domain": validated["domain"],
        "active_slider_count": len(active_names),
        "active_sliders": active_names,
        "inactive_slider_count": len(inactive_names),
        "inactive_sliders": inactive_names,
        "strongest_derivative": strongest,
        "absolute_threshold": threshold,
    }


def rebase_response_model(
    response_path: str | Path,
    fit_path: str | Path,
    output_path: str | Path,
    *,
    feature_weight_overrides: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Move a linear response model to an accepted fit without resampling Maker."""

    from .fit import FitResult

    source = Path(response_path).resolve()
    with source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    fit_source = Path(fit_path).resolve()
    fit = FitResult.load(fit_source)
    values = np.asarray(fit.face if validated["domain"] == "face" else fit.body, dtype=np.float64)
    if values.shape != validated["baseline_values"].shape:
        raise ValueError("fit values do not match the response slider contract")

    jacobian = (
        (validated["sample_features"] - validated["baseline_features"])
        / validated["deltas"][:, np.newaxis]
    ).T
    rebased_features = validated["baseline_features"] + jacobian @ (
        values - validated["baseline_values"]
    )
    sample_values = values + validated["deltas"]
    sample_features = rebased_features + (jacobian * validated["deltas"][np.newaxis, :]).T
    weights = validated["feature_weights"].copy()
    feature_names = validated["feature_names"]
    overrides = feature_weight_overrides or {}
    if overrides:
        if feature_names is None:
            raise ValueError("feature weight overrides require named response features")
        unknown = sorted(set(overrides).difference(feature_names))
        if unknown:
            raise ValueError(f"unknown response features for weight override: {unknown}")
        for name, value in overrides.items():
            if not math.isfinite(value) or value < 0.0:
                raise ValueError("feature weight overrides must be finite and non-negative")
            weights[feature_names.index(name)] = value

    descriptor = dict(response.get("feature_descriptor", {}))
    descriptor["rebase"] = {
        "method": "linear-jacobian",
        "source_response": str(source),
        "source_fit": str(fit_source),
        "feature_weight_overrides": overrides,
    }
    rebased = dict(response)
    rebased["baseline_values"] = values.tolist()
    rebased["sample_values"] = sample_values.tolist()
    rebased["baseline_features"] = rebased_features.tolist()
    rebased["sample_features"] = sample_features.tolist()
    rebased["feature_weights"] = weights.tolist()
    rebased["feature_descriptor"] = descriptor
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(rebased, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "domain": validated["domain"],
        "source_fit": str(fit_source),
        "feature_weight_overrides": overrides,
    }


def merge_response_models(
    paths: list[str | Path],
    output_path: str | Path,
    *,
    source_weights: list[float] | None = None,
) -> dict[str, Any]:
    if len(paths) < 2:
        raise ValueError("at least two response models are required for merging")
    if source_weights is None:
        source_weights = [1.0] * len(paths)
    if len(source_weights) != len(paths):
        raise ValueError("source_weights must match the number of response models")
    if any(not math.isfinite(value) or value <= 0.0 for value in source_weights):
        raise ValueError("source_weights must be positive finite values")
    loaded = []
    validated = []
    resolved_paths = []
    for path in paths:
        source = Path(path).resolve()
        with source.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        loaded.append(data)
        validated.append(validate_response_data(data, enforce_contract=True))
        resolved_paths.append(source)

    reference = validated[0]
    for current in validated[1:]:
        if current["domain"] != reference["domain"] or current["names"] != reference["names"]:
            raise ValueError("response domains and slider contracts must match")
        if not np.allclose(current["baseline_values"], reference["baseline_values"], atol=1e-7, rtol=0.0):
            raise ValueError("response baseline_values do not match")
        if not np.allclose(current["sample_values"], reference["sample_values"], atol=1e-7, rtol=0.0):
            raise ValueError("response sample_values do not match")

    baseline_features = np.concatenate([item["baseline_features"] for item in validated])
    sample_features = np.concatenate([item["sample_features"] for item in validated], axis=1)
    weights = np.concatenate(
        [item["feature_weights"] * source_weight for item, source_weight in zip(validated, source_weights, strict=True)]
    )
    all_feature_names = all(item["feature_names"] is not None for item in validated)
    feature_names = (
        [name for item in validated for name in item["feature_names"]]
        if all_feature_names
        else None
    )
    descriptor = {
        "kind": "composite",
        "sources": [
            {
                "path": str(path),
                "feature_count": int(item["baseline_features"].size),
                "descriptor": data.get("feature_descriptor", {}),
            }
            for path, item, data in zip(resolved_paths, validated, loaded, strict=True)
        ],
    }
    for source, source_weight in zip(descriptor["sources"], source_weights, strict=True):
        source["source_weight"] = source_weight
    if feature_names is not None:
        descriptor["feature_names"] = feature_names
    merged = {
        "schema": RESPONSE_SCHEMA,
        "domain": reference["domain"],
        "slider_names": reference["names"],
        "baseline_values": reference["baseline_values"].tolist(),
        "sample_values": reference["sample_values"].tolist(),
        "baseline_features": baseline_features.tolist(),
        "sample_features": sample_features.tolist(),
        "feature_weights": weights.tolist(),
        "feature_descriptor": descriptor,
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "domain": reference["domain"],
        "source_count": len(paths),
        "source_weights": source_weights,
        "feature_count": int(baseline_features.size),
    }


def merge_target_models(paths: list[str | Path], output_path: str | Path) -> dict[str, Any]:
    if len(paths) < 2:
        raise ValueError("at least two target models are required for merging")
    validated = []
    resolved_paths = []
    for path in paths:
        source = Path(path).resolve()
        with source.open("r", encoding="utf-8") as handle:
            validated.append(validate_target_data(json.load(handle)))
        resolved_paths.append(source)

    features = np.concatenate([item["features"] for item in validated])
    names = [name for item in validated for name in item["feature_names"]]
    merged = {
        "schema": TARGET_SCHEMA,
        "features": features.tolist(),
        "feature_names": names,
        "metadata": {
            "kind": "composite",
            "sources": [
                {
                    "path": str(path),
                    "feature_count": int(item["features"].size),
                    "metadata": item["metadata"],
                }
                for path, item in zip(resolved_paths, validated, strict=True)
            ],
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "source_count": len(paths),
        "feature_count": int(features.size),
    }
