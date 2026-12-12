from __future__ import annotations

import json
import math
import statistics
from pathlib import Path
from typing import Any

import numpy as np

from .fit import RESPONSE_SCHEMA
from .response import TARGET_SCHEMA, validate_response_data

JOINT_ALIASES = {
    # Blender humanoid rigs place `hips` at the pelvis/upper-leg origin. In
    # Koikatu, cf_j_hips sits above the pelvis and parents two descending waist
    # bones; cf_j_waist02 is the matching pelvic centre. Keep cf_j_hips as a
    # compatibility fallback for captures that do not expose the waist chain.
    "hips": (("hips", "Hips", "pelvis"), ("cf_j_waist02", "cf_j_hips")),
    "spine": (("spine", "Spine"), ("cf_j_spine01",)),
    "chest": (("chest", "Chest", "upper_chest"), ("cf_j_spine03", "cf_j_spine02")),
    "neck": (("neck", "Neck"), ("cf_j_neck",)),
    "head": (("Head", "head"), ("cf_j_head",)),
    "shoulder_l": (("shoulder.L", "LeftShoulder"), ("cf_j_shoulder_L",)),
    "upper_arm_l": (("upper_arm.L", "LeftUpperArm"), ("cf_j_arm00_L",)),
    "lower_arm_l": (("lower_arm.L", "LeftLowerArm"), ("cf_j_forearm01_L", "cf_j_forearm_L")),
    "hand_l": (("hand.L", "LeftHand"), ("cf_j_hand_L",)),
    "shoulder_r": (("shoulder.R", "RightShoulder"), ("cf_j_shoulder_R",)),
    "upper_arm_r": (("upper_arm.R", "RightUpperArm"), ("cf_j_arm00_R",)),
    "lower_arm_r": (("lower_arm.R", "RightLowerArm"), ("cf_j_forearm01_R", "cf_j_forearm_R")),
    "hand_r": (("hand.R", "RightHand"), ("cf_j_hand_R",)),
    "upper_leg_l": (("upper_leg.L", "LeftUpperLeg"), ("cf_j_thigh00_L",)),
    "lower_leg_l": (("lower_leg.L", "LeftLowerLeg"), ("cf_j_leg01_L", "cf_j_leg00_L")),
    "foot_l": (("foot.L", "LeftFoot"), ("cf_j_foot_L",)),
    "toes_l": (("toes.L", "LeftToes"), ("cf_j_toes_L",)),
    "upper_leg_r": (("upper_leg.R", "RightUpperLeg"), ("cf_j_thigh00_R",)),
    "lower_leg_r": (("lower_leg.R", "RightLowerLeg"), ("cf_j_leg01_R", "cf_j_leg00_R")),
    "foot_r": (("foot.R", "RightFoot"), ("cf_j_foot_R",)),
    "toes_r": (("toes.R", "RightToes"), ("cf_j_toes_R",)),
}

SEGMENTS = {
    "torso": ("hips", "head"),
    "shoulder_width": ("upper_arm_l", "upper_arm_r"),
    "hip_width": ("upper_leg_l", "upper_leg_r"),
    "upper_arm_l": ("upper_arm_l", "lower_arm_l"),
    "forearm_l": ("lower_arm_l", "hand_l"),
    "upper_arm_r": ("upper_arm_r", "lower_arm_r"),
    "forearm_r": ("lower_arm_r", "hand_r"),
    "thigh_l": ("upper_leg_l", "lower_leg_l"),
    "shin_l": ("lower_leg_l", "foot_l"),
    "foot_l": ("foot_l", "toes_l"),
    "thigh_r": ("upper_leg_r", "lower_leg_r"),
    "shin_r": ("lower_leg_r", "foot_r"),
    "foot_r": ("foot_r", "toes_r"),
}

def _load_json(path: str | Path) -> tuple[Path, Any]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    with source.open("r", encoding="utf-8") as handle:
        return source, json.load(handle)


