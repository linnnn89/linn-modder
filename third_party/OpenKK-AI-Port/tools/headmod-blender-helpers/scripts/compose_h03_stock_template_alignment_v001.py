"""Compose the six H03 alignment renders into one labeled review sheet."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def font(size: int):
    for path in (
        Path(r"C:\Windows\Fonts\arialbd.ttf"),
        Path(r"C:\Windows\Fonts\segoeuib.ttf"),
    ):
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = args.input_dir.resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite review sheet: {output}")

    modes = [("stock", "STOCK HEAD — SCALE 1.0"), ("candidate", "CANDIDATE — ALIGNED"), ("overlay", "OVERLAY — CYAN STOCK WIRE")]
    views = [("front", "FRONT"), ("profile", "PROFILE")]
    panels = {}
    for view, _ in views:
        for mode, _ in modes:
            path = root / f"h03-alignment-{view}-{mode}-v001.png"
            panels[(view, mode)] = Image.open(path).convert("RGB")
    panel_w, panel_h = panels[("front", "stock")].size
    header_h = 58
    title_h = 76
    footer_h = 54
    canvas = Image.new("RGB", (panel_w * 3, title_h + (panel_h + header_h) * 2 + footer_h), (11, 15, 23))
    draw = ImageDraw.Draw(canvas)
    draw.text((20, 18), "H03 STOCK-TEMPLATE SCALE + MOUTH-PRIORITY ALIGNMENT", font=font(28), fill=(245, 248, 255))
    y = title_h
    for view, view_label in views:
        for column, (mode, mode_label) in enumerate(modes):
            x = column * panel_w
            draw.rectangle((x, y, x + panel_w, y + header_h), fill=(20, 25, 34), outline=(74, 84, 99), width=2)
            draw.text((x + 14, y + 13), f"{view_label} | {mode_label}", font=font(22), fill=(245, 248, 255))
            canvas.paste(panels[(view, mode)], (x, y + header_h))
        y += panel_h + header_h
    draw.text((20, y + 13), "Warm/orange: source candidate    Blue/cyan: official stock template    Alignment priority: mouth, then eyes", font=font(20), fill=(190, 206, 224))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)
    print(f"H03_ALIGNMENT_REVIEW_SHEET_READY {output}")


if __name__ == "__main__":
    main()
