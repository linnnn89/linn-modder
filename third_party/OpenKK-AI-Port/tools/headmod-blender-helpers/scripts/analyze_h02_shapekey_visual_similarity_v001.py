#!/usr/bin/env python3
"""Rank H02 Shape Keys for visual review without comparing character identity pixels.

The analyzer builds pairwise expression-distance matrices independently for the
tutorial and candidate renders. It then compares each key's relationship to the
other keys in the same Morph group. Static hair, skin tone, and most identity
differences cancel because image differences are measured within each source.

This is a triage tool. Its score is not an acceptance decision.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont


SCHEMA = "kkchara.headmod.h02-visual-similarity-triage.v1"
STATUS = "CANDIDATE_H02_MACHINE_VISION_TRIAGE_READY_FOR_HUMAN_REVIEW_NOT_VISUALLY_ACCEPTED"
GROUPS = ("eye_face", "kuti_face", "mayuge")
VIEWS = ("front", "profile")

# Fractions of each fixed-camera raw render. Static content cancels in the
# within-source distance matrices, so these intentionally remain broad.
ROIS = {
    "eye_face": {
        "front": (0.05, 0.18, 0.95, 0.70),
        "profile": (0.48, 0.16, 0.99, 0.72),
    },
    "kuti_face": {
        "front": (0.14, 0.48, 0.86, 0.97),
        "profile": (0.52, 0.43, 1.00, 0.94),
    },
    "mayuge": {
        "front": (0.06, 0.14, 0.94, 0.56),
        "profile": (0.46, 0.12, 0.99, 0.58),
    },
}

BASELINES = {
    "eye_face": "eye_face.f00_def_op_0",
    "kuti_face": "kuti_face.f00_def_cl_0",
    "mayuge": "mayuge.mayu00_0",
}

STATE_ANCHORS = {
    "eye_face": {
        "closed": "eye_face.f00_def_cl_0",
        "open": "eye_face.f00_def_op_0",
    },
    "kuti_face": {
        "closed": "kuti_face.f00_def_cl_0",
        "open": "kuti_face.f00_def_op_0",
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--authority", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--feature-size", type=int, default=96)
    parser.add_argument("--contact-sheet-page-size", type=int, default=16)
    parser.add_argument("--flag-threshold", type=float, default=45.0)
    parser.add_argument("--manual-component-threshold", type=float, default=0.3)
    parser.add_argument("--minimum-manual-rank-count", type=int, default=20)
    parser.add_argument("--fail-if-exists", action="store_true")
    return parser.parse_args()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def manifest_path(root: Path, mode: str) -> Path:
    folder = root / ("01-tutorial-renders" if mode == "tutorial" else "02-candidate-renders")
    matches = sorted(folder.glob(f"{mode}-all-shapekey-render-manifest-*.json"))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {mode} render manifest in {folder}, found {len(matches)}")
    return matches[0]


def validate_inputs(
    authority: dict[str, Any], tutorial: dict[str, Any], candidate: dict[str, Any]
) -> list[dict[str, Any]]:
    keys = sorted(authority.get("shapeKeys", []), key=lambda item: int(item["order"]))
    if len(keys) != 92:
        raise RuntimeError(f"Authority must contain exactly 92 Shape Keys, found {len(keys)}")
    expected = [(int(item["order"]), item["group"], item["name"]) for item in keys]
    for label, manifest in (("tutorial", tutorial), ("candidate", candidate)):
        actual = [
            (int(item["order"]), item["group"], item["name"])
            for item in sorted(manifest.get("keys", []), key=lambda item: int(item["order"]))
        ]
        if actual != expected:
            raise RuntimeError(f"{label} manifest does not match the frozen authority order")
        if int(manifest.get("renderCount", -1)) != 184:
            raise RuntimeError(f"{label} manifest must contain 184 renders")
    return keys


def render_lookup(manifest: dict[str, Any]) -> dict[tuple[str, str], Path]:
    lookup: dict[tuple[str, str], Path] = {}
    for key in manifest["keys"]:
        for render in key["renders"]:
            path = Path(render["path"])
            if not path.is_file():
                raise FileNotFoundError(path)
            lookup[(key["name"], render["view"])] = path
    return lookup


def crop_box(width: int, height: int, roi: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
    left, top, right, bottom = roi
    return (
        int(round(left * width)),
        int(round(top * height)),
        int(round(right * width)),
        int(round(bottom * height)),
    )


def preprocess(path: Path, roi: tuple[float, float, float, float], size: int) -> tuple[np.ndarray, np.ndarray]:
    with Image.open(path) as source:
        image = source.convert("L")
        image = image.crop(crop_box(image.width, image.height, roi))
        image = image.resize((size, size), Image.Resampling.LANCZOS)
        smooth = image.filter(ImageFilter.GaussianBlur(radius=0.7))

    values = np.asarray(smooth, dtype=np.float32) / 255.0
    low, high = np.percentile(values, (2.0, 98.0))
    if high - low > 1e-6:
        values = np.clip((values - low) / (high - low), 0.0, 1.0)
    else:
        values = np.zeros_like(values)

    grad_y, grad_x = np.gradient(values)
    edge = np.hypot(grad_x, grad_y)
    edge_scale = float(np.percentile(edge, 95.0))
    if edge_scale > 1e-6:
        edge = np.clip(edge / edge_scale, 0.0, 1.0)
    return values.astype(np.float32), edge.astype(np.float32)


def distance_matrix(features: list[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    count = len(features)
    matrix = np.zeros((count, count), dtype=np.float64)
    for left in range(count):
        gray_left, edge_left = features[left]
        for right in range(left + 1, count):
            gray_right, edge_right = features[right]
            gray_distance = float(np.sqrt(np.mean(np.square(gray_left - gray_right))))
            edge_distance = float(np.sqrt(np.mean(np.square(edge_left - edge_right))))
            value = 0.58 * gray_distance + 0.42 * edge_distance
            matrix[left, right] = value
            matrix[right, left] = value
    positive = matrix[matrix > 1e-10]
    scale = float(np.median(positive)) if positive.size else 1.0
    return matrix / max(scale, 1e-10)


def rank_values(values: np.ndarray) -> np.ndarray:
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(values.size, dtype=np.float64)
    ranks[order] = np.arange(values.size, dtype=np.float64)
    return ranks


def safe_correlation(left: np.ndarray, right: np.ndarray) -> float:
    left = left - float(left.mean())
    right = right - float(right.mean())
    denom = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denom < 1e-12:
        return 1.0 if np.allclose(left, right) else 0.0
    return float(np.clip(np.dot(left, right) / denom, -1.0, 1.0))


def row_mismatch(standard: np.ndarray, candidate: np.ndarray, index: int) -> tuple[float, float, float]:
    mask = np.arange(standard.shape[0]) != index
    std_row = standard[index, mask]
    can_row = candidate[index, mask]
    rho = safe_correlation(rank_values(std_row), rank_values(can_row))
    rank_component = (1.0 - rho) * 0.5
    magnitude_component = float(
        np.clip(np.median(np.abs(np.log1p(std_row) - np.log1p(can_row))) / 0.75, 0.0, 1.0)
    )
    mismatch = float(np.clip(0.68 * rank_component + 0.32 * magnitude_component, 0.0, 1.0))
    return mismatch, rho, magnitude_component


def state_coordinate(matrix: np.ndarray, index: int, closed_index: int, open_index: int) -> float:
    to_closed = float(matrix[index, closed_index])
    to_open = float(matrix[index, open_index])
    if index == closed_index:
        return 0.0
    if index == open_index:
        return 1.0
    total = to_closed + to_open
    return 0.5 if total < 1e-10 else float(np.clip(to_closed / total, 0.0, 1.0))


def nearest_other(matrix: np.ndarray, index: int, names: list[str]) -> tuple[str, float]:
    row = matrix[index].copy()
    row[index] = np.inf
    nearest = int(np.argmin(row))
    return names[nearest], float(row[nearest])


def severity(score: float) -> str:
    if score >= 70.0:
        return "CRITICAL"
    if score >= 55.0:
        return "HIGH"
    if score >= 40.0:
        return "MEDIUM"
    return "LOW"


def find_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    choices = (
        Path("C:/Windows/Fonts/msyh.ttc"),
        Path("C:/Windows/Fonts/arial.ttf"),
    )
    for path in choices:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def comparison_path(dataset_root: Path, item: dict[str, Any]) -> Path:
    return (
        dataset_root
        / "03-four-panel-comparisons"
        / item["group"]
        / f"{int(item['order']):03d}__{item['name']}.png"
    )


def make_contact_sheets(
    dataset_root: Path,
    output_dir: Path,
    ranking: list[dict[str, Any]],
    page_size: int,
) -> list[str]:
    page_size = max(4, page_size)
    columns = 4
    rows = int(math.ceil(page_size / columns))
    tile_width = 384
    image_height = 403
    label_height = 50
    header_height = 64
    font = find_font(18)
    small_font = find_font(15)
    pages: list[str] = []

    for page_index, start in enumerate(range(0, len(ranking), page_size), start=1):
        items = ranking[start : start + page_size]
        canvas = Image.new("RGB", (columns * tile_width, header_height + rows * (label_height + image_height)), "#151515")
        draw = ImageDraw.Draw(canvas)
        draw.text(
            (16, 15),
            f"H02 machine-vision review queue | page {page_index} | ranks {start + 1}-{start + len(items)}",
            fill="white",
            font=font,
        )
        for offset, item in enumerate(items):
            row = offset // columns
            column = offset % columns
            x = column * tile_width
            y = header_height + row * (label_height + image_height)
            level = item["severity"]
            color = {"CRITICAL": "#b71c1c", "HIGH": "#e65100", "MEDIUM": "#8d6e00", "LOW": "#263238"}[level]
            draw.rectangle((x, y, x + tile_width, y + label_height), fill=color)
            label = f"#{item['rank']:02d}  {item['riskScore']:05.1f}  {level}"
            draw.text((x + 8, y + 4), label, fill="white", font=font)
            draw.text((x + 8, y + 27), item["name"], fill="white", font=small_font)

            source_path = comparison_path(dataset_root, item)
            with Image.open(source_path) as source:
                thumb = source.convert("RGB")
                thumb.thumbnail((tile_width, image_height), Image.Resampling.LANCZOS)
                paste_x = x + (tile_width - thumb.width) // 2
                paste_y = y + label_height + (image_height - thumb.height) // 2
                canvas.paste(thumb, (paste_x, paste_y))

        page_path = output_dir / f"review-queue-page-{page_index:02d}.png"
        canvas.save(page_path, format="PNG", optimize=True)
        pages.append(str(page_path))
    return pages


def main() -> int:
    args = parse_args()
    dataset_root = args.dataset_root.resolve()
    authority_path = args.authority.resolve()
    output_dir = args.output_dir.resolve()

    if output_dir.exists() and any(output_dir.iterdir()) and args.fail_if_exists:
        raise RuntimeError(f"Refusing non-empty output directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    tutorial_manifest_path = manifest_path(dataset_root, "tutorial")
    candidate_manifest_path = manifest_path(dataset_root, "candidate")
    authority = read_json(authority_path)
    tutorial_manifest = read_json(tutorial_manifest_path)
    candidate_manifest = read_json(candidate_manifest_path)
    authority_keys = validate_inputs(authority, tutorial_manifest, candidate_manifest)
    tutorial_paths = render_lookup(tutorial_manifest)
    candidate_paths = render_lookup(candidate_manifest)

    matrices: dict[str, dict[str, dict[str, np.ndarray]]] = {
        group: {view: {} for view in VIEWS} for group in GROUPS
    }
    group_keys: dict[str, list[dict[str, Any]]] = {
        group: [item for item in authority_keys if item["group"] == group] for group in GROUPS
    }

    for group in GROUPS:
        items = group_keys[group]
        for view in VIEWS:
            roi = ROIS[group][view]
            for mode, paths in (("tutorial", tutorial_paths), ("candidate", candidate_paths)):
                features = [
                    preprocess(paths[(item["name"], view)], roi, args.feature_size)
                    for item in items
                ]
                matrices[group][view][mode] = distance_matrix(features)

    results: list[dict[str, Any]] = []
    for group in GROUPS:
        items = group_keys[group]
        names = [item["name"] for item in items]
        index_by_name = {name: index for index, name in enumerate(names)}
        baseline_index = index_by_name[BASELINES[group]]
        state_anchor = STATE_ANCHORS.get(group)

        for index, authority_item in enumerate(items):
            per_view: dict[str, Any] = {}
            row_scores: list[float] = []
            strength_scores: list[float] = []
            state_scores: list[float] = []
            duplicate_scores: list[float] = []
            reasons: list[str] = []

            for view in VIEWS:
                standard = matrices[group][view]["tutorial"]
                candidate = matrices[group][view]["candidate"]
                mismatch, rho, magnitude_component = row_mismatch(standard, candidate, index)
                row_scores.append(mismatch)

                std_strength = float(standard[index, baseline_index])
                can_strength = float(candidate[index, baseline_index])
                strength_mismatch = float(
                    np.clip(abs(math.log1p(std_strength) - math.log1p(can_strength)) / 0.85, 0.0, 1.0)
                )
                strength_scores.append(strength_mismatch)

                std_nearest_name, std_nearest_distance = nearest_other(standard, index, names)
                can_nearest_name, can_nearest_distance = nearest_other(candidate, index, names)
                duplicate_score = float(
                    np.clip((0.10 - can_nearest_distance) / 0.10, 0.0, 1.0)
                    * np.clip((std_nearest_distance - can_nearest_distance) / 0.18, 0.0, 1.0)
                )
                duplicate_scores.append(duplicate_score)

                view_state: dict[str, Any] | None = None
                if state_anchor and ("Open" in authority_item["state"] or "Close" in authority_item["state"]):
                    closed_index = index_by_name[state_anchor["closed"]]
                    open_index = index_by_name[state_anchor["open"]]
                    std_coordinate = state_coordinate(standard, index, closed_index, open_index)
                    can_coordinate = state_coordinate(candidate, index, closed_index, open_index)
                    target = 1.0 if "Open" in authority_item["state"] else 0.0
                    std_error = abs(std_coordinate - target)
                    can_error = abs(can_coordinate - target)
                    state_score = float(
                        np.clip(max(can_error - std_error, 0.70 * abs(std_coordinate - can_coordinate)), 0.0, 1.0)
                    )
                    state_scores.append(state_score)
                    view_state = {
                        "expected": "open" if target == 1.0 else "closed",
                        "tutorialOpenCoordinate": round(std_coordinate, 6),
                        "candidateOpenCoordinate": round(can_coordinate, 6),
                        "score": round(state_score, 6),
                    }

                per_view[view] = {
                    "rowMismatch": round(mismatch, 6),
                    "rankCorrelation": round(rho, 6),
                    "distanceMagnitudeMismatch": round(magnitude_component, 6),
                    "strengthMismatch": round(strength_mismatch, 6),
                    "tutorialStrengthFromBaseline": round(std_strength, 6),
                    "candidateStrengthFromBaseline": round(can_strength, 6),
                    "tutorialNearestKey": std_nearest_name,
                    "tutorialNearestDistance": round(std_nearest_distance, 6),
                    "candidateNearestKey": can_nearest_name,
                    "candidateNearestDistance": round(can_nearest_distance, 6),
                    "duplicateScore": round(duplicate_score, 6),
                    "state": view_state,
                }

            row_score = 0.68 * row_scores[0] + 0.32 * row_scores[1]
            strength_score = 0.68 * strength_scores[0] + 0.32 * strength_scores[1]
            duplicate_score = max(duplicate_scores)
            state_score = (0.75 * state_scores[0] + 0.25 * state_scores[1]) if state_scores else 0.0

            if state_scores:
                risk = 100.0 * (
                    0.52 * state_score
                    + 0.29 * row_score
                    + 0.12 * strength_score
                    + 0.07 * duplicate_score
                )
            else:
                risk = 100.0 * (
                    0.55 * row_score + 0.29 * strength_score + 0.16 * duplicate_score
                )

            front_state = per_view["front"]["state"]
            if front_state and front_state["score"] >= 0.35:
                reasons.append(
                    f"state-semantic-mismatch:{front_state['expected']}:"
                    f"candidate-open-coordinate={front_state['candidateOpenCoordinate']:.3f}"
                )
            if row_score >= 0.42:
                reasons.append(f"expression-distance-profile-mismatch={row_score:.3f}")
            if strength_score >= 0.42:
                reasons.append(f"deformation-strength-mismatch={strength_score:.3f}")
            if duplicate_score >= 0.45:
                reasons.append(
                    "candidate-near-duplicate=" + per_view["front"]["candidateNearestKey"]
                )
            if not reasons:
                reasons.append("no-strong-automatic-reason;retain-for-human-review")

            results.append(
                {
                    "order": int(authority_item["order"]),
                    "group": group,
                    "name": authority_item["name"],
                    "description": ";".join(authority_item.get("expressionDescriptions", [])),
                    "state": authority_item["state"],
                    "special": bool(authority_item.get("special", False)),
                    "riskScore": round(float(np.clip(risk, 0.0, 100.0)), 3),
                    "severity": "",
                    "flagged": False,
                    "reasons": reasons,
                    "aggregate": {
                        "stateMismatch": round(state_score, 6),
                        "distanceProfileMismatch": round(row_score, 6),
                        "strengthMismatch": round(strength_score, 6),
                        "duplicateScore": round(duplicate_score, 6),
                    },
                    "views": per_view,
                }
            )

    ranking = sorted(results, key=lambda item: (-item["riskScore"], item["order"]))
    for rank, item in enumerate(ranking, start=1):
        item["rank"] = rank
        item["severity"] = severity(item["riskScore"])
        item["flagged"] = item["riskScore"] >= args.flag_threshold
        item["comparison"] = str(comparison_path(dataset_root, item))
        item["maximumComponentMismatch"] = round(max(item["aggregate"].values()), 6)
        item["manualReviewRequired"] = (
            rank <= max(1, args.minimum_manual_rank_count)
            or item["maximumComponentMismatch"] > args.manual_component_threshold
        )

    priority_dir = output_dir / "priority-sorted-comparisons"
    priority_dir.mkdir()
    for item in ranking:
        source = Path(item["comparison"])
        destination = priority_dir / (
            f"{item['rank']:03d}__risk-{item['riskScore']:06.3f}__"
            f"max-{item['maximumComponentMismatch']:.3f}__{item['name']}.png"
        )
        shutil.copy2(source, destination)
        item["priorityImage"] = str(destination)

    csv_path = output_dir / "h02-machine-vision-ranking-v001.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        fieldnames = [
            "rank",
            "riskScore",
            "severity",
            "flagged",
            "manualReviewRequired",
            "maximumComponentMismatch",
            "order",
            "group",
            "name",
            "description",
            "state",
            "stateMismatch",
            "distanceProfileMismatch",
            "strengthMismatch",
            "duplicateScore",
            "candidateFrontOpenCoordinate",
            "candidateFrontNearestKey",
            "reasons",
            "comparison",
            "priorityImage",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for item in ranking:
            front_state = item["views"]["front"]["state"]
            writer.writerow(
                {
                    "rank": item["rank"],
                    "riskScore": item["riskScore"],
                    "severity": item["severity"],
                    "flagged": item["flagged"],
                    "manualReviewRequired": item["manualReviewRequired"],
                    "maximumComponentMismatch": item["maximumComponentMismatch"],
                    "order": item["order"],
                    "group": item["group"],
                    "name": item["name"],
                    "description": item["description"],
                    "state": item["state"],
                    "stateMismatch": item["aggregate"]["stateMismatch"],
                    "distanceProfileMismatch": item["aggregate"]["distanceProfileMismatch"],
                    "strengthMismatch": item["aggregate"]["strengthMismatch"],
                    "duplicateScore": item["aggregate"]["duplicateScore"],
                    "candidateFrontOpenCoordinate": "" if not front_state else front_state["candidateOpenCoordinate"],
                    "candidateFrontNearestKey": item["views"]["front"]["candidateNearestKey"],
                    "reasons": " | ".join(item["reasons"]),
                    "comparison": item["comparison"],
                    "priorityImage": item["priorityImage"],
                }
            )

    pages = make_contact_sheets(
        dataset_root,
        output_dir,
        ranking,
        args.contact_sheet_page_size,
    )

    group_summary = {
        group: {
            "count": sum(item["group"] == group for item in ranking),
            "flagged": sum(item["group"] == group and item["flagged"] for item in ranking),
            "maximumRisk": max(item["riskScore"] for item in ranking if item["group"] == group),
        }
        for group in GROUPS
    }
    report = {
        "schema": SCHEMA,
        "status": STATUS,
        "qualification": "AUTOMATIC_TRIAGE_ONLY_NOT_VISUAL_ACCEPTANCE",
        "createdUtc": datetime.now(timezone.utc).isoformat(),
        "datasetRoot": str(dataset_root),
        "authority": {"path": str(authority_path), "sha256": sha256(authority_path)},
        "inputs": {
            "tutorialManifest": {"path": str(tutorial_manifest_path), "sha256": sha256(tutorial_manifest_path)},
            "candidateManifest": {"path": str(candidate_manifest_path), "sha256": sha256(candidate_manifest_path)},
        },
        "configuration": {
            "featureSize": args.feature_size,
            "flagThreshold": args.flag_threshold,
            "manualComponentThreshold": args.manual_component_threshold,
            "minimumManualRankCount": args.minimum_manual_rank_count,
            "rois": ROIS,
            "baselines": BASELINES,
            "stateAnchors": STATE_ANCHORS,
            "algorithm": "within-source grayscale+edge expression-distance matrices; cross-source row-structure comparison",
        },
        "counts": {
            "shapeKeys": len(ranking),
            "flagged": sum(item["flagged"] for item in ranking),
            "manualReviewRequired": sum(item["manualReviewRequired"] for item in ranking),
            "groups": group_summary,
            "contactSheets": len(pages),
        },
        "rankingCsv": str(csv_path),
        "prioritySortedDirectory": str(priority_dir),
        "contactSheets": pages,
        "ranking": ranking,
        "limitations": [
            "Scores rank likely mismatches; they never prove acceptance.",
            "Hair occlusion remains in formal front renders, although static pixels cancel within each source.",
            "The method cannot prove tongue-root depth, teeth order, mouth-lining penetration, or other 3D spatial validity.",
            "Thresholds require calibration from user-labeled pass/fail examples before they can be treated as stable.",
        ],
    }
    report_path = output_dir / "h02-machine-vision-triage-report-v001.json"
    write_json(report_path, report)

    print(json.dumps({
        "status": STATUS,
        "shapeKeys": len(ranking),
        "flagged": report["counts"]["flagged"],
        "top10": [{"rank": item["rank"], "name": item["name"], "risk": item["riskScore"]} for item in ranking[:10]],
        "csv": str(csv_path),
        "report": str(report_path),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
