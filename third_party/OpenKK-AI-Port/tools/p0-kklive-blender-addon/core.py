from __future__ import annotations

import json
import math
import os
import time
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

STATE_SCHEMA = "kkchara.live-state.v1"
COMMAND_SCHEMA = "kkchara.live-command.v1"
RESPONSE_SCHEMA = "kkchara.response.v1"
FACE_UV_CONTRACT_SCHEMA = "kkchara.face-uv-contracts.v1"
UNITY_TO_BLENDER_BASIS = np.asarray(
    ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    dtype=np.float64,
)


@dataclass(frozen=True)
class BodyCandidateSeed:
    key: str
    label: str
    type_bone: int
    body: tuple[float, ...]


@dataclass(frozen=True)
class FaceCandidateSeed:
    key: str
    label: str
    face: tuple[float, ...]


@dataclass(frozen=True)
class FaceObservationMasks:
    half: np.ndarray
    front: np.ndarray
    front_half: np.ndarray
    center_x: float
    front_depth_cutoff: float


@dataclass(frozen=True)
class FaceOrganMeasurements:
    """Perceptual face measurements kept separate from the skin-shell RMS."""

    values: dict[str, float]
    ratios: dict[str, float]


def sample_uv_masked_triangles(
    vertices: np.ndarray,
    triangles: np.ndarray,
    triangle_uvs: np.ndarray,
    image_rgba: np.ndarray,
    *,
    alpha_threshold: float = 0.05,
    samples_per_edge: int = 12,
) -> np.ndarray:
    """Sample the actually visible part of a textured triangle surface.

    Geometry bounds overestimate authored anime eye and lash layers when most of
    a UV shell is transparent. Evaluate the texture Alpha mask at a deterministic
    barycentric grid and return the corresponding surface points.
    """

    points = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(triangles, dtype=np.int64)
    uvs = np.asarray(triangle_uvs, dtype=np.float64)
    image = np.asarray(image_rgba, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("vertices must have shape (n, 3)")
    if faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError("triangles must have shape (m, 3)")
    if uvs.shape != (len(faces), 3, 2):
        raise ValueError("triangle_uvs must have shape (m, 3, 2)")
    if image.ndim != 3 or image.shape[2] != 4:
        raise ValueError("image_rgba must have shape (height, width, 4)")
    if not 0.0 <= alpha_threshold <= 1.0:
        raise ValueError("alpha_threshold must be between 0 and 1")
    if samples_per_edge < 1:
        raise ValueError("samples_per_edge must be positive")
    if np.any(faces < 0) or np.any(faces >= len(points)):
        raise ValueError("triangle index is out of range")

    barycentric = np.asarray(
        [
            (left / samples_per_edge, middle / samples_per_edge, right / samples_per_edge)
            for left in range(samples_per_edge + 1)
            for middle in range(samples_per_edge + 1 - left)
            for right in (samples_per_edge - left - middle,)
        ],
        dtype=np.float64,
    )
    height, width = image.shape[:2]
    visible: list[np.ndarray] = []
    for index, triangle in enumerate(faces):
        triangle_points = points[triangle]
        sampled_uvs = barycentric @ uvs[index]
        sampled_uvs = sampled_uvs - np.floor(sampled_uvs)
        pixel_x = np.clip(np.rint(sampled_uvs[:, 0] * (width - 1)).astype(int), 0, width - 1)
        pixel_y = np.clip(np.rint(sampled_uvs[:, 1] * (height - 1)).astype(int), 0, height - 1)
        mask = image[pixel_y, pixel_x, 3] >= alpha_threshold
        if np.any(mask):
            visible.append((barycentric[mask] @ triangle_points).astype(np.float64))
    if not visible:
        return np.empty((0, 3), dtype=np.float64)
    return np.concatenate(visible, axis=0)


@dataclass(frozen=True)
class SimilarityTransform:
    scale: float
    rotation: np.ndarray
    translation: np.ndarray
    matrix: np.ndarray
    residuals: np.ndarray
    rmse: float
    maximum_error: float


@dataclass(frozen=True)
class GeometryBounds:
    lower: np.ndarray
    upper: np.ndarray
    center: np.ndarray
    dimensions: np.ndarray


@dataclass(frozen=True)
class HeadBodyHairSolution:
    strategy: str
    body_matrix: np.ndarray
    face_matrix: np.ndarray
    hair_matrix: np.ndarray
    face_shape_locked: bool
    score: float
    metrics: dict[str, Any]


@dataclass(frozen=True)
class FrozenHeadBodySolution:
    strategy: str
    body_vertices: np.ndarray
    face_matrix: np.ndarray
    hair_matrix: np.ndarray
    face_shape_locked: bool
    score: float
    metrics: dict[str, Any]


@dataclass(frozen=True)
class HairHeadTopSolution:
    hair_matrix: np.ndarray
    face_matrix: np.ndarray
    face_shape_locked: bool
    scale: float
    score: float
    metrics: dict[str, Any]


@dataclass(frozen=True)
class AnatomyCompletionResult:
    vertices: np.ndarray
    confidence: np.ndarray
    displacement: np.ndarray
    nearest_distance: np.ndarray
    metrics: dict[str, Any]


@dataclass(frozen=True)
class ClothingFitResult:
    vertices: np.ndarray
    displacement: np.ndarray
    nearest_body_indices: np.ndarray
    metrics: dict[str, Any]


@dataclass(frozen=True)
class SkinningWeightTransferResult:
    weights: np.ndarray
    bone_indices: np.ndarray
    nearest_distance: np.ndarray
    metrics: dict[str, Any]


@dataclass(frozen=True)
class HeadModResidualFitResult:
    vertices: np.ndarray
    displacement: np.ndarray
    fit_weight: np.ndarray
    interface_protection: np.ndarray
    crown_protection: np.ndarray
    back_protection: np.ndarray
    side_depth_protection: np.ndarray
    silhouette_protection: np.ndarray
    metrics: dict[str, Any]


def _nearest_points_chunked(
    queries: np.ndarray,
    reference: np.ndarray,
    *,
    chunk_size: int = 256,
) -> tuple[np.ndarray, np.ndarray]:
    nearest = np.empty_like(queries)
    distances = np.empty(len(queries), dtype=np.float64)
    for start in range(0, len(queries), chunk_size):
        stop = min(start + chunk_size, len(queries))
        delta = queries[start:stop, None, :] - reference[None, :, :]
        squared = np.einsum("ijk,ijk->ij", delta, delta)
        indices = np.argmin(squared, axis=1)
        nearest[start:stop] = reference[indices]
        distances[start:stop] = np.sqrt(squared[np.arange(stop - start), indices])
    return nearest, distances


def complete_anatomy_from_partial(
    template_vertices: Sequence[Sequence[float]] | np.ndarray,
    template_triangles: Sequence[Sequence[int]] | np.ndarray,
    observation_vertices: Sequence[Sequence[float]] | np.ndarray,
    *,
    observed_distance: float = 0.012,
    hidden_distance: float = 0.04,
    maximum_displacement: float = 0.035,
    smoothing_iterations: int = 12,
    smoothing_weight: float = 0.45,
    prior_weight: float = 0.85,
    mirror_observation: bool = True,
) -> AnatomyCompletionResult:
    """Complete an occluded body with a continuous template topology.

    The observation only constrains nearby template vertices. Unobserved regions
    remain governed by the template prior while a Laplacian field carries small,
    smooth boundary corrections into the occluded area. Mirroring the observation
    prevents one visible side from producing an asymmetric hidden-body guess.
    """

    template = np.asarray(template_vertices, dtype=np.float64)
    triangles = np.asarray(template_triangles, dtype=np.int64)
    observation = np.asarray(observation_vertices, dtype=np.float64)
    if template.ndim != 2 or template.shape[1] != 3 or len(template) < 4:
        raise ValueError("anatomy template must be an [N, 3] point array")
    if observation.ndim != 2 or observation.shape[1] != 3 or len(observation) < 3:
        raise ValueError("anatomy observation must be an [N, 3] point array")
    if triangles.ndim != 2 or triangles.shape[1] != 3 or len(triangles) < 2:
        raise ValueError("anatomy template triangles must be an [M, 3] index array")
    if np.any(triangles < 0) or np.any(triangles >= len(template)):
        raise ValueError("anatomy template triangle index is out of range")
    if not np.isfinite(template).all() or not np.isfinite(observation).all():
        raise ValueError("anatomy completion contains a non-finite input")
    if not (0.0 < observed_distance < hidden_distance):
        raise ValueError("observed_distance must be positive and below hidden_distance")
    if maximum_displacement <= 0.0:
        raise ValueError("maximum_displacement must be positive")
    if smoothing_iterations < 0 or smoothing_iterations > 200:
        raise ValueError("smoothing_iterations must be in 0..200")
    if smoothing_weight <= 0.0 or prior_weight < 0.0:
        raise ValueError("completion weights are invalid")

    reference = observation
    lateral_center = float((template[:, 0].min() + template[:, 0].max()) * 0.5)
    if mirror_observation:
        mirrored = observation.copy()
        mirrored[:, 0] = 2.0 * lateral_center - mirrored[:, 0]
        reference = np.concatenate((observation, mirrored), axis=0)

    nearest, nearest_distance = _nearest_points_chunked(template, reference)
    normalized = np.clip(
        (hidden_distance - nearest_distance) / (hidden_distance - observed_distance),
        0.0,
        1.0,
    )
    confidence = normalized * normalized * (3.0 - 2.0 * normalized)
    direct = nearest - template
    lengths = np.linalg.norm(direct, axis=1)
    scale = np.minimum(1.0, maximum_displacement / np.maximum(lengths, 1e-12))
    direct *= scale[:, None]

    edges = np.concatenate(
        (
            triangles[:, (0, 1)],
            triangles[:, (1, 2)],
            triangles[:, (2, 0)],
        ),
        axis=0,
    )
    edges = np.concatenate((edges, edges[:, ::-1]), axis=0)
    displacement = direct * confidence[:, None]
    for _iteration in range(smoothing_iterations):
        neighbor_sum = np.zeros_like(displacement)
        neighbor_count = np.zeros(len(template), dtype=np.float64)
        np.add.at(neighbor_sum, edges[:, 0], displacement[edges[:, 1]])
        np.add.at(neighbor_count, edges[:, 0], 1.0)
        neighbor_average = neighbor_sum / np.maximum(neighbor_count[:, None], 1.0)
        denominator = (
            confidence + smoothing_weight + prior_weight * (1.0 - confidence)
        )
        displacement = (
            confidence[:, None] * direct + smoothing_weight * neighbor_average
        ) / denominator[:, None]

    completed = template + displacement
    if not np.isfinite(completed).all():
        raise ValueError("anatomy completion produced a non-finite result")
    observed_mask = confidence >= 0.8
    hidden_mask = confidence <= 0.05
    metrics = {
        "templateVertices": int(len(template)),
        "templateTriangles": int(len(triangles)),
        "observationVertices": int(len(observation)),
        "mirroredObservation": bool(mirror_observation),
        "observedDistance": float(observed_distance),
        "hiddenDistance": float(hidden_distance),
        "maximumDisplacement": float(maximum_displacement),
        "smoothingIterations": int(smoothing_iterations),
        "highConfidenceVertices": int(np.count_nonzero(observed_mask)),
        "hiddenPriorVertices": int(np.count_nonzero(hidden_mask)),
        "meanConfidence": float(np.mean(confidence)),
        "meanAppliedDisplacement": float(np.mean(np.linalg.norm(displacement, axis=1))),
        "maximumAppliedDisplacement": float(np.max(np.linalg.norm(displacement, axis=1))),
        "interpretation": (
            "Observed vertices follow visible source surfaces; hidden vertices remain a smooth "
            "Koikatu-template prior and are not recovered source anatomy."
        ),
    }
    return AnatomyCompletionResult(
        vertices=completed,
        confidence=confidence,
        displacement=displacement,
        nearest_distance=nearest_distance,
        metrics=metrics,
    )


def _validate_surface(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    label: str,
) -> tuple[np.ndarray, np.ndarray]:
    points = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(triangles, dtype=np.int64)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 3:
        raise ValueError(f"{label} vertices must be an [N, 3] point array")
    if faces.ndim != 2 or faces.shape[1] != 3 or len(faces) < 1:
        raise ValueError(f"{label} triangles must be an [M, 3] index array")
    if np.any(faces < 0) or np.any(faces >= len(points)):
        raise ValueError(f"{label} triangle index is out of range")
    if not np.isfinite(points).all():
        raise ValueError(f"{label} vertices contain a non-finite value")
    return points, faces


def _surface_vertex_normals(vertices: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(vertices)
    first = vertices[triangles[:, 0]]
    second = vertices[triangles[:, 1]]
    third = vertices[triangles[:, 2]]
    face_normals = np.cross(second - first, third - first)
    for column in range(3):
        np.add.at(normals, triangles[:, column], face_normals)
    lengths = np.linalg.norm(normals, axis=1)
    normals /= np.maximum(lengths[:, None], 1e-12)
    radial = vertices - vertices.mean(axis=0)
    if float(np.mean(np.sum(normals * radial, axis=1))) < 0.0:
        normals *= -1.0
    return normals


def _smoothstep_array(lower: float, upper: float, values: np.ndarray) -> np.ndarray:
    if not math.isfinite(lower) or not math.isfinite(upper) or upper <= lower:
        raise ValueError("smoothstep bounds must be finite and increasing")
    ratio = np.clip((values - lower) / (upper - lower), 0.0, 1.0)
    return ratio * ratio * (3.0 - 2.0 * ratio)


def _symmetric_vector_field(
    vertices: np.ndarray,
    vectors: np.ndarray,
    *,
    lateral_axis: int,
    tolerance: float,
) -> tuple[np.ndarray, int]:
    center = float((vertices[:, lateral_axis].min() + vertices[:, lateral_axis].max()) * 0.5)
    reflected = vertices.copy()
    reflected[:, lateral_axis] = 2.0 * center - reflected[:, lateral_axis]
    indices, distances = _nearest_indices_chunked(reflected, vertices)
    paired = indices[:, 0]
    mutual = paired[paired] == np.arange(len(vertices))
    valid = mutual & (distances[:, 0] <= tolerance)
    result = vectors.copy()
    pair_count = 0
    for left in np.flatnonzero(valid):
        right = int(paired[left])
        if right < left or not valid[right]:
            continue
        if right == left:
            result[left, lateral_axis] = 0.0
            continue
        lateral = 0.5 * (vectors[left, lateral_axis] - vectors[right, lateral_axis])
        result[left, lateral_axis] = lateral
        result[right, lateral_axis] = -lateral
        for axis in range(3):
            if axis == lateral_axis:
                continue
            shared = 0.5 * (vectors[left, axis] + vectors[right, axis])
            result[left, axis] = shared
            result[right, axis] = shared
        pair_count += 1
    return result, pair_count


def fit_headmod_surface_residual(
    head_vertices: Sequence[Sequence[float]] | np.ndarray,
    head_triangles: Sequence[Sequence[int]] | np.ndarray,
    closest_source_points: Sequence[Sequence[float]] | np.ndarray,
    *,
    interface_lock: Sequence[float] | np.ndarray | None = None,
    maximum_displacement: float = 0.00035,
    strength: float = 0.28,
    observed_distance: float = 0.004,
    hidden_distance: float = 0.012,
    smoothing_iterations: int = 8,
    smoothing_weight: float = 0.35,
    lateral_axis: int = 0,
    depth_axis: int = 1,
    up_axis: int = 2,
    front_sign: int = -1,
    crown_start: float = 0.76,
    crown_full: float = 0.90,
    back_start: float = 0.42,
    back_full: float = 0.62,
    side_depth_start: float = 0.55,
    side_depth_full: float = 0.82,
    silhouette_start: float = 0.80,
    silhouette_full: float = 0.96,
    bottom_start: float = 0.04,
    bottom_full: float = 0.14,
    enforce_symmetry: bool = True,
) -> HeadModResidualFitResult:
    """Apply one conservative, animation-safe Head Mod residual step.

    The accepted head is the immutable baseline. Only the point-to-surface residual's
    normal component is used, and it is confidence-gated, smoothed, symmetry-coupled,
    and capped. Eye/nose/mouth interfaces, crown/back, silhouette extrema, and accepted
    side-profile depth are protected so the solve cannot recreate socket or lip dents or
    silently rescale the head.
    """

    head, triangles = _validate_surface(head_vertices, head_triangles, "Head Mod")
    source = np.asarray(closest_source_points, dtype=np.float64)
    if source.shape != head.shape or not np.isfinite(source).all():
        raise ValueError("closest_source_points must be one finite XYZ point per Head Mod vertex")
    if sorted((lateral_axis, depth_axis, up_axis)) != [0, 1, 2]:
        raise ValueError("lateral_axis, depth_axis, and up_axis must be a permutation of 0,1,2")
    if front_sign not in (-1, 1):
        raise ValueError("front_sign must be -1 or 1")
    if not 0.0 < maximum_displacement <= 0.003:
        raise ValueError("maximum_displacement must stay inside 0..0.003 meters")
    if not 0.0 < strength <= 1.0:
        raise ValueError("strength must stay inside 0..1")
    if not 0.0 < observed_distance < hidden_distance <= 0.05:
        raise ValueError("residual observation distances are invalid")
    if not 0 <= smoothing_iterations <= 50:
        raise ValueError("smoothing_iterations must stay inside 0..50")
    if not 0.0 <= smoothing_weight <= 1.0:
        raise ValueError("smoothing_weight must stay inside 0..1")
    for label, lower, upper in (
        ("crown", crown_start, crown_full),
        ("back", back_start, back_full),
        ("side depth", side_depth_start, side_depth_full),
        ("silhouette", silhouette_start, silhouette_full),
        ("bottom", bottom_start, bottom_full),
    ):
        if not 0.0 <= lower < upper <= 1.0:
            raise ValueError(f"{label} protection bounds must stay inside 0..1")

    if interface_lock is None:
        interface = np.zeros(len(head), dtype=np.float64)
    else:
        interface = np.asarray(interface_lock, dtype=np.float64)
        if interface.shape != (len(head),) or not np.isfinite(interface).all():
            raise ValueError("interface_lock must contain one finite value per Head Mod vertex")
        if np.any(interface < 0.0) or np.any(interface > 1.0):
            raise ValueError("interface_lock values must stay inside 0..1")

    lower = head.min(axis=0)
    upper = head.max(axis=0)
    extent = upper - lower
    if np.any(extent <= 1e-8):
        raise ValueError("Head Mod must have non-zero lateral, depth, and vertical extents")
    center = (lower + upper) * 0.5
    lateral_normalized = np.abs(head[:, lateral_axis] - center[lateral_axis]) / (
        extent[lateral_axis] * 0.5
    )
    up_normalized = (head[:, up_axis] - lower[up_axis]) / extent[up_axis]
    front_coordinate = front_sign * head[:, depth_axis]
    front_normalized = (front_coordinate - front_coordinate.min()) / (
        front_coordinate.max() - front_coordinate.min()
    )

    crown = _smoothstep_array(crown_start, crown_full, up_normalized)
    back = 1.0 - _smoothstep_array(back_start, back_full, front_normalized)
    side_depth = _smoothstep_array(side_depth_start, side_depth_full, lateral_normalized)
    side_silhouette = _smoothstep_array(
        silhouette_start, silhouette_full, lateral_normalized
    )
    bottom = 1.0 - _smoothstep_array(bottom_start, bottom_full, up_normalized)
    silhouette = np.maximum(side_silhouette, bottom)

    # Preserve all six original extrema exactly. The final coordinate clamp additionally
    # prevents an interior point from creating a new bound outside the accepted head.
    scale = max(float(np.max(extent)), 1.0)
    extrema_tolerance = max(scale * 1e-7, 1e-9)
    extent_anchor = np.zeros(len(head), dtype=bool)
    for axis in range(3):
        extent_anchor |= np.abs(head[:, axis] - lower[axis]) <= extrema_tolerance
        extent_anchor |= np.abs(head[:, axis] - upper[axis]) <= extrema_tolerance
    silhouette = np.maximum(silhouette, extent_anchor.astype(np.float64))

    source_delta = source - head
    source_distance = np.linalg.norm(source_delta, axis=1)
    confidence_ratio = np.clip(
        (hidden_distance - source_distance) / (hidden_distance - observed_distance),
        0.0,
        1.0,
    )
    confidence = confidence_ratio * confidence_ratio * (3.0 - 2.0 * confidence_ratio)
    full_protection = np.maximum.reduce((interface, crown, back, silhouette))
    fit_weight = confidence * (1.0 - full_protection)

    normals = _surface_vertex_normals(head, triangles)
    normal_distance = np.sum(source_delta * normals, axis=1)
    direct = normals * (normal_distance * strength * fit_weight)[:, None]
    direct[:, depth_axis] *= 1.0 - side_depth

    symmetry_tolerance = max(float(np.max(extent)) * 0.015, 1e-5)
    symmetry_pairs = 0
    if enforce_symmetry:
        direct, symmetry_pairs = _symmetric_vector_field(
            head,
            direct,
            lateral_axis=lateral_axis,
            tolerance=symmetry_tolerance,
        )

    lengths = np.linalg.norm(direct, axis=1)
    direct *= np.minimum(1.0, maximum_displacement / np.maximum(lengths, 1e-12))[:, None]
    edges = np.concatenate(
        (triangles[:, (0, 1)], triangles[:, (1, 2)], triangles[:, (2, 0)]), axis=0
    )
    edges = np.concatenate((edges, edges[:, ::-1]), axis=0)
    displacement = direct.copy()
    axis_allow = np.repeat((1.0 - full_protection)[:, None], 3, axis=1)
    axis_allow[:, depth_axis] *= 1.0 - side_depth
    for _iteration in range(smoothing_iterations):
        neighbor_sum = np.zeros_like(displacement)
        neighbor_count = np.zeros(len(head), dtype=np.float64)
        np.add.at(neighbor_sum, edges[:, 0], displacement[edges[:, 1]])
        np.add.at(neighbor_count, edges[:, 0], 1.0)
        average = neighbor_sum / np.maximum(neighbor_count[:, None], 1.0)
        displacement = (
            (1.0 - smoothing_weight) * direct + smoothing_weight * average
        ) * axis_allow

    if enforce_symmetry:
        displacement, symmetry_pairs = _symmetric_vector_field(
            head,
            displacement,
            lateral_axis=lateral_axis,
            tolerance=symmetry_tolerance,
        )
        displacement *= axis_allow
    lengths = np.linalg.norm(displacement, axis=1)
    displacement *= np.minimum(
        1.0, maximum_displacement / np.maximum(lengths, 1e-12)
    )[:, None]
    displacement[interface >= 1.0 - 1e-9] = 0.0
    displacement[extent_anchor] = 0.0

    fitted = np.clip(head + displacement, lower, upper)
    displacement = fitted - head
    if not np.isfinite(fitted).all():
        raise ValueError("Head Mod residual fit produced a non-finite result")
    applied = np.linalg.norm(displacement, axis=1)
    before_error = source_distance
    after_error = np.linalg.norm(source - fitted, axis=1)
    active = fit_weight > 1e-6
    protected = full_protection >= 1.0 - 1e-9
    metrics = {
        "headVertices": int(len(head)),
        "headTriangles": int(len(triangles)),
        "maximumDisplacementMeters": float(maximum_displacement),
        "strength": float(strength),
        "observedDistanceMeters": float(observed_distance),
        "hiddenDistanceMeters": float(hidden_distance),
        "smoothingIterations": int(smoothing_iterations),
        "smoothingWeight": float(smoothing_weight),
        "activeVertices": int(np.count_nonzero(active)),
        "fullyProtectedVertices": int(np.count_nonzero(protected)),
        "hardInterfaceVertices": int(np.count_nonzero(interface >= 1.0 - 1e-9)),
        "crownProtectedVertices": int(np.count_nonzero(crown >= 0.5)),
        "backProtectedVertices": int(np.count_nonzero(back >= 0.5)),
        "sideDepthProtectedVertices": int(np.count_nonzero(side_depth >= 0.5)),
        "silhouetteProtectedVertices": int(np.count_nonzero(silhouette >= 0.5)),
        "symmetryPairs": int(symmetry_pairs),
        "meanAppliedDisplacementMeters": float(np.mean(applied)),
        "p95AppliedDisplacementMeters": float(np.quantile(applied, 0.95)),
        "maximumAppliedDisplacementMeters": float(np.max(applied)),
        "activeSourceErrorBeforeMeters": float(np.mean(before_error[active])) if np.any(active) else 0.0,
        "activeSourceErrorAfterMeters": float(np.mean(after_error[active])) if np.any(active) else 0.0,
        "boundsPreserved": bool(
            np.array_equal(fitted.min(axis=0), lower)
            and np.array_equal(fitted.max(axis=0), upper)
        ),
        "normalOnlyObjective": True,
        "interpretation": (
            "One bounded local residual step. It preserves the accepted overall bounds, native organ "
            "interfaces, crown/back prior, and side-profile depth; it is not a new global head fit."
        ),
    }
    return HeadModResidualFitResult(
        vertices=fitted,
        displacement=displacement,
        fit_weight=fit_weight,
        interface_protection=interface,
        crown_protection=crown,
        back_protection=back,
        side_depth_protection=side_depth,
        silhouette_protection=silhouette,
        metrics=metrics,
    )


def _nearest_indices_chunked(
    queries: np.ndarray,
    reference: np.ndarray,
    *,
    neighbors: int = 1,
    chunk_size: int = 256,
) -> tuple[np.ndarray, np.ndarray]:
    if neighbors < 1 or neighbors > min(16, len(reference)):
        raise ValueError("neighbors must stay inside 1..16 and not exceed the reference size")
    indices = np.empty((len(queries), neighbors), dtype=np.int64)
    distances = np.empty((len(queries), neighbors), dtype=np.float64)
    for start in range(0, len(queries), chunk_size):
        stop = min(start + chunk_size, len(queries))
        delta = queries[start:stop, None, :] - reference[None, :, :]
        squared = np.einsum("ijk,ijk->ij", delta, delta)
        if neighbors == 1:
            selected = np.argmin(squared, axis=1)[:, None]
        else:
            selected = np.argpartition(squared, neighbors - 1, axis=1)[:, :neighbors]
            selected_squared = np.take_along_axis(squared, selected, axis=1)
            order = np.argsort(selected_squared, axis=1)
            selected = np.take_along_axis(selected, order, axis=1)
        indices[start:stop] = selected
        distances[start:stop] = np.sqrt(np.take_along_axis(squared, selected, axis=1))
    return indices, distances


def fit_clothing_surface_to_body(
    clothing_vertices: Sequence[Sequence[float]] | np.ndarray,
    clothing_triangles: Sequence[Sequence[int]] | np.ndarray,
    body_vertices: Sequence[Sequence[float]] | np.ndarray,
    body_triangles: Sequence[Sequence[int]] | np.ndarray,
    *,
    clearance: float | Sequence[float] | np.ndarray = 0.007,
    contact_distance: float = 0.12,
    maximum_displacement: float = 0.08,
    smoothing_iterations: int = 10,
    smoothing_weight: float = 0.3,
    safety_displacement: float = 0.02,
    bidirectional: bool = False,
    contact_mask: Sequence[bool] | np.ndarray | None = None,
    maximum_inward_displacement: float | None = None,
) -> ClothingFitResult:
    """Fit body-contact clothing to a target clearance while preserving loose volume.

    Both surfaces must already share one pose and coordinate frame. This function
    deliberately does not align poses, shrink the body, or bind the output to bones.
    The default remains outward-only for compatibility. ``bidirectional=True`` may
    also pull a verified contact shell inward; callers should pass ``contact_mask``
    so skirts, bell sleeves, ribbons, and other intentionally loose pieces are not
    shrink-wrapped by accident.
    """

    clothing, triangles = _validate_surface(
        clothing_vertices, clothing_triangles, "clothing"
    )
    body, body_faces = _validate_surface(body_vertices, body_triangles, "body")
    if not 0.001 <= contact_distance <= 1.0:
        raise ValueError("contact_distance must stay inside 0.001..1.0 meters")
    if not 0.0 < maximum_displacement <= 0.25:
        raise ValueError("maximum_displacement must stay inside 0..0.25 meters")
    if not 0 <= smoothing_iterations <= 100:
        raise ValueError("smoothing_iterations must stay inside 0..100")
    if not 0.0 <= smoothing_weight <= 2.0:
        raise ValueError("smoothing_weight must stay inside 0..2")
    if not 0.0 <= safety_displacement <= maximum_displacement:
        raise ValueError("safety_displacement must stay inside 0..maximum_displacement")
    inward_limit = (
        maximum_displacement
        if maximum_inward_displacement is None
        else float(maximum_inward_displacement)
    )
    if not 0.0 <= inward_limit <= 0.25:
        raise ValueError("maximum_inward_displacement must stay inside 0..0.25 meters")

    clearances = np.asarray(clearance, dtype=np.float64)
    if clearances.ndim == 0:
        clearances = np.full(len(clothing), float(clearances), dtype=np.float64)
    if clearances.shape != (len(clothing),) or not np.isfinite(clearances).all():
        raise ValueError("clearance must be one finite value or one value per clothing vertex")
    if np.any(clearances < 0.0) or np.any(clearances > 0.05):
        raise ValueError("clearance values must stay inside 0..0.05 meters")

    if contact_mask is None:
        permitted = np.ones(len(clothing), dtype=bool)
    else:
        permitted = np.asarray(contact_mask, dtype=bool)
        if permitted.shape != (len(clothing),):
            raise ValueError("contact_mask must contain one boolean per clothing vertex")

    body_normals = _surface_vertex_normals(body, body_faces)
    nearest_indices, nearest_distances = _nearest_indices_chunked(clothing, body)
    nearest_index = nearest_indices[:, 0]
    nearest_distance = nearest_distances[:, 0]
    nearest = body[nearest_index]
    normals = body_normals[nearest_index]
    signed = np.sum((clothing - nearest) * normals, axis=1)
    contact = (nearest_distance <= contact_distance) & permitted
    correction_lower = -inward_limit if bidirectional else 0.0
    correction = np.clip(
        clearances - signed, correction_lower, maximum_displacement
    )
    anchors = contact & (np.abs(correction) > 1e-12)
    direct = normals * (correction * contact)[:, None]

    edges = np.concatenate(
        (triangles[:, (0, 1)], triangles[:, (1, 2)], triangles[:, (2, 0)]),
        axis=0,
    )
    edges = np.concatenate((edges, edges[:, ::-1]), axis=0)
    displacement = direct.copy()
    anchor_strength = anchors.astype(np.float64)
    for _iteration in range(smoothing_iterations):
        neighbor_sum = np.zeros_like(displacement)
        neighbor_count = np.zeros(len(displacement), dtype=np.float64)
        np.add.at(neighbor_sum, edges[:, 0], displacement[edges[:, 1]])
        np.add.at(neighbor_count, edges[:, 0], 1.0)
        average = neighbor_sum / np.maximum(neighbor_count[:, None], 1.0)
        denominator = anchor_strength + smoothing_weight + 0.9 * (1.0 - anchor_strength)
        displacement = (
            anchor_strength[:, None] * direct + smoothing_weight * average
        ) / np.maximum(denominator[:, None], 1e-12)
        # A semantic mask is a hard safety boundary.  It intentionally prevents
        # smoothing from leaking a contact-shell correction into loose garment
        # volume across a shared seam.
        displacement *= permitted[:, None]
    smoothing_limit = max(maximum_displacement - safety_displacement, 0.0)
    lengths = np.linalg.norm(displacement, axis=1)
    displacement *= np.minimum(
        1.0, smoothing_limit / np.maximum(lengths, 1e-12)
    )[:, None]

    intermediate = clothing + displacement
    final_indices, final_distances = _nearest_indices_chunked(intermediate, body)
    final_index = final_indices[:, 0]
    final_nearest = body[final_index]
    final_normals = body_normals[final_index]
    final_signed = np.sum((intermediate - final_nearest) * final_normals, axis=1)
    final_contact = (final_distances[:, 0] <= contact_distance) & permitted
    remaining = np.maximum(
        maximum_displacement - np.linalg.norm(displacement, axis=1), 0.0
    )
    final_error = clearances - final_signed
    if bidirectional:
        safety = np.clip(final_error, -safety_displacement, safety_displacement)
        safety = np.sign(safety) * np.minimum(np.abs(safety), remaining)
    else:
        safety = np.minimum(
            np.clip(final_error, 0.0, safety_displacement), remaining
        )
    safety *= final_contact
    safety_delta = final_normals * safety[:, None]
    fitted = intermediate + safety_delta
    total_displacement = fitted - clothing
    after_signed = final_signed + np.sum(safety_delta * final_normals, axis=1)
    metrics = {
        "clothingVertices": int(len(clothing)),
        "clothingTriangles": int(len(triangles)),
        "bodyVertices": int(len(body)),
        "contactVertices": int(np.count_nonzero(contact)),
        "correctedVertices": int(np.count_nonzero(anchors)),
        "pushedOutwardVertices": int(np.count_nonzero(contact & (correction > 1e-12))),
        "pulledInwardVertices": int(np.count_nonzero(contact & (correction < -1e-12))),
        "semanticMaskVertices": int(np.count_nonzero(permitted)),
        "bidirectional": bool(bidirectional),
        "approximatePenetratingBefore": int(np.count_nonzero(contact & (signed < 0.0))),
        "approximatePenetratingAfter": int(
            np.count_nonzero(final_contact & (after_signed < -1e-6))
        ),
        "maximumCorrectionMeters": float(
            np.max(np.linalg.norm(total_displacement, axis=1))
        ),
        "meanCorrectionMeters": float(
            np.mean(np.linalg.norm(total_displacement, axis=1))
        ),
        "contactDistanceMeters": float(contact_distance),
        "smoothingIterations": int(smoothing_iterations),
        "warning": (
            "Nearest-vertex normal penetration is an approximation. Validate the fitted garment "
            "in front/profile/three-quarter views and animated poses."
        ),
    }
    return ClothingFitResult(
        vertices=fitted,
        displacement=total_displacement,
        nearest_body_indices=nearest_index,
        metrics=metrics,
    )


def transfer_skinning_weights_nearest(
    target_vertices: Sequence[Sequence[float]] | np.ndarray,
    donor_vertices: Sequence[Sequence[float]] | np.ndarray,
    donor_weights: Sequence[Sequence[float]] | np.ndarray,
    donor_bone_indices: Sequence[Sequence[int]] | np.ndarray,
    *,
    neighbors: int = 4,
    maximum_influences: int = 4,
    maximum_distance: float = 0.12,
) -> SkinningWeightTransferResult:
    """Transfer nearby donor skin weights and flag loose regions for semantic mapping."""

    target = np.asarray(target_vertices, dtype=np.float64)
    donor = np.asarray(donor_vertices, dtype=np.float64)
    weights = np.asarray(donor_weights, dtype=np.float64)
    bone_indices = np.asarray(donor_bone_indices, dtype=np.int64)
    if target.ndim != 2 or target.shape[1] != 3 or len(target) < 1:
        raise ValueError("target vertices must be an [N, 3] point array")
    if donor.ndim != 2 or donor.shape[1] != 3 or len(donor) < 1:
        raise ValueError("donor vertices must be an [N, 3] point array")
    if weights.ndim != 2 or weights.shape[0] != len(donor):
        raise ValueError("donor weights must have one row per donor vertex")
    if bone_indices.shape != weights.shape:
        raise ValueError("donor bone indices must match donor weights")
    if not np.isfinite(target).all() or not np.isfinite(donor).all() or not np.isfinite(weights).all():
        raise ValueError("weight transfer input contains a non-finite value")
    if np.any(weights < 0.0) or np.any(bone_indices < 0):
        raise ValueError("donor weights and bone indices must be non-negative")
    if not 1 <= maximum_influences <= 8:
        raise ValueError("maximum_influences must stay inside 1..8")
    if not 0.001 <= maximum_distance <= 1.0:
        raise ValueError("maximum_distance must stay inside 0.001..1.0 meters")

    nearest_indices, nearest_distances = _nearest_indices_chunked(
        target, donor, neighbors=neighbors
    )
    output_weights = np.zeros((len(target), maximum_influences), dtype=np.float64)
    output_indices = np.zeros((len(target), maximum_influences), dtype=np.int64)
    spatial = 1.0 / np.maximum(nearest_distances, 1e-6) ** 2
    spatial /= np.maximum(spatial.sum(axis=1, keepdims=True), 1e-12)
    for target_index in range(len(target)):
        accumulated: dict[int, float] = {}
        for neighbor_column, donor_index in enumerate(nearest_indices[target_index]):
            spatial_weight = float(spatial[target_index, neighbor_column])
            for bone_index, bone_weight in zip(
                bone_indices[donor_index], weights[donor_index], strict=True
            ):
                value = spatial_weight * float(bone_weight)
                if value > 0.0:
                    key = int(bone_index)
                    accumulated[key] = accumulated.get(key, 0.0) + value
        selected = sorted(accumulated.items(), key=lambda item: item[1], reverse=True)[
            :maximum_influences
        ]
        total = sum(value for _bone, value in selected)
        if total <= 1e-12:
            raise ValueError(f"donor weights provide no influence for target vertex {target_index}")
        for column, (bone_index, value) in enumerate(selected):
            output_indices[target_index, column] = bone_index
            output_weights[target_index, column] = value / total

    nearest_distance = nearest_distances[:, 0]
    unresolved = nearest_distance > maximum_distance
    metrics = {
        "targetVertices": int(len(target)),
        "donorVertices": int(len(donor)),
        "neighbors": int(neighbors),
        "maximumInfluences": int(maximum_influences),
        "maximumDistanceMeters": float(maximum_distance),
        "unresolvedLooseVertices": int(np.count_nonzero(unresolved)),
        "nearestDistanceMeanMeters": float(np.mean(nearest_distance)),
        "nearestDistanceP95Meters": float(np.quantile(nearest_distance, 0.95)),
        "nearestDistanceMaximumMeters": float(np.max(nearest_distance)),
        "warning": (
            "Vertices beyond maximumDistanceMeters require PMX-to-Koikatu semantic bone mapping; "
            "do not accept nearest-body weights for loose skirts, sleeves, hair, or decorations."
        ),
    }
    return SkinningWeightTransferResult(
        weights=output_weights,
        bone_indices=output_indices,
        nearest_distance=nearest_distance,
        metrics=metrics,
    )


def geometry_bounds(points: Sequence[Sequence[float]] | np.ndarray) -> GeometryBounds:
    """Return strict axis-aligned bounds for a finite 3D point cloud."""
    vertices = np.asarray(points, dtype=np.float64)
    if vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 3:
        raise ValueError("geometry bounds require an [N, 3] point array")
    if not np.isfinite(vertices).all():
        raise ValueError("geometry bounds contain a non-finite value")
    lower = vertices.min(axis=0)
    upper = vertices.max(axis=0)
    dimensions = upper - lower
    if np.any(dimensions <= 1e-8):
        raise ValueError("geometry bounds have insufficient 3D extent")
    return GeometryBounds(
        lower=lower,
        upper=upper,
        center=(lower + upper) * 0.5,
        dimensions=dimensions,
    )


def transform_points(
    matrix: Sequence[Sequence[float]] | np.ndarray,
    points: Sequence[Sequence[float]] | np.ndarray,
) -> np.ndarray:
    transform = np.asarray(matrix, dtype=np.float64)
    vertices = np.asarray(points, dtype=np.float64)
    if transform.shape != (4, 4) or not np.isfinite(transform).all():
        raise ValueError("point transform must be a finite [4, 4] matrix")
    if vertices.ndim != 2 or vertices.shape[1] != 3 or not np.isfinite(vertices).all():
        raise ValueError("points must be a finite [N, 3] array")
    return (transform[:3, :3] @ vertices.T).T + transform[:3, 3]


def _translation_matrix(offset: Sequence[float] | np.ndarray) -> np.ndarray:
    values = np.asarray(offset, dtype=np.float64)
    if values.shape != (3,) or not np.isfinite(values).all():
        raise ValueError("translation offset must contain three finite values")
    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, 3] = values
    return matrix


def _foot_locked_vertical_matrix(source: GeometryBounds, target: GeometryBounds) -> np.ndarray:
    scale_z = float(target.dimensions[2] / source.dimensions[2])
    matrix = np.eye(4, dtype=np.float64)
    matrix[2, 2] = scale_z
    matrix[0, 3] = float(target.center[0] - source.center[0])
    matrix[1, 3] = float(target.center[1] - source.center[1])
    matrix[2, 3] = float(target.lower[2] - scale_z * source.lower[2])
    return matrix


def _uniform_bounds_matrix(source: GeometryBounds, target: GeometryBounds) -> np.ndarray:
    ratios = target.dimensions / source.dimensions
    scale = float(np.median(ratios))
    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, :3] *= scale
    matrix[:3, 3] = target.center - scale * source.center
    return matrix