def _first_named(records: list[dict[str, Any]], candidates: tuple[str, ...]) -> dict[str, Any] | None:
    by_name: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        by_name.setdefault(str(record.get("name", "")), []).append(record)
    for candidate in candidates:
        matches = by_name.get(candidate)
        if matches:
            return min(matches, key=lambda record: len(str(record.get("path", ""))))
    return None


def _select_source_armature(armatures: list[dict[str, Any]]) -> dict[str, Any]:
    if not armatures:
        raise ValueError("source inspection contains no armatures")

    def score(armature: dict[str, Any]) -> tuple[int, int]:
        bones = armature.get("bones", [])
        matched = sum(_first_named(bones, aliases[0]) is not None for aliases in JOINT_ALIASES.values())
        return matched, int(armature.get("bone_count", len(bones)))

    selected = max(armatures, key=score)
    if score(selected)[0] < 5:
        raise ValueError("no source armature has enough recognizable humanoid joints")
    return selected


def _point(record: dict[str, Any], field: str) -> np.ndarray:
    value = np.asarray(record[field], dtype=np.float64)
    if value.shape != (3,) or not np.all(np.isfinite(value)):
        raise ValueError(f"invalid 3D point in {field}")
    return value


def load_source_joint_points(
    source_inspection: str | Path,
    *,
    scale: float = 1.0,
) -> tuple[Path, str, dict[str, np.ndarray]]:
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("scale must be a positive finite value")
    source_path, source_data = _load_json(source_inspection)
    if source_data.get("schema") != "kkchara.blend-inspection.v1":
        raise ValueError("source must be a kkchara.blend-inspection.v1 document")
    armature = _select_source_armature(source_data.get("armatures", []))
    bones = armature.get("bones", [])
    points = {}
    for semantic, (source_aliases, _target_aliases) in JOINT_ALIASES.items():
        bone = _first_named(bones, source_aliases)
        if bone is not None:
            field = "pose_head_world" if bone.get("pose_head_world") is not None else "head_local"
            points[semantic] = _point(bone, field) * scale
    return source_path, str(armature.get("name", "")), points


def response_joint_points(descriptor: dict[str, Any], features: np.ndarray) -> dict[str, np.ndarray]:
    bone_names = [str(value) for value in descriptor.get("bone_names", [])]
    values = np.asarray(features, dtype=np.float64)
    if descriptor.get("kind") != "bone-positions" or len(bone_names) * 3 != values.size:
        raise ValueError("response must contain a valid bone-positions descriptor")
    semantic_by_bone = {
        alias: semantic
        for semantic, (_source_aliases, target_aliases) in JOINT_ALIASES.items()
        for alias in target_aliases
    }
    raw_points = values.reshape(-1, 3)
    points = {
        semantic_by_bone[name]: raw_points[index]
        for index, name in enumerate(bone_names)
        if name in semantic_by_bone
    }
    by_name = dict(zip(bone_names, raw_points, strict=True))
    if "cf_j_waist02" in by_name:
        points["hips"] = by_name["cf_j_waist02"]
    elif "upper_leg_l" in points and "upper_leg_r" in points:
        # Older bridge captures did not include cf_j_waist02. The midpoint of
        # both thigh roots is a stable pelvis proxy and is far closer to a
        # humanoid rig's `hips` joint than Koikatu's high cf_j_hips node.
        points["hips"] = (points["upper_leg_l"] + points["upper_leg_r"]) * 0.5
    return points


