"""Inspect an H02 candidate and an imported stock-head FBX without saving either scene."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def args_after_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stock-fbx", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    return parser.parse_args(args_after_dash())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().lower()


def vector(value) -> list[float]:
    return [float(component) for component in value]


def matrix(value) -> list[list[float]]:
    return [[float(component) for component in row] for row in value]


def world_points(obj, indices=None) -> list[Vector]:
    vertices = obj.data.vertices
    selected = range(len(vertices)) if indices is None else indices
    return [obj.matrix_world @ vertices[index].co for index in selected]


def bounds(points: list[Vector]) -> dict:
    if not points:
        return {"count": 0, "minimum": None, "maximum": None, "center": None, "size": None}
    minimum = Vector((min(p[i] for p in points) for i in range(3)))
    maximum = Vector((max(p[i] for p in points) for i in range(3)))
    return {
        "count": len(points),
        "minimum": vector(minimum),
        "maximum": vector(maximum),
        "center": vector((minimum + maximum) * 0.5),
        "size": vector(maximum - minimum),
    }


def material_regions(obj) -> list[dict]:
    by_slot: dict[int, set[int]] = {}
    for polygon in obj.data.polygons:
        by_slot.setdefault(int(polygon.material_index), set()).update(int(i) for i in polygon.vertices)
    rows = []
    for slot_index, indices in sorted(by_slot.items()):
        material = obj.material_slots[slot_index].material if slot_index < len(obj.material_slots) else None
        rows.append(
            {
                "slot": slot_index,
                "material": material.name if material else None,
                "boundsWorld": bounds(world_points(obj, sorted(indices))),
            }
        )
    return rows


def shapekey_region(obj, key_name: str, epsilon: float = 1.0e-7) -> dict:
    shape_keys = obj.data.shape_keys
    if shape_keys is None or key_name not in shape_keys.key_blocks:
        return {"key": key_name, "present": False}
    basis = shape_keys.key_blocks["Basis"]
    key = shape_keys.key_blocks[key_name]
    indices = [
        index
        for index, (base_point, key_point) in enumerate(zip(basis.data, key.data, strict=True))
        if (key_point.co - base_point.co).length > epsilon
    ]
    basis_world = [obj.matrix_world @ basis.data[index].co for index in indices]
    negative = [point for point in basis_world if point.x < 0.0]
    positive = [point for point in basis_world if point.x >= 0.0]
    centroid = (
        sum(basis_world, Vector()) / len(basis_world)
        if basis_world
        else None
    )
    return {
        "key": key_name,
        "present": True,
        "changedVertexCount": len(indices),
        "basisRegionWorld": bounds(basis_world),
        "basisCentroidWorld": vector(centroid) if centroid is not None else None,
        "negativeXBasisRegionWorld": bounds(negative),
        "positiveXBasisRegionWorld": bounds(positive),
    }


def object_row(obj) -> dict:
    row = {
        "name": obj.name,
        "type": obj.type,
        "parent": obj.parent.name if obj.parent else None,
        "location": vector(obj.location),
        "rotationEuler": vector(obj.rotation_euler),
        "scale": vector(obj.scale),
        "matrixWorld": matrix(obj.matrix_world),
        "dimensions": vector(obj.dimensions),
    }
    if obj.type == "MESH":
        row.update(
            {
                "dataName": obj.data.name,
                "vertexCount": len(obj.data.vertices),
                "polygonCount": len(obj.data.polygons),
                "boundsWorld": bounds(world_points(obj)),
                "materials": [slot.material.name if slot.material else None for slot in obj.material_slots],
                "materialRegions": material_regions(obj),
                "shapeKeys": (
                    [key.name for key in obj.data.shape_keys.key_blocks]
                    if obj.data.shape_keys is not None
                    else []
                ),
                "alignmentRegions": [
                    shapekey_region(obj, "eye_face.f00_def_cl_0"),
                    shapekey_region(obj, "kuti_face.f00_def_op_0"),
                ],
            }
        )
    elif obj.type == "ARMATURE":
        row["boneCount"] = len(obj.data.bones)
    return row


def main() -> None:
    args = parse_args()
    stock_fbx = args.stock_fbx.resolve()
    report = args.report.resolve()
    candidate = Path(bpy.data.filepath).resolve()
    if not candidate.is_file() or not stock_fbx.is_file():
        raise FileNotFoundError("Candidate Blend or stock FBX is missing")
    if report.exists():
        raise FileExistsError(f"Refusing to overwrite report: {report}")

    candidate_objects = sorted(list(bpy.context.scene.objects), key=lambda obj: obj.name)
    before = set(bpy.data.objects)
    result = bpy.ops.import_scene.fbx(
        filepath=str(stock_fbx),
        use_anim=False,
        use_image_search=False,
        automatic_bone_orientation=False,
    )
    if result != {"FINISHED"}:
        raise RuntimeError(f"Stock FBX import failed: {result}")
    stock_objects = sorted(set(bpy.data.objects) - before, key=lambda obj: obj.name)

    stock_imported_rows = [object_row(obj) for obj in stock_objects]
    stock_armatures = [obj for obj in stock_objects if obj.type == "ARMATURE" and obj.parent is None]
    if len(stock_armatures) != 1:
        raise RuntimeError(f"Expected one imported stock root armature, found {len(stock_armatures)}")
    stock_armature = stock_armatures[0]
    imported_scale = vector(stock_armature.scale)
    if any(abs(component - 0.01) > 1.0e-6 for component in imported_scale):
        raise RuntimeError(f"Stock root armature did not import at scale 0.01: {imported_scale}")
    stock_armature.scale = (1.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    stock_scale_one_rows = [object_row(obj) for obj in stock_objects]

    payload = {
        "schema": "kkchara.headmod.h03-template-alignment-input-inspection.v1",
        "status": "H03_TEMPLATE_ALIGNMENT_INPUTS_INSPECTED_READ_ONLY",
        "candidateBlend": {"path": str(candidate), "sha256": sha256(candidate)},
        "stockFbx": {"path": str(stock_fbx), "sha256": sha256(stock_fbx)},
        "fbxImportOptions": {
            "use_anim": False,
            "use_image_search": False,
            "automatic_bone_orientation": False,
        },
        "candidateObjects": [object_row(obj) for obj in candidate_objects],
        "stockObjectsImported": stock_imported_rows,
        "stockScaleNormalization": {
            "rootObject": stock_armature.name,
            "importedScale": imported_scale,
            "normalizedScale": vector(stock_armature.scale),
            "uniformGain": 100.0,
        },
        "stockObjectsAtScaleOne": stock_scale_one_rows,
        "mutationPolicy": "READ_ONLY_INPUTS_NO_BLEND_SAVE",
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "report": str(report)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