def _bounds_error(points: np.ndarray, target: GeometryBounds) -> float:
    candidate = geometry_bounds(points)
    extent = np.maximum(target.dimensions, 1e-8)
    residual = np.concatenate(
        ((candidate.lower - target.lower) / extent, (candidate.upper - target.upper) / extent)
    )
    return float(np.sqrt(np.mean(residual * residual)))


def solve_hair_to_head_top(
    runtime_face: Sequence[Sequence[float]] | np.ndarray,
    runtime_hair: Sequence[Sequence[float]] | np.ndarray,
    target_face: Sequence[Sequence[float]] | np.ndarray,
    target_hair: Sequence[Sequence[float]] | np.ndarray,
    *,
    face_matrix: Sequence[Sequence[float]] | np.ndarray | None = None,
    allow_scale: bool = True,
    top_quantile: float = 0.995,
    preserve_depth: bool = True,
) -> HairHeadTopSolution:
    """Place hair independently from a locked face using the source crown gap.

    The face transform must be translation-only. Hair keeps its own transform:
    its robust top is placed at the target hair-to-face top clearance, its
    lateral center reproduces the target hair-to-face offset, and accepted
    profile depth can remain fixed. This deliberately does not make face and
    hair one rigid bundle.
    """
    if not 0.9 <= top_quantile <= 1.0 or not math.isfinite(top_quantile):
        raise ValueError("top_quantile must stay inside 0.9..1")
    runtime_face_points = np.asarray(runtime_face, dtype=np.float64)
    runtime_hair_points = np.asarray(runtime_hair, dtype=np.float64)
    target_face_points = np.asarray(target_face, dtype=np.float64)
    target_hair_points = np.asarray(target_hair, dtype=np.float64)
    bounds = {
        "runtimeFace": geometry_bounds(runtime_face_points),
        "runtimeHair": geometry_bounds(runtime_hair_points),
        "targetFace": geometry_bounds(target_face_points),
        "targetHair": geometry_bounds(target_hair_points),
    }
    locked_face_matrix = (
        np.eye(4, dtype=np.float64)
        if face_matrix is None
        else np.asarray(face_matrix, dtype=np.float64)
    )
    if locked_face_matrix.shape != (4, 4) or not np.isfinite(locked_face_matrix).all():
        raise ValueError("face_matrix must be a finite [4, 4] matrix")
    if not np.allclose(locked_face_matrix[:3, :3], np.eye(3), atol=1e-9):
        raise ValueError("the accepted face matrix must be translation-only")
    corrected_face = transform_points(locked_face_matrix, runtime_face_points)

    runtime_face_top = float(np.quantile(corrected_face[:, 2], top_quantile))
    runtime_hair_top = float(np.quantile(runtime_hair_points[:, 2], top_quantile))
    target_face_top = float(np.quantile(target_face_points[:, 2], top_quantile))
    target_hair_top = float(np.quantile(target_hair_points[:, 2], top_quantile))
    target_top_clearance = target_hair_top - target_face_top
    desired_hair_top = runtime_face_top + target_top_clearance

    if allow_scale:
        ratios = bounds["targetHair"].dimensions / bounds["runtimeHair"].dimensions
        scale = float(np.median(ratios))
    else:
        scale = 1.0
    if not math.isfinite(scale) or not 0.5 <= scale <= 2.0:
        raise ValueError("hair scale must stay inside 0.5..2")

    runtime_face_center = corrected_face.mean(axis=0)
    runtime_hair_center = runtime_hair_points.mean(axis=0)
    target_face_center = target_face_points.mean(axis=0)
    target_hair_center = target_hair_points.mean(axis=0)
    desired_hair_center_x = runtime_face_center[0] + (
        target_hair_center[0] - target_face_center[0]
    )
    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, :3] *= scale
    matrix[0, 3] = desired_hair_center_x - scale * runtime_hair_center[0]
    matrix[2, 3] = desired_hair_top - scale * runtime_hair_top
    if preserve_depth:
        matrix[1, 3] = runtime_hair_center[1] - scale * runtime_hair_center[1]
    else:
        desired_hair_center_y = runtime_face_center[1] + (
            target_hair_center[1] - target_face_center[1]
        )
        matrix[1, 3] = desired_hair_center_y - scale * runtime_hair_center[1]

    corrected_hair = transform_points(matrix, runtime_hair_points)
    corrected_hair_top = float(np.quantile(corrected_hair[:, 2], top_quantile))
    corrected_clearance = corrected_hair_top - runtime_face_top
    clearance_error = abs(corrected_clearance - target_top_clearance)
    lateral_error = abs(
        (corrected_hair.mean(axis=0)[0] - runtime_face_center[0])
        - (target_hair_center[0] - target_face_center[0])
    )
    score = float(np.hypot(clearance_error, lateral_error))
    return HairHeadTopSolution(
        hair_matrix=matrix,
        face_matrix=locked_face_matrix.copy(),
        face_shape_locked=True,
        scale=scale,
        score=score,
        metrics={
            "topQuantile": top_quantile,
            "preserveDepth": preserve_depth,
            "runtimeFaceTopMeters": runtime_face_top,
            "runtimeHairTopMeters": runtime_hair_top,
            "targetFaceTopMeters": target_face_top,
            "targetHairTopMeters": target_hair_top,
            "targetTopClearanceMeters": target_top_clearance,
            "correctedTopClearanceMeters": corrected_clearance,
            "hairTranslationMeters": matrix[:3, 3].tolist(),
            "hairScale": scale,
            "clearanceErrorMeters": clearance_error,
            "lateralErrorMeters": lateral_error,
            "faceLinearTransform": locked_face_matrix[:3, :3].tolist(),
        },
    )


