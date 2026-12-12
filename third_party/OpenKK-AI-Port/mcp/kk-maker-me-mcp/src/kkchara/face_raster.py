from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


@dataclass(frozen=True)
class MaskComparison:
    intersection_over_union: float
    symmetric_chamfer: float
    target_pixels: int
    candidate_pixels: int


@dataclass(frozen=True)
class BilateralEyeCage:
    """Symmetric image-space control cage for one neutral pair of anime eyes.

    Points use normalized image coordinates.  Each curve is ordered from the
    inner corner to the outer corner, independent of the side of the face.
    """

    image_size: tuple[int, int]
    bins: int
    symmetry_axis_x: float
    left_upper: np.ndarray
    left_lower: np.ndarray
    right_upper: np.ndarray
    right_lower: np.ndarray

    def __post_init__(self) -> None:
        if self.image_size[0] < 2 or self.image_size[1] < 2:
            raise ValueError("eye cage image dimensions must both be at least two pixels")
        if self.bins < 5:
            raise ValueError("eye cage requires at least five samples")
        if not 0.0 <= self.symmetry_axis_x <= 1.0:
            raise ValueError("eye cage symmetry axis must stay inside normalized image bounds")
        for name in ("left_upper", "left_lower", "right_upper", "right_lower"):
            points = np.asarray(getattr(self, name), dtype=np.float64)
            if points.shape != (self.bins, 2) or not np.isfinite(points).all():
                raise ValueError(f"{name} must be a finite [bins, 2] array")
            if np.any(points < 0.0) or np.any(points > 1.0):
                raise ValueError(f"{name} must stay inside normalized image bounds")
            points = points.copy()
            points.setflags(write=False)
            object.__setattr__(self, name, points)

    def points(self, side: str, boundary: str) -> np.ndarray:
        if side not in {"left", "right"}:
            raise ValueError("eye cage side must be left or right")
        if boundary not in {"upper", "lower"}:
            raise ValueError("eye cage boundary must be upper or lower")
        return getattr(self, f"{side}_{boundary}")

    def as_dict(self) -> dict[str, object]:
        return {
            "imageSize": list(self.image_size),
            "bins": self.bins,
            "symmetryAxisX": self.symmetry_axis_x,
            "curves": {
                side: {
                    boundary: self.points(side, boundary).tolist()
                    for boundary in ("upper", "lower")
                }
                for side in ("left", "right")
            },
        }


def load_alpha_mask(path: Path | str, *, threshold: int = 16) -> np.ndarray:
    """Load a rendered RGBA organ layer as a validated binary Alpha mask."""
    if not 0 <= threshold <= 255:
        raise ValueError("Alpha threshold must be inside 0..255")
    image = Image.open(path).convert("RGBA")
    alpha = np.asarray(image.getchannel("A"), dtype=np.uint8)
    mask = alpha >= threshold
    return validate_mask(mask)


def validate_mask(mask: np.ndarray, *, minimum_pixels: int = 1) -> np.ndarray:
    values = np.asarray(mask)
    if values.ndim != 2:
        raise ValueError("face raster mask must be a two-dimensional array")
    if values.size == 0:
        raise ValueError("face raster mask must not be empty")
    result = values.astype(bool, copy=False)
    if int(np.count_nonzero(result)) < minimum_pixels:
        raise ValueError("face raster mask does not contain enough visible pixels")
    return result


def mask_boundary(mask: np.ndarray) -> np.ndarray:
    values = validate_mask(mask)
    interior = values.copy()
    interior[1:, :] &= values[:-1, :]
    interior[:-1, :] &= values[1:, :]
    interior[:, 1:] &= values[:, :-1]
    interior[:, :-1] &= values[:, 1:]
    return values & ~interior


def enclosed_holes(mask: np.ndarray, *, minimum_pixels: int = 8) -> np.ndarray:
    """Return background islands enclosed by an opaque eyelid carrier mesh."""
    values = validate_mask(mask)
    background = ~values
    exterior = np.zeros_like(values, dtype=bool)
    stack = []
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
    holes = background & ~exterior
    if int(np.count_nonzero(holes)) < minimum_pixels:
        raise ValueError("eyelid carrier mask does not enclose a visible aperture")
    return holes


