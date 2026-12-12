"""Compose H04 v005 neck-splice renders into one labeled review sheet."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def font(size: int):
    for path in (Path(r"C:\Windows\Fonts\arialbd.ttf"), Path(r"C:\Windows\Fonts\segoeuib.ttf")):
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
    panels_spec = [
        ("full-front", "FULL FRONT"),
        ("full-profile", "FULL PROFILE"),
        ("seam-front", "SEAM FRONT"),
        ("seam-profile", "SEAM PROFILE"),
        ("seam-back", "SEAM BACK"),
        ("seam-bottom", "SEAM BOTTOM"),
    ]
    panels = {
        key: Image.open(root / f"h04-official-neck-splice-{key}-v005.png").convert("RGB")
        for key, _ in panels_spec
    }
    panel_w, panel_h = panels["full-front"].size
    title_h = 90
    label_h = 54
    footer_h = 72
    canvas = Image.new("RGB", (panel_w * 2, title_h + (panel_h + label_h) * 3 + footer_h), (11, 15, 23))
    draw = ImageDraw.Draw(canvas)
    draw.text((22, 22), "H04 v005 — TARGET HEAD + STATIC OFFICIAL NECK", font=font(30), fill=(245, 248, 255))
    for index, (key, label) in enumerate(panels_spec):
        row, column = divmod(index, 2)
        x = column * panel_w
        y = title_h + row * (panel_h + label_h)
        draw.rectangle((x, y, x + panel_w, y + label_h), fill=(20, 25, 34), outline=(74, 84, 99), width=2)
        draw.text((x + 16, y + 12), label, font=font(23), fill=(245, 248, 255))
        canvas.paste(panels[key], (x, y + label_h))
    footer_y = title_h + (panel_h + label_h) * 3
    draw.text((22, footer_y + 16), "Warm: target head | Cyan: official static neck | Green: target cut frontier | Magenta: snapped official frontier", font=font(21), fill=(190, 206, 224))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)
    print(f"H04_NECK_SPLICE_REVIEW_SHEET_READY {output}")


if __name__ == "__main__":
    main()
