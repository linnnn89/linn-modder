from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ABMX_SAMPLING_PLAN_SCHEMA = "kkchara.abmx-sampling-plan.v1"

HOHETO_SCALE_GROUPS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("spine01", ("cf_s_spine01",), ("x", "z")),
    ("spine02", ("cf_s_spine02",), ("x", "z")),
    ("spine03", ("cf_s_spine03",), ("x", "z")),
    ("waist01", ("cf_s_waist01",), ("x", "z")),
    ("waist02", ("cf_s_waist02",), ("x", "z")),
    ("shoulder02", ("cf_s_shoulder02_L", "cf_s_shoulder02_R"), ("x", "z")),
    ("upper_arm01", ("cf_s_arm01_L", "cf_s_arm01_R"), ("x", "z")),
    ("upper_arm02", ("cf_s_arm02_L", "cf_s_arm02_R"), ("x", "z")),
    ("upper_arm03", ("cf_s_arm03_L", "cf_s_arm03_R"), ("x", "z")),
    ("bust00", ("cf_s_bust00_L", "cf_s_bust00_R"), ("x", "y", "z")),
    ("glute", ("cf_s_siri_L", "cf_s_siri_R"), ("x", "y", "z")),
    ("thigh01", ("cf_s_thigh01_L", "cf_s_thigh01_R"), ("x", "z")),
    ("thigh02", ("cf_s_thigh02_L", "cf_s_thigh02_R"), ("x", "z")),
    ("thigh03", ("cf_s_thigh03_L", "cf_s_thigh03_R"), ("x", "z")),
    ("knee", ("cf_s_leg01_L", "cf_s_leg01_R"), ("x", "z")),
)


def build_hoheto_scale_plan(*, delta: float = 0.05, settle_frames: int = 4) -> dict[str, Any]:
    if not 0.0 < delta <= 0.25:
        raise ValueError("delta must be in (0, 0.25]")
    if settle_frames < 1:
        raise ValueError("settle_frames must be positive")
    parameter_names: list[str] = []
    parameter_starts: list[int] = []
    parameter_counts: list[int] = []
    bones: list[str] = []
    scale_deltas = {"x": [], "y": [], "z": []}
    zero_arrays: dict[str, list[float]] = {
        name: []
        for name in (
            "lengthDelta",
            "positionDeltaX",
            "positionDeltaY",
            "positionDeltaZ",
            "rotationDeltaX",
            "rotationDeltaY",
            "rotationDeltaZ",
        )
    }
    for label, group_bones, axes in HOHETO_SCALE_GROUPS:
        for axis in axes:
            parameter_names.append(f"{label}.scale.{axis}")
            parameter_starts.append(len(bones))
            parameter_counts.append(len(group_bones))
            for bone in group_bones:
                bones.append(bone)
                for current_axis in "xyz":
                    scale_deltas[current_axis].append(delta if current_axis == axis else 0.0)
                for values in zero_arrays.values():
                    values.append(0.0)
    return {
        "schema": ABMX_SAMPLING_PLAN_SCHEMA,
        "rendererName": "o_body_a",
        "settleFrames": settle_frames,
        "parameterNames": parameter_names,
        "parameterStarts": parameter_starts,
        "parameterCounts": parameter_counts,
        "bones": bones,
        "scaleDeltaX": scale_deltas["x"],
        "scaleDeltaY": scale_deltas["y"],
        "scaleDeltaZ": scale_deltas["z"],
        **zero_arrays,
        "metadata": {
            "character": "Hoheto",
            "method": "symmetric paired helper-bone scale perturbations",
            "scale_delta_per_coefficient": delta,
            "parameter_count": len(parameter_names),
            "record_count": len(bones),
        },
    }


def write_hoheto_scale_plan(
    output: str | Path,
    *,
    delta: float = 0.05,
    settle_frames: int = 4,
) -> Path:
    destination = Path(output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            build_hoheto_scale_plan(delta=delta, settle_frames=settle_frames),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return destination
