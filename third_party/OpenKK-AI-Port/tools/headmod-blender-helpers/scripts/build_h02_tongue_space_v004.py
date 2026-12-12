"""Build H02 V004 by anchoring tongue roots in the oral cavity.

V003 matched tutorial silhouettes but amplified whole-tongue translations.  This
fail-if-exists correction preserves the posterior tongue at its Basis coordinates,
smoothly blends the middle, and keeps the authored exposed tip.  No topology,
materials, non-tongue Shape Key coordinates, hair, or rig data are changed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


JOB_SCHEMA = "kkchara.headmod.h02-tutorial-job.v2"
RECIPE_REVISION = "TONGUE_SPATIAL_ANCHOR_V004"
BUILD_STATUS = "CANDIDATE_H02_V004_TONGUE_ROOT_ANCHORED_PENDING_FRESH_OPEN_AUDIT_AND_USER_REVIEW"


PREVIEW_SPECS = [
    ("neutral_front", None, "front", False),
    ("f20_front", "kuti_face.f20_0", "front", False),
    ("f20_profile_left_nohair", "kuti_face.f20_0", "profile_left", True),
    ("f20_profile_right_nohair", "kuti_face.f20_0", "profile_right", True),
    ("f20_oblique_nohair", "kuti_face.f20_0", "oblique", True),
    ("f21_front", "kuti_face.f21_lick_op_0", "front", False),
    ("f21_profile_nohair", "kuti_face.f21_lick_op_0", "profile_left", True),
    ("f22_internal_front", "kuti_face.f22_suck_op_0", "front", False),
    ("f24_front", "kuti_face.f24_optongue_op_0", "front", False),
    ("f24_profile_left_nohair", "kuti_face.f24_optongue_op_0", "profile_left", True),
    ("f24_profile_right_nohair", "kuti_face.f24_optongue_op_0", "profile_right", True),
    ("f24_oblique_nohair", "kuti_face.f24_optongue_op_0", "oblique", True),
]


def load_base_module():
    path = Path(__file__).with_name("build_h02_tutorial_groups.py")
    spec = importlib.util.spec_from_file_location("h02_tutorial_builder_helpers_v002", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load H02 helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    return parser.parse_args(argv)


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def key_coordinates(key_block) -> np.ndarray:
    coordinates = np.empty(len(key_block.data) * 3, dtype=np.float64)
    key_block.data.foreach_get("co", coordinates)
    return coordinates.reshape((-1, 3))


def tongue_topology(obj: bpy.types.Object, material_name: str) -> dict:
    material_index = next(
        (
            index
            for index, slot in enumerate(obj.material_slots)
            if slot.material is not None and slot.material.name == material_name
        ),
        None,
    )
    if material_index is None:
        raise RuntimeError(f"Tongue material is missing from {obj.name}: {material_name}")
    vertices = sorted(
        {
            int(vertex)
            for polygon in obj.data.polygons
            if polygon.material_index == material_index
            for vertex in polygon.vertices
        }
    )
    vertex_set = set(vertices)
    edges = [tuple(int(value) for value in edge.vertices) for edge in obj.data.edges if set(edge.vertices) <= vertex_set]
    if not vertices or not edges:
        raise RuntimeError("Tongue material did not resolve a connected mesh")
    adjacency = {vertex: set() for vertex in vertices}
    for left, right in edges:
        adjacency[left].add(right)
        adjacency[right].add(left)
    remaining = set(vertices)
    components = []
    while remaining:
        seed = remaining.pop()
        component = {seed}
        stack = [seed]
        while stack:
            current = stack.pop()
            for neighbor in adjacency[current]:
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    component.add(neighbor)
                    stack.append(neighbor)
        components.append(sorted(component))
    return {
        "materialIndex": material_index,
        "vertices": vertices,
        "edges": edges,
        "connectedComponents": components,
    }


def tongue_axis_partition(basis: np.ndarray, tongue_vertices: list[int], config: dict) -> dict:
    points = basis[tongue_vertices]
    centered = points - points.mean(axis=0)
    _u, singular_values, axes = np.linalg.svd(centered, full_matrices=False)
    axis = axes[0].copy()
    if axis[1] < 0.0:
        axis *= -1.0
    projections = points @ axis
    tip_threshold = float(np.quantile(projections, float(config["tipFullQuantile"])))
    root_threshold = float(np.quantile(projections, float(config["rootAnchorQuantile"])))
    if not root_threshold > tip_threshold:
        raise RuntimeError("Tongue root/tip projection thresholds are invalid")
    linear = np.clip((root_threshold - projections) / (root_threshold - tip_threshold), 0.0, 1.0)
    factors = linear * linear * (3.0 - 2.0 * linear)
    root_local = np.flatnonzero(factors <= 1e-12)
    tip_local = np.flatnonzero(factors >= 1.0 - 1e-12)
    if len(root_local) < 8 or len(tip_local) < 8:
        raise RuntimeError(f"Tongue partition is too small: root={len(root_local)}, tip={len(tip_local)}")
    return {
        "axis": axis,
        "singularValues": singular_values,
        "projections": projections,
        "tipThreshold": tip_threshold,
        "rootThreshold": root_threshold,
        "factors": factors,
        "rootLocalIndices": root_local,
        "tipLocalIndices": tip_local,
    }


def spatial_stats(
    basis: np.ndarray,
    target: np.ndarray,
    topology: dict,
    partition: dict,
) -> dict:
    tongue_vertices = topology["vertices"]
    basis_tongue = basis[tongue_vertices]
    target_tongue = target[tongue_vertices]
    delta = target_tongue - basis_tongue
    lengths = np.linalg.norm(delta, axis=1)
    root_lengths = lengths[partition["rootLocalIndices"]]
    tip_lengths = lengths[partition["tipLocalIndices"]]
    global_to_local = {vertex: index for index, vertex in enumerate(tongue_vertices)}
    edge_ratios = []
    for left, right in topology["edges"]:
        left_local = global_to_local[left]
        right_local = global_to_local[right]
        basis_length = np.linalg.norm(basis_tongue[left_local] - basis_tongue[right_local])
        target_length = np.linalg.norm(target_tongue[left_local] - target_tongue[right_local])
        if basis_length > 1e-10:
            edge_ratios.append(float(target_length / basis_length))
    return {
        "tongueVertexCount": len(tongue_vertices),
        "connectedComponentCount": len(topology["connectedComponents"]),
        "rootVertexCount": int(len(root_lengths)),
        "tipVertexCount": int(len(tip_lengths)),
        "rootMaxDelta": float(root_lengths.max()) if len(root_lengths) else 0.0,
        "rootMeanDelta": float(root_lengths.mean()) if len(root_lengths) else 0.0,
        "tipMaxDelta": float(tip_lengths.max()) if len(tip_lengths) else 0.0,
        "tipMeanDelta": float(tip_lengths.mean()) if len(tip_lengths) else 0.0,
        "minimumY": float(target_tongue[:, 1].min()),
        "maximumY": float(target_tongue[:, 1].max()),
        "minimumZ": float(target_tongue[:, 2].min()),
        "maximumZ": float(target_tongue[:, 2].max()),
        "maxEdgeStretchRatio": max(edge_ratios),
        "minEdgeStretchRatio": min(edge_ratios),
    }


def anchor_tongue_key(
    obj: bpy.types.Object,
    key_name: str,
    basis: np.ndarray,
    topology: dict,
    partition: dict,
) -> dict:
    key = obj.data.shape_keys.key_blocks.get(key_name)
    if key is None:
        raise RuntimeError(f"Required tongue Shape Key is missing: {key_name}")
    before = key_coordinates(key)
    after = before.copy()
    vertices = topology["vertices"]
    factors = partition["factors"][:, None]
    after[vertices] = basis[vertices] + (before[vertices] - basis[vertices]) * factors
    key.data.foreach_set("co", after.astype(np.float32).reshape(-1))
    reread = key_coordinates(key)
    return {
        "name": key_name,
        "before": spatial_stats(basis, before, topology, partition),
        "after": spatial_stats(basis, reread, topology, partition),
        "nonTongueMaxChange": float(
            np.linalg.norm((reread - before)[sorted(set(range(len(basis))) - set(vertices))], axis=1).max()
        ),
    }


def reset_shape_values(objects: list[bpy.types.Object]) -> None:
    for obj in objects:
        if obj.data.shape_keys is not None:
            for key in obj.data.shape_keys.key_blocks:
                key.value = 0.0


def world_bounds(objects: list[bpy.types.Object]) -> tuple[Vector, Vector]:
    points = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    minimum = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
    maximum = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
    return minimum, maximum


def aim_camera(camera: bpy.types.Object, target: Vector) -> None:
    camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()


def render_previews(job: dict, face: bpy.types.Object, mayuge: bpy.types.Object) -> list[dict]:
    preview_directory = Path(job["previewDirectory"]).resolve()
    if preview_directory.exists():
        raise RuntimeError(f"Refusing to reuse H02 V004 preview directory: {preview_directory}")
    preview_directory.mkdir(parents=True)
    hair = [bpy.data.objects[name] for name in job["retainedHairObjects"]]
    original_hair_state = {
        obj.name: (obj.hide_viewport, obj.hide_render, obj.hide_get())
        for obj in hair
    }
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = 768
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.display.shading.show_shadows = True
    scene.display.shading.show_cavity = True
    scene.display.shading.show_specular_highlight = True
    scene.world.color = (0.055, 0.055, 0.055)

    minimum, maximum = world_bounds([face, mayuge])
    center = (minimum + maximum) * 0.5
    dimensions = maximum - minimum
    distance = max(dimensions) * 4.0
    camera_data = bpy.data.cameras.new("H02_V004_TONGUE_SPACE_CAMERA_DATA")
    camera_data.type = "ORTHO"
    camera_data.clip_start = 0.001
    camera_data.clip_end = max(1000.0, distance * 10.0)
    camera_data.ortho_scale = max(dimensions.x, dimensions.z) * 1.12
    camera = bpy.data.objects.new("H02_V004_TONGUE_SPACE_CAMERA", camera_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    outputs = []
    for label, key_name, view, hide_hair in PREVIEW_SPECS:
        reset_shape_values([face, mayuge])
        if key_name is not None:
            face.data.shape_keys.key_blocks[key_name].value = 1.0
        for obj in hair:
            obj.hide_viewport = hide_hair
            obj.hide_render = hide_hair
            obj.hide_set(hide_hair)
        if view == "front":
            camera.location = Vector((center.x, minimum.y - distance, center.z))
        elif view == "profile_left":
            camera.location = Vector((minimum.x - distance, center.y, center.z))
        elif view == "profile_right":
            camera.location = Vector((maximum.x + distance, center.y, center.z))
        elif view == "oblique":
            camera.location = Vector((minimum.x - distance * 0.58, minimum.y - distance * 0.72, center.z + distance * 0.20))
        else:
            raise RuntimeError(f"Unsupported H02 V004 preview view: {view}")
        aim_camera(camera, center)
        output = preview_directory / f"H02_v004_{label}.png"
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        outputs.append(
            {
                "label": label,
                "shapeKey": key_name,
                "view": view,
                "hairHidden": hide_hair,
                "path": str(output),
                "bytes": output.stat().st_size,
            }
        )
    reset_shape_values([face, mayuge])
    for obj in hair:
        hidden_viewport, hidden_render, hidden_set = original_hair_state[obj.name]
        obj.hide_viewport = hidden_viewport
        obj.hide_render = hidden_render
        obj.hide_set(hidden_set)
    scene.camera = None
    bpy.data.objects.remove(camera, do_unlink=True)
    bpy.data.cameras.remove(camera_data)
    actual = [Path(item["path"]).name for item in outputs]
    if actual != job["expectedPreviewFiles"]:
        raise RuntimeError(f"H02 V004 preview contract mismatch: {actual}")
    return outputs


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA:
        raise RuntimeError(f"Unsupported H02 V004 job schema: {job.get('schema')}")
    if job.get("recipeRevision") != RECIPE_REVISION:
        raise RuntimeError(f"Unexpected H02 V004 recipe revision: {job.get('recipeRevision')}")

    source = Path(job["sourceCandidateBlend"]).resolve()
    accepted_h01 = Path(job["acceptedH01Blend"]).resolve()
    authority_path = Path(job["authorityDefinition"]).resolve()
    tutorial_blend = Path(job["tutorialBlend"]).resolve()
    output_blend = Path(job["outputBlend"]).resolve()
    build_report = Path(job["buildReport"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if normalized(bpy.data.filepath) != normalized(source):
        raise RuntimeError(f"Open blend is not the declared H02 V003 input: {bpy.data.filepath}")
    for path in (output_blend, build_report, audit_path):
        if path.exists():
            raise RuntimeError(f"Refusing to overwrite H02 V004 output: {path}")
    output_blend.parent.mkdir(parents=True, exist_ok=True)

    pinned = {
        "sourceCandidateSha256": (source, job["sourceCandidateSha256"]),
        "acceptedH01Sha256": (accepted_h01, job["acceptedH01Sha256"]),
        "authoritySha256": (authority_path, job["authoritySha256"]),
        "tutorialBlendSha256": (tutorial_blend, job["tutorialBlendSha256"]),
    }
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned H02 V004 input hash mismatch for {label}: {actual}")

    authority = read_json(authority_path)
    expected_face_names = [
        entry["name"] for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}
    ]
    expected_mayuge_names = [entry["name"] for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("H02 V004 face/mayuge carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("H02 V004 armature is missing")
    if [key.name for key in face.data.shape_keys.key_blocks] != ["Basis"] + expected_face_names:
        raise RuntimeError("H02 V003 face key order does not match tutorial authority")
    if [key.name for key in mayuge.data.shape_keys.key_blocks] != ["Basis"] + expected_mayuge_names:
        raise RuntimeError("H02 V003 mayuge key order does not match tutorial authority")

    helpers = load_base_module()
    rig_before = helpers.armature_signature(armature)
    if rig_before["boneCount"] != 641 or rig_before["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"H02 V004 input rig mismatch: {rig_before}")
    basis = key_coordinates(face.data.shape_keys.key_blocks[0])
    topology = tongue_topology(face, job["tongueSpatial"]["materialName"])
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError(f"Source tongue is not one connected component: {len(topology['connectedComponents'])}")
    if len(topology["vertices"]) != int(job["tongueSpatial"]["expectedTongueVertices"]):
        raise RuntimeError(f"Unexpected tongue vertex count: {len(topology['vertices'])}")
    partition = tongue_axis_partition(basis, topology["vertices"], job["tongueSpatial"])
    key_reports = [
        anchor_tongue_key(face, key_name, basis, topology, partition)
        for key_name in job["tongueSpatial"]["anchoredKeys"]
    ]
    for report in key_reports:
        if report["nonTongueMaxChange"] > 1e-8:
            raise RuntimeError(f"Tongue correction changed non-tongue vertices: {report}")
        if report["after"]["rootMaxDelta"] > float(job["tongueSpatial"]["maxRootDelta"]):
            raise RuntimeError(f"Tongue root is not anchored for {report['name']}: {report['after']['rootMaxDelta']}")
        exposure_limit = float(job["tongueSpatial"]["exposureMinimumYMaximum"][report["name"]])
        if report["after"]["minimumY"] > exposure_limit:
            raise RuntimeError(
                f"Tongue tip does not extend far enough for {report['name']}: "
                f"{report['after']['minimumY']} > {exposure_limit}"
            )
        if report["after"]["tipMeanDelta"] <= float(job["tongueSpatial"]["minimumTipMeanDelta"]):
            raise RuntimeError(f"Tongue tip has insufficient displacement for {report['name']}: {report['after']}")
        if report["after"]["maxEdgeStretchRatio"] > float(job["tongueSpatial"]["maxEdgeStretchRatio"]):
            raise RuntimeError(f"Tongue edge stretch is excessive for {report['name']}: {report['after']}")

    internal_reports = []
    for key_name in job["tongueSpatial"]["internalKeys"]:
        target = key_coordinates(face.data.shape_keys.key_blocks[key_name])
        stats = spatial_stats(basis, target, topology, partition)
        lower_bound = float(job["tongueSpatial"]["internalMinimumYLowerBound"][key_name])
        if stats["minimumY"] < lower_bound:
            raise RuntimeError(f"Internal tongue escaped the mouth for {key_name}: {stats['minimumY']} < {lower_bound}")
        internal_reports.append({"name": key_name, "stats": stats, "minimumYLowerBound": lower_bound})

    previews = render_previews(job, face, mayuge)
    reset_shape_values([face, mayuge])
    scene = bpy.context.scene
    scene["h02_tutorial_schema"] = JOB_SCHEMA
    scene["h02_tutorial_status"] = BUILD_STATUS
    scene["h02_tutorial_job"] = str(job_path)
    scene["h02_source_candidate"] = str(source)
    scene["h02_source_candidate_sha256"] = job["sourceCandidateSha256"]
    scene["h02_tongue_recipe_revision"] = RECIPE_REVISION
    scene["h02_tongue_material"] = job["tongueSpatial"]["materialName"]
    scene["h02_tongue_vertex_count"] = len(topology["vertices"])
    scene["h02_tongue_root_threshold"] = float(partition["rootThreshold"])
    scene["h02_tongue_tip_threshold"] = float(partition["tipThreshold"])
    scene["h02_tongue_axis"] = json.dumps([float(value) for value in partition["axis"]])
    bpy.ops.wm.save_as_mainfile(filepath=str(output_blend), compress=True, check_existing=False)
    rig_after = helpers.armature_signature(bpy.data.objects[job["armatureObject"]])
    if rig_after != rig_before:
        raise RuntimeError("H02 V004 tongue correction changed the armature")

    payload = {
        "schema": "kkchara.headmod.h02-tongue-space-build-report.v4",
        "status": BUILD_STATUS,
        "qualification": "TONGUE_SPACE_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "outputBlend": str(output_blend),
        "outputBytes": output_blend.stat().st_size,
        "inputSource": {"path": str(source), "sha256": sha256_file(source)},
        "armature": rig_after,
        "tongueTopology": {
            "materialName": job["tongueSpatial"]["materialName"],
            "materialIndex": topology["materialIndex"],
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
        },
        "tonguePartition": {
            "principalAxis": [float(value) for value in partition["axis"]],
            "singularValues": [float(value) for value in partition["singularValues"]],
            "tipThreshold": float(partition["tipThreshold"]),
            "rootThreshold": float(partition["rootThreshold"]),
            "tipVertexCount": int(len(partition["tipLocalIndices"])),
            "rootVertexCount": int(len(partition["rootLocalIndices"])),
        },
        "anchoredKeys": key_reports,
        "internalKeys": internal_reports,
        "previews": previews,
    }
    write_json(build_report, payload)
    print(json.dumps({"status": BUILD_STATUS, "output": str(output_blend)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