def mask_iou(target: np.ndarray, candidate: np.ndarray) -> float:
    left = validate_mask(target)
    right = validate_mask(candidate)
    if left.shape != right.shape:
        raise ValueError("face raster masks must have identical dimensions")
    union = int(np.count_nonzero(left | right))
    if union == 0:
        return 1.0
    return float(np.count_nonzero(left & right) / union)


def symmetric_chamfer_distance(target: np.ndarray, candidate: np.ndarray) -> float:
    """Return a resolution-independent symmetric contour distance."""
    left = np.argwhere(mask_boundary(target)).astype(np.float64)
    right = np.argwhere(mask_boundary(candidate)).astype(np.float64)
    if len(left) == 0 or len(right) == 0:
        raise ValueError("face raster contour is empty")

    def directed(source: np.ndarray, destination: np.ndarray) -> float:
        minima = np.full(len(source), np.inf, dtype=np.float64)
        for start in range(0, len(destination), 1024):
            block = destination[start : start + 1024]
            squared = np.sum((source[:, np.newaxis, :] - block[np.newaxis, :, :]) ** 2, axis=2)
            minima = np.minimum(minima, np.min(squared, axis=1))
        return float(np.mean(np.sqrt(minima)))

    diagonal = float(np.hypot(*target.shape))
    return (directed(left, right) + directed(right, left)) / (2.0 * diagonal)


def compare_masks(target: np.ndarray, candidate: np.ndarray) -> MaskComparison:
    left = validate_mask(target)
    right = validate_mask(candidate)
    if left.shape != right.shape:
        raise ValueError("face raster masks must have identical dimensions")
    return MaskComparison(
        intersection_over_union=mask_iou(left, right),
        symmetric_chamfer=symmetric_chamfer_distance(left, right),
        target_pixels=int(np.count_nonzero(left)),
        candidate_pixels=int(np.count_nonzero(right)),
    )


