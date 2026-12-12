"""Choose a low-variation target-skin rectangle for the official-neck map0 island."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--seam-report", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--preview", required=True, type=Path)
    return parser.parse_args()


def region_stats(integral: np.ndarray, integral_sq: np.ndarray, x: int, y: int, w: int, h: int):
    x2, y2 = x + w, y + h
    total = integral[y2, x2] - integral[y, x2] - integral[y2, x] + integral[y, x]
    total_sq = integral_sq[y2, x2] - integral_sq[y, x2] - integral_sq[y2, x] + integral_sq[y, x]
    count = float(w * h)
    mean = total / count
    variance = np.maximum(0.0, total_sq / count - mean * mean)
    return mean, np.sqrt(variance)


def main() -> None:
    args = arguments()
    if args.output.exists() or args.preview.exists():
        raise FileExistsError("Refusing to overwrite H05 skin-region evidence")
    image = Image.open(args.image).convert("RGB")
    rgb = np.asarray(image, dtype=np.float64)
    height, width, _ = rgb.shape
    integral = np.pad(rgb.cumsum(0).cumsum(1), ((1, 0), (1, 0), (0, 0)))
    integral_sq = np.pad((rgb * rgb).cumsum(0).cumsum(1), ((1, 0), (1, 0), (0, 0)))
    seam = json.loads(args.seam_report.read_text(encoding="utf-8"))
    target_mean = np.array([
        seam["rgba"][channel]["mean"] * 255.0 for channel in ("r", "g", "b")
    ])
    aspect = (0.997838020324707 - 0.0021619799081236124) / (0.20294877886772156 - 0.014999998733401299)
    candidates = []
    for uv_width in (0.28, 0.32, 0.36, 0.40):
        uv_height = uv_width / aspect
        window_w = max(8, round(width * uv_width))
        window_h = max(8, round(height * uv_height))
        x_start = round(width * 0.50)
        x_stop = min(width - window_w, round(width * 0.98) - window_w)
        # Blender V=0 is the bottom of the image. Restrict to the target lower-face band V 0.02..0.40.
        y_start = round(height * (1.0 - 0.40))
        y_stop = min(height - window_h, round(height * (1.0 - 0.02)) - window_h)
        step = max(4, round(width * 0.004))
        for y in range(y_start, y_stop + 1, step):
            for x in range(x_start, x_stop + 1, step):
                mean, std = region_stats(integral, integral_sq, x, y, window_w, window_h)
                mean_distance = float(np.linalg.norm(mean - target_mean) / 255.0)
                variation = float(np.mean(std) / 255.0)
                score = mean_distance + 1.5 * variation
                u0 = x / width
                u1 = (x + window_w) / width
                v1 = 1.0 - y / height
                v0 = 1.0 - (y + window_h) / height
                candidates.append({
                    "score": score,
                    "meanDistance": mean_distance,
                    "variation": variation,
                    "uvBounds": {"minimum": [u0, v0], "maximum": [u1, v1]},
                    "pixelBounds": [x, y, x + window_w, y + window_h],
                    "meanRgb": mean.tolist(),
                    "stdRgb": std.tolist(),
                })
    candidates.sort(key=lambda item: item["score"])
    chosen = candidates[0]
    payload = {
        "schema": "kkchara.headmod.h05-skin-uv-region-choice.v1",
        "status": "H05_LOW_VARIATION_TARGET_SKIN_REGION_SELECTED",
        "image": str(args.image.resolve()),
        "targetSeamMeanRgb": target_mean.tolist(),
        "officialMap0SourceBounds": {
            "minimum": [0.0021619799081236124, 0.014999998733401299],
            "maximum": [0.997838020324707, 0.20294877886772156],
        },
        "chosen": chosen,
        "alternatives": candidates[1:5],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    preview = image.copy()
    draw = ImageDraw.Draw(preview)
    for index, candidate in enumerate([chosen] + candidates[1:5]):
        color = (0, 255, 0) if index == 0 else (255, 180, 0)
        draw.rectangle(candidate["pixelBounds"], outline=color, width=6)
        draw.text((candidate["pixelBounds"][0] + 8, candidate["pixelBounds"][1] + 8), str(index), fill=color)
    preview.save(args.preview)
    print(json.dumps({"status": payload["status"], "chosen": chosen}, ensure_ascii=False))


if __name__ == "__main__":
    main()