def compare_skeletons(source_inspection: str | Path, runtime_bones: str | Path) -> dict[str, Any]:
    source_path, source_data = _load_json(source_inspection)
    bones_path, target_records = _load_json(runtime_bones)
    if source_data.get("schema") != "kkchara.blend-inspection.v1":
        raise ValueError("source must be a kkchara.blend-inspection.v1 document")
    if not isinstance(target_records, list):
        raise ValueError("runtime bones must be a JSON array")

    armature = _select_source_armature(source_data.get("armatures", []))
    source_bones = armature.get("bones", [])
    joints: dict[str, dict[str, Any]] = {}
    missing_source: list[str] = []
    missing_target: list[str] = []
    for semantic, (source_aliases, target_aliases) in JOINT_ALIASES.items():
        source_bone = _first_named(source_bones, source_aliases)
        target_bone = _first_named(target_records, target_aliases)
        if source_bone is None:
            missing_source.append(semantic)
        if target_bone is None:
            missing_target.append(semantic)
        if source_bone is not None and target_bone is not None:
            joints[semantic] = {
                "source_name": source_bone["name"],
                "target_name": target_bone["name"],
                "source": _point(source_bone, "head_local"),
                "target": _point(target_bone, "position"),
            }

    segments = []
    scale_samples = []
    for name, (start, end) in SEGMENTS.items():
        if start not in joints or end not in joints:
            continue
        source_length = float(np.linalg.norm(joints[end]["source"] - joints[start]["source"]))
        target_length = float(np.linalg.norm(joints[end]["target"] - joints[start]["target"]))
        if source_length <= 1e-9 or target_length <= 1e-9:
            continue
        target_per_source = target_length / source_length
        scale_samples.append(target_per_source)
        segments.append(
            {
                "name": name,
                "source_length": source_length,
                "target_length": target_length,
                "target_per_source_scale": target_per_source,
            }
        )

    return {
        "schema": "kkchara.skeleton-comparison.v1",
        "source_inspection": str(source_path),
        "runtime_bones": str(bones_path),
        "source_armature": armature.get("name"),
        "matched_joint_count": len(joints),
        "missing_source_joints": missing_source,
        "missing_target_joints": missing_target,
        "median_target_per_source_scale": statistics.median(scale_samples) if scale_samples else None,
        "segments": segments,
        "joint_mapping": {
            name: {"source": value["source_name"], "target": value["target_name"]}
            for name, value in joints.items()
        },
    }


def _segment_vector(points: dict[str, np.ndarray]) -> tuple[list[str], np.ndarray]:
    names = []
    values = []
    for name, (start, end) in SEGMENTS.items():
        if start not in points or end not in points:
            raise ValueError(f"missing semantic joints for segment {name}")
        names.append(name)
        values.append(float(np.linalg.norm(points[end] - points[start])))
    return names, np.asarray(values, dtype=np.float64)


def project_bone_response(response_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    source = Path(response_path).resolve()
    with source.open("r", encoding="utf-8") as handle:
        response = json.load(handle)
    validated = validate_response_data(response, enforce_contract=True)
    descriptor = response.get("feature_descriptor", {})
    def project(features: np.ndarray) -> tuple[list[str], np.ndarray]:
        return _segment_vector(response_joint_points(descriptor, features))

    segment_names, baseline = project(validated["baseline_features"])
    samples = np.stack([project(sample)[1] for sample in validated["sample_features"]])
    weights = [
        2.0 if name == "torso" else 1.5 if name in {"shoulder_width", "hip_width"} else 1.0
        for name in segment_names
    ]
    projected = {
        "schema": RESPONSE_SCHEMA,
        "domain": validated["domain"],
        "slider_names": validated["names"],
        "baseline_values": validated["baseline_values"].tolist(),
        "sample_values": validated["sample_values"].tolist(),
        "baseline_features": baseline.tolist(),
        "sample_features": samples.tolist(),
        "feature_weights": weights,
        "feature_descriptor": {
            "kind": "skeleton-segments",
            "feature_names": segment_names,
            "source_response": str(source),
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(projected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "feature_count": len(segment_names)}


def create_skeleton_target(
    source_inspection: str | Path,
    output_path: str | Path,
    *,
    scale: float = 1.0,
) -> dict[str, Any]:
    source_path, armature_name, points = load_source_joint_points(source_inspection, scale=scale)
    names, features = _segment_vector(points)
    target = {
        "schema": TARGET_SCHEMA,
        "features": features.tolist(),
        "feature_names": names,
        "metadata": {
            "source_inspection": str(source_path),
            "source_armature": armature_name,
            "source_to_target_scale": scale,
        },
    }
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(target, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"output": str(destination), "feature_count": len(names)}
