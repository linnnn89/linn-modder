"""Read-only probe for visible mouth and eye Shape Key anchor candidates.

The broad changed-vertex centroid used by H03 v003 includes large interior face
regions.  This probe reports displacement-weighted and top-displacement Basis
centroids so a visible lip/eyelid anchor can be selected without editing data.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def vec(value: Vector) -> list[float]:
    return [float(component) for component in value]


def summarize(obj, key_name: str, epsilon: float) -> dict:
    keys = obj.data.shape_keys.key_blocks
    basis = keys["Basis"]
    key = keys[key_name]
    rows = []
    for index, (base, target) in enumerate(zip(basis.data, key.data, strict=True)):
        delta = target.co - base.co
        magnitude = float(delta.length)
        if magnitude <= epsilon:
            continue
        rows.append({
            "index": index,
            "magnitude": magnitude,
            "basis": obj.matrix_world @ base.co,
            "target": obj.matrix_world @ target.co,
        })
    if not rows:
        raise RuntimeError(f"Shape Key has no changed vertices: {obj.name}/{key_name}")
    rows.sort(key=lambda row: row["magnitude"], reverse=True)

    def group_payload(group: list[dict]) -> dict:
        basis_centroid = sum((row["basis"] for row in group), Vector()) / len(group)
        target_centroid = sum((row["target"] for row in group), Vector()) / len(group)
        total_weight = sum(row["magnitude"] for row in group)
        weighted_basis = sum((row["basis"] * row["magnitude"] for row in group), Vector()) / total_weight
        weighted_target = sum((row["target"] * row["magnitude"] for row in group), Vector()) / total_weight
        return {
            "count": len(group),
            "minimumMagnitude": min(row["magnitude"] for row in group),
            "maximumMagnitude": max(row["magnitude"] for row in group),
            "basisCentroid": vec(basis_centroid),
            "targetCentroid": vec(target_centroid),
            "weightedBasisCentroid": vec(weighted_basis),
            "weightedTargetCentroid": vec(weighted_target),
            "basisBounds": {
                "minimum": [float(min(row["basis"][axis] for row in group)) for axis in range(3)],
                "maximum": [float(max(row["basis"][axis] for row in group)) for axis in range(3)],
            },
        }

    quantiles = {}
    for percent in (1, 2, 5, 10, 20, 40, 100):
        count = max(1, int(math.ceil(len(rows) * percent / 100.0)))
        quantiles[str(percent)] = group_payload(rows[:count])
    all_payload = group_payload(rows)
    return {
        "object": obj.name,
        "key": key_name,
        "changedVertexCount": len(rows),
        "all": all_payload,
        "topDisplacementPercent": quantiles,
    }


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    source = bpy.data.objects[job["sourceFaceObject"]]
    stock = bpy.data.objects[job["stockFaceObject"]]
    epsilon = float(job.get("changedVertexEpsilon", 1.0e-7))
    result = {
        "schema": "kkchara.headmod.h03-visible-anchor-candidates.v1",
        "status": "READ_ONLY_VISIBLE_ANCHOR_CANDIDATES_INSPECTED",
        "blend": bpy.data.filepath,
        "job": str(job_path),
        "source": {
            "mouth": summarize(source, job["mouthDiagnosticKey"], epsilon),
            "eye": summarize(source, job["eyeDiagnosticKey"], epsilon),
        },
        "stock": {
            "mouth": summarize(stock, job["stockMouthDiagnosticKey"], epsilon),
            "eye": summarize(stock, job["stockEyeDiagnosticKey"], epsilon),
        },
    }
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        output = args.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite inspection report: {output}")
        output.write_text(serialized + "\n", encoding="utf-8")
    print("H03_VISIBLE_ANCHORS " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
