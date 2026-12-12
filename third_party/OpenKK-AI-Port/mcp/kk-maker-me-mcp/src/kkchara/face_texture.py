from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def build_eye_overlay(
    source_path: str | Path,
    output_path: str | Path,
    uv_bounds: tuple[float, float, float, float],
    *,
    output_size: int = 1024,
    content_width_ratio: float = 0.3759765625,
    content_height_ratio: float = 0.38671875,
    center_x_ratio: float = 0.5,
    center_y_ratio: float = 0.5302734375,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Crop one source iris by UV bounds and place it on a transparent KSOX eye canvas."""
    source = Path(source_path).resolve()
    output = Path(output_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    if output_size < 64 or output_size > 8192:
        raise ValueError("output_size must be inside 64..8192")
    for name, value in (
        ("content_width_ratio", content_width_ratio),
        ("content_height_ratio", content_height_ratio),
    ):
        if not 0.05 <= value <= 1.0:
            raise ValueError(f"{name} must be inside 0.05..1.0")
    for name, value in (("center_x_ratio", center_x_ratio), ("center_y_ratio", center_y_ratio)):
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{name} must be inside 0..1")

    u_min, v_min, u_max, v_max = uv_bounds
    if not all(math.isfinite(value) for value in uv_bounds):
        raise ValueError("UV bounds must be finite")
    if not (0.0 <= u_min < u_max <= 1.0 and 0.0 <= v_min < v_max <= 1.0):
        raise ValueError("UV bounds must be ordered inside 0..1")

    with Image.open(source) as opened:
        atlas = opened.convert("RGBA")
    left = max(0, math.floor(u_min * atlas.width))
    right = min(atlas.width, math.ceil(u_max * atlas.width))
    top = max(0, math.floor((1.0 - v_max) * atlas.height))
    bottom = min(atlas.height, math.ceil((1.0 - v_min) * atlas.height))
    if right <= left or bottom <= top:
        raise ValueError("UV bounds produced an empty source crop")

    crop = atlas.crop((left, top, right, bottom))
    content_width = max(1, round(output_size * content_width_ratio))
    content_height = max(1, round(output_size * content_height_ratio))
    if content_width > output_size or content_height > output_size:
        raise ValueError("the requested iris content does not fit the output canvas")
    resized = crop.resize((content_width, content_height), Image.Resampling.LANCZOS)

    antialias = 4
    mask_large = Image.new("L", (content_width * antialias, content_height * antialias), 0)
    ImageDraw.Draw(mask_large).ellipse(
        (0, 0, mask_large.width - 1, mask_large.height - 1),
        fill=255,
    )
    mask = mask_large.resize((content_width, content_height), Image.Resampling.LANCZOS)
    resized.putalpha(ImageChops.multiply(resized.getchannel("A"), mask))

    canvas = Image.new("RGBA", (output_size, output_size), (0, 0, 0, 0))
    center = (round(output_size * center_x_ratio), round(output_size * center_y_ratio))
    offset = (center[0] - content_width // 2, center[1] - content_height // 2)
    outside_canvas = (
        offset[0] < 0
        or offset[1] < 0
        or offset[0] + content_width > output_size
        or offset[1] + content_height > output_size
    )
    if outside_canvas:
        raise ValueError("the requested iris content center places pixels outside the output canvas")
    canvas.alpha_composite(resized, offset)
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, format="PNG", optimize=True)

    return {
        "schema": "kkchara.eye-overlay-build.v1",
        "source": str(source),
        "source_sha256": _sha256(source),
        "source_size": [atlas.width, atlas.height],
        "uv_bounds": [float(value) for value in uv_bounds],
        "pixel_crop": [left, top, right, bottom],
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size": [output_size, output_size],
        "content_size": [content_width, content_height],
        "content_offset": list(offset),
        "content_width_ratio": content_width_ratio,
        "content_height_ratio": content_height_ratio,
        "center_ratio": [center_x_ratio, center_y_ratio],
    }


def build_maker_face_candidate_sheets(
    report_path: str | Path,
    output_directory: str | Path,
    *,
    columns: int = 6,
    tile_size: int = 160,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Render labeled contact sheets from the native Maker thumbnail export report."""
    source = Path(report_path).resolve()
    output = Path(output_directory).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not 1 <= columns <= 16:
        raise ValueError("columns must be inside 1..16")
    if not 96 <= tile_size <= 512:
        raise ValueError("tile_size must be inside 96..512")

    payload = json.loads(source.read_text(encoding="utf-8"))
    if payload.get("schema") != "kkchara.maker-face-candidates.v1":
        raise ValueError("unsupported Maker face candidate report schema")
    records = payload.get("textures")
    if not isinstance(records, list) or not records:
        raise ValueError("Maker face candidate report contains no textures")

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Maker face candidate texture record must be an object")
        category = record.get("category")
        name = record.get("name")
        path = Path(str(record.get("path", ""))).resolve()
        if not isinstance(category, str) or not category or not isinstance(name, str) or not name:
            raise ValueError("Maker face candidate texture record is missing category or name")
        if not path.is_file():
            raise FileNotFoundError(path)
        groups[category].append({"name": name, "path": path})

    output.mkdir(parents=True, exist_ok=True)
    sheets = []
    label_height = 24
    preview_size = tile_size - label_height - 8
    for category, candidates in sorted(groups.items()):
        candidates.sort(key=lambda item: item["name"])
        rows = math.ceil(len(candidates) / columns)
        sheet_path = output / f"{category}.png"
        if sheet_path.exists() and not overwrite:
            raise FileExistsError(f"output already exists: {sheet_path}")
        sheet = Image.new("RGBA", (columns * tile_size, rows * tile_size), (36, 38, 42, 255))
        draw = ImageDraw.Draw(sheet)
        for index, candidate in enumerate(candidates):
            x = (index % columns) * tile_size
            y = (index // columns) * tile_size
            draw.rectangle((x + 2, y + 2, x + tile_size - 3, y + tile_size - 3), fill=(224, 226, 230, 255))
            with Image.open(candidate["path"]) as opened:
                image = opened.convert("RGBA")
            image.thumbnail((preview_size, preview_size), Image.Resampling.LANCZOS)
            preview_x = x + (tile_size - image.width) // 2
            preview_y = y + 4 + (preview_size - image.height) // 2
            sheet.alpha_composite(image, (preview_x, preview_y))
            label = candidate["name"]
            draw.text((x + 5, y + tile_size - label_height + 4), label, fill=(20, 22, 25, 255))
        sheet.save(sheet_path, format="PNG", optimize=True)
        sheets.append(
            {
                "category": category,
                "candidate_count": len(candidates),
                "path": str(sheet_path),
                "sha256": _sha256(sheet_path),
                "size": list(sheet.size),
            }
        )

    return {
        "schema": "kkchara.maker-face-candidate-sheets.v1",
        "source": str(source),
        "source_sha256": _sha256(source),
        "output_directory": str(output),
        "columns": columns,
        "tile_size": tile_size,
        "sheets": sheets,
    }
