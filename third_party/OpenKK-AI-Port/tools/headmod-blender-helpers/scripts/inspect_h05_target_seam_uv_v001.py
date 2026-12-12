"""Inspect target seam UV/color evidence in the intact H04 v013 baseline."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--target", default="H02_FACE_MORPH_CARRIER")
    parser.add_argument("--group", default="H04_TARGET_NECK_SEAM")
    parser.add_argument("--image", default="Ex_facenew.png")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def stats(values: list[float]) -> dict:
    return {
        "count": len(values),
        "minimum": min(values, default=0.0),
        "mean": sum(values) / len(values) if values else 0.0,
        "maximum": max(values, default=0.0),
    }


def main() -> None:
    args = arguments()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite: {output}")
    obj = bpy.data.objects[args.target]
    mesh = obj.data
    layer = mesh.uv_layers.active
    group = obj.vertex_groups[args.group]
    seam = {
        vertex.index
        for vertex in mesh.vertices
        if any(item.group == group.index and item.weight > 0.5 for item in vertex.groups)
    }
    image = bpy.data.images[args.image]
    width, height = image.size
    pixels = list(image.pixels)
    points = []
    colors = []
    for polygon in mesh.polygons:
        for loop_index in polygon.loop_indices:
            loop = mesh.loops[loop_index]
            if loop.vertex_index not in seam:
                continue
            uv = layer.uv[loop_index].vector
            u = float(uv.x)
            v = float(uv.y)
            x = min(width - 1, max(0, int(round(u * (width - 1)))))
            y = min(height - 1, max(0, int(round(v * (height - 1)))))
            offset = (y * width + x) * 4
            rgba = [float(pixels[offset + channel]) for channel in range(4)]
            points.append([u, v])
            colors.append(rgba)
    unique_points = sorted({(round(u, 9), round(v, 9)) for u, v in points})
    payload = {
        "schema": "kkchara.headmod.h05-target-seam-uv-inspection.v1",
        "status": "READ_ONLY_TARGET_SEAM_UV_INSPECTED",
        "target": obj.name,
        "uvLayer": layer.name,
        "image": {"name": image.name, "size": [width, height]},
        "seamVertices": len(seam),
        "seamLoopSamples": len(points),
        "uniqueUvSamples": len(unique_points),
        "uvBounds": {
            "minimum": [min((p[i] for p in points), default=0.0) for i in range(2)],
            "maximum": [max((p[i] for p in points), default=0.0) for i in range(2)],
        },
        "rgba": {
            "r": stats([color[0] for color in colors]),
            "g": stats([color[1] for color in colors]),
            "b": stats([color[2] for color in colors]),
            "a": stats([color[3] for color in colors]),
        },
        "uvSamples": [list(point) for point in unique_points],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: payload[key] for key in ("status", "uvBounds", "rgba")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