def solve_frozen_head_body_relationship(
    runtime_body: Sequence[Sequence[float]] | np.ndarray,
    runtime_face: Sequence[Sequence[float]] | np.ndarray,
    runtime_hair: Sequence[Sequence[float]] | np.ndarray,
    target_body: Sequence[Sequence[float]] | np.ndarray,
    target_face: Sequence[Sequence[float]] | np.ndarray,
    target_hair: Sequence[Sequence[float]] | np.ndarray,
    *,
    runtime_neck_anchor: Sequence[float],
    runtime_head_anchor: Sequence[float],
    strategy: str,
    face_weight: float = 4.0,
    minimum_neck_scale: float = 0.5,
) -> FrozenHeadBodySolution:
    """Preserve the complete face/hair bundle while changing only its support body.

    ``neck_length_compress`` shortens the neck segment and translates every
    point above the head anchor as one rigid bundle. ``body_height_compress``
    compresses the body from the feet to the head anchor and applies only the
    resulting head-anchor translation to face and hair. Neither strategy scales,
    rotates, or independently repositions the face.
    """
    allowed = {"neck_length_compress", "body_height_compress"}
    if strategy not in allowed:
        raise ValueError("strategy must be neck_length_compress or body_height_compress")
    if not math.isfinite(face_weight) or face_weight <= 0.0:
        raise ValueError("face_weight must be positive and finite")
    if not math.isfinite(minimum_neck_scale) or not 0.1 <= minimum_neck_scale <= 1.0:
        raise ValueError("minimum_neck_scale must stay inside 0.1..1")

    runtime = {
        "body": np.asarray(runtime_body, dtype=np.float64),
        "face": np.asarray(runtime_face, dtype=np.float64),
        "hair": np.asarray(runtime_hair, dtype=np.float64),
    }
    target = {
        "body": np.asarray(target_body, dtype=np.float64),
        "face": np.asarray(target_face, dtype=np.float64),
        "hair": np.asarray(target_hair, dtype=np.float64),
    }
    runtime_bounds = {key: geometry_bounds(value) for key, value in runtime.items()}
    target_bounds = {key: geometry_bounds(value) for key, value in target.items()}
    neck_anchor = np.asarray(runtime_neck_anchor, dtype=np.float64)
    head_anchor = np.asarray(runtime_head_anchor, dtype=np.float64)
    if neck_anchor.shape != (3,) or head_anchor.shape != (3,):
        raise ValueError("neck and head anchors must contain three values")
    if not np.isfinite(neck_anchor).all() or not np.isfinite(head_anchor).all():
        raise ValueError("neck and head anchors must be finite")
    neck_length = float(head_anchor[2] - neck_anchor[2])
    if neck_length <= 1e-5:
        raise ValueError("head anchor must be vertically above the neck anchor")

    face_delta = float(target_bounds["face"].lower[2] - runtime_bounds["face"].lower[2])
    hair_delta = float(target_bounds["hair"].center[2] - runtime_bounds["hair"].center[2])
    requested_head_delta = (face_weight * face_delta + hair_delta) / (face_weight + 1.0)
    body_vertices = runtime["body"].copy()

    if strategy == "neck_length_compress":
        requested_neck_scale = 1.0 + requested_head_delta / neck_length
        neck_scale = float(np.clip(requested_neck_scale, minimum_neck_scale, 1.5))
        head_delta = (neck_scale - 1.0) * neck_length
        lower = body_vertices[:, 2] <= neck_anchor[2]
        upper = body_vertices[:, 2] >= head_anchor[2]
        middle = ~(lower | upper)
        body_vertices[middle, 2] = neck_anchor[2] + neck_scale * (
            body_vertices[middle, 2] - neck_anchor[2]
        )
        body_vertices[upper, 2] += head_delta
        body_scale = 1.0
        body_warp = "piecewise neck segment; torso and head bundle rigid"
    else:
        body_scale = float(target_bounds["body"].dimensions[2] / runtime_bounds["body"].dimensions[2])
        body_scale = float(np.clip(body_scale, 0.5, 1.5))
        foot_z = float(runtime_bounds["body"].lower[2])
        body_vertices[:, 2] = foot_z + body_scale * (body_vertices[:, 2] - foot_z)
        head_delta = (body_scale - 1.0) * (head_anchor[2] - foot_z)
        neck_scale = 1.0
        requested_neck_scale = 1.0
        body_warp = "foot-locked vertical body compression; head bundle rigid"

    head_offset = np.asarray((0.0, 0.0, head_delta), dtype=np.float64)
    face_matrix = _translation_matrix(head_offset)
    hair_matrix = _translation_matrix(head_offset)
    corrected_face = transform_points(face_matrix, runtime["face"])
    corrected_hair = transform_points(hair_matrix, runtime["hair"])
    errors = {
        "body": _bounds_error(body_vertices, target_bounds["body"]),
        "face": _bounds_error(corrected_face, target_bounds["face"]),
        "hair": _bounds_error(corrected_hair, target_bounds["hair"]),
    }
    score = float(
        (face_weight * errors["face"] + errors["body"] + errors["hair"])
        / (face_weight + 2.0)
    )
    return FrozenHeadBodySolution(
        strategy=strategy,
        body_vertices=body_vertices,
        face_matrix=face_matrix,
        hair_matrix=hair_matrix,
        face_shape_locked=True,
        score=score,
        metrics={
            "boundsError": errors,
            "requestedHeadTranslationMeters": requested_head_delta,
            "appliedHeadTranslationMeters": head_delta,
            "faceRequestedTranslationMeters": face_delta,
            "hairRequestedTranslationMeters": hair_delta,
            "neckLengthMeters": neck_length,
            "requestedNeckScale": requested_neck_scale,
            "neckScale": neck_scale,
            "bodyVerticalScale": body_scale,
            "bodyWarp": body_warp,
            "faceLinearTransform": face_matrix[:3, :3].tolist(),
            "hairLinearTransform": hair_matrix[:3, :3].tolist(),
        },
    )


