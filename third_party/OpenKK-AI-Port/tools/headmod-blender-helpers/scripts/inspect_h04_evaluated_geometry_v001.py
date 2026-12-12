"""Compare raw and dependency-graph-evaluated H04 mesh geometry without saving the blend."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def bounds(points) -> dict:
    return {
        "minimum": [min(float(point[axis]) for point in points) for axis in range(3)],
        "maximum": [max(float(point[axis]) for point in points) for axis in range(3)],
    }


def inspect_object(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> dict:
    raw_points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
    evaluated = obj.evaluated_get(depsgraph)
    evaluated_mesh = evaluated.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
    try:
        evaluated_points = [evaluated.matrix_world @ vertex.co for vertex in evaluated_mesh.vertices]
        count = min(len(raw_points), len(evaluated_points))
        deltas = [float((raw_points[index] - evaluated_points[index]).length) for index in range(count)]
        return {
            "object": obj.name,
            "parent": obj.parent.name if obj.parent else None,
            "matrixWorld": [[float(value) for value in row] for row in obj.matrix_world],
            "modifiers": [
                {
                    "name": modifier.name,
                    "type": modifier.type,
                    "showRender": bool(modifier.show_render),
                    "object": getattr(getattr(modifier, "object", None), "name", None),
                }
                for modifier in obj.modifiers
            ],
            "raw": {"vertices": len(raw_points), "bounds": bounds(raw_points)},
            "evaluated": {"vertices": len(evaluated_points), "bounds": bounds(evaluated_points)},
            "sameIndexedVertexDelta": {
                "count": count,
                "minimum": min(deltas, default=0.0),
                "mean": sum(deltas) / len(deltas) if deltas else 0.0,
                "maximum": max(deltas, default=0.0),
            },
        }
    finally:
        evaluated.to_mesh_clear()


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    depsgraph = bpy.context.evaluated_depsgraph_get()
    names = [job["targetFaceObject"], job["outputOfficialNeckObject"]]
    payload = {
        "schema": "kkchara.headmod.h04-evaluated-geometry-inspection.v1",
        "blend": bpy.data.filepath,
        "objects": [inspect_object(bpy.data.objects[name], depsgraph) for name in names],
        "sourceMutationsSaved": 0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
