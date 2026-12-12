"""Export target and official-neck map0 edge coordinates for H05 visual review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def uv_edges(obj: bpy.types.Object, layer_name: str) -> list[list[list[float]]]:
    layer = obj.data.uv_layers[layer_name]
    result = []
    seen = set()
    for polygon in obj.data.polygons:
        loops = list(polygon.loop_indices)
        for index, loop_index in enumerate(loops):
            next_loop = loops[(index + 1) % len(loops)]
            a = tuple(round(float(value), 8) for value in layer.uv[loop_index].vector)
            b = tuple(round(float(value), 8) for value in layer.uv[next_loop].vector)
            key = tuple(sorted((a, b)))
            if key in seen:
                continue
            seen.add(key)
            result.append([list(a), list(b)])
    return result


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    output = Path(job["uvLayoutData"]).resolve()
    if output.exists():
        raise FileExistsError("Refusing to overwrite H05 UV layout data")
    target = bpy.data.objects[job["targetFaceObject"]]
    donor = bpy.data.objects[job["officialNeckObject"]]
    payload = {
        "schema": "kkchara.headmod.h05-uv-layout-data.v1",
        "status": "H05_UV_LAYOUT_DATA_EXPORTED_FOR_VISUAL_REVIEW",
        "blend": bpy.data.filepath,
        "image": job["targetImage"],
        "target": {"object": target.name, "layer": "map0", "edges": uv_edges(target, "map0")},
        "officialNeck": {"object": donor.name, "layer": "map0", "edges": uv_edges(donor, "map0")},
        "officialMap0TargetBounds": job["officialMap0TargetBounds"],
    }
    output.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": payload["status"],
        "targetEdges": len(payload["target"]["edges"]),
        "officialEdges": len(payload["officialNeck"]["edges"]),
        "output": str(output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
