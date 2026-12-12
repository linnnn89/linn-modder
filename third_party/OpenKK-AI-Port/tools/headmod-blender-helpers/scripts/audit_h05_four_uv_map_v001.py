"""Fresh-open audit for H05 four-UV reconstruction and official-neck map0 remap."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from build_h05_four_uv_map_v001 import (
    mesh_geometry_hash,
    sha256_file,
    shape_key_hash,
    uv_bounds,
    uv_hash,
    weight_hash,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def load_source_objects(path: Path, names: list[str]) -> list[bpy.types.Object]:
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        missing = [name for name in names if name not in data_from.objects]
        if missing:
            raise RuntimeError(f"Input objects missing: {missing}")
        data_to.objects = names
    return list(data_to.objects)


def close_vector(actual: list[float], expected: list[float], tolerance: float = 1.0e-7) -> bool:
    return all(abs(float(a) - float(e)) <= tolerance for a, e in zip(actual, expected, strict=True))


def material_slots_equivalent(current: bpy.types.Object, loaded_source: bpy.types.Object) -> bool:
    current_names = [material.name if material else None for material in current.data.materials]
    source_names = [material.name if material else None for material in loaded_source.data.materials]
    if len(current_names) != len(source_names):
        return False
    for current_name, source_name in zip(current_names, source_names, strict=True):
        if current_name is None or source_name is None:
            if current_name != source_name:
                return False
            continue
        # Appending the input objects into an already-open output adds Blender's numeric ID suffix.
        if source_name != current_name and not source_name.startswith(current_name + "."):
            return False
    return True


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open H05 output")
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open H05 output hash differs from build report")
    if sha256_file(job_path) != report["job"]["sha256"]:
        raise RuntimeError("H05 job hash differs from build report")
    if audit_path.exists():
        raise FileExistsError("Refusing to overwrite H05 audit")
    names = [job["targetFaceObject"], job["officialNeckObject"]]
    target = bpy.data.objects[names[0]]
    donor = bpy.data.objects[names[1]]
    source_target, source_donor = load_source_objects(Path(job["inputBlend"]).resolve(), names)
    for current, source in ((target, source_target), (donor, source_donor)):
        if mesh_geometry_hash(current) != mesh_geometry_hash(source):
            raise RuntimeError(f"Fresh-open geometry changed: {current.name}")
        if weight_hash(current) != weight_hash(source):
            raise RuntimeError(f"Fresh-open weights changed: {current.name}")
        if not material_slots_equivalent(current, source):
            raise RuntimeError(f"Fresh-open material slots changed: {current.name}")
        if [(modifier.name, modifier.type) for modifier in current.modifiers] != [(modifier.name, modifier.type) for modifier in source.modifiers]:
            raise RuntimeError(f"Fresh-open modifiers changed: {current.name}")
    if shape_key_hash(target) != shape_key_hash(source_target):
        raise RuntimeError("Fresh-open target Shape Keys changed")
    expected_names = list(job["uvLayerNames"])
    target_names = [layer.name for layer in target.data.uv_layers]
    donor_names = [layer.name for layer in donor.data.uv_layers]
    if target_names != expected_names or donor_names != expected_names:
        raise RuntimeError(f"Fresh-open four-UV names/order failed: target={target_names}, donor={donor_names}")
    for obj in (target, donor):
        for layer in obj.data.uv_layers:
            if len(layer.uv) != len(obj.data.loops):
                raise RuntimeError(f"Fresh-open UV data length failed: {obj.name}/{layer.name}")
            for item in layer.uv:
                if not math.isfinite(float(item.vector.x)) or not math.isfinite(float(item.vector.y)):
                    raise RuntimeError(f"Fresh-open non-finite UV: {obj.name}/{layer.name}")
    target_hashes = [uv_hash(layer) for layer in target.data.uv_layers]
    if len(set(target_hashes)) != 1:
        raise RuntimeError("Target map0-map3 are not exact duplicates of the restored source UV")
    actual_bounds = uv_bounds(donor.data.uv_layers["map0"])
    expected_bounds = job["officialMap0TargetBounds"]
    if not close_vector(actual_bounds["minimum"], expected_bounds["minimum"]) or not close_vector(actual_bounds["maximum"], expected_bounds["maximum"]):
        raise RuntimeError(f"Official map0 target bounds failed: {actual_bounds}")
    payload = {
        "schema": "kkchara.headmod.h05-four-uv-map-fresh-open-audit.v1",
        "status": job["auditStatus"],
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "geometryPreservedFromUserCompliantInput": True,
        "shapeKeysPreservedFromUserCompliantInput": True,
        "vertexWeightsPreservedFromUserCompliantInput": True,
        "materialsPreservedFromUserCompliantInput": True,
        "modifiersPreservedFromUserCompliantInput": True,
        "meshObjectsRemainSeparate": target.name in bpy.data.objects and donor.name in bpy.data.objects,
        "target": {
            "uvLayers": [{"name": layer.name, "loops": len(layer.uv), "sha256": uv_hash(layer)} for layer in target.data.uv_layers],
            "fourMapsAreExactCopies": True,
            "shapeKeys": len(target.data.shape_keys.key_blocks) - 1 if target.data.shape_keys else 0,
        },
        "officialNeck": {
            "uvLayers": [{"name": layer.name, "loops": len(layer.uv), "sha256": uv_hash(layer), "bounds": uv_bounds(layer)} for layer in donor.data.uv_layers],
            "map0TargetBounds": actual_bounds,
            "map0TargetImage": job["targetImage"],
        },
        "eligibleForUserUvVisualReview": True,
        "meshJoinAllowed": False,
        "fbxAllowed": False,
        "sb3Allowed": False,
    }
    with audit_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "geometryPreserved": True,
        "shapeKeys": payload["target"]["shapeKeys"],
        "targetUvLayers": target_names,
        "officialUvLayers": donor_names,
        "officialMap0Bounds": actual_bounds,
        "meshJoined": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
