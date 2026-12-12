from __future__ import annotations

import hashlib
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


SCHEMA = "kkchara.native-body-snapshot.v1"
COLLECTION_NAME = "KKChara_MakerBodySnapshot"
ARMATURE_NAME = "KKChara_MakerBody_Armature"
BIND_OBJECT_NAME = "KKChara_MakerBody_BindAuthority"
RUNTIME_OBJECT_NAME = "KKChara_MakerBody_EvaluatedTarget"

_UNITY_TO_BLENDER = np.asarray(
    (
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, -1.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ),
    dtype=np.float64,
)
_BLENDER_TO_UNITY = np.linalg.inv(_UNITY_TO_BLENDER)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _file_records(document: dict) -> dict[str, dict]:
    records = {}
    for record in document.get("dataFiles", []):
        role = str(record.get("role", ""))
        if not role or role in records:
            raise ValueError(f"Invalid or duplicate native body data role: {role!r}")
        records[role] = record
    return records


def _load_array(directory: Path, records: dict[str, dict], role: str) -> np.ndarray:
    if role not in records:
        raise KeyError(f"Native body snapshot is missing required role: {role}")
    record = records[role]
    path = (directory / str(record["file"])).resolve()
    if path.parent != directory.resolve() or not path.is_file():
        raise FileNotFoundError(f"Native body payload is missing or escapes its capture: {path}")
    if path.stat().st_size != int(record["bytes"]):
        raise ValueError(f"Native body payload byte count differs for {role}: {path}")
    if _sha256(path) != str(record["sha256"]).upper():
        raise ValueError(f"Native body payload SHA-256 differs for {role}: {path}")
    element_type = str(record["elementType"])
    dtype = {
        "float32-le": np.dtype("<f4"),
        "int32-le": np.dtype("<i4"),
        "uint8": np.dtype("u1"),
    }.get(element_type)
    if dtype is None:
        raise ValueError(f"Unsupported native body element type: {element_type}")
    components = int(record["components"])
    count = int(record["count"])
    values = np.fromfile(path, dtype=dtype)
    expected = components * count
    if values.size != expected:
        raise ValueError(f"Native body payload element count differs for {role}: {values.size} != {expected}")
    return values.reshape((count, components))


def _unity_matrix(values) -> np.ndarray:
    matrix = np.asarray(values, dtype=np.float64)
    if matrix.size != 16:
        raise ValueError("Expected a 4x4 Unity matrix")
    return matrix.reshape((4, 4))


def _blender_matrix(values) -> Matrix:
    unity = _unity_matrix(values)
    converted = _UNITY_TO_BLENDER @ unity @ _BLENDER_TO_UNITY
    return Matrix(tuple(tuple(float(value) for value in row) for row in converted))


