"""Read-only inventory for the H05 four-UV and official-neck map0 stage."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

import bpy


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--target", default="H02_FACE_MORPH_CARRIER")
    parser.add_argument("--donor", default="H04_OFFICIAL_NECK_STATIC")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def uv_hash(layer: bpy.types.MeshUVLoopLayer) -> str:
    digest = hashlib.sha256()
    for item in layer.uv:
        digest.update(struct.pack("<2d", float(item.vector.x), float(item.vector.y)))
    return digest.hexdigest()


def uv_record(mesh: bpy.types.Mesh, layer: bpy.types.MeshUVLoopLayer) -> dict:
    points = [(float(item.vector.x), float(item.vector.y)) for item in layer.uv]
    return {
        "name": layer.name,
        "activeRender": bool(layer.active_render),
        "loopCount": len(points),
        "minimum": [min((p[i] for p in points), default=0.0) for i in range(2)],
        "maximum": [max((p[i] for p in points), default=0.0) for i in range(2)],
        "sha256": uv_hash(layer),
    }


def material_record(material: bpy.types.Material | None) -> dict:
    if material is None:
        return {"name": None, "images": []}
    images = []
    if material.use_nodes and material.node_tree:
        for node in material.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image:
                image = node.image
                images.append({
                    "node": node.name,
                    "image": image.name,
                    "size": list(image.size),
                    "filepath": image.filepath,
                    "packed": image.packed_file is not None,
                })
    return {"name": material.name, "images": images}


def object_record(obj: bpy.types.Object) -> dict:
    mesh = obj.data
    return {
        "name": obj.name,
        "vertices": len(mesh.vertices),
        "polygons": len(mesh.polygons),
        "loops": len(mesh.loops),
        "shapeKeys": [key.name for key in mesh.shape_keys.key_blocks] if mesh.shape_keys else [],
        "uvLayers": [uv_record(mesh, layer) for layer in mesh.uv_layers],
        "activeUv": mesh.uv_layers.active.name if mesh.uv_layers.active else None,
        "materials": [material_record(material) for material in mesh.materials],
        "modifiers": [{"name": modifier.name, "type": modifier.type} for modifier in obj.modifiers],
        "parent": obj.parent.name if obj.parent else None,
    }


def main() -> None:
    args = arguments()
    blend = Path(bpy.data.filepath).resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite inventory: {output}")
    target = bpy.data.objects[args.target]
    donor = bpy.data.objects[args.donor]
    payload = {
        "schema": "kkchara.headmod.h05-uv-map-input-inventory.v1",
        "status": "READ_ONLY_H05_UV_INPUT_INVENTORIED",
        "blend": {"path": str(blend), "sha256": sha256_file(blend), "bytes": blend.stat().st_size},
        "target": object_record(target),
        "officialNeck": object_record(donor),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "targetUv": [item["name"] for item in payload["target"]["uvLayers"]],
        "officialUv": [item["name"] for item in payload["officialNeck"]["uvLayers"]],
        "targetMaterials": payload["target"]["materials"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