def solve_head_body_hair_relationships(
    runtime_body: Sequence[Sequence[float]] | np.ndarray,
    runtime_face: Sequence[Sequence[float]] | np.ndarray,
    runtime_hair: Sequence[Sequence[float]] | np.ndarray,
    target_body: Sequence[Sequence[float]] | np.ndarray,
    target_face: Sequence[Sequence[float]] | np.ndarray,
    target_hair: Sequence[Sequence[float]] | np.ndarray,
    *,
    runtime_head_anchor: Sequence[float],
    target_head_anchor: Sequence[float],
    strategy: str,
    face_weight: float = 4.0,
) -> HeadBodyHairSolution:
    """Solve absolute body/face/hair relationships without re-sculpting the face.

    The native 52-value face solution is treated as immutable.  Strategies may
    translate it vertically, but never change its rotation, scale, or proportions.
    Hair is then positioned from the corrected face/head frame instead of from the
    body bounds.  Body alignment is deliberately lower priority.
    """
    allowed = {"face_anchor_first", "head_body_first", "source_proportion"}
    if strategy not in allowed:
        raise ValueError("strategy must be face_anchor_first, head_body_first, or source_proportion")
    if not math.isfinite(face_weight) or face_weight <= 0.0:
        raise ValueError("face_weight must be positive and finite")

    runtime = {
        "body": np.asarray(runtime_body, dtype=np.float64),
        "face": np.asarray(runtime_face, dtype=np.float64),
        "hair": np.asarray(runtime_hair, dtype=np.float64),
    }
    target = {
        "body": np.asarray(target_body, dtype=np.float64),
        "face": np.asarray(target_face, dtype=np.float64),
        "hair": np.asarray(target_hair, dtype=np.float64),
    }
    runtime_bounds = {key: geometry_bounds(value) for key, value in runtime.items()}
    target_bounds = {key: geometry_bounds(value) for key, value in target.items()}
    runtime_anchor = np.asarray(runtime_head_anchor, dtype=np.float64)
    target_anchor = np.asarray(target_head_anchor, dtype=np.float64)
    if runtime_anchor.shape != (3,) or target_anchor.shape != (3,):
        raise ValueError("head anchors must contain three values")
    if not np.isfinite(runtime_anchor).all() or not np.isfinite(target_anchor).all():
        raise ValueError("head anchors must be finite")

    # Lock the already optimized face morphology.  Only the vertical world-space
    # offset is corrected; this specifically protects the correct profile/depth.
    face_offset = np.zeros(3, dtype=np.float64)
    if strategy == "face_anchor_first":
        # The lower face/chin is the stable semantic attachment to the neck.  It
        # remains meaningful when the two games expose different amounts of scalp.
        face_offset[2] = target_bounds["face"].lower[2] - runtime_bounds["face"].lower[2]
        face_vertical_anchor = "lower_face_chin"
    else:
        face_offset[2] = target_bounds["face"].center[2] - runtime_bounds["face"].center[2]
        face_vertical_anchor = "head_body_bounds_center"
    face_matrix = _translation_matrix(face_offset)
    corrected_face_center = transform_points(face_matrix, runtime["face"]).mean(axis=0)
    target_face_centroid = target["face"].mean(axis=0)

    if strategy == "face_anchor_first":
        # The face establishes the head frame.  Preserve body size and align only
        # its centerline/feet, since body geometry has lower priority.
        body_offset = target_bounds["body"].center - runtime_bounds["body"].center
        body_offset[2] = target_bounds["body"].lower[2] - runtime_bounds["body"].lower[2]
        body_matrix = _translation_matrix(body_offset)
    elif strategy == "head_body_first":
        # Establish the body height and head anchor first.  The locked face then
        # receives only its vertical residual, never a shape-changing scale.
        body_matrix = _foot_locked_vertical_matrix(
            runtime_bounds["body"], target_bounds["body"]
        )
    else:
        # Compatibility strategy: direct source-proportion matching, but still
        # keep the face locked.  Uniform body/hair scale preserves proportions.
        body_matrix = _uniform_bounds_matrix(runtime_bounds["body"], target_bounds["body"])

    # Hair placement is expressed in the target face frame.  Once the locked face
    # is corrected, reproducing target (hair centroid - face centroid) provides a
    # stable attachment that cannot drift when the body solver changes.
    runtime_hair_centroid = runtime["hair"].mean(axis=0)
    target_hair_offset_from_face = target["hair"].mean(axis=0) - target_face_centroid
    desired_hair_centroid = corrected_face_center + target_hair_offset_from_face
    hair_offset = desired_hair_centroid - runtime_hair_centroid
    # A profile that has already passed visual validation is a stronger depth
    # constraint than cross-game centroid Y (whose forward-axis contract may
    # differ).  Keep depth fixed and solve the visible front-view X/Z relation.
    hair_offset[1] = 0.0
    hair_matrix = _translation_matrix(hair_offset)
    if strategy == "source_proportion":
        direct = _uniform_bounds_matrix(runtime_bounds["hair"], target_bounds["hair"])
        direct_correction = desired_hair_centroid - transform_points(
            direct, runtime["hair"]
        ).mean(axis=0)
        direct_correction[1] = 0.0
        direct[:3, 3] += direct_correction
        hair_matrix = direct

    transformed = {
        "body": transform_points(body_matrix, runtime["body"]),
        "face": transform_points(face_matrix, runtime["face"]),
        "hair": transform_points(hair_matrix, runtime["hair"]),
    }
    errors = {
        key: _bounds_error(transformed[key], target_bounds[key])
        for key in ("body", "face", "hair")
    }
    transformed_anchor = transform_points(body_matrix, runtime_anchor.reshape(1, 3))[0]
    anchor_error = float(np.linalg.norm(transformed_anchor - target_anchor))
    relation_runtime = transformed["face"].mean(axis=0) - transformed["body"].mean(axis=0)
    relation_target = target["face"].mean(axis=0) - target["body"].mean(axis=0)
    relation_error = float(np.linalg.norm(relation_runtime - relation_target))
    score = float(
        (face_weight * errors["face"] + errors["body"] + errors["hair"])
        / (face_weight + 2.0)
        + relation_error
    )
    return HeadBodyHairSolution(
        strategy=strategy,
        body_matrix=body_matrix,
        face_matrix=face_matrix,
        hair_matrix=hair_matrix,
        face_shape_locked=True,
        score=score,
        metrics={
            "boundsError": errors,
            "headAnchorErrorMeters": anchor_error,
            "headBodyRelationErrorMeters": relation_error,
            "runtimeHeadAnchor": runtime_anchor.tolist(),
            "targetHeadAnchor": target_anchor.tolist(),
            "faceTranslationMeters": face_matrix[:3, 3].tolist(),
            "faceVerticalAnchor": face_vertical_anchor,
            "bodyVerticalScale": float(body_matrix[2, 2]),
            "hairTranslationMeters": hair_matrix[:3, 3].tolist(),
        },
    )


