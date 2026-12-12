"""Compose labeled candidate front/profile pairs from an H02 axis-grid manifest."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    output = Path(args.output).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = manifest["grid"]
    if not rows:
        raise RuntimeError("Axis grid is empty")
    font = ImageFont.load_default(size=24)
    sample = Image.open(rows[0]["renders"]["front"]).convert("RGB")
    width, height = sample.size
    columns = 3
    grid_rows = (len(rows) + columns - 1) // columns
    label_height = 42
    cell_width = width * 2
    cell_height = height + label_height
    canvas = Image.new("RGB", (cell_width * columns, cell_height * grid_rows), (20, 20, 20))
    draw = ImageDraw.Draw(canvas)
    for index, item in enumerate(rows):
        column = index % columns
        row = index // columns
        left = column * cell_width
        top = row * cell_height
        front = Image.open(item["renders"]["front"]).convert("RGB")
        profile = Image.open(item["renders"]["profile"]).convert("RGB")
        canvas.paste(front, (left, top + label_height))
        canvas.paste(profile, (left + width, top + label_height))
        label = f"X {item['xScale']:.2f}   Y {item['yScale']:.2f}   Z {item['zScale']:.2f}"
        draw.text((left + 12, top + 8), label, fill=(255, 255, 255), font=font)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)
    print(json.dumps({"status": "H02_KEY_AXIS_GRID_COMPOSED", "output": str(output), "variants": len(rows)}))


if __name__ == "__main__":
    main()