def _transform_points(points: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    homogeneous = np.concatenate(
        (np.asarray(points, dtype=np.float64), np.ones((len(points), 1), dtype=np.float64)),
        axis=1,
    )
    transformed = (matrix @ homogeneous.T).T
    return transformed[:, :3] / transformed[:, 3:4]


def _unity_points_to_blender(points: np.ndarray) -> np.ndarray:
    return _transform_points(points, _UNITY_TO_BLENDER).astype(np.float32)


def _transform_normals(normals: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    normal_matrix = np.linalg.inv(matrix[:3, :3]).T
    transformed = np.asarray(normals, dtype=np.float64) @ normal_matrix.T
    lengths = np.linalg.norm(transformed, axis=1)
    valid = lengths > 1.0e-12
    transformed[valid] /= lengths[valid, None]
    return transformed.astype(np.float32)


def _unity_normals_to_blender(normals: np.ndarray) -> np.ndarray:
    return _transform_normals(normals, _UNITY_TO_BLENDER)


def _remove_previous_snapshot() -> None:
    collection = bpy.data.collections.get(COLLECTION_NAME)
    if collection is not None:
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)


def _new_collection() -> bpy.types.Collection:
    _remove_previous_snapshot()
    collection = bpy.data.collections.new(COLLECTION_NAME)
    bpy.context.scene.collection.children.link(collection)
    return collection


def _mesh_from_snapshot(
    name: str,
    vertices: np.ndarray,
    faces: list[tuple[int, int, int]],
    material_indices: list[int],
    materials: list[str],
    uv_sets: list[tuple[str, np.ndarray]],
    normals: np.ndarray | None,
    colors: np.ndarray | None,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(vertices.tolist(), [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)

    for material_name in materials:
        safe_name = material_name or "KKChara_Material"
        material = bpy.data.materials.get(safe_name)
        if material is None:
            material = bpy.data.materials.new(safe_name)
            material.diffuse_color = (0.10, 0.42, 0.68, 1.0)
        mesh.materials.append(material)
    for polygon, material_index in zip(mesh.polygons, material_indices):
        polygon.material_index = min(material_index, max(0, len(mesh.materials) - 1))

    for layer_name, coordinates in uv_sets:
        if coordinates.shape != (len(vertices), 2):
            continue
        layer = mesh.uv_layers.new(name=layer_name)
        for loop in mesh.loops:
            coordinate = coordinates[loop.vertex_index]
            layer.data[loop.index].uv = (float(coordinate[0]), float(coordinate[1]))
    if normals is not None and normals.shape == (len(vertices), 3):
        mesh.normals_split_custom_set_from_vertices(normals.tolist())
    if colors is not None and colors.shape == (len(vertices), 4):
        attribute = mesh.color_attributes.new(name="Col", type="BYTE_COLOR", domain="POINT")
        normalized = colors.astype(np.float32) / 255.0 if colors.dtype == np.uint8 else colors.astype(np.float32)
        for index, value in enumerate(normalized):
            attribute.data[index].color = tuple(float(component) for component in value)
    return obj


def _topology(document: dict, directory: Path, records: dict[str, dict]):
    faces: list[tuple[int, int, int]] = []
    material_indices: list[int] = []
    for submesh in sorted(document.get("subMeshes", []), key=lambda item: int(item["index"])):
        triangles = _load_array(directory, records, str(submesh["triangleRole"]))
        material_index = int(submesh.get("materialIndex", submesh["index"]))
        for triangle in triangles:
            faces.append((int(triangle[0]), int(triangle[1]), int(triangle[2])))
            material_indices.append(material_index)
    return faces, material_indices


def _unique_bone_names(bones: list[dict]) -> dict[str, str]:
    counts: dict[str, int] = {}
    result: dict[str, str] = {}
    for bone in bones:
        name = str(bone["name"])
        counts[name] = counts.get(name, 0) + 1
    for bone in bones:
        path = str(bone["path"])
        name = str(bone["name"])
        # Blender bone names have a 63-byte UTF-8 limit. Expanding a duplicate
        # name to its entire Unity path causes silent truncation, breaking pose
        # lookup and potentially the palette. Keep the exact identity as a prop.
        if counts[name] == 1 and len(name.encode("utf-8")) <= 63:
            result[path] = name
        else:
            prefix = name.encode("utf-8")[:49].decode("utf-8", errors="ignore")
            suffix = hashlib.sha256(path.encode("utf-8")).hexdigest()[:12]
            result[path] = f"{prefix}__{suffix}"
    if len(set(result.values())) != len(result):
        raise ValueError("Native bone identities do not map to unique Blender names")
    return result


def _bone_authority_matrix(bone: dict) -> Matrix:
    values = bone.get("bindRootMatrix") if int(bone.get("skinIndex", -1)) >= 0 else None
    if not isinstance(values, list) or len(values) != 16:
        values = bone.get("currentRootMatrix")
    matrix = _blender_matrix(values)
    rotation = matrix.to_3x3().normalized().to_4x4()
    rotation.translation = matrix.translation
    return rotation


def _create_armature(
    collection: bpy.types.Collection,
    bones: list[dict],
) -> tuple[bpy.types.Object, dict[int, str]]:
    armature = bpy.data.armatures.new(ARMATURE_NAME + "_Data")
    armature_obj = bpy.data.objects.new(ARMATURE_NAME, armature)
    collection.objects.link(armature_obj)
    armature_obj.show_in_front = True
    names = _unique_bone_names(bones)
    records_by_path = {str(bone["path"]): bone for bone in bones}
    children: dict[str, list[str]] = {}
    for bone in bones:
        children.setdefault(str(bone.get("parentPath", "")), []).append(str(bone["path"]))

    previous_active = bpy.context.view_layer.objects.active
    previous_mode = previous_active.mode if previous_active is not None else "OBJECT"
    if previous_active is not None and previous_active.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.objects.active = armature_obj
    armature_obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    created = {}
    for bone in sorted(bones, key=lambda item: (str(item["path"]).count("/"), str(item["path"]))):
        path = str(bone["path"])
        edit_bone = armature.edit_bones.new(names[path])
        matrix = _bone_authority_matrix(bone)
        # A zero-length EditBone cannot retain a requested orientation.
        edit_bone.tail = (0.0, 0.012, 0.0)
        edit_bone.matrix = matrix
        child_distances = []
        for child_path in children.get(path, []):
            child = records_by_path.get(child_path)
            if child is None:
                continue
            # Never subtract a skin bone's bind origin from a helper's current
            # origin. Measure the captured child offset in the parent's frame,
            # then express that vector in this display/rest frame.
            offset = (_blender_matrix(bone["currentRootMatrix"]).inverted()
                      @ _blender_matrix(child["currentRootMatrix"]).translation)
            distance = (matrix.to_3x3() @ offset).length
            if distance > 1.0e-5:
                child_distances.append(distance)
        edit_bone.length = max(0.004, min(0.12, min(child_distances) if child_distances else 0.012))
        created[path] = edit_bone
    for bone in bones:
        path = str(bone["path"])
        parent_path = str(bone.get("parentPath", ""))
        # Older captures omitted intermediate cf_d_*/p_* helpers. This fallback
        # remains for legacy previews; the v2 hierarchy policy exports every
        # direct parent and does not need it.
        while parent_path and parent_path not in created:
            parent_path = parent_path.rsplit("/", 1)[0] if "/" in parent_path else ""
        if parent_path in created:
            created[path].parent = created[parent_path]
            created[path].use_connect = False
    bpy.ops.object.mode_set(mode="POSE")
    for bone in bones:
        imported = armature.bones[names[str(bone["path"])]]
        imported["kkchara_source_bone_name"] = str(bone["name"])
        imported["kkchara_source_bone_path"] = str(bone["path"])
        imported["kkchara_source_parent_path"] = str(bone.get("parentPath", ""))
    for bone in sorted(bones, key=lambda item: (str(item["path"]).count("/"), str(item["path"]))):
        current = bone.get("currentRootMatrix")
        pose_bone = armature_obj.pose.bones.get(names[str(bone["path"])])
        if pose_bone is not None and isinstance(current, list) and len(current) == 16:
            pose_bone.matrix = _blender_matrix(current)
            # The setter uses the evaluated parent. Batch writes without an
            # update solve every descendant against a stale parent pose.
            bpy.context.view_layer.update()

    # EditBone rest frames are rigid, while native bindposes can contain scale.
    # Dedicated hidden skin adapters preserve inverse binds without changing
    # the native bones' captured transforms. These belong to the capture
    # reconstruction only, never to a P2 production skeleton.
    bpy.ops.object.mode_set(mode="EDIT")
    skin_names = {}
    for bone in bones:
        if int(bone.get("skinIndex", -1)) < 0:
            continue
        parent = armature.edit_bones[names[str(bone["path"])]]
        adapter = armature.edit_bones.new("__NativeBind__" + parent.name)
        adapter.tail = (0.0, 0.012, 0.0)
        adapter.matrix = parent.matrix.copy()
        adapter.length = parent.length
        adapter.parent = parent
        skin_names[int(bone["skinIndex"])] = adapter.name
    bpy.ops.object.mode_set(mode="OBJECT")
    adapters = armature.collections.new("Native bind adapters (capture only)")
    for bone in bones:
        if int(bone.get("skinIndex", -1)) < 0:
            continue
        adapter = armature_obj.pose.bones[skin_names[int(bone["skinIndex"])]]
        adapter.bone["kkchara_role"] = "capture_bind_adapter"
        adapter.bone["kkchara_source_bone_path"] = str(bone["path"])
        adapters.assign(adapter.bone)
        adapter.matrix = (_blender_matrix(bone["currentRootMatrix"])
                          @ _blender_matrix(bone["bindPose"])
                          @ adapter.bone.matrix_local)
        bpy.context.view_layer.update()
    adapters.is_visible = False
    armature_obj.select_set(False)
    if previous_active is not None and previous_active.name in bpy.data.objects:
        bpy.context.view_layer.objects.active = previous_active
        if previous_mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode=previous_mode)
            except RuntimeError:
                pass

    armature_obj["kkchara_schema"] = SCHEMA
    armature_obj["kkchara_rig_usage"] = "CAPTURE_RECONSTRUCTION_NOT_P2_PRODUCTION"
    armature_obj["kkchara_root_bone_path"] = next(
        (str(bone["path"]) for bone in bones if str(bone["name"]) == "p_cf_body_00"),
        "",
    )
    return armature_obj, skin_names


def _evaluated_reconstruction_error(obj, runtime_vertices, armature_obj, bones):
    """Check Blender's actual deform result, not only source-array algebra."""
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        actual = np.asarray([v.co[:] for v in mesh.vertices], dtype=np.float64)
        if actual.shape != runtime_vertices.shape:
            raise ValueError("Evaluated native body topology differs from capture")
        errors = np.linalg.norm(actual - runtime_vertices, axis=1)
    finally:
        evaluated.to_mesh_clear()
    names = _unique_bone_names(bones)
    pose_error = max(float(np.max(np.abs(
        np.asarray(armature_obj.pose.bones[names[str(b["path"])]].matrix)
        - np.asarray(_blender_matrix(b["currentRootMatrix"]))))) for b in bones)
    return float(errors.max()), float(np.sqrt(np.mean(errors ** 2))), pose_error


def _assign_skinning(
    obj: bpy.types.Object,
    armature_obj: bpy.types.Object,
    skin_names: dict[int, str],
    weights: np.ndarray,
    indices: np.ndarray,
) -> None:
    groups = {index: obj.vertex_groups.new(name=name) for index, name in skin_names.items()}
    for vertex_index in range(len(weights)):
        for influence in range(4):
            weight = float(weights[vertex_index, influence])
            bone_index = int(indices[vertex_index, influence])
            if weight > 0.0 and bone_index in groups:
                groups[bone_index].add((vertex_index,), weight, "REPLACE")
    modifier = obj.modifiers.new(name="KKChara Native Skin", type="ARMATURE")
    modifier.object = armature_obj


def _assign_blend_shapes(
    obj: bpy.types.Object,
    document: dict,
    directory: Path,
    records: dict[str, dict],
) -> int:
    shapes = list(document.get("blendShapes", []))
    if not shapes:
        return 0
    basis = obj.shape_key_add(name="Basis", from_mix=False)
    basis_vertices = np.asarray([vertex.co[:] for vertex in basis.data], dtype=np.float32)
    created = 0
    for shape in sorted(shapes, key=lambda item: int(item.get("index", 0))):
        frames = list(shape.get("frames", []))
        for frame in sorted(frames, key=lambda item: int(item.get("index", 0))):
            role = str(frame.get("deltaPositionRole", ""))
            if not role or role not in records:
                continue
            # Blend-shape deltas are vectors, but unlike normals they must retain magnitude.
            deltas_unity = np.asarray(_load_array(directory, records, role), dtype=np.float64)
            deltas_blender = deltas_unity @ _UNITY_TO_BLENDER[:3, :3].T
            shape_name = str(shape.get("name", "BlendShape"))
            if len(frames) > 1:
                shape_name += "__frame_" + str(frame.get("weight", frame.get("index", 0)))
            key = obj.shape_key_add(name=shape_name, from_mix=False)
            coordinates = basis_vertices + deltas_blender.astype(np.float32)
            for index, coordinate in enumerate(coordinates):
                key.data[index].co = tuple(float(value) for value in coordinate)
            key.slider_min = 0.0
            key.slider_max = 1.0
            created += 1
    return created


def _reconstruction_error(
    raw_positions: np.ndarray,
    runtime_positions: np.ndarray,
    weights: np.ndarray,
    indices: np.ndarray,
    bones: list[dict],
) -> tuple[float, float]:
    by_skin = {
        int(bone["skinIndex"]): bone
        for bone in bones
        if int(bone.get("skinIndex", -1)) >= 0
    }
    raw_h = np.concatenate(
        (raw_positions.astype(np.float64), np.ones((len(raw_positions), 1), dtype=np.float64)),
        axis=1,
    )
    predicted = np.zeros((len(raw_positions), 3), dtype=np.float64)
    for influence in range(4):
        for skin_index in np.unique(indices[:, influence]):
            mask = indices[:, influence] == skin_index
            weighted = weights[mask, influence].astype(np.float64)
            if not np.any(weighted > 0.0):
                continue
            bone = by_skin.get(int(skin_index))
            if bone is None:
                raise ValueError(f"Snapshot weights reference missing skin bone {skin_index}")
            current = _unity_matrix(bone["currentRootMatrix"])
            bind_pose = _unity_matrix(bone["bindPose"])
            transformed = (current @ bind_pose @ raw_h[mask].T).T[:, :3]
            predicted[mask] += transformed * weighted[:, None]
    distances = np.linalg.norm(predicted - runtime_positions.astype(np.float64), axis=1)
    return float(np.max(distances)), float(np.sqrt(np.mean(distances * distances)))


def _export_fbx(
    output_path: Path,
    armature_obj: bpy.types.Object,
    bind_obj: bpy.types.Object,
    runtime_obj: bpy.types.Object,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    selected = list(bpy.context.selected_objects)
    active = bpy.context.view_layer.objects.active
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    for obj in (armature_obj, bind_obj, runtime_obj):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = armature_obj
    result = bpy.ops.export_scene.fbx(
        filepath=str(output_path),
        use_selection=True,
        object_types={"ARMATURE", "MESH"},
        global_scale=1.0,
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_NONE",
        axis_forward="-Z",
        axis_up="Y",
        add_leaf_bones=False,
        use_armature_deform_only=False,
        bake_anim=False,
        use_custom_props=True,
        use_tspace=True,
        path_mode="AUTO",
    )
    for obj in (armature_obj, bind_obj, runtime_obj):
        obj.select_set(False)
    for obj in selected:
        if obj.name in bpy.data.objects:
            obj.select_set(True)
    if active is not None and active.name in bpy.data.objects:
        bpy.context.view_layer.objects.active = active
    if "FINISHED" not in result:
        raise RuntimeError(f"Blender FBX export failed: {result}")


def import_native_body_snapshot(
    capture_directory: str | Path,
    manifest_name: str,
    *,
    export_fbx: bool = True,
    export_directory: str = "",
) -> dict:
    directory = Path(capture_directory).expanduser().resolve()
    manifest_path = (directory / manifest_name).resolve()
    if manifest_path.parent != directory or not manifest_path.is_file():
        raise FileNotFoundError(f"Native body manifest is missing or escapes its capture: {manifest_path}")
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"Unsupported native body snapshot schema: {document.get('schema')!r}")
    records = _file_records(document)
    raw_positions = _load_array(directory, records, "rawPositions")
    runtime_positions = _load_array(directory, records, "runtimePositions")
    weights = _load_array(directory, records, "weights")
    indices = _load_array(directory, records, "boneIndices")
    vertex_count = int(document["vertexCount"])
    if any(len(values) != vertex_count for values in (raw_positions, runtime_positions, weights, indices)):
        raise ValueError("Native body vertex, runtime, and skinning array counts differ")
    if int(document["skinBoneCount"]) != int(document["bindPoseCount"]):
        raise ValueError("Native body bones[] and bindposes[] counts differ")

    faces, material_indices = _topology(document, directory, records)
    renderer_to_character = _unity_matrix(document["rendererToCharacterMatrix"])
    bind_vertices = _unity_points_to_blender(raw_positions)
    runtime_vertices = _unity_points_to_blender(runtime_positions)
    bind_normals = None
    if "rawNormals" in records:
        bind_normals = _unity_normals_to_blender(_load_array(directory, records, "rawNormals"))
    runtime_normals = (
        _unity_normals_to_blender(_load_array(directory, records, "runtimeNormals"))
        if "runtimeNormals" in records
        else None
    )
    colors = _load_array(directory, records, "colors") if "colors" in records else None
    uv_sets = []
    for index in range(4):
        role = f"uv{index}"
        if role in records:
            uv_sets.append(("map" + str(index), _load_array(directory, records, role)))

    collection = _new_collection()
    materials = [str(value) for value in document.get("materials", [])]
    bind_obj = _mesh_from_snapshot(
        BIND_OBJECT_NAME,
        bind_vertices,
        faces,
        material_indices,
        materials,
        uv_sets,
        bind_normals,
        colors,
        collection,
    )
    runtime_obj = _mesh_from_snapshot(
        RUNTIME_OBJECT_NAME,
        runtime_vertices,
        faces,
        material_indices,
        materials,
        uv_sets,
        runtime_normals,
        colors,
        collection,
    )
    runtime_obj.display_type = "WIRE"
    runtime_obj.show_in_front = True
    runtime_obj.color = (0.0, 0.75, 1.0, 0.35)
    armature_obj, skin_names = _create_armature(collection, list(document.get("bones", [])))
    _assign_skinning(bind_obj, armature_obj, skin_names, weights, indices)
    imported_blend_shapes = _assign_blend_shapes(
        bind_obj,
        document,
        directory,
        records,
    )

    max_error, rms_error = _reconstruction_error(
        raw_positions,
        runtime_positions,
        weights,
        indices,
        list(document.get("bones", [])),
    )
    evaluated_max, evaluated_rms, pose_error = _evaluated_reconstruction_error(
        bind_obj, runtime_vertices, armature_obj, list(document["bones"]),
    )
    reconstruction_ok = max(max_error, evaluated_max, pose_error) <= 5.0e-5
    for obj, role in (
        (bind_obj, "bind_authority"),
        (runtime_obj, "evaluated_target"),
        (armature_obj, "capture_reconstruction_armature"),
    ):
        obj["kkchara_schema"] = SCHEMA
        obj["kkchara_role"] = role
        obj["kkchara_capture_directory"] = str(directory)
        obj["kkchara_renderer_path"] = str(document.get("rendererPath", ""))
        obj["kkchara_root_bone_path"] = str(document.get("rootBonePath", ""))
        obj["kkchara_skeleton_root_path"] = str(document.get("skeletonRootPath", ""))
        obj["kkchara_hierarchy_root_path"] = str(document.get("hierarchyRootPath", ""))
        obj["kkchara_hierarchy_root_parent_path"] = str(document.get("hierarchyRootParentPath", ""))
        obj["kkchara_pose_mode"] = str(document.get("poseMode", ""))
        obj["kkchara_runtime_reconstruction_max_error_m"] = max_error
        obj["kkchara_runtime_reconstruction_rms_error_m"] = rms_error

    output_path = None
    if export_fbx and reconstruction_ok:
        output_root = Path(export_directory).expanduser().resolve() if export_directory else directory
        output_path = output_root / "MakerBody_NativeSnapshot_v001.fbx"
        _export_fbx(output_path, armature_obj, bind_obj, runtime_obj)

    report = {
        "schema": "kkchara.native-body-fbx-export-report.v1",
        "sourceManifest": str(manifest_path),
        "sourceManifestSha256": _sha256(manifest_path),
        "vertexCount": vertex_count,
        "triangleCount": len(faces),
        "subMeshCount": int(document["subMeshCount"]),
        "uvSetCount": len(uv_sets),
        "skinBoneCount": int(document["skinBoneCount"]),
        "hierarchyBoneCount": int(document["hierarchyBoneCount"]),
        "bindPoseCount": int(document["bindPoseCount"]),
        "blendShapeCount": int(document.get("blendShapeCount", 0)),
        "importedBlendShapeKeys": imported_blend_shapes,
        "rootBoneName": str(document.get("rootBoneName", "")),
        "rootBonePath": str(document.get("rootBonePath", "")),
        "poseMode": str(document.get("poseMode", "")),
        "runtimeReconstructionMaxErrorMeters": max_error,
        "runtimeReconstructionRmsErrorMeters": rms_error,
        "runtimeReconstructionStatus": "PASS" if reconstruction_ok else "REVIEW_REQUIRED",
        "blenderEvaluatedMaxErrorMeters": evaluated_max,
        "blenderEvaluatedRmsErrorMeters": evaluated_rms,
        "blenderNativePoseMatrixMaxError": pose_error,
        "rigUsage": "CAPTURE_RECONSTRUCTION_NOT_P2_PRODUCTION",
        "captureBindAdapterCount": len(skin_names),
        "fbx": str(output_path) if output_path is not None else "",
        "fbxSha256": _sha256(output_path) if output_path is not None else "",
        "fbxBytes": output_path.stat().st_size if output_path is not None else 0,
        "objects": {
            "armature": armature_obj.name,
            "bindAuthority": bind_obj.name,
            "evaluatedTarget": runtime_obj.name,
        },
    }
    report_root = Path(export_directory).expanduser().resolve() if export_directory else directory
    report_root.mkdir(parents=True, exist_ok=True)
    report_path = report_root / "maker-body-native-fbx-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report["reportPath"] = str(report_path)
    if not reconstruction_ok:
        raise ValueError("Native Blender reconstruction failed; FBX withheld. See " + str(report_path))
    return report