def split_bilateral_mask(mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split a two-eye layer without assuming that each eyelash is connected."""
    values = validate_mask(mask, minimum_pixels=8)
    rows, columns = np.nonzero(values)
    midpoint = (int(columns.min()) + int(columns.max())) / 2.0
    left = values.copy()
    left[:, np.arange(values.shape[1]) >= midpoint] = False
    right = values.copy()
    right[:, np.arange(values.shape[1]) < midpoint] = False
    validate_mask(left, minimum_pixels=4)
    validate_mask(right, minimum_pixels=4)
    return left, right


def _component_bounds(mask: np.ndarray) -> tuple[int, int, int, int]:
    rows, columns = np.nonzero(validate_mask(mask))
    return int(columns.min()), int(rows.min()), int(columns.max()), int(rows.max())


def _sample_column(mask: np.ndarray, x: float, radius: int) -> tuple[float, float]:
    center = int(round(x))
    for expansion in range(radius, radius + 6):
        start = max(0, center - expansion)
        end = min(mask.shape[1], center + expansion + 1)
        rows = np.nonzero(mask[:, start:end])[0]
        if len(rows):
            return float(np.quantile(rows, 0.03)), float(np.quantile(rows, 0.97))
    raise ValueError("eye contour has an unsupported horizontal gap")


def _eye_component_features(mask: np.ndarray, *, side: str, bins: int) -> dict[str, object]:
    if side not in {"left", "right"}:
        raise ValueError("eye side must be left or right")
    if bins < 5:
        raise ValueError("eye contour requires at least five samples")
    values = validate_mask(mask, minimum_pixels=bins)
    width_pixels = values.shape[1] - 1
    height_pixels = values.shape[0] - 1
    x0, y0, x1, y1 = _component_bounds(values)
    width = max(1, x1 - x0)
    radius = max(1, int(round(width / (bins * 2.5))))
    samples = []
    for u in np.linspace(0.0, 1.0, bins):
        # u=0 is always the inner corner and u=1 is always the outer corner.
        x = x1 - u * width if side == "left" else x0 + u * width
        upper, lower = _sample_column(values, x, radius)
        samples.append((x / width_pixels, upper / height_pixels, lower / height_pixels))
    sample_values = np.asarray(samples, dtype=np.float64)
    midpoint_y = (sample_values[:, 1] + sample_values[:, 2]) * 0.5
    rows, columns = np.nonzero(values)
    return {
        "center_x": float(np.median(columns) / width_pixels),
        "center_y": float(np.median(rows) / height_pixels),
        "width": float((x1 - x0) / width_pixels),
        "height": float((y1 - y0) / height_pixels),
        "inner_y": float(midpoint_y[0]),
        "outer_y": float(midpoint_y[-1]),
        "outer_minus_inner_y": float(midpoint_y[-1] - midpoint_y[0]),
        "sample_x": sample_values[:, 0],
        "upper": sample_values[:, 1],
        "lower": sample_values[:, 2],
    }


def bilateral_eye_features(mask: np.ndarray, *, bins: int = 17) -> tuple[list[str], np.ndarray, dict[str, object]]:
    """Measure the final visible eye contour, mirrored into one symmetric eye."""
    values = validate_mask(mask, minimum_pixels=bins * 2)
    left_mask, right_mask = split_bilateral_mask(values)
    left = _eye_component_features(left_mask, side="left", bins=bins)
    right = _eye_component_features(right_mask, side="right", bins=bins)

    names = [
        "eye_spacing",
        "eye_center_y",
        "eye_width",
        "eye_height",
        "eye_inner_y",
        "eye_outer_y",
        "eye_outer_minus_inner_y",
    ]
    feature_values = [
        float(right["center_x"] - left["center_x"]),
        float((left["center_y"] + right["center_y"]) * 0.5),
        float((left["width"] + right["width"]) * 0.5),
        float((left["height"] + right["height"]) * 0.5),
        float((left["inner_y"] + right["inner_y"]) * 0.5),
        float((left["outer_y"] + right["outer_y"]) * 0.5),
        float((left["outer_minus_inner_y"] + right["outer_minus_inner_y"]) * 0.5),
    ]
    for label in ("upper", "lower"):
        left_curve = np.asarray(left[label], dtype=np.float64)
        right_curve = np.asarray(right[label], dtype=np.float64)
        average = (left_curve + right_curve) * 0.5
        for index, value in enumerate(average):
            names.append(f"eye_{label}_{index:02d}")
            feature_values.append(float(value))
    report = {
        "imageSize": [values.shape[1], values.shape[0]],
        "bins": bins,
        "left": {key: _json_value(value) for key, value in left.items()},
        "right": {key: _json_value(value) for key, value in right.items()},
    }
    return names, np.asarray(feature_values, dtype=np.float64), report


def bilateral_eye_cage(mask: np.ndarray, *, bins: int = 17) -> BilateralEyeCage:
    """Build a symmetric eye cage from the final visible two-eye silhouette."""
    values = validate_mask(mask, minimum_pixels=bins * 2)
    _, _, detail = bilateral_eye_features(values, bins=bins)
    left = detail["left"]
    right = detail["right"]
    left_x = np.asarray(left["sample_x"], dtype=np.float64)
    right_x = np.asarray(right["sample_x"], dtype=np.float64)
    axis = float(
        np.median(
            (
                (left_x[0] + right_x[0]) * 0.5,
                (left_x[-1] + right_x[-1]) * 0.5,
                (float(left["center_x"]) + float(right["center_x"])) * 0.5,
            )
        )
    )
    inner_distance = float(((axis - left_x[0]) + (right_x[0] - axis)) * 0.5)
    outer_distance = float(((axis - left_x[-1]) + (right_x[-1] - axis)) * 0.5)
    distances = np.linspace(inner_distance, outer_distance, bins)
    upper = (
        np.asarray(left["upper"], dtype=np.float64)
        + np.asarray(right["upper"], dtype=np.float64)
    ) * 0.5
    lower = (
        np.asarray(left["lower"], dtype=np.float64)
        + np.asarray(right["lower"], dtype=np.float64)
    ) * 0.5
    return BilateralEyeCage(
        image_size=(values.shape[1], values.shape[0]),
        bins=bins,
        symmetry_axis_x=axis,
        left_upper=np.column_stack((axis - distances, upper)),
        left_lower=np.column_stack((axis - distances, lower)),
        right_upper=np.column_stack((axis + distances, upper)),
        right_lower=np.column_stack((axis + distances, lower)),
    )


def compare_eye_cages(target: BilateralEyeCage, current: BilateralEyeCage) -> dict[str, object]:
    """Return auditable target-minus-current control-point displacements."""
    if target.image_size != current.image_size or target.bins != current.bins:
        raise ValueError("eye cages must use the same image and sample contract")
    width, height = target.image_size
    pixel_scale = np.asarray((width - 1, height - 1), dtype=np.float64)
    control_points = []
    pixel_distances = []
    boundary_metrics = {}
    for side in ("left", "right"):
        for boundary in ("upper", "lower"):
            target_points = target.points(side, boundary)
            current_points = current.points(side, boundary)
            normalized_delta = target_points - current_points
            pixel_delta = normalized_delta * pixel_scale
            distances = np.linalg.norm(pixel_delta, axis=1)
            pixel_distances.extend(distances.tolist())
            boundary_metrics[f"{side}_{boundary}"] = {
                "rmsPixels": float(np.sqrt(np.mean(distances**2))),
                "maximumPixels": float(np.max(distances)),
            }
            for index in range(target.bins):
                control_points.append(
                    {
                        "side": side,
                        "boundary": boundary,
                        "index": index,
                        "u": float(index / (target.bins - 1)),
                        "current": current_points[index].tolist(),
                        "target": target_points[index].tolist(),
                        "deltaNormalized": normalized_delta[index].tolist(),
                        "deltaPixels": pixel_delta[index].tolist(),
                    }
                )
    distances = np.asarray(pixel_distances, dtype=np.float64)
    return {
        "schema": "kkchara.eye-cage-comparison.v1",
        "controlPoints": control_points,
        "metrics": {
            "rmsDisplacementPixels": float(np.sqrt(np.mean(distances**2))),
            "p95DisplacementPixels": float(np.quantile(distances, 0.95)),
            "maximumDisplacementPixels": float(np.max(distances)),
            "boundaries": boundary_metrics,
        },
    }


def eye_cage_overlay(target: BilateralEyeCage, current: BilateralEyeCage) -> Image.Image:
    """Draw target, current, and target-minus-current cage vectors."""
    comparison = compare_eye_cages(target, current)
    width, height = target.image_size
    image = Image.new("RGBA", target.image_size, (9, 11, 16, 255))
    draw = ImageDraw.Draw(image)

    def pixels(points: np.ndarray) -> list[tuple[int, int]]:
        return [
            (int(round(point[0] * (width - 1))), int(round(point[1] * (height - 1))))
            for point in points
        ]

    axis_x = int(round(target.symmetry_axis_x * (width - 1)))
    draw.line((axis_x, 0, axis_x, height - 1), fill=(96, 105, 124, 170), width=1)
    for item in comparison["controlPoints"]:
        start = pixels(np.asarray([item["current"]], dtype=np.float64))[0]
        end = pixels(np.asarray([item["target"]], dtype=np.float64))[0]
        draw.line((*start, *end), fill=(255, 210, 64, 110), width=1)
    for cage, color in ((current, (32, 210, 255, 255)), (target, (255, 72, 48, 255))):
        for side in ("left", "right"):
            for boundary in ("upper", "lower"):
                curve = pixels(cage.points(side, boundary))
                draw.line(curve, fill=color, width=3)
                for index in (0, len(curve) - 1):
                    x, y = curve[index]
                    draw.ellipse((x - 4, y - 4, x + 4, y + 4), outline=color, width=2)
    return image


def visible_eye_envelope_from_render(
    image_path: Path | str,
    region_hint: np.ndarray,
    *,
    chroma_threshold: float = 32.0,
    darkness_threshold: float = 145.0,
) -> np.ndarray:
    """Extract the perceived eye aperture from the final composited anime-eye pixels."""
    image = np.asarray(Image.open(image_path).convert("RGBA"), dtype=np.float64)
    hint = validate_mask(region_hint, minimum_pixels=16)
    if image.shape[:2] != hint.shape:
        raise ValueError("render and eye-region hint must have identical dimensions")
    rgb = image[:, :, :3]
    chroma = np.max(rgb, axis=2) - np.min(rgb, axis=2)
    luminance = np.mean(rgb, axis=2)
    ink = (
        ((chroma >= chroma_threshold) | (luminance <= darkness_threshold))
        & (image[:, :, 3] >= 16)
    )
    result = np.zeros_like(hint)
    for side in split_bilateral_mask(hint):
        x0, y0, x1, y1 = _component_bounds(side)
        width = x1 - x0 + 1
        height = y1 - y0 + 1
        crop_x0 = max(0, x0 - int(round(width * 0.08)))
        crop_x1 = min(hint.shape[1], x1 + int(round(width * 0.08)) + 1)
        # The source carrier is taller than the visible eye. This band removes brow/eyeshadow
        # above it and cheek/mouth shading below it while retaining the outer lash tips.
        crop_y0 = max(0, y0 + int(round(height * 0.17)))
        crop_y1 = min(hint.shape[0], y0 + int(round(height * 0.88)) + 1)
        crop = _largest_connected_component(ink[crop_y0:crop_y1, crop_x0:crop_x1])
        columns = []
        upper = []
        lower = []
        for local_x in range(crop.shape[1]):
            rows = np.nonzero(crop[:, local_x])[0]
            if len(rows) < 2:
                continue
            columns.append(local_x)
            upper.append(float(np.quantile(rows, 0.03)))
            lower.append(float(np.quantile(rows, 0.97)))
        if len(columns) < 12:
            raise ValueError("render does not contain a supported visible eye contour")
        columns_array = np.asarray(columns, dtype=np.int64)
        upper_array = _median_smooth(np.asarray(upper, dtype=np.float64), 7)
        lower_array = _median_smooth(np.asarray(lower, dtype=np.float64), 7)
        for local_x, top, bottom in zip(columns_array, upper_array, lower_array, strict=True):
            start = max(crop_y0, crop_y0 + int(round(top)))
            end = min(crop_y1, crop_y0 + int(round(bottom)) + 1)
            result[start:end, crop_x0 + int(local_x)] = True
    return validate_mask(result, minimum_pixels=32)


def comparison_overlay(target: np.ndarray, candidate: np.ndarray) -> Image.Image:
    left = validate_mask(target)
    right = validate_mask(candidate)
    if left.shape != right.shape:
        raise ValueError("face raster masks must have identical dimensions")
    pixels = np.zeros((*left.shape, 4), dtype=np.uint8)
    pixels[left, :] = (255, 72, 48, 220)
    pixels[right, :] = (32, 210, 255, 220)
    pixels[left & right, :] = (255, 255, 255, 255)
    return Image.fromarray(pixels, mode="RGBA")


def mask_image(mask: np.ndarray) -> Image.Image:
    values = validate_mask(mask)
    pixels = np.zeros((*values.shape, 4), dtype=np.uint8)
    pixels[values, :] = (255, 255, 255, 255)
    return Image.fromarray(pixels, mode="RGBA")


def _median_smooth(values: np.ndarray, width: int) -> np.ndarray:
    if width < 1 or width % 2 == 0:
        raise ValueError("median smoothing width must be a positive odd integer")
    radius = width // 2
    padded = np.pad(values, (radius, radius), mode="edge")
    return np.asarray(
        [np.median(padded[index : index + width]) for index in range(len(values))],
        dtype=np.float64,
    )


def _largest_connected_component(mask: np.ndarray) -> np.ndarray:
    values = np.asarray(mask, dtype=bool)
    visited = np.zeros_like(values)
    largest: list[tuple[int, int]] = []
    for seed_y, seed_x in zip(*np.nonzero(values), strict=True):
        if visited[seed_y, seed_x]:
            continue
        component = []
        stack = [(int(seed_y), int(seed_x))]
        while stack:
            y, x = stack.pop()
            if visited[y, x] or not values[y, x]:
                continue
            visited[y, x] = True
            component.append((y, x))
            for offset_y in (-1, 0, 1):
                for offset_x in (-1, 0, 1):
                    if offset_x == 0 and offset_y == 0:
                        continue
                    next_y = y + offset_y
                    next_x = x + offset_x
                    if 0 <= next_y < values.shape[0] and 0 <= next_x < values.shape[1]:
                        stack.append((next_y, next_x))
        if len(component) > len(largest):
            largest = component
    if not largest:
        raise ValueError("rendered eye crop contains no connected ink component")
    result = np.zeros_like(values)
    rows, columns = zip(*largest, strict=True)
    result[np.asarray(rows), np.asarray(columns)] = True
    return result


def _json_value(value: object) -> object:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.floating):
        return float(value)
    return value