def fit_similarity_transform(
    source: Sequence[Sequence[float]] | np.ndarray,
    target: Sequence[Sequence[float]] | np.ndarray,
    *,
    allow_scale: bool = True,
) -> SimilarityTransform:
    """Fit a proper 3D rigid/similarity transform from paired landmarks."""
    source_points = np.asarray(source, dtype=np.float64)
    target_points = np.asarray(target, dtype=np.float64)
    if source_points.shape != target_points.shape or source_points.ndim != 2:
        raise ValueError("source and target landmarks must have the same [N, 3] shape")
    if source_points.shape[1] != 3 or len(source_points) < 3:
        raise ValueError("hair attachment fitting requires at least three paired 3D landmarks")
    if not np.isfinite(source_points).all() or not np.isfinite(target_points).all():
        raise ValueError("hair attachment landmarks contain a non-finite value")

    source_center = source_points.mean(axis=0)
    target_center = target_points.mean(axis=0)
    source_centered = source_points - source_center
    target_centered = target_points - target_center
    if np.linalg.matrix_rank(source_centered, tol=1e-9) < 2:
        raise ValueError("source landmarks must not be collinear")

    covariance = target_centered.T @ source_centered / len(source_points)
    left, singular_values, right_transpose = np.linalg.svd(covariance)
    signs = np.ones(3, dtype=np.float64)
    if np.linalg.det(left @ right_transpose) < 0.0:
        signs[-1] = -1.0
    rotation = left @ np.diag(signs) @ right_transpose
    source_variance = float(np.mean(np.sum(source_centered * source_centered, axis=1)))
    if source_variance <= 1e-12:
        raise ValueError("source landmarks have insufficient spatial extent")
    scale = (
        float(np.dot(singular_values, signs) / source_variance)
        if allow_scale
        else 1.0
    )
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("fitted hair attachment scale is not positive and finite")
    translation = target_center - scale * (rotation @ source_center)
    fitted = (scale * (rotation @ source_points.T)).T + translation
    residuals = np.linalg.norm(fitted - target_points, axis=1)
    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, :3] = scale * rotation
    matrix[:3, 3] = translation
    return SimilarityTransform(
        scale=scale,
        rotation=rotation,
        translation=translation,
        matrix=matrix,
        residuals=residuals,
        rmse=float(np.sqrt(np.mean(residuals * residuals))),
        maximum_error=float(np.max(residuals)),
    )


def resolved_accessory_runtime_id(
    document: dict[str, Any],
    *,
    slot: int,
    expected_type: int,
    expected_parent_key: str,
) -> int:
    """Return the Sideloader-resolved runtime ID for the guarded accessory."""
    if not bool(document.get("accessoryAvailable", False)):
        raise ValueError("the guarded accessory is not available in Maker")
    if int(document.get("accessorySlot", -1)) != int(slot):
        raise ValueError("the active Maker accessory slot does not match")
    if int(document.get("accessoryType", -1)) != int(expected_type):
        raise ValueError("the active Maker accessory type does not match")
    if str(document.get("accessoryParentKey", "")) != str(expected_parent_key):
        raise ValueError("the active Maker accessory parent does not match")
    runtime_id = int(document.get("accessoryId", -1))
    if runtime_id < 0:
        raise ValueError("Maker did not publish a resolved accessory ID")
    return runtime_id


def _normalized_quaternion_xyzw(values: Sequence[float]) -> np.ndarray:
    quaternion = np.asarray(values, dtype=np.float64)
    if quaternion.shape != (4,) or not np.isfinite(quaternion).all():
        raise ValueError("accessory rotation quaternion must contain four finite XYZW values")
    magnitude = float(np.linalg.norm(quaternion))
    if magnitude <= 0.5:
        raise ValueError("accessory rotation quaternion has insufficient magnitude")
    return quaternion / magnitude


def _rotation_matrix_to_quaternion_xyzw(rotation: np.ndarray) -> np.ndarray:
    matrix = np.asarray(rotation, dtype=np.float64)
    if matrix.shape != (3, 3):
        raise ValueError("rotation matrix must have shape [3, 3]")
    trace = float(np.trace(matrix))
    if trace > 0.0:
        factor = math.sqrt(trace + 1.0) * 2.0
        quaternion = np.asarray(
            (
                (matrix[2, 1] - matrix[1, 2]) / factor,
                (matrix[0, 2] - matrix[2, 0]) / factor,
                (matrix[1, 0] - matrix[0, 1]) / factor,
                0.25 * factor,
            )
        )
    else:
        axis = int(np.argmax(np.diag(matrix)))
        if axis == 0:
            factor = math.sqrt(1.0 + matrix[0, 0] - matrix[1, 1] - matrix[2, 2]) * 2.0
            quaternion = np.asarray(
                (
                    0.25 * factor,
                    (matrix[0, 1] + matrix[1, 0]) / factor,
                    (matrix[0, 2] + matrix[2, 0]) / factor,
                    (matrix[2, 1] - matrix[1, 2]) / factor,
                )
            )
        elif axis == 1:
            factor = math.sqrt(1.0 + matrix[1, 1] - matrix[0, 0] - matrix[2, 2]) * 2.0
            quaternion = np.asarray(
                (
                    (matrix[0, 1] + matrix[1, 0]) / factor,
                    0.25 * factor,
                    (matrix[1, 2] + matrix[2, 1]) / factor,
                    (matrix[0, 2] - matrix[2, 0]) / factor,
                )
            )
        else:
            factor = math.sqrt(1.0 + matrix[2, 2] - matrix[0, 0] - matrix[1, 1]) * 2.0
            quaternion = np.asarray(
                (
                    (matrix[0, 2] + matrix[2, 0]) / factor,
                    (matrix[1, 2] + matrix[2, 1]) / factor,
                    0.25 * factor,
                    (matrix[1, 0] - matrix[0, 1]) / factor,
                )
            )
    return _normalized_quaternion_xyzw(quaternion)


def _quaternion_xyzw_to_rotation_matrix(values: Sequence[float]) -> np.ndarray:
    x, y, z, w = _normalized_quaternion_xyzw(values)
    return np.asarray(
        (
            (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)),
            (2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)),
            (2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)),
        ),
        dtype=np.float64,
    )


def blender_matrix_to_maker_accessory(
    matrix: Sequence[Sequence[float]] | np.ndarray,
    *,
    maker_units_per_meter: float = 100.0,
) -> dict[str, list[float]]:
    """Convert a Blender-space TRS delta into Unity/Maker local values."""
    blender_matrix = np.asarray(matrix, dtype=np.float64)
    if blender_matrix.shape != (4, 4) or not np.isfinite(blender_matrix).all():
        raise ValueError("hair calibration matrix must be a finite [4, 4] matrix")
    if not math.isfinite(maker_units_per_meter) or not 1.0 <= maker_units_per_meter <= 10000.0:
        raise ValueError("maker_units_per_meter must stay inside 1..10000")
    basis = np.eye(4, dtype=np.float64)
    basis[:3, :3] = UNITY_TO_BLENDER_BASIS
    unity_matrix = basis.T @ blender_matrix @ basis
    linear = unity_matrix[:3, :3]
    scale = np.linalg.norm(linear, axis=0)
    if np.any(scale <= 1e-8):
        raise ValueError("hair calibration scale must stay positive")
    rotation = linear / scale[None, :]
    if np.linalg.det(rotation) < 0.0:
        raise ValueError("hair calibration does not support mirrored transforms")
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-5):
        raise ValueError("hair calibration matrix contains unsupported shear")
    return {
        "position": (unity_matrix[:3, 3] * maker_units_per_meter).tolist(),
        "rotationQuaternion": _rotation_matrix_to_quaternion_xyzw(rotation).tolist(),
        "scale": scale.tolist(),
    }


def maker_accessory_to_blender_matrix(
    position: Sequence[float],
    rotation_quaternion: Sequence[float],
    scale: Sequence[float],
    *,
    maker_units_per_meter: float = 100.0,
) -> np.ndarray:
    """Convert Unity/Maker local values into a Blender-space TRS delta."""
    translation = np.asarray(position, dtype=np.float64)
    scale_values = np.asarray(scale, dtype=np.float64)
    if translation.shape != (3,) or scale_values.shape != (3,):
        raise ValueError("accessory position and scale must contain three values")
    if not np.isfinite(translation).all() or not np.isfinite(scale_values).all():
        raise ValueError("accessory position and scale must be finite")
    if np.any(scale_values <= 0.0):
        raise ValueError("accessory scale must stay positive")
    if not math.isfinite(maker_units_per_meter) or not 1.0 <= maker_units_per_meter <= 10000.0:
        raise ValueError("maker_units_per_meter must stay inside 1..10000")
    unity_matrix = np.eye(4, dtype=np.float64)
    unity_matrix[:3, :3] = _quaternion_xyzw_to_rotation_matrix(rotation_quaternion) @ np.diag(
        scale_values
    )
    unity_matrix[:3, 3] = translation / maker_units_per_meter
    basis = np.eye(4, dtype=np.float64)
    basis[:3, :3] = UNITY_TO_BLENDER_BASIS
    return basis @ unity_matrix @ basis.T


def compose_hair_calibration_matrix(
    preview_delta: Sequence[Sequence[float]] | np.ndarray,
    capture_accessory: Sequence[Sequence[float]] | np.ndarray,
) -> np.ndarray:
    """Compose a blue-runtime-preview correction with the captured Maker transform.

    The Blender calibration root moves the already captured runtime mesh onto the
    fixed source hair.  Therefore its delta has the same direction as the Maker
    correction and is applied after the accessory transform stored at capture time.
    """
    preview = np.asarray(preview_delta, dtype=np.float64)
    captured = np.asarray(capture_accessory, dtype=np.float64)
    for name, matrix in (("preview delta", preview), ("capture accessory", captured)):
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise ValueError(f"hair calibration {name} must be a finite [4, 4] matrix")
        if not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-8):
            raise ValueError(f"hair calibration {name} must be affine")
    return preview @ captured


