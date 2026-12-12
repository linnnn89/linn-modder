from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from .fit import RESPONSE_SCHEMA
from .geometry import load_points
from .response import TARGET_SCHEMA, validate_response_data
from .skeleton import load_source_joint_points, response_joint_points


@dataclass(frozen=True)
class RegionSpec:
    name: str
    kind: Literal["torso", "limb"]
    start: str
    end: str
    fraction: float
    slab_ratio: float
    radius_ratio: float
    lateral_pair: tuple[str, str] | None = None


REGIONS = (
    RegionSpec("chest", "torso", "hips", "chest", 0.80, 0.10, 0.80, ("upper_arm_r", "upper_arm_l")),
    RegionSpec("waist", "torso", "hips", "chest", 0.38, 0.10, 0.95, ("upper_leg_r", "upper_leg_l")),
    RegionSpec("hips", "torso", "hips", "chest", 0.08, 0.12, 1.15, ("upper_leg_r", "upper_leg_l")),
    RegionSpec("upper_arm_l", "limb", "upper_arm_l", "lower_arm_l", 0.52, 0.10, 0.26),
    RegionSpec("forearm_l", "limb", "lower_arm_l", "hand_l", 0.48, 0.11, 0.25),
    RegionSpec("upper_arm_r", "limb", "upper_arm_r", "lower_arm_r", 0.52, 0.10, 0.26),
    RegionSpec("forearm_r", "limb", "lower_arm_r", "hand_r", 0.48, 0.11, 0.25),
    RegionSpec("thigh_l", "limb", "upper_leg_l", "lower_leg_l", 0.48, 0.075, 0.25),
    RegionSpec("shin_l", "limb", "lower_leg_l", "foot_l", 0.48, 0.075, 0.20),
    RegionSpec("thigh_r", "limb", "upper_leg_r", "lower_leg_r", 0.48, 0.075, 0.25),
    RegionSpec("shin_r", "limb", "lower_leg_r", "foot_r", 0.48, 0.075, 0.20),
)


def body_cross_section_feature_names() -> list[str]:
    names = []
    for region in REGIONS:
        suffixes = ("width", "depth") if region.kind == "torso" else ("major_diameter", "minor_diameter")
        names.extend(f"{region.name}_{suffix}" for suffix in suffixes)
    return names


def _unit(vector: np.ndarray, *, label: str) -> np.ndarray:
    length = float(np.linalg.norm(vector))
    if length <= 1e-9:
        raise ValueError(f"{label} has zero length")
    return vector / length


