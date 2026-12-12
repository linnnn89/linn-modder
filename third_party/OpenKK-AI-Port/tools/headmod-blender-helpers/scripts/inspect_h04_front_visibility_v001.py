"""Classify H04 donor polygon centers against the target from the canonical front view."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def main() -> None:
    args = arguments()
    job = json.loads(args.job.resolve().read_text(encoding="utf-8"))
    target = bpy.data.objects[job["targetFaceObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    target_world = [target.matrix_world @ vertex.co for vertex in target.data.vertices]
    donor_world = [donor.matrix_world @ vertex.co for vertex in donor.data.vertices]
    target_bvh = BVHTree.FromPolygons(
        target_world,
        [tuple(polygon.vertices) for polygon in target.data.polygons],
        all_triangles=False,
    )
    all_y = [float(point.y) for point in target_world] + [float(point.y) for point in donor_world]
    ray_origin_y = min(all_y) - max(1.0, max(all_y) - min(all_y))
    ray_distance = max(all_y) - ray_origin_y + 1.0
    tolerance = 0.000001
    counts = {"inFrontOfTarget": 0, "behindTarget": 0, "noTargetHit": 0}
    maximum_front_distance = 0.0
    for polygon in donor.data.polygons:
        center = sum((donor_world[index] for index in polygon.vertices), Vector()) / len(polygon.vertices)
        hit, _normal, _face, _distance = target_bvh.ray_cast(
            Vector((float(center.x), ray_origin_y, float(center.z))),
            Vector((0.0, 1.0, 0.0)),
            ray_distance,
        )
        if hit is None:
            counts["noTargetHit"] += 1
        elif float(center.y) < float(hit.y) - tolerance:
            counts["inFrontOfTarget"] += 1
            maximum_front_distance = max(maximum_front_distance, float(hit.y) - float(center.y))
        else:
            counts["behindTarget"] += 1
    payload = {
        "schema": "kkchara.headmod.h04-front-visibility-inspection.v1",
        "blend": bpy.data.filepath,
        "viewDirection": "NEGATIVE_Y_TO_POSITIVE_Y",
        "donorPolygonCount": len(donor.data.polygons),
        "polygonCenterClassification": counts,
        "maximumDonorDistanceInFrontOfTarget": maximum_front_distance,
        "sourceMutationsSaved": 0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
