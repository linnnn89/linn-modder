"""Overlay H05 target and official-neck map0 layouts on the target face texture."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--layout", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    return parser.parse_args()


def point(uv: list[float], width: int, height: int) -> tuple[int, int]:
    return round(uv[0] * width), round((1.0 - uv[1]) * height)


def main() -> None:
    args = arguments()
    if args.output.exists():
        raise FileExistsError("Refusing to overwrite H05 UV preview")
    base = Image.open(args.image).convert("RGBA")
    width, height = base.size
    layout = json.loads(args.layout.read_text(encoding="utf-8"))
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for a, b in layout["target"]["edges"]:
        draw.line((point(a, width, height), point(b, width, height)), fill=(0, 210, 255, 80), width=1)
    for a, b in layout["officialNeck"]["edges"]:
        draw.line((point(a, width, height), point(b, width, height)), fill=(255, 0, 210, 235), width=3)
    bounds = layout["officialMap0TargetBounds"]
    minimum = bounds["minimum"]
    maximum = bounds["maximum"]
    draw.rectangle(
        (point([minimum[0], maximum[1]], width, height), point([maximum[0], minimum[1]], width, height)),
        outline=(60, 255, 40, 255),
        width=5,
    )
    result = Image.alpha_composite(base, overlay)
    result.save(args.output)
    print(json.dumps({
        "status": "H05_UV_LAYOUT_PREVIEW_COMPOSED",
        "legend": {"targetMap0": "cyan", "officialNeckMap0": "magenta", "chosenSkinBounds": "green"},
        "output": str(args.output.resolve()),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