def _region_frame(
    joints: dict[str, np.ndarray],
    region: RegionSpec,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    missing = [name for name in (region.start, region.end) if name not in joints]
    if missing:
        raise ValueError(f"missing joints for {region.name}: {', '.join(missing)}")
    start = joints[region.start]
    end = joints[region.end]
    segment = end - start
    length = float(np.linalg.norm(segment))
    axis = _unit(segment, label=region.name)
    center = start + segment * region.fraction

    if region.lateral_pair is not None:
        first, second = region.lateral_pair
        if first not in joints or second not in joints:
            raise ValueError(f"missing lateral reference joints for {region.name}")
        lateral_hint = joints[second] - joints[first]
    else:
        coordinate_axes = np.eye(3)
        lateral_hint = coordinate_axes[int(np.argmin(np.abs(coordinate_axes @ axis)))]
    lateral = lateral_hint - axis * float(np.dot(lateral_hint, axis))
    lateral = _unit(lateral, label=f"{region.name} lateral reference")
    depth = _unit(np.cross(axis, lateral), label=f"{region.name} depth reference")
    return center, axis, lateral, depth, length


def select_body_region_vertices(
    points: np.ndarray,
    joints: dict[str, np.ndarray],
) -> dict[str, np.ndarray]:
    values = np.asarray(points, dtype=np.float64)
    if values.ndim != 2 or values.shape[1] != 3 or values.shape[0] < 100:
        raise ValueError("body mesh must contain at least 100 XYZ points")
    selections = {}
    for region in REGIONS:
        center, axis, lateral, depth, length = _region_frame(joints, region)
        offset = values - center
        axial = np.abs(offset @ axis)
        lateral_distance = np.abs(offset @ lateral)
        depth_distance = np.abs(offset @ depth)
        if region.kind == "torso":
            assert region.lateral_pair is not None
            lateral_reference = float(
                np.linalg.norm(joints[region.lateral_pair[1]] - joints[region.lateral_pair[0]])
            )
            radial_mask = (
                (lateral_distance <= lateral_reference * region.radius_ratio)
                & (depth_distance <= length * 0.65)
            )
        else:
            radial_mask = np.hypot(lateral_distance, depth_distance) <= length * region.radius_ratio
        selected = np.flatnonzero((axial <= length * region.slab_ratio) & radial_mask)
        if selected.size < 12:
            raise ValueError(f"region {region.name} selected only {selected.size} vertices")
        selections[region.name] = selected
    return selections


def measure_body_regions(
    points: np.ndarray,
    joints: dict[str, np.ndarray],
    selections: dict[str, np.ndarray],
) -> np.ndarray:
    values = np.asarray(points, dtype=np.float64)
    features = []
    for region in REGIONS:
        indices = selections.get(region.name)
        if indices is None or indices.size < 12 or int(np.max(indices)) >= values.shape[0]:
            raise ValueError(f"invalid fixed vertex selection for region {region.name}")
        center, axis, lateral, depth, _length = _region_frame(joints, region)
        offset = values[indices] - center
        lateral_values = offset @ lateral
        depth_values = offset @ depth
        if region.kind == "torso":
            width = float(np.quantile(lateral_values, 0.98) - np.quantile(lateral_values, 0.02))
            thickness = float(np.quantile(depth_values, 0.98) - np.quantile(depth_values, 0.02))
            features.extend((width, thickness))
            continue

        radial = np.column_stack((lateral_values, depth_values))
        centered = radial - np.mean(radial, axis=0)
        covariance = centered.T @ centered / max(centered.shape[0] - 1, 1)
        _eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        projected = centered @ eigenvectors
        diameters = np.quantile(projected, 0.98, axis=0) - np.quantile(projected, 0.02, axis=0)
        major, minor = sorted((float(diameters[0]), float(diameters[1])), reverse=True)
        features.extend((major, minor))
    result = np.asarray(features, dtype=np.float64)
    if np.any(~np.isfinite(result)) or np.any(result <= 1e-9):
        raise ValueError("body cross-section projection produced an invalid diameter")
    return result


def _load_response(path: str | Path) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    source = Path(path).resolve()
    with source.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return source, data, validate_response_data(data, enforce_contract=True)


def project_body_cross_sections(
    mesh_response_path: str | Path,
    bone_response_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    mesh_source, mesh_response, mesh = _load_response(mesh_response_path)
    bone_source, bone_response, bones = _load_response(bone_response_path)
    descriptor = mesh_response.get("feature_descriptor", {})
    if descriptor.get("kind") != "baked-mesh-vertices" or mesh["baseline_features"].size % 3:
        raise ValueError("mesh response must contain baked XYZ vertices")
    if mesh["domain"] != "body" or bones["domain"] != "body" or mesh["names"] != bones["names"]:
        raise ValueError("mesh and bone responses must share the body slider contract")
    if not np.allclose(mesh["baseline_values"], bones["baseline_values"], atol=1e-7, rtol=0.0):
        raise ValueError("mesh and bone response baseline values do not match")
    if not np.allclose(mesh["sample_values"], bones["sample_values"], atol=1e-7, rtol=0.0):
        raise ValueError("mesh and bone response sample values do not match")

    bone_descriptor = bone_response.get("feature_descriptor", {})
    baseline_points = mesh["baseline_features"].reshape(-1, 3)
    baseline_joints = response_joint_points(bone_descriptor, bones["baseline_features"])
    selections = select_body_region_vertices(baseline_points, baseline_joints)
    baseline = measure_body_regions(baseline_points, baseline_joints, selections)
    samples = np.stack(
        [
            measure_body_regions(
                mesh_sample.reshape(-1, 3),
                response_joint_points(bone_descriptor, bone_sample),
                selections,
            )
            for mesh_sample, bone_sample in zip(mesh["sample_features"], bones["sample_features"], strict=True)
        ]
    )
    names = body_cross_section_feature_names()
    projected = {
        "schema": RESPONSE_SCHEMA,
        "domain": "body",
        "slider_names": mesh["names"],
        "baseline_values": mesh["baseline_values"].tolist(),
        "sample_values": mesh["sample_values"].tolist(),
        "baseline_features": baseline.tolist(),
        "sample_features": samples.tolist(),
        "feature_weights": [1.5 if name.startswith(("chest_", "waist_", "hips_")) else 1.0 for name in names],
        "feature_descriptor": {
            "kind": "bone-local-cross-sections",
            "feature_names": names,
            "mesh_response": str(mesh_source),
            "bone_response": str(bone_source),
            "selection_space": descriptor.get("space"),
            "regions": [
                {
                    "name": region.name,
                    "kind": region.kind,
                    "start": region.start,
                    "end": region.end,
                    "fraction": region.fraction,
                    "slab_ratio": region.slab_ratio,
                    "radius_ratio": region.radius_ratio,
                    "fixed_vertex_indices": selections[region.name].tolist(),
                }
                for region in REGIONS
            ],
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(projected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "feature_count": len(names),
        "regions": {name: int(indices.size) for name, indices in selections.items()},
    }


def create_body_cross_section_target(
    mesh_path: str | Path,
    source_inspection: str | Path,
    output_path: str | Path,
    *,
    scale: float = 1.0,
) -> dict[str, Any]:
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be a positive finite value")
    mesh_source = Path(mesh_path).resolve()
    points = load_points(mesh_source) * scale
    inspection_source, armature_name, joints = load_source_joint_points(source_inspection, scale=scale)
    selections = select_body_region_vertices(points, joints)
    features = measure_body_regions(points, joints, selections)
    names = body_cross_section_feature_names()
    target = {
        "schema": TARGET_SCHEMA,
        "features": features.tolist(),
        "feature_names": names,
        "metadata": {
            "kind": "bone-local-cross-sections",
            "source_mesh": str(mesh_source),
            "source_inspection": str(inspection_source),
            "source_armature": armature_name,
            "source_to_target_scale": scale,
            "regions": {name: int(indices.size) for name, indices in selections.items()},
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "output": str(destination),
        "feature_count": len(names),
        "regions": target["metadata"]["regions"],
    }