def solve_repeated_accessory_correction(
    desired_world_delta: Sequence[Sequence[float]] | np.ndarray,
    baseline_correction: Sequence[Sequence[float]] | np.ndarray,
    *,
    repeat_count: int = 2,
) -> np.ndarray:
    """Invert a Maker accessory correction that is evaluated repeatedly.

    Some accessory prefabs expose one ``addMove`` correction in two nested
    ``N_move`` transforms.  Writing a scale of ``s`` therefore scales the
    rendered mesh by ``s ** 2``.  For a translation plus uniform-scale world
    delta, solve the single stored TRS matrix whose repeated composition is
    exactly ``desired_world_delta @ baseline_correction ** repeat_count``.

    The accepted rotation is preserved.  This is intentional for a hair asset
    whose source and runtime orientation already match and only its head-local
    scale/position require correction.
    """
    if repeat_count < 1 or repeat_count > 8:
        raise ValueError("repeat_count must stay inside 1..8")
    desired = np.asarray(desired_world_delta, dtype=np.float64)
    baseline = np.asarray(baseline_correction, dtype=np.float64)
    for label, matrix in (("desired world delta", desired), ("baseline correction", baseline)):
        if matrix.shape != (4, 4) or not np.isfinite(matrix).all():
            raise ValueError(f"{label} must be a finite [4, 4] matrix")
        if not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-8):
            raise ValueError(f"{label} must be affine")

    desired_linear = desired[:3, :3]
    desired_scale = float(np.trace(desired_linear) / 3.0)
    if desired_scale <= 0.0 or not np.allclose(
        desired_linear, np.eye(3) * desired_scale, atol=1e-7
    ):
        raise ValueError("desired world delta must use translation and positive uniform scale")

    baseline_linear = baseline[:3, :3]
    baseline_scales = np.linalg.norm(baseline_linear, axis=0)
    baseline_scale = float(np.mean(baseline_scales))
    if baseline_scale <= 0.0 or not np.allclose(
        baseline_scales, baseline_scale, rtol=1e-6, atol=1e-8
    ):
        raise ValueError("baseline correction must use positive uniform scale")
    rotation = baseline_linear / baseline_scale
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6):
        raise ValueError("baseline correction contains unsupported shear")

    target_total = desired @ np.linalg.matrix_power(baseline, repeat_count)
    corrected_scale = baseline_scale * desired_scale ** (1.0 / repeat_count)
    corrected_linear = corrected_scale * rotation
    translation_series = np.zeros((3, 3), dtype=np.float64)
    term = np.eye(3, dtype=np.float64)
    for _index in range(repeat_count):
        translation_series += term
        term = term @ corrected_linear
    try:
        corrected_translation = np.linalg.solve(
            translation_series, target_total[:3, 3]
        )
    except np.linalg.LinAlgError as exception:
        raise ValueError("repeated accessory translation system is singular") from exception

    corrected = np.eye(4, dtype=np.float64)
    corrected[:3, :3] = corrected_linear
    corrected[:3, 3] = corrected_translation
    repeated = np.linalg.matrix_power(corrected, repeat_count)
    if not np.allclose(repeated, target_total, rtol=1e-7, atol=1e-8):
        raise RuntimeError("repeated accessory correction inverse did not converge")
    return corrected


def affine_matrix_from_flat_property(values: object) -> np.ndarray | None:
    """Read a 4x4 matrix from Blender-compatible flat property storage."""
    if values is None:
        return None
    try:
        matrix = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if matrix.shape != (16,) or not np.isfinite(matrix).all():
        return None
    return matrix.reshape(4, 4).copy()


def canonical_face_observation_masks(
    vertices: np.ndarray,
    *,
    front_depth_fraction: float = 0.64,
) -> FaceObservationMasks:
    """Select one canonical side of a symmetric face response mesh."""
    points = np.asarray(vertices, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) < 3:
        raise ValueError("face observation requires an [N, 3] vertex array")
    if not np.isfinite(points).all():
        raise ValueError("face observation vertices contain a non-finite value")
    if not 0.0 < front_depth_fraction <= 1.0:
        raise ValueError("front_depth_fraction must be inside (0, 1]")

    lower = points.min(axis=0)
    upper = points.max(axis=0)
    width = max(float(upper[0] - lower[0]), 1e-8)
    depth = max(float(upper[1] - lower[1]), 1e-8)
    center_x = float((lower[0] + upper[0]) * 0.5)
    center_tolerance = max(width * 1e-5, 1e-8)
    front_depth_cutoff = float(lower[1] + depth * front_depth_fraction)
    half = points[:, 0] >= center_x - center_tolerance
    front = points[:, 1] <= front_depth_cutoff
    front_half = half & front
    if int(np.count_nonzero(front_half)) < 3:
        raise ValueError("canonical face observation contains too few vertices")
    return FaceObservationMasks(
        half=half,
        front=front,
        front_half=front_half,
        center_x=center_x,
        front_depth_cutoff=front_depth_cutoff,
    )


def measure_face_organs(
    face_vertices: Sequence[Sequence[float]] | np.ndarray,
    eye_negative_vertices: Sequence[Sequence[float]] | np.ndarray,
    eye_positive_vertices: Sequence[Sequence[float]] | np.ndarray,
    *,
    mouth_vertices: Sequence[Sequence[float]] | np.ndarray | None = None,
    iris_negative_vertices: Sequence[Sequence[float]] | np.ndarray | None = None,
    iris_positive_vertices: Sequence[Sequence[float]] | np.ndarray | None = None,
    lateral_axis: int = 0,
    depth_axis: int = 1,
    up_axis: int = 2,
    front_sign: int = -1,
) -> FaceOrganMeasurements:
    """Measure anime face organs without letting the head shell dominate the score.

    Eye aperture and iris geometry are observed directly.  Nose and mouth depth are
    measured relative to the eye plane, which makes the result translation invariant
    and exposes the flattened-profile failure that a whole-face RMS tends to hide.
    """

    axes = (int(lateral_axis), int(depth_axis), int(up_axis))
    if sorted(axes) != [0, 1, 2]:
        raise ValueError("lateral, depth, and up axes must be a permutation of 0, 1, 2")
    if front_sign not in (-1, 1):
        raise ValueError("front_sign must be -1 or 1")

    def points(values: Sequence[Sequence[float]] | np.ndarray, label: str) -> np.ndarray:
        result = np.asarray(values, dtype=np.float64)
        if result.ndim != 2 or result.shape[1] != 3 or len(result) < 3:
            raise ValueError(f"{label} must be an [N, 3] array with at least three points")
        if not np.isfinite(result).all():
            raise ValueError(f"{label} contains a non-finite value")
        return result

    face = points(face_vertices, "face vertices")
    eye_negative = points(eye_negative_vertices, "negative eye vertices")
    eye_positive = points(eye_positive_vertices, "positive eye vertices")
    mouth = points(mouth_vertices, "mouth vertices") if mouth_vertices is not None else None
    iris_negative = (
        points(iris_negative_vertices, "negative iris vertices")
        if iris_negative_vertices is not None
        else None
    )
    iris_positive = (
        points(iris_positive_vertices, "positive iris vertices")
        if iris_positive_vertices is not None
        else None
    )
    if (iris_negative is None) != (iris_positive is None):
        raise ValueError("both iris sides must be supplied together")

    lower = np.quantile(face, 0.01, axis=0)
    upper = np.quantile(face, 0.99, axis=0)
    dimensions = upper - lower
    face_height = max(float(dimensions[up_axis]), 1e-8)
    face_width = max(float(dimensions[lateral_axis]), 1e-8)
    face_depth = max(float(dimensions[depth_axis]), 1e-8)

    def region(values: np.ndarray, prefix: str) -> dict[str, float]:
        low = np.quantile(values, 0.01, axis=0)
        high = np.quantile(values, 0.99, axis=0)
        return {
            f"{prefix}_center_lateral": float(np.median(values[:, lateral_axis])),
            f"{prefix}_center_up": float(np.median(values[:, up_axis])),
            f"{prefix}_center_front": float(np.median(front_sign * values[:, depth_axis])),
            f"{prefix}_width": float(high[lateral_axis] - low[lateral_axis]),
            f"{prefix}_height": float(high[up_axis] - low[up_axis]),
        }

    values: dict[str, float] = {
        "face_width": face_width,
        "face_height": face_height,
        "face_depth": face_depth,
    }
    values.update(region(eye_negative, "eye_negative"))
    values.update(region(eye_positive, "eye_positive"))
    eye_up = (values["eye_negative_center_up"] + values["eye_positive_center_up"]) * 0.5
    eye_front = (
        values["eye_negative_center_front"] + values["eye_positive_center_front"]
    ) * 0.5
    values["eye_spacing"] = abs(
        values["eye_positive_center_lateral"] - values["eye_negative_center_lateral"]
    )

    if iris_negative is not None and iris_positive is not None:
        values.update(region(iris_negative, "iris_negative"))
        values.update(region(iris_positive, "iris_positive"))
        values["iris_spacing"] = abs(
            values["iris_positive_center_lateral"]
            - values["iris_negative_center_lateral"]
        )

    center_lateral = float(np.median(face[:, lateral_axis]))
    central = np.abs(face[:, lateral_axis] - center_lateral) <= face_width * 0.065
    if mouth is not None:
        values.update(region(mouth, "mouth"))
        mouth_up = values["mouth_center_up"]
        lower_up, upper_up = sorted((mouth_up, eye_up))
        nose_band = central & (face[:, up_axis] >= lower_up) & (face[:, up_axis] <= upper_up)
        bridge_center = eye_up * 0.68 + mouth_up * 0.32
        bridge_band = central & (
            np.abs(face[:, up_axis] - bridge_center) <= face_height * 0.035
        )
        values["mouth_projection_from_eye"] = values["mouth_center_front"] - eye_front
    else:
        nose_band = central & (
            (face[:, up_axis] >= lower[up_axis] + face_height * 0.38)
            & (face[:, up_axis] <= lower[up_axis] + face_height * 0.68)
        )
        bridge_band = central & (
            (face[:, up_axis] >= lower[up_axis] + face_height * 0.60)
            & (face[:, up_axis] <= lower[up_axis] + face_height * 0.72)
        )
    if int(np.count_nonzero(nose_band)) < 6 or int(np.count_nonzero(bridge_band)) < 3:
        raise ValueError("face contains too few central vertices for nose profiling")
    nose_front = front_sign * face[nose_band, depth_axis]
    bridge_front = front_sign * face[bridge_band, depth_axis]
    values["nose_tip_front"] = float(np.quantile(nose_front, 0.98))
    values["nose_bridge_front"] = float(np.median(bridge_front))
    values["nose_projection_from_eye"] = values["nose_tip_front"] - eye_front
    values["nose_tip_over_bridge"] = values["nose_tip_front"] - values["nose_bridge_front"]

    ratios = {
        name + "_to_face_height": float(value / face_height)
        for name, value in values.items()
        if name.endswith(("_width", "_height", "_spacing"))
        and name not in {"face_width", "face_height"}
    }
    ratios.update(
        {
            "face_width_to_height": face_width / face_height,
            "face_depth_to_height": face_depth / face_height,
            "nose_projection_to_face_height": values["nose_projection_from_eye"] / face_height,
            "nose_tip_over_bridge_to_face_height": values["nose_tip_over_bridge"] / face_height,
        }
    )
    if "mouth_projection_from_eye" in values:
        ratios["mouth_projection_to_face_height"] = (
            values["mouth_projection_from_eye"] / face_height
        )
    return FaceOrganMeasurements(values=values, ratios=ratios)


def live_directory(game_root: str | Path) -> Path:
    return Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "live"


def body_candidate_seeds(current_body: Sequence[float]) -> tuple[BodyCandidateSeed, ...]:
    current = tuple(float(value) for value in current_body)
    if len(current) != 44:
        raise ValueError("body candidate generation requires exactly 44 values")
    _validate_range(current, "current body", -1.0, 2.0)
    neutral = (0.5,) * 44
    return tuple(
        BodyCandidateSeed(
            key=f"{seed_key}-bone-{type_bone}",
            label=f"{seed_label}, bone type {type_bone}",
            type_bone=type_bone,
            body=body,
        )
        for seed_key, seed_label, body in (
            ("current", "Current card seed", current),
            ("neutral", "Neutral 0.5 seed", neutral),
        )
        for type_bone in (0, 1)
    )


def face_candidate_seeds(current_face: Sequence[float]) -> tuple[FaceCandidateSeed, ...]:
    current = tuple(float(value) for value in current_face)
    if len(current) != 52:
        raise ValueError("face candidate generation requires exactly 52 values")
    _validate_range(current, "current face", -1.0, 2.0)
    return (
        FaceCandidateSeed("current", "Current card seed", current),
        FaceCandidateSeed("neutral", "Neutral 0.5 seed", (0.5,) * 52),
    )


def newest_abmx_fit_resources(game_root: str | Path) -> tuple[Path, Path]:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "responses"
    if not root.is_dir():
        raise FileNotFoundError(f"ABMX response root does not exist: {root}")
    for directory in sorted((path for path in root.iterdir() if path.is_dir()), reverse=True):
        response = directory / "abmx-response.json"
        plan = directory / "abmx-sampling-plan.json"
        if response.is_file() and plan.is_file():
            return response, plan
    raise FileNotFoundError(f"no paired ABMX response and sampling plan was found under {root}")


def state_path(game_root: str | Path) -> Path:
    return live_directory(game_root) / "state.json"


def command_path(game_root: str | Path) -> Path:
    return live_directory(game_root) / "command.json"


