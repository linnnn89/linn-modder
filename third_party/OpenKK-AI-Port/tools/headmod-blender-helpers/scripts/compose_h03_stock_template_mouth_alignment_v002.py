"""Compose H03 mouth-only full and closeup overlays into one review sheet."""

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
    parser.add_argument("--tag", default="v002")
    parser.add_argument("--title", default="H03 V002 — USER MOUTH CALIBRATION (MOUTH IS THE ONLY AUTHORITY)")
    parser.add_argument("--footer", default="Warm/red: source candidate   Cyan wire: official stock   Eyes: observation only; not a solver input")
    args = parser.parse_args()
    root = args.input_dir.resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite review sheet: {output}")
    panels = [
        ("full-front", "FULL FRONT — HAIR VISIBLE"),
        ("full-profile", "FULL PROFILE — HAIR VISIBLE"),
        ("mouth-front", "MOUTH FRONT — CLOSEUP"),
        ("mouth-profile", "MOUTH PROFILE — CLOSEUP"),
    ]
    images = {
        key: Image.open(root / f"h03-mouth-calibration-{key}-overlay-{args.tag}.png").convert("RGB")
        for key, _ in panels
    }
    panel_w, panel_h = images["full-front"].size
    title_h, header_h, footer_h = 78, 56, 58
    canvas = Image.new("RGB", (panel_w * 2, title_h + (panel_h + header_h) * 2 + footer_h), (11, 15, 23))
    draw = ImageDraw.Draw(canvas)
    draw.text((22, 20), args.title, font=font(28), fill=(245, 248, 255))
    for index, (key, label) in enumerate(panels):
        column, row = index % 2, index // 2
        x = column * panel_w
        y = title_h + row * (panel_h + header_h)
        draw.rectangle((x, y, x + panel_w, y + header_h), fill=(20, 25, 34), outline=(74, 84, 99), width=2)
        draw.text((x + 16, y + 13), label, font=font(22), fill=(245, 248, 255))
        canvas.paste(images[key], (x, y + header_h))
    footer_y = title_h + (panel_h + header_h) * 2
    draw.text((22, footer_y + 15), args.footer, font=font(20), fill=(190, 206, 224))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)
    print(f"H03_MOUTH_ALIGNMENT_REVIEW_SHEET_READY {output}")


if __name__ == "__main__":
    main()
