from __future__ import annotations

from collections.abc import Sequence

import numpy as np

EYE_LAYOUT_FEATURES = (
    "eye_spacing",
    "eye_center_y",
    "eye_width",
    "eye_height",
)

EYE_LAYOUT_SLIDERS = (
    "eye_height",
    "eye_horizontal",
    "eye_vertical_size",
    "eye_horizontal_size",
)

_FEATURE_WEIGHTS = {
    "eye_spacing": 7.0,
    "eye_center_y": 5.0,
    "eye_width": 10.0,
    "eye_height": 10.0,
}


def select_eye_layout_features(
    feature_names: Sequence[str],
    feature_values: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Select the coarse, visible two-dimensional eye layout contract.

    Detailed upper/lower lid curve samples are deliberately excluded. They are
    useful for a custom eye mesh, but make the Maker slider solve chase small
    contour residuals instead of the perceived size, spacing, height, and tilt.
    """
    names = [str(name) for name in feature_names]
    if len(set(names)) != len(names):
        raise ValueError("eye feature names must be unique")
    values = np.asarray(feature_values, dtype=np.float64)
    if values.shape != (len(names),) or not np.isfinite(values).all():
        raise ValueError("eye feature values must be one finite value per name")
    missing = [name for name in EYE_LAYOUT_FEATURES if name not in names]
    if missing:
        raise ValueError(f"eye layout features are missing: {missing}")
    return values[[names.index(name) for name in EYE_LAYOUT_FEATURES]]


def eye_layout_feature_weights() -> np.ndarray:
    """Return stable weights for the coarse visible-layout objective."""
    return np.asarray([_FEATURE_WEIGHTS[name] for name in EYE_LAYOUT_FEATURES], dtype=np.float64)