def load_live_state(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    last_error: OSError | json.JSONDecodeError | None = None
    document: dict[str, Any] | None = None
    for _attempt in range(8):
        try:
            document = json.loads(source.read_text(encoding="utf-8"))
            break
        except (OSError, json.JSONDecodeError) as exception:
            last_error = exception
            time.sleep(0.01)
    if document is None:
        raise RuntimeError(f"could not read a complete live state from {source}") from last_error
    if document.get("schema") != STATE_SCHEMA:
        raise ValueError(f"live state schema must be {STATE_SCHEMA}")
    if len(document.get("face") or ()) != 52:
        raise ValueError("live state must contain exactly 52 face values")
    if len(document.get("body") or ()) != 44:
        raise ValueError("live state must contain exactly 44 body values")
    return document


def make_live_command(
    face: Iterable[float],
    body: Iterable[float],
    *,
    type_bone: int,
    bust_softness: float,
    bust_weight: float,
    allow_extended: bool,
    command_id: str | None = None,
) -> dict[str, Any]:
    face_values = [float(value) for value in face]
    body_values = [float(value) for value in body]
    if len(face_values) != 52 or len(body_values) != 44:
        raise ValueError("live command requires 52 face and 44 body values")
    minimum, maximum = (-1.0, 2.0) if allow_extended else (0.0, 1.0)
    _validate_range(face_values, "face", minimum, maximum)
    _validate_range(body_values, "body", minimum, maximum)
    _validate_range([bust_softness, bust_weight], "bust settings", 0.0, 1.0)
    if type_bone not in (0, 1):
        raise ValueError("type_bone must be 0 or 1")
    return {
        "schema": COMMAND_SCHEMA,
        "commandId": command_id or f"blender-{time.time_ns()}-{uuid.uuid4().hex[:8]}",
        "allowExtended": bool(allow_extended),
        "applyFace": True,
        "face": face_values,
        "applyBody": True,
        "body": body_values,
        "applyBodySettings": True,
        "typeBone": int(type_bone),
        "bustSoftness": float(bust_softness),
        "bustWeight": float(bust_weight),
    }


def make_accessory_live_command(
    *,
    slot: int,
    expected_type: int,
    expected_id: int,
    expected_parent_key: str,
    position: Sequence[float],
    rotation_quaternion: Sequence[float],
    scale: Sequence[float],
    correction_mask: int = 3,
    command_id: str | None = None,
) -> dict[str, Any]:
    position_values = [float(value) for value in position]
    scale_values = [float(value) for value in scale]
    quaternion_values = _normalized_quaternion_xyzw(rotation_quaternion).tolist()
    if slot < 0 or slot > 19:
        raise ValueError("accessory slot must stay inside 0..19")
    if expected_type < 0 or expected_id < 0 or not expected_parent_key:
        raise ValueError("accessory command requires type, ID, and parent guards")
    if correction_mask not in (1, 2, 3):
        raise ValueError("accessory correction mask must select 0, 1, or both")
    if len(position_values) != 3 or len(scale_values) != 3:
        raise ValueError("accessory position and scale must contain three values")
    _validate_range(position_values, "accessory position", -100.0, 100.0)
    _validate_range(scale_values, "accessory scale", 0.01, 100.0)
    return {
        "schema": COMMAND_SCHEMA,
        "commandId": command_id or f"blender-hair-{time.time_ns()}-{uuid.uuid4().hex[:8]}",
        "applyAccessory": True,
        "accessorySlot": int(slot),
        "expectedAccessoryType": int(expected_type),
        "expectedAccessoryId": int(expected_id),
        "expectedAccessoryParentKey": str(expected_parent_key),
        "accessoryCorrectionMask": int(correction_mask),
        "accessoryPosition": position_values,
        "accessoryRotationQuaternion": quaternion_values,
        "accessoryScale": scale_values,
    }


def write_live_command(path: str | Path, command: dict[str, Any]) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.write_text(
        json.dumps(command, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporary, destination)
    return destination


def _validate_range(values: Iterable[float], label: str, minimum: float, maximum: float) -> None:
    array = np.asarray(tuple(values), dtype=np.float64)
    if not np.isfinite(array).all():
        raise ValueError(f"{label} contains a non-finite value")
    if array.size and (float(array.min()) < minimum or float(array.max()) > maximum):
        raise ValueError(f"{label} values must stay inside {minimum}..{maximum}")


@dataclass(frozen=True)
class ObjTopology:
    vertices: np.ndarray
    triangles: tuple[tuple[int, int, int], ...]
    # OBJ stores texture coordinates per face corner, so they cannot always be
    # represented by one UV per position vertex (seams are common).  Keep both
    # the complete ``vt`` table and the per-triangle corner indices.
    uv: np.ndarray | None = None
    triangle_uvs: tuple[tuple[int, int, int], ...] = ()
    triangle_materials: tuple[str, ...] = ()


@dataclass(frozen=True)
class FaceUvContract:
    name: str
    asset_path: str
    vertex_count: int
    triangles: tuple[tuple[int, int, int], ...]
    uv: np.ndarray


def load_face_uv_contracts(path: str | Path) -> dict[str, FaceUvContract]:
    source = Path(path)
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != FACE_UV_CONTRACT_SCHEMA:
        raise ValueError(f"face UV contract schema must be {FACE_UV_CONTRACT_SCHEMA}")
    records = document.get("meshes")
    if not isinstance(records, list) or not records:
        raise ValueError("face UV contract document must contain a non-empty meshes array")

    result: dict[str, FaceUvContract] = {}
    for record in records:
        name = str(record.get("name", "")).strip()
        if not name or name in result:
            raise ValueError(f"face UV contract contains an invalid or duplicate name: {name!r}")
        vertex_count = int(record.get("vertexCount", 0))
        triangle_count = int(record.get("triangleCount", 0))
        uv = np.asarray(record.get("uv", ()), dtype=np.float32)
        flat_triangles = np.asarray(record.get("triangles", ()), dtype=np.int64)
        if vertex_count <= 0 or triangle_count <= 0:
            raise ValueError(f"face UV contract {name} has an invalid mesh size")
        if uv.shape != (vertex_count * 2,) or not np.isfinite(uv).all():
            raise ValueError(f"face UV contract {name} has an invalid UV array")
        if flat_triangles.shape != (triangle_count * 3,):
            raise ValueError(f"face UV contract {name} has an invalid triangle array")
        if int(flat_triangles.min()) < 0 or int(flat_triangles.max()) >= vertex_count:
            raise ValueError(f"face UV contract {name} contains an out-of-range vertex index")
        triangles = tuple(
            tuple(int(value) for value in flat_triangles[offset : offset + 3])
            for offset in range(0, flat_triangles.size, 3)
        )
        result[name] = FaceUvContract(
            name=name,
            asset_path=str(record.get("assetPath", "")),
            vertex_count=vertex_count,
            triangles=triangles,
            uv=uv.reshape(vertex_count, 2),
        )
    return result


def load_obj_topology(path: str | Path) -> ObjTopology:
    vertices: list[tuple[float, float, float]] = []
    uv: list[tuple[float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    triangle_uvs: list[tuple[int, int, int]] = []
    triangle_materials: list[str] = []
    current_material = ""
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("v "):
            values = line.split()
            vertices.append((float(values[1]), float(values[2]), float(values[3])))
        elif line.startswith("vt "):
            values = line.split()
            if len(values) < 3:
                raise ValueError(f"OBJ contains an invalid texture coordinate: {path}")
            uv.append((float(values[1]), float(values[2])))
        elif line.startswith("usemtl "):
            current_material = line.split(None, 1)[1].strip()
        elif line.startswith("f "):
            tokens = line.split()[1:]
            indices = [_obj_index(token.split("/", 1)[0], len(vertices)) for token in tokens]
            corner_uvs = []
            for token in tokens:
                fields = token.split("/")
                if len(fields) > 1 and fields[1]:
                    corner_uvs.append(_obj_index(fields[1], len(uv)))
                else:
                    corner_uvs.append(-1)
            for offset in range(1, len(indices) - 1):
                triangles.append((indices[0], indices[offset], indices[offset + 1]))
                triangle_uvs.append((corner_uvs[0], corner_uvs[offset], corner_uvs[offset + 1]))
                triangle_materials.append(current_material)
    if not vertices or not triangles:
        raise ValueError(f"OBJ does not contain a usable triangle mesh: {path}")
    has_uv = bool(uv) and all(min(item) >= 0 for item in triangle_uvs)
    return ObjTopology(
        np.asarray(vertices, dtype=np.float32),
        tuple(triangles),
        np.asarray(uv, dtype=np.float32) if has_uv else None,
        tuple(triangle_uvs) if has_uv else (),
        tuple(triangle_materials),
    )


def _obj_index(token: str, vertex_count: int) -> int:
    value = int(token.split("/", 1)[0])
    return value - 1 if value > 0 else vertex_count + value


@dataclass
class ResponseModel:
    domain: str
    slider_names: tuple[str, ...]
    baseline_values: np.ndarray
    baseline_vertices: np.ndarray
    derivatives: np.ndarray
    renderer_name: str
    renderer_path: str

    @classmethod
    def load(cls, path: str | Path) -> ResponseModel:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        if document.get("schema") != RESPONSE_SCHEMA:
            raise ValueError(f"response schema must be {RESPONSE_SCHEMA}")
        names = tuple(document["slider_names"])
        baseline_values = np.asarray(document["baseline_values"], dtype=np.float32)
        sample_values = np.asarray(document["sample_values"], dtype=np.float32)
        baseline = np.asarray(document["baseline_features"], dtype=np.float32)
        samples = np.asarray(document["sample_features"], dtype=np.float32)
        descriptor = document["feature_descriptor"]
        vertex_count = int(descriptor["vertex_count"])
        if baseline.size != vertex_count * 3 or samples.shape != (len(names), vertex_count * 3):
            raise ValueError("response dimensions do not match the declared vertex count")
        deltas = sample_values - baseline_values
        if np.any(np.abs(deltas) < 1e-8):
            raise ValueError("response contains a zero slider sample delta")
        derivatives = ((samples - baseline[None, :]) / deltas[:, None]).reshape(len(names), vertex_count, 3)
        return cls(
            domain=str(document["domain"]),
            slider_names=names,
            baseline_values=baseline_values,
            baseline_vertices=baseline.reshape(vertex_count, 3),
            derivatives=derivatives,
            renderer_name=str(descriptor["renderer_name"]),
            renderer_path=str(descriptor.get("renderer_path", "")),
        )

    def predict(self, values: Iterable[float]) -> np.ndarray:
        current = np.asarray(tuple(values), dtype=np.float32)
        if current.shape != self.baseline_values.shape:
            raise ValueError(
                f"expected {self.baseline_values.size} values for {self.domain}, got {current.size}"
            )
        offsets = np.tensordot(current - self.baseline_values, self.derivatives, axes=(0, 0))
        return self.baseline_vertices + offsets

    def displacement(
        self,
        values: Iterable[float],
        reference_values: Iterable[float],
    ) -> np.ndarray:
        current = np.asarray(tuple(values), dtype=np.float32)
        reference = np.asarray(tuple(reference_values), dtype=np.float32)
        if current.shape != self.baseline_values.shape or reference.shape != self.baseline_values.shape:
            raise ValueError(
                f"expected {self.baseline_values.size} current and reference values for {self.domain}"
            )
        return np.tensordot(current - reference, self.derivatives, axes=(0, 0))


def unity_to_blender(vertices: np.ndarray) -> np.ndarray:
    points = np.asarray(vertices, dtype=np.float32)
    converted = np.empty_like(points)
    converted[:, 0] = points[:, 0]
    converted[:, 1] = -points[:, 2]
    converted[:, 2] = points[:, 1]
    return converted


def newest_response_directory(game_root: str | Path) -> Path:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "responses"
    candidates = sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)
    for candidate in candidates:
        if (candidate / "face-response.json").is_file() and (candidate / "body-response.json").is_file():
            return candidate
    raise FileNotFoundError(f"no complete response directory was found under {root}")


def response_directory_matches(
    directory: str | Path,
    *,
    body_renderer_name: str,
    body_vertex_count: int,
    face_renderer_name: str,
    face_vertex_count: int,
) -> bool:
    root = Path(directory)
    try:
        body = json.loads((root / "body-response.json").read_text(encoding="utf-8"))
        face = json.loads((root / "face-response.json").read_text(encoding="utf-8"))
        body_descriptor = body["feature_descriptor"]
        face_descriptor = face["feature_descriptor"]
        return (
            str(body_descriptor["renderer_name"]) == body_renderer_name
            and int(body_descriptor["vertex_count"]) == body_vertex_count
            and str(face_descriptor["renderer_name"]) == face_renderer_name
            and int(face_descriptor["vertex_count"]) == face_vertex_count
        )
    except (FileNotFoundError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return False


def newest_compatible_response_directory(
    game_root: str | Path,
    *,
    body_renderer_name: str,
    body_vertex_count: int,
    face_renderer_name: str,
    face_vertex_count: int,
) -> Path:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "responses"
    candidates = sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)
    for candidate in candidates:
        if response_directory_matches(
            candidate,
            body_renderer_name=body_renderer_name,
            body_vertex_count=body_vertex_count,
            face_renderer_name=face_renderer_name,
            face_vertex_count=face_vertex_count,
        ):
            return candidate
    raise FileNotFoundError(
        "no response directory matches the current Maker body/face mesh contract "
        f"({body_renderer_name}/{body_vertex_count}, {face_renderer_name}/{face_vertex_count})"
    )


def find_capture_mesh(
    game_root: str | Path,
    renderer_name: str,
    vertex_count: int,
) -> tuple[Path, Path]:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "captures"
    candidates = sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)
    for candidate in candidates:
        manifest_path = candidate / "renderers.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        records = manifest if isinstance(manifest, list) else manifest.get("renderers", ())
        matching = [
            record
            for record in records
            if record.get("name") == renderer_name
            and int(record.get("vertices", -1)) == vertex_count
            and int(record.get("triangles", 0)) > 0
            and "Highlight_" not in str(record.get("path", ""))
        ]
        if matching:
            record = max(matching, key=lambda item: int(item.get("triangles", 0)))
            return candidate / str(record["meshFile"]), candidate
    raise FileNotFoundError(
        f"no capture mesh matches {renderer_name} with {vertex_count} vertices under {root}"
    )


def latest_capture_meshes(game_root: str | Path) -> tuple[tuple[Path, dict[str, Any]], ...]:
    meshes, _document = latest_capture_snapshot(game_root)
    return meshes


def capture_renderer_snapshot(
    game_root: str | Path,
    contracts: dict[str, FaceUvContract],
    *,
    capture_directory: str | Path | None = None,
) -> tuple[tuple[tuple[Path, dict[str, Any], FaceUvContract], ...], Path]:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "captures"
    if capture_directory is None:
        candidates = sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)
    else:
        selected = Path(capture_directory).expanduser().resolve()
        try:
            selected.relative_to(root)
        except ValueError as exception:
            raise ValueError("capture directory must be below the configured game capture root") from exception
        candidates = [selected]

    for candidate in candidates:
        manifest_path = candidate / "renderers.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        records = manifest if isinstance(manifest, list) else manifest.get("renderers", ())
        selected_records: list[tuple[Path, dict[str, Any], FaceUvContract]] = []
        for name, contract in contracts.items():
            matching = [
                record
                for record in records
                if record.get("name") == name
                and int(record.get("vertices", -1)) == contract.vertex_count
                and int(record.get("triangles", -1)) == len(contract.triangles)
                and "Highlight_" not in str(record.get("path", ""))
            ]
            if not matching:
                selected_records = []
                break
            record = matching[0]
            mesh_path = candidate / str(record.get("meshFile", ""))
            if not mesh_path.is_file():
                selected_records = []
                break
            selected_records.append((mesh_path, record, contract))
        if len(selected_records) == len(contracts):
            return tuple(selected_records), candidate
    raise FileNotFoundError(
        "no single runtime capture contains every requested face renderer with matching topology"
    )


def completed_capture_snapshot(directory):
    """Read one fully published capture; missing/partial files remain retryable.

    The bridge removes capture.request before exporting and writes capture.json
    last. renderers.json alone is therefore not a completion signal.
    """
    directory = Path(directory)
    document = json.loads((directory / "capture.json").read_text(encoding="utf-8-sig"))
    for domain, count in (("face", 52), ("body", 44)):
        values = document.get(domain)
        if not isinstance(values, list) or len(values) != count:
            raise ValueError(f"capture {domain} parameters must contain {count} values")
        if not all(isinstance(value, (int, float)) and np.isfinite(value) for value in values):
            raise ValueError(f"capture {domain} parameters must be finite numbers")
    manifest = json.loads((directory / "renderers.json").read_text(encoding="utf-8-sig"))
    records = manifest if isinstance(manifest, list) else manifest.get("renderers", ())
    selected = []
    for name in ("o_body_a", "cf_O_face"):
        matching = [record for record in records if record.get("name") == name
                    and "Highlight_" not in str(record.get("path", ""))]
        if not matching:
            raise ValueError(f"capture is missing renderer {name}")
        record = max(matching, key=lambda item: int(item.get("vertices", 0)))
        path = directory / str(record["meshFile"])
        if not path.is_file():
            raise FileNotFoundError(f"capture mesh is not ready: {path}")
        selected.append((path, record))
    return tuple(selected), document


def latest_capture_snapshot(
    game_root: str | Path,
) -> tuple[tuple[tuple[Path, dict[str, Any]], ...], dict[str, Any]]:
    root = Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "captures"
    candidates = sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)
    for candidate in candidates:
        manifest_path = candidate / "renderers.json"
        if not manifest_path.is_file():
            continue
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        records = manifest if isinstance(manifest, list) else manifest.get("renderers", ())
        selected: list[tuple[Path, dict[str, Any]]] = []
        for renderer_name in ("o_body_a", "cf_O_face"):
            matching = [
                record
                for record in records
                if record.get("name") == renderer_name and "Highlight_" not in str(record.get("path", ""))
            ]
            if matching:
                record = max(matching, key=lambda item: int(item.get("vertices", 0)))
                selected.append((candidate / str(record["meshFile"]), record))
        if selected:
            capture_path = candidate / "capture.json"
            capture_document = (
                json.loads(capture_path.read_text(encoding="utf-8"))
                if capture_path.is_file()
                else {}
            )
            return tuple(selected), capture_document
    raise FileNotFoundError(f"no runtime capture was found under {root}")


