"""Restore four UV maps and remap only the official-neck map0 per video 5."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def mesh_geometry_hash(obj: bpy.types.Object) -> str:
    digest = hashlib.sha256()
    for vertex in obj.data.vertices:
        digest.update(struct.pack("<3d", *[float(value) for value in vertex.co]))
    for polygon in obj.data.polygons:
        digest.update(struct.pack("<I", len(polygon.vertices)))
        for index in polygon.vertices:
            digest.update(struct.pack("<I", int(index)))
        digest.update(struct.pack("<I", int(polygon.material_index)))
    return digest.hexdigest()


def shape_key_hash(obj: bpy.types.Object) -> str:
    digest = hashlib.sha256()
    if not obj.data.shape_keys:
        return digest.hexdigest()
    for key in obj.data.shape_keys.key_blocks:
        digest.update(key.name.encode("utf-8"))
        digest.update(b"\0")
        for point in key.data:
            digest.update(struct.pack("<3d", *[float(value) for value in point.co]))
    return digest.hexdigest()


def weight_hash(obj: bpy.types.Object) -> str:
    digest = hashlib.sha256()
    for vertex in obj.data.vertices:
        digest.update(struct.pack("<I", vertex.index))
        for item in sorted(vertex.groups, key=lambda value: value.group):
            digest.update(struct.pack("<Id", int(item.group), float(item.weight)))
    return digest.hexdigest()


def rebuild_mesh_storage(obj: bpy.types.Object) -> dict:
    """Replace a zero-length CustomData mesh block while preserving semantic payloads."""
    old = obj.data
    old_name = old.name
    vertices = [tuple(float(value) for value in vertex.co) for vertex in old.vertices]
    edges = [tuple(int(value) for value in edge.vertices) for edge in old.edges]
    faces = [tuple(int(value) for value in polygon.vertices) for polygon in old.polygons]
    polygon_state = [
        (int(polygon.material_index), bool(polygon.use_smooth)) for polygon in old.polygons
    ]
    materials = list(old.materials)
    group_state = [
        {"index": int(group.index), "name": group.name, "lockWeight": bool(group.lock_weight)}
        for group in obj.vertex_groups
    ]
    weights = [
        [(int(item.group), float(item.weight)) for item in vertex.groups]
        for vertex in old.vertices
    ]
    shape_state = []
    shape_settings = None
    if old.shape_keys:
        shape_settings = {
            "useRelative": bool(old.shape_keys.use_relative),
            "evalTime": float(old.shape_keys.eval_time),
        }
        for key in old.shape_keys.key_blocks:
            shape_state.append({
                "name": key.name,
                "coordinates": [tuple(float(value) for value in point.co) for point in key.data],
                "relativeKey": key.relative_key.name if key.relative_key else None,
                "interpolation": key.interpolation,
                "mute": bool(key.mute),
                "sliderMin": float(key.slider_min),
                "sliderMax": float(key.slider_max),
                "value": float(key.value),
                "vertexGroup": key.vertex_group,
            })
    replacement = bpy.data.meshes.new(f"{old_name}_H05_STORAGE_REBUILD")
    replacement.from_pydata(vertices, edges, faces)
    replacement.update(calc_edges=True)
    for material in materials:
        replacement.materials.append(material)
    for polygon, state in zip(replacement.polygons, polygon_state, strict=True):
        polygon.material_index, polygon.use_smooth = state
    obj.data = replacement
    if obj.vertex_groups:
        obj.vertex_groups.clear()
    recreated_groups = {}
    for state in group_state:
        group = obj.vertex_groups.new(name=state["name"])
        group.lock_weight = state["lockWeight"]
        recreated_groups[state["index"]] = group
    for vertex_index, assignments in enumerate(weights):
        for group_index, weight in assignments:
            recreated_groups[group_index].add([vertex_index], weight, "REPLACE")
    if shape_state:
        created = {}
        for state in shape_state:
            key = obj.shape_key_add(name=state["name"], from_mix=False)
            for point, coordinates in zip(key.data, state["coordinates"], strict=True):
                point.co = coordinates
            key.interpolation = state["interpolation"]
            key.mute = state["mute"]
            key.slider_min = state["sliderMin"]
            key.slider_max = state["sliderMax"]
            key.value = state["value"]
            key.vertex_group = state["vertexGroup"]
            created[state["name"]] = key
        for state in shape_state:
            if state["relativeKey"]:
                created[state["name"]].relative_key = created[state["relativeKey"]]
        replacement.shape_keys.use_relative = shape_settings["useRelative"]
        replacement.shape_keys.eval_time = shape_settings["evalTime"]
    bpy.data.meshes.remove(old)
    replacement.name = old_name
    return {
        "vertices": len(vertices),
        "edges": len(edges),
        "polygons": len(faces),
        "shapeKeys": len(shape_state),
        "vertexGroups": len(group_state),
        "reason": "input CustomData UV arrays had zero length and Blender could not allocate usable replacement UV layers",
    }


def uv_hash(layer: bpy.types.MeshUVLoopLayer) -> str:
    digest = hashlib.sha256()
    for item in layer.uv:
        digest.update(struct.pack("<2d", float(item.vector.x), float(item.vector.y)))
    return digest.hexdigest()


def uv_bounds(layer: bpy.types.MeshUVLoopLayer) -> dict:
    points = [(float(item.vector.x), float(item.vector.y)) for item in layer.uv]
    return {
        "minimum": [min(point[i] for point in points) for i in range(2)],
        "maximum": [max(point[i] for point in points) for i in range(2)],
    }


def load_reference_objects(path: Path, names: list[str]) -> list[bpy.types.Object]:
    with bpy.data.libraries.load(str(path), link=False) as (data_from, data_to):
        missing = [name for name in names if name not in data_from.objects]
        if missing:
            raise RuntimeError(f"UV reference objects missing: {missing}")
        data_to.objects = names
    if any(obj is None for obj in data_to.objects):
        raise RuntimeError("Failed to load UV reference objects")
    return list(data_to.objects)


def clear_uv_layers(mesh: bpy.types.Mesh) -> None:
    while mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[-1])


def copy_target_uvs(target: bpy.types.Object, reference: bpy.types.Object, names: list[str]) -> dict:
    if len(target.data.vertices) != len(reference.data.vertices) or len(target.data.polygons) != len(reference.data.polygons):
        raise RuntimeError("Target topology count differs from intact v013 UV reference")
    if any(tuple(poly.vertices) != tuple(ref.vertices) for poly, ref in zip(target.data.polygons, reference.data.polygons, strict=True)):
        raise RuntimeError("Target polygon topology differs from intact v013 UV reference")
    if len(reference.data.uv_layers) != 1 or len(reference.data.uv_layers[0].uv) != len(target.data.loops):
        raise RuntimeError("Intact target UV reference is unavailable")
    source = reference.data.uv_layers[0]
    clear_uv_layers(target.data)
    hashes = {}
    for index, name in enumerate(names):
        layer = target.data.uv_layers.new(name=name, do_init=False)
        for loop_index, item in enumerate(source.uv):
            layer.uv[loop_index].vector = item.vector
        layer.active_render = index == 0
        hashes[name] = uv_hash(layer)
    target.data.uv_layers.active_index = 0
    return hashes


def coordinate_key(vector: Vector) -> tuple[float, float, float]:
    return tuple(round(float(value), 9) for value in vector)


def transfer_official_uvs(current: bpy.types.Object, reference: bpy.types.Object, names: list[str]) -> dict:
    if [layer.name for layer in reference.data.uv_layers] != names:
        raise RuntimeError("Official UV reference does not contain map0-map3 in order")
    if any(len(layer.uv) != len(reference.data.loops) for layer in reference.data.uv_layers):
        raise RuntimeError("Official UV reference layer data is incomplete")
    reference_polygons = defaultdict(list)
    for polygon in reference.data.polygons:
        key = tuple(sorted(coordinate_key(reference.data.vertices[index].co) for index in polygon.vertices))
        reference_polygons[key].append(polygon.index)
    bvh = BVHTree.FromPolygons(
        [vertex.co.copy() for vertex in reference.data.vertices],
        [tuple(polygon.vertices) for polygon in reference.data.polygons],
        all_triangles=True,
    )
    clear_uv_layers(current.data)
    layers = [current.data.uv_layers.new(name=name, do_init=False) for name in names]
    exact_polygons = 0
    fallback_polygons = 0
    fallback_distances = []
    for polygon in current.data.polygons:
        key = tuple(sorted(coordinate_key(current.data.vertices[index].co) for index in polygon.vertices))
        matches = reference_polygons.get(key, [])
        if len(matches) == 1 and len(reference.data.polygons[matches[0]].vertices) == len(polygon.vertices):
            ref_polygon = reference.data.polygons[matches[0]]
            ref_loop_by_coord = {
                coordinate_key(reference.data.vertices[reference.data.loops[loop_index].vertex_index].co): loop_index
                for loop_index in ref_polygon.loop_indices
            }
            for loop_index in polygon.loop_indices:
                coord = coordinate_key(current.data.vertices[current.data.loops[loop_index].vertex_index].co)
                ref_loop = ref_loop_by_coord[coord]
                for layer, ref_layer in zip(layers, reference.data.uv_layers, strict=True):
                    layer.uv[loop_index].vector = ref_layer.uv[ref_loop].vector
            exact_polygons += 1
            continue
        fallback_polygons += 1
        for loop_index in polygon.loop_indices:
            point = current.data.vertices[current.data.loops[loop_index].vertex_index].co
            location, _normal, ref_polygon_index, distance = bvh.find_nearest(point)
            if location is None or ref_polygon_index is None:
                raise RuntimeError("Official UV nearest-surface transfer failed")
            fallback_distances.append(float(distance))
            ref_polygon = reference.data.polygons[ref_polygon_index]
            if len(ref_polygon.vertices) != 3:
                raise RuntimeError("Official UV reference is expected to be triangulated")
            ref_vertices = [reference.data.vertices[index].co for index in ref_polygon.vertices]
            ref_loops = list(ref_polygon.loop_indices)
            for layer, ref_layer in zip(layers, reference.data.uv_layers, strict=True):
                uv3 = [Vector((*ref_layer.uv[index].vector, 0.0)) for index in ref_loops]
                result = barycentric_transform(location, *ref_vertices, *uv3)
                layer.uv[loop_index].vector = result.xy
    for index, layer in enumerate(layers):
        layer.active_render = index == 0
    current.data.uv_layers.active_index = 0
    return {
        "exactPolygons": exact_polygons,
        "fallbackPolygons": fallback_polygons,
        "fallbackSamples": len(fallback_distances),
        "fallbackDistance": {
            "minimum": min(fallback_distances, default=0.0),
            "mean": sum(fallback_distances) / len(fallback_distances) if fallback_distances else 0.0,
            "maximum": max(fallback_distances, default=0.0),
        },
    }


def remap_layer_to_bounds(layer: bpy.types.MeshUVLoopLayer, target_bounds: dict) -> tuple[dict, dict]:
    source = uv_bounds(layer)
    source_min = source["minimum"]
    source_max = source["maximum"]
    target_min = [float(value) for value in target_bounds["minimum"]]
    target_max = [float(value) for value in target_bounds["maximum"]]
    spans = [source_max[i] - source_min[i] for i in range(2)]
    if min(spans) <= 1.0e-12:
        raise RuntimeError("Recovered official map0 has a degenerate UV extent")
    for item in layer.uv:
        u, v = float(item.vector.x), float(item.vector.y)
        item.vector.x = target_min[0] + (u - source_min[0]) / spans[0] * (target_max[0] - target_min[0])
        item.vector.y = target_min[1] + (v - source_min[1]) / spans[1] * (target_max[1] - target_min[1])
    return source, uv_bounds(layer)


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != "kkchara.headmod.h05-four-uv-map-job.v1":
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    reference_blend = Path(job["uvReferenceBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned user-compliant input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("User-compliant input hash mismatch")
    if sha256_file(reference_blend) != job["uvReferenceBlendSha256"]:
        raise RuntimeError("Intact v013 UV reference hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H05 output or report")
    if bpy.context.object is not None and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    target = bpy.data.objects[job["targetFaceObject"]]
    donor = bpy.data.objects[job["officialNeckObject"]]
    target_geometry_before = mesh_geometry_hash(target)
    donor_geometry_before = mesh_geometry_hash(donor)
    target_shapes_before = shape_key_hash(target)
    target_weights_before = weight_hash(target)
    donor_weights_before = weight_hash(donor)
    target_materials_before = [material.name if material else None for material in target.data.materials]
    donor_materials_before = [material.name if material else None for material in donor.data.materials]
    target_modifiers_before = [(modifier.name, modifier.type) for modifier in target.modifiers]
    donor_modifiers_before = [(modifier.name, modifier.type) for modifier in donor.modifiers]
    names = list(job["uvLayerNames"])
    reference_target, reference_donor = load_reference_objects(
        reference_blend, [job["targetFaceObject"], job["officialNeckObject"]]
    )
    storage_rebuild = {
        "target": rebuild_mesh_storage(target),
        "officialNeck": rebuild_mesh_storage(donor),
    }
    target_hashes = copy_target_uvs(target, reference_target, names)
    transfer = transfer_official_uvs(donor, reference_donor, names)
    donor_map0_source, donor_map0_target = remap_layer_to_bounds(
        donor.data.uv_layers["map0"], job["officialMap0TargetBounds"]
    )
    if mesh_geometry_hash(target) != target_geometry_before or mesh_geometry_hash(donor) != donor_geometry_before:
        raise RuntimeError("H05 UV work changed geometry")
    if shape_key_hash(target) != target_shapes_before:
        raise RuntimeError("H05 UV work changed target Shape Keys")
    if weight_hash(target) != target_weights_before or weight_hash(donor) != donor_weights_before:
        raise RuntimeError("H05 UV storage rebuild changed vertex weights")
    if [material.name if material else None for material in target.data.materials] != target_materials_before:
        raise RuntimeError("H05 changed target material slots")
    if [material.name if material else None for material in donor.data.materials] != donor_materials_before:
        raise RuntimeError("H05 changed official-neck material slots")
    if [(modifier.name, modifier.type) for modifier in target.modifiers] != target_modifiers_before:
        raise RuntimeError("H05 changed target modifiers")
    if [(modifier.name, modifier.type) for modifier in donor.modifiers] != donor_modifiers_before:
        raise RuntimeError("H05 changed official-neck modifiers")
    bpy.context.scene["h05_four_uv_map_status"] = job["buildStatus"]
    bpy.context.scene["h05_four_uv_map_job"] = str(job_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H05 save failed: {result}")
    payload = {
        "schema": "kkchara.headmod.h05-four-uv-map-build-report.v1",
        "status": job["buildStatus"],
        "tutorialAuthority": {"video": job["tutorialVideo"], "segment": job["tutorialUvSegment"]},
        "job": {"path": str(job_path), "sha256": sha256_file(job_path)},
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "uvReferenceBlend": {"path": str(reference_blend), "sha256": sha256_file(reference_blend)},
        "geometryChanged": False,
        "meshJoined": False,
        "meshStorageRebuilt": storage_rebuild,
        "target": {
            "object": target.name,
            "uvLayers": [{"name": layer.name, "loops": len(layer.uv), "sha256": uv_hash(layer)} for layer in target.data.uv_layers],
            "allFourLayersCopiedFromOriginalUv": len(set(target_hashes.values())) == 1,
            "shapeKeyPayloadPreserved": True,
            "vertexWeightsPreserved": True,
            "materialsPreserved": True,
            "modifiersPreserved": True,
            "vertexWeightsPreserved": True,
        },
        "officialNeck": {
            "object": donor.name,
            "uvLayers": [{"name": layer.name, "loops": len(layer.uv), "sha256": uv_hash(layer), "bounds": uv_bounds(layer)} for layer in donor.data.uv_layers],
            "referenceTransfer": transfer,
            "map0SourceBounds": donor_map0_source,
            "map0TargetBounds": donor_map0_target,
            "map0TargetImage": job["targetImage"],
            "materialsPreserved": True,
            "modifiersPreserved": True,
        },
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "nextGate": "USER_VISUAL_UV_REVIEW_BEFORE_MESH_JOIN",
        "fbxAllowed": False,
        "sb3Allowed": False,
    }
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "targetUvLayers": [item["name"] for item in payload["target"]["uvLayers"]],
        "officialUvLayers": [item["name"] for item in payload["officialNeck"]["uvLayers"]],
        "officialMap0Bounds": donor_map0_target,
        "geometryChanged": False,
        "meshJoined": False,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