def audit_afu_neutral_runtime_scale(
    summary: dict[str, Any],
    renderers: Sequence[dict[str, Any]],
    *,
    expected_renderer_name: str = "AFU_V011_FACE",
    expected_bounds_size: Sequence[float] = (
        0.236750856,
        0.240470529,
        0.153908730,
    ),
    neutral_value: float = 0.5,
    parameter_tolerance: float = 1.0e-4,
    root_scale_tolerance: float = 5.0e-3,
    bounds_relative_tolerance: float = 1.0e-2,
    expected_head_id: int | None = None,
    expected_hair_id: int | None = None,
    source_vertices: np.ndarray | None = None,
    runtime_vertices: np.ndarray | None = None,
    affine_scale_tolerance: float = 5.0e-3,
    accepted_runtime_singular_values: Sequence[float] | None = None,
    runtime_fingerprint_tolerance: float = 5.0e-4,
) -> dict[str, Any]:
    """Audit the Afu V020 no-compensation neutral-root contract.

    The runtime capture is already expressed in ``ChaControlRootLocal``.  This
    audit therefore keeps three independent gates instead of attempting to
    disguise a hierarchy error by scaling the asset:

    * the four Maker face-root values and body head-size must be neutral;
    * ``cf_s_head * cf_J_FaceBase`` must be isotropic and approximately one;
    * the baked face bounds must match the frozen V016/V020 face bounds.

    It is intentionally read-only.  A failure means the card/root hierarchy or
    build must be corrected and recaptured; it never recommends inverse vertex
    compensation.
    """

    for name, value in (
        ("parameter_tolerance", parameter_tolerance),
        ("root_scale_tolerance", root_scale_tolerance),
        ("bounds_relative_tolerance", bounds_relative_tolerance),
        ("affine_scale_tolerance", affine_scale_tolerance),
        ("runtime_fingerprint_tolerance", runtime_fingerprint_tolerance),
    ):
        if not math.isfinite(float(value)) or float(value) < 0.0:
            raise ValueError(f"{name} must be a finite non-negative number")

    face = np.asarray(summary.get("face", ()), dtype=np.float64)
    body = np.asarray(summary.get("body", ()), dtype=np.float64)
    if face.shape != (52,):
        raise ValueError("Maker capture must contain exactly 52 face parameters")
    if body.shape != (44,):
        raise ValueError("Maker capture must contain exactly 44 body parameters")
    if not np.all(np.isfinite(face)) or not np.all(np.isfinite(body)):
        raise ValueError("Maker face/body parameters must be finite")

    key_transforms = summary.get("keyTransforms")
    if not isinstance(key_transforms, list):
        raise ValueError("Maker capture has no keyTransforms list")

    def unique_transform(transform_name: str) -> dict[str, Any]:
        matches = [
            item
            for item in key_transforms
            if str(item.get("name", "")).casefold() == transform_name.casefold()
        ]
        if len(matches) != 1:
            raise ValueError(
                f"Maker capture must contain exactly one {transform_name}; found {len(matches)}"
            )
        return matches[0]

    s_head_record = unique_transform("cf_s_head")
    face_base_record = unique_transform("cf_J_FaceBase")
    s_head = np.asarray(s_head_record.get("localScale", ()), dtype=np.float64)
    face_base = np.asarray(face_base_record.get("localScale", ()), dtype=np.float64)
    if s_head.shape != (3,) or face_base.shape != (3,):
        raise ValueError("cf_s_head and cf_J_FaceBase localScale must each have three axes")
    if (
        not np.all(np.isfinite(s_head))
        or not np.all(np.isfinite(face_base))
        or np.any(s_head <= 0.0)
        or np.any(face_base <= 0.0)
    ):
        raise ValueError("captured head-root scales must be finite and positive")

    combined = s_head * face_base
    combined_error = np.abs(combined - 1.0)
    combined_anisotropy = float(np.max(combined) - np.min(combined))
    root_scale_pass = bool(
        np.max(combined_error) <= float(root_scale_tolerance)
        and combined_anisotropy <= float(root_scale_tolerance)
    )

    neutral_observed = np.concatenate((face[:4], body[1:2]))
    neutral_errors = np.abs(neutral_observed - float(neutral_value))
    neutral_parameters_pass = bool(np.max(neutral_errors) <= float(parameter_tolerance))

    matching_renderers = [
        item
        for item in renderers
        if str(item.get("category", "")) == "head"
        and str(item.get("name", "")) == expected_renderer_name
    ]
    if len(matching_renderers) != 1:
        raise ValueError(
            "Maker capture must contain exactly one active head renderer named "
            f"{expected_renderer_name}; found {len(matching_renderers)}"
        )
    renderer = matching_renderers[0]
    observed_bounds = np.asarray(renderer.get("boundsSize", ()), dtype=np.float64)
    frozen_bounds = np.asarray(expected_bounds_size, dtype=np.float64)
    if observed_bounds.shape != (3,) or frozen_bounds.shape != (3,):
        raise ValueError("observed and expected face bounds must each have three axes")
    if (
        not np.all(np.isfinite(observed_bounds))
        or not np.all(np.isfinite(frozen_bounds))
        or np.any(observed_bounds <= 0.0)
        or np.any(frozen_bounds <= 0.0)
    ):
        raise ValueError("observed and expected face bounds must be finite and positive")
    bounds_ratio = observed_bounds / frozen_bounds
    bounds_relative_error = np.abs(bounds_ratio - 1.0)
    bounds_aabb_pass = bool(np.max(bounds_relative_error) <= float(bounds_relative_tolerance))

    affine_fit = None
    if source_vertices is not None or runtime_vertices is not None:
        if source_vertices is None or runtime_vertices is None:
            raise ValueError("source_vertices and runtime_vertices must be supplied together")
        source_points = np.asarray(source_vertices, dtype=np.float64)
        runtime_points = np.asarray(runtime_vertices, dtype=np.float64)
        if source_points.shape != runtime_points.shape or source_points.ndim != 2 or source_points.shape[1] != 3:
            raise ValueError("source and runtime vertices must have the same (n, 3) shape")
        if len(source_points) < 4 or not np.all(np.isfinite(source_points)) or not np.all(np.isfinite(runtime_points)):
            raise ValueError("source and runtime vertex arrays must contain at least four finite points")
        design = np.concatenate((source_points, np.ones((len(source_points), 1))), axis=1)
        coefficients, _residuals, rank, _singular = np.linalg.lstsq(design, runtime_points, rcond=None)
        if rank < 4:
            raise ValueError("source vertices do not span a full 3D affine fit")
        linear = coefficients[:3, :].T
        translation = coefficients[3, :]
        fitted = source_points @ coefficients[:3, :] + translation
        errors = np.linalg.norm(fitted - runtime_points, axis=1)
        singular_values = np.linalg.svd(linear, compute_uv=False)
        scale_errors = np.abs(singular_values - 1.0)
        expected_singular_values = None
        if accepted_runtime_singular_values is not None:
            expected_singular_values = np.asarray(
                accepted_runtime_singular_values,
                dtype=np.float64,
            )
            if expected_singular_values.shape != (3,) or not np.all(np.isfinite(expected_singular_values)):
                raise ValueError("accepted_runtime_singular_values must contain three finite values")
            fingerprint_errors = np.abs(singular_values - expected_singular_values)
            affine_pass = bool(np.max(fingerprint_errors) <= float(runtime_fingerprint_tolerance))
        else:
            fingerprint_errors = None
            affine_pass = bool(np.max(scale_errors) <= float(affine_scale_tolerance))
        affine_fit = {
            "linear": linear.tolist(),
            "translation": translation.tolist(),
            "singularValues": singular_values.tolist(),
            "maximumScaleErrorFromOne": float(np.max(scale_errors)),
            "anisotropy": float(np.max(singular_values) - np.min(singular_values)),
            "rmse": float(np.sqrt(np.mean(errors * errors))),
            "maximumVertexError": float(np.max(errors)),
            "tolerance": float(affine_scale_tolerance),
            "acceptedRuntimeFingerprint": (
                expected_singular_values.tolist() if expected_singular_values is not None else None
            ),
            "maximumFingerprintError": (
                float(np.max(fingerprint_errors)) if fingerprint_errors is not None else None
            ),
            "fingerprintTolerance": float(runtime_fingerprint_tolerance),
            "pass": affine_pass,
        }
    bounds_pass = bool(affine_fit["pass"] if affine_fit is not None else bounds_aabb_pass)

    observed_head_id = int(summary.get("headId", -1))
    head_identity_pass = expected_head_id is None or observed_head_id == int(expected_head_id)
    accessory_records = summary.get("accessories") or []
    # Sideloader resolves Afu Hair V005 as Maker accessory type 122 on this
    # installation.  Do not hard-code the older type-120 assumption: capture
    # identity is the stable runtime ID, while the type is retained as evidence.
    observed_accessories = [
        {"slot": int(item.get("slot", -1)), "type": int(item.get("type", -1)), "id": int(item.get("id", -1))}
        for item in accessory_records
        if int(item.get("id", -1)) != 0
    ]
    observed_hair_ids = [item["id"] for item in observed_accessories]
    hair_identity_pass = expected_hair_id is None or int(expected_hair_id) in observed_hair_ids

    passed = bool(
        neutral_parameters_pass
        and root_scale_pass
        and bounds_pass
        and head_identity_pass
        and hair_identity_pass
    )
    return {
        "schema": "kkchara.afu-neutral-runtime-scale-audit.v1",
        "status": "PASS" if passed else "FAIL",
        "readOnly": True,
        "coordinateSpace": str(summary.get("coordinateSpace", "")),
        "capturePluginVersion": str(summary.get("pluginVersion", "")),
        "head": {
            "expectedRuntimeId": expected_head_id,
            "observedRuntimeId": observed_head_id,
            "identityPass": bool(head_identity_pass),
            "renderer": expected_renderer_name,
        },
        "hair": {
            "expectedRuntimeId": expected_hair_id,
            "observedRuntimeIds": observed_hair_ids,
            "observedAccessories": observed_accessories,
            "identityPass": bool(hair_identity_pass),
        },
        "neutralParameters": {
            "expected": float(neutral_value),
            "faceRootObserved": face[:4].tolist(),
            "headSizeObserved": float(body[1]),
            "maximumAbsoluteError": float(np.max(neutral_errors)),
            "tolerance": float(parameter_tolerance),
            "pass": neutral_parameters_pass,
        },
        "rootScale": {
            "cfSHead": s_head.tolist(),
            "cfJFaceBase": face_base.tolist(),
            "combined": combined.tolist(),
            "maximumAbsoluteErrorFromOne": float(np.max(combined_error)),
            "anisotropy": combined_anisotropy,
            "tolerance": float(root_scale_tolerance),
            "pass": root_scale_pass,
        },
        "faceBounds": {
            "expected": frozen_bounds.tolist(),
            "observed": observed_bounds.tolist(),
            "ratio": bounds_ratio.tolist(),
            "maximumRelativeError": float(np.max(bounds_relative_error)),
            "tolerance": float(bounds_relative_tolerance),
            "aabbPass": bounds_aabb_pass,
            "affineFit": affine_fit,
            "pass": bounds_pass,
        },
        "verdict": {
            "pass": passed,
            "inverseVertexCompensationAllowed": False,
            "failureAction": (
                "accept this static visual/runtime fingerprint and preserve asset vertices"
                if passed
                else "fix card neutral parameters, transform hierarchy, or bundle build and recapture"
            ),
        },
    }
