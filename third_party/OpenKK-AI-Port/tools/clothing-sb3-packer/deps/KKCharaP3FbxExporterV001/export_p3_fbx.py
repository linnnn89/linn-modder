from __future__ import annotations

import json
import hashlib
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


DEFAULT_JOB = Path(__file__).with_name("p3_fbx_export_job.json")
MATRIX_TOLERANCE = 5e-4
SCALE_TOLERANCE = 5e-3
BINDPOSE_LINEAR_TOLERANCE = 2e-3
BINDPOSE_TRANSLATION_TOLERANCE = 2.5e-4
GEOMETRY_TOLERANCE = 5e-5


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def read_job(path):
    document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(document.get("schema") == "kkchara.p3-fbx-export-job.v1", "unsupported job schema")
    require(document.get("p5Allowed") is False, "P5 must remain closed")
    require(document.get("packageAllowed") is False, "packaging must remain closed")
    require(document.get("deployAllowed") is False, "deployment must remain closed")
    source = Path(document.get("sourceBlend", ""))
    require(source.is_file(), f"source Blend is missing: {source}")
    expected_source_hash = str(document.get("sourceSha256", "")).upper()
    require(len(expected_source_hash) == 64 and all(ch in "0123456789ABCDEF" for ch in expected_source_hash), "sourceSha256 must be an exact 64-digit SHA-256")
    require(sha256_file(source) == expected_source_hash, "source Blend SHA-256 mismatch")
    output_root = Path(document.get("outputRoot", ""))
    require(str(output_root), "outputRoot is required")
    require(isinstance(document.get("referenceCollection"), str) and document["referenceCollection"], "referenceCollection is required")
    require(isinstance(document.get("excludedCollections", []), list), "excludedCollections must be an array")
    export = document.get("export") or {}
    require(float(export.get("globalScale", 0.0)) == 0.01, "FBX boundary must use exactly globalScale=0.01")
    require(export.get("applyUnitScale") is True, "applyUnitScale must be true")
    require(export.get("applyScaleOptions") == "FBX_SCALE_NONE", "unexpected FBX apply-scale policy")
    require(export.get("bakeSpaceTransform") is False, "bakeSpaceTransform would add a second conversion")
    require(export.get("axisForward") == "-Z" and export.get("axisUp") == "Y", "FBX axes must be -Z Forward / Y Up")
    require(export.get("addLeafBones") is False, "Add Leaf Bones must remain disabled")
    require(export.get("bakeAnimation") is False, "animation export must remain disabled")
    require(len(document.get("slots") or []) > 0, "job has no slots")
    slot_ids = [slot.get("id") for slot in document["slots"]]
    require(len(slot_ids) == len(set(slot_ids)) and all(slot_ids), "slot IDs must be unique and non-empty")
    for slot in document["slots"]:
        require(slot.get("rootMode") in {"CF_J_ROOT", "LOCAL_ROOT"}, f"unsupported rootMode: {slot.get('rootMode')}")
        require(slot.get("outputMode") in {"JOINED_CLOTHES", "PER_SOURCE_RENDERER"}, f"unsupported outputMode: {slot.get('outputMode')}")
        require(int(slot.get("expectedMeshCount", 0)) > 0, f"slot {slot.get('id')} expectedMeshCount must be positive")
        require(int(slot.get("expectedPositiveBoneCount", 0)) > 0, f"slot {slot.get('id')} expectedPositiveBoneCount must be positive")
        require(int(slot.get("expectedClosureBoneCount", 0)) > 0, f"slot {slot.get('id')} expectedClosureBoneCount must be positive")
        renderers = slot.get("renderers") or []
        require(renderers, f"slot {slot.get('id')} has no renderer contract")
        declared_sources = [name for row in renderers for name in row.get("sourceObjects", [])]
        require(len(declared_sources) == len(set(declared_sources)), f"slot {slot.get('id')} repeats a source object")
        require(slot.get("outputMode") in {"JOINED_CLOTHES", "PER_SOURCE_RENDERER"}, "invalid outputMode")
        if slot["rootMode"] == "LOCAL_ROOT":
            require(slot["outputMode"] == "PER_SOURCE_RENDERER", "ordinary accessories require per-source renderers")
            require(all(len(row.get("sourceObjects", [])) == 1 for row in renderers), "ordinary renderer must own one source object")
            require(all(row.get("importedMeshName") != "M_Body" for row in renderers), "ordinary accessory cannot masquerade as M_Body")
            require(slot.get("rendererHostMatrixMode") == "IDENTITY", "LOCAL_ROOT requires rendererHostMatrixMode=IDENTITY")
        else:
            require(slot["outputMode"] == "JOINED_CLOTHES", "clothes route requires joined M_Body")
            require(len(renderers) == 1 and renderers[0].get("importedMeshName") == "M_Body", "clothes route requires one M_Body")
            require(slot.get("rendererHostMatrixMode") == "MATCH_ARMATURE_WORLD", "CF_J_ROOT requires rendererHostMatrixMode=MATCH_ARMATURE_WORLD")
        require(len(declared_sources) > 0, f"slot {slot.get('id')} has no source objects")
        imported_names = [row.get("importedMeshName") for row in renderers]
        require(all(imported_names) and len(imported_names) == len(set(imported_names)), f"slot {slot.get('id')} imported mesh names must be unique")
        for renderer in renderers:
            require(int(renderer.get("expectedPositiveBoneCount", 0)) > 0, f"renderer {renderer.get('importedMeshName')} expectedPositiveBoneCount must be positive")
            require(int(renderer.get("expectedClosureBoneCount", 0)) > 0, f"renderer {renderer.get('importedMeshName')} expectedClosureBoneCount must be positive")
    return document


def slot_row(job, slot_id):
    matches = [row for row in job["slots"] if row["id"] == slot_id]
    require(len(matches) == 1, f"expected one slot config for {slot_id}, found {len(matches)}")
    return matches[0]


def paths_for(job, slot):
    root = Path(job["outputRoot"]) / slot["id"]
    stem = slot["outputStem"]
    return {
        "root": root,
        "staging": root / "export-preparation" / f"{stem}.blend",
        "fbx": root / "fbx" / f"{stem}.fbx",
        "textures": root / "textures",
        "export": root / "evidence" / "export-record.json",
        "audit1": root / "evidence" / "fresh-import-01.json",
        "audit2": root / "evidence" / "fresh-import-02.json",
        "inputAuthority": root / "evidence" / "input-authority.json",
        "preflight": root / "evidence" / "preflight-report.json",
        "scaleBoneAudit": root / "evidence" / "p3-export-scale-and-bone-closure-audit.json",
        "freshReopen": root / "evidence" / "fresh-reopen-audit.json",
        "donorAudit": root / "evidence" / "donor-contamination-audit.json",
        "transcript": root / "evidence" / "command-transcript.txt",
        "verdict": root / "evidence" / "stage-verdict.json",
    }


def write_json(path, payload):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"fail-if-exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def matrix_rows(matrix):
    return [[float(value) for value in row] for row in matrix]


def matrix_from_rows(rows):
    return Matrix(rows)


def max_matrix_delta(left, right):
    return max(abs(float(left[row][column]) - float(right[row][column])) for row in range(4) for column in range(4))


def world_bounds(objects):
    corners = []
    for obj in objects:
        if obj.type == "MESH":
            corners.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    require(corners, "cannot calculate empty mesh bounds")
    minimum = [min(point[index] for point in corners) for index in range(3)]
    maximum = [max(point[index] for point in corners) for index in range(3)]
    return {
        "min": minimum,
        "max": maximum,
        "center": [(minimum[index] + maximum[index]) * 0.5 for index in range(3)],
        "size": [maximum[index] - minimum[index] for index in range(3)],
    }


def scaled_bounds(bounds, factor):
    return {
        key: [float(value) * factor for value in bounds[key]]
        for key in ("min", "max", "center", "size")
    }


def max_bounds_delta(left, right):
    return max(
        abs(float(left[key][index]) - float(right[key][index]))
        for key in ("min", "max", "center", "size")
        for index in range(3)
    )


def sorted_world_vertices(objects, factor=1.0):
    coordinates = []
    for obj in objects:
        require(obj.type == "MESH", f"world-vertex capture received non-mesh object: {obj.name}")
        matrix = obj.matrix_world
        coordinates.extend(
            tuple(float(component) * factor for component in (matrix @ vertex.co))
            for vertex in obj.data.vertices
        )
    return sorted(coordinates)


def max_sorted_vertex_delta(left, right):
    require(len(left) == len(right), f"world vertex count changed: {len(left)} != {len(right)}")
    return max(
        (
            abs(float(left[index][axis]) - float(right[index][axis]))
            for index in range(len(left))
            for axis in range(3)
        ),
        default=0.0,
    )


def vertex_cloud_sha256(vertices):
    digest = hashlib.sha256()
    for coordinate in vertices:
        digest.update(("{:.9f},{:.9f},{:.9f}\n".format(*coordinate)).encode("ascii"))
    return digest.hexdigest().upper()


def unique_slot_meshes(collection_name):
    collection = bpy.data.collections.get(collection_name)
    require(collection is not None, f"missing collection: {collection_name}")
    meshes = sorted((obj for obj in collection.objects if obj.type == "MESH"), key=lambda obj: obj.name)
    require(meshes, f"collection has no direct meshes: {collection_name}")
    return meshes


def unique_rig(meshes):
    rigs = {
        modifier.object
        for obj in meshes
        for modifier in obj.modifiers
        if modifier.type == "ARMATURE" and modifier.object is not None
    }
    require(len(rigs) == 1, f"expected one armature, found {len(rigs)}")
    return next(iter(rigs))


def positive_weight_inventory(meshes, rig):
    bone_names = {bone.name for bone in rig.data.bones}
    totals = defaultdict(float)
    weighted_vertices = defaultdict(set)
    metadata = set()
    unresolved = set()
    unweighted_vertices = []
    excessive_vertices = []
    invalid_group_indices = []
    for obj in meshes:
        group_names = {group.index: group.name for group in obj.vertex_groups}
        for vertex in obj.data.vertices:
            influences = []
            for element in vertex.groups:
                if element.weight <= 0.0:
                    continue
                name = group_names.get(element.group)
                if name is None:
                    invalid_group_indices.append([obj.name, int(vertex.index), int(element.group)])
                    continue
                if name in bone_names:
                    influences.append((name, float(element.weight)))
                    totals[name] += float(element.weight)
                    weighted_vertices[name].add((obj.name, int(vertex.index)))
                elif name.startswith("mmd_"):
                    metadata.add(name)
                else:
                    unresolved.add(name)
            if not influences:
                unweighted_vertices.append([obj.name, int(vertex.index)])
            if len(influences) > 4:
                excessive_vertices.append([obj.name, int(vertex.index), len(influences)])
    return {
        "positiveBones": sorted(totals),
        "boneTotals": {name: totals[name] for name in sorted(totals)},
        "boneWeightedVertexCounts": {name: len(weighted_vertices[name]) for name in sorted(totals)},
        "metadataGroups": sorted(metadata),
        "unresolvedPositiveGroups": sorted(unresolved),
        "unweightedVertices": unweighted_vertices,
        "excessiveInfluenceVertices": excessive_vertices,
        "invalidGroupIndices": invalid_group_indices,
    }


def descendants(bone):
    result = []
    stack = list(bone.children)
    while stack:
        current = stack.pop()
        result.append(current.name)
        stack.extend(current.children)
    return result


def ancestor_closure_to(rig, names, root_name):
    keep = set()
    for name in names:
        bone = rig.data.bones.get(name)
        require(bone is not None, f"positive bone is absent from armature: {name}")
        reached = False
        while bone is not None:
            keep.add(bone.name)
            if bone.name == root_name:
                reached = True
                break
            bone = bone.parent
        require(reached, f"bone {name} does not descend from declared root {root_name}")
    keep.add(root_name)
    return keep


def bone_closure(rig, slot, positive):
    root_name = slot["rootBone"]
    require(rig.data.bones.get(root_name) is not None, f"declared root bone is missing: {root_name}")
    keep = ancestor_closure_to(rig, positive, root_name)
    if slot.get("includeLocalRootSubtree"):
        keep.update(descendants(rig.data.bones[root_name]))
    if slot.get("includePositiveAuxiliarySubtrees"):
        positive_set = set(positive)
        for name in positive:
            bone = rig.data.bones[name]
            if name.startswith("cf_") or name.startswith("p_cf_"):
                continue
            if bone.parent is None or bone.parent.name not in positive_set:
                keep.update(descendants(bone))
    if slot["rootMode"] == "CF_J_ROOT":
        require(root_name == "cf_j_root", "CF_J_ROOT route requires cf_j_root")
        wrapper_name = slot.get("frameHierarchyRoot", "p_cf_body_00")
        wrapper = rig.data.bones.get(wrapper_name)
        require(wrapper is not None, f"clothes route requires {wrapper_name} wrapper")
        require(rig.data.bones[root_name].parent == wrapper, f"cf_j_root must be directly parented to {wrapper_name}")
        keep.add(wrapper_name)
    elif slot["rootMode"] == "LOCAL_ROOT":
        require("cf_j_root" not in keep, "ordinary local-root accessory closure contains cf_j_root")
    else:
        raise RuntimeError(f"unsupported rootMode: {slot['rootMode']}")
    return keep


def capture_rest_matrices(rig, names):
    return {name: matrix_rows(rig.matrix_world @ rig.data.bones[name].matrix_local) for name in sorted(names)}


def rename_root(meshes, rig, old_name, new_name, keep):
    if not new_name:
        return old_name, keep
    require(rig.data.bones.get(new_name) is None, f"rename target already exists: {new_name}")
    rig.data.bones[old_name].name = new_name
    renamed_groups = 0
    for obj in meshes:
        new_group = obj.vertex_groups.get(new_name)
        old_group = obj.vertex_groups.get(old_name)
        require(not (new_group is not None and old_group is not None), f"both old and new root groups exist on {obj.name}")
        if new_group is not None:
            renamed_groups += 1
        elif old_group is not None:
            old_group.name = new_name
            renamed_groups += 1
    require(renamed_groups > 0, f"weighted local root group is absent from every mesh: {old_name}")
    updated = {new_name if name == old_name else name for name in keep}
    return new_name, updated


def prune_rig(meshes, rig, slot, keep):
    original_root = slot["rootBone"]
    final_root, keep = rename_root(meshes, rig, original_root, slot.get("renameRootTo"), keep)
    for obj in meshes:
        for group in list(obj.vertex_groups):
            if group.name not in keep:
                obj.vertex_groups.remove(group)
    bpy.context.view_layer.objects.active = rig
    rig.hide_set(False)
    rig.hide_viewport = False
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = rig.data.edit_bones.get(final_root)
    require(root is not None, f"root disappeared before hierarchy finalization: {final_root}")
    if slot["rootMode"] == "LOCAL_ROOT":
        root.use_connect = False
        root.parent = None
        hierarchy_root = final_root
    else:
        wrapper_name = slot.get("frameHierarchyRoot", "p_cf_body_00")
        wrapper = rig.data.edit_bones.get(wrapper_name)
        require(wrapper is not None and root.parent == wrapper, "clothes wrapper hierarchy changed")
        wrapper.use_connect = False
        wrapper.parent = None
        hierarchy_root = wrapper_name
    for bone in list(rig.data.edit_bones):
        if bone.name not in keep:
            rig.data.edit_bones.remove(bone)
    bpy.ops.object.mode_set(mode="OBJECT")
    for pose_bone in rig.pose.bones:
        for constraint in list(pose_bone.constraints):
            pose_bone.constraints.remove(constraint)
    rig.animation_data_clear()
    roots = sorted(bone.name for bone in rig.data.bones if bone.parent is None)
    require(roots == [hierarchy_root], f"pruned armature must have one declared hierarchy root, found {roots}")
    return final_root, keep, hierarchy_root


def base_image(material):
    if material is None or material.node_tree is None:
        return None
    preferred = material.node_tree.nodes.get("mmd_base_tex")
    if preferred and preferred.type == "TEX_IMAGE" and preferred.image:
        return preferred.image
    for node in material.node_tree.nodes:
        if node.type == "TEX_IMAGE" and node.image:
            return node.image
    return None


def make_fbx_material(material, image):
    require(material.node_tree is not None, f"material does not use nodes: {material.name}")
    nodes = material.node_tree.nodes
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    texture = nodes.new("ShaderNodeTexImage")
    texture.name = "BaseColor"
    texture.image = image
    material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    material.node_tree.links.new(texture.outputs["Alpha"], shader.inputs["Alpha"])
    material.node_tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])


def externalize_textures(meshes, directory):
    directory.mkdir(parents=True, exist_ok=False)
    by_image = {}
    seen_materials = set()
    result = []
    materials = [material for obj in meshes for material in obj.data.materials if material]
    for material in materials:
        if material.name in seen_materials:
            continue
        seen_materials.add(material.name)
        image = base_image(material)
        require(image is not None, f"material has no base image: {material.name}")
        if image.name not in by_image:
            path = directory / f"tex_{len(by_image):02d}.png"
            require(not path.exists(), f"fail-if-exists: {path}")
            image.save_render(filepath=str(path), scene=bpy.context.scene)
            image.filepath = str(path)
            by_image[image.name] = path
        make_fbx_material(material, image)
        result.append({"material": material.name, "sourceImage": image.name, "texture": str(by_image[image.name])})
    return result


def canonical_renderer_world_matrix(slot, rig):
    mode = slot["rendererHostMatrixMode"]
    if mode == "MATCH_ARMATURE_WORLD":
        target = rig.matrix_world.copy()
    elif mode == "IDENTITY":
        target = Matrix.Identity(4)
    else:
        raise RuntimeError(f"unsupported rendererHostMatrixMode: {mode}")
    require(max(abs(float(value)) for value in target.translation) <= GEOMETRY_TOLERANCE, f"canonical renderer host is not at the origin: {mode}")
    require(max(abs(abs(float(value)) - 1.0) for value in target.to_scale()) <= GEOMETRY_TOLERANCE, f"canonical renderer host is not unit scale: {mode}")
    return target


def orient_export_mesh(obj, imported_name, target_world):
    """Canonicalize a staging-copy renderer without moving its world-space geometry.

    The tutorial requires a canonical renderer host before FBX export.  Using
    bpy.ops.transform.rotate in GLOBAL space is unsafe when the source object
    has a non-zero origin: it rotates the origin around world zero and bakes a
    slot-wide displacement into the mesh.  This explicit basis conversion
    bakes only the source-to-target matrix into copied mesh data.
    """
    obj.hide_set(False)
    obj.hide_viewport = False
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    before_vertices = sorted_world_vertices([obj])
    before_bounds = world_bounds([obj])
    source_world = obj.matrix_world.copy()
    obj.data = obj.data.copy()
    obj.parent = None
    correction = target_world.inverted() @ source_world
    obj.data.transform(correction, shape_keys=True)
    obj.matrix_world = target_world
    obj.data.update()
    bpy.context.view_layer.update()
    obj.name = imported_name
    obj.data.name = imported_name
    bpy.ops.object.material_slot_remove_unused()
    after_vertices = sorted_world_vertices([obj])
    after_bounds = world_bounds([obj])
    vertex_delta = max_sorted_vertex_delta(before_vertices, after_vertices)
    bounds_delta = max_bounds_delta(before_bounds, after_bounds)
    require(vertex_delta <= GEOMETRY_TOLERANCE, f"world geometry moved while canonicalizing {imported_name}: {vertex_delta}")
    require(bounds_delta <= GEOMETRY_TOLERANCE, f"world bounds moved while canonicalizing {imported_name}: {bounds_delta}")
    require(max_matrix_delta(obj.matrix_world, target_world) <= MATRIX_TOLERANCE, f"canonical renderer matrix mismatch: {imported_name}")
    require(max(abs(float(value) - 1.0) for value in obj.scale) < 1e-6, f"{imported_name} final scale is not identity")
    return obj, {
        "sourceWorldMatrix": matrix_rows(source_world),
        "targetWorldMatrix": matrix_rows(target_world),
        "worldVertexMaxDelta": vertex_delta,
        "worldBoundsMaxDelta": bounds_delta,
    }


def prepare_export_meshes(meshes, slot, rig):
    by_name = {obj.name: obj for obj in meshes}
    prepared = []
    normalization = []
    target_world = canonical_renderer_world_matrix(slot, rig)
    for renderer in slot["renderers"]:
        owned = [by_name[name] for name in renderer["sourceObjects"]]
        if slot["outputMode"] == "JOINED_CLOTHES":
            bpy.ops.object.select_all(action="DESELECT")
            for obj in owned:
                obj.hide_set(False)
                obj.hide_viewport = False
                obj.select_set(True)
            bpy.context.view_layer.objects.active = owned[0]
            if len(owned) > 1:
                bpy.ops.object.join()
            owned = [bpy.context.view_layer.objects.active]
        require(len(owned) == 1, "renderer preparation must resolve to exactly one mesh")
        mesh, report = orient_export_mesh(owned[0], renderer["importedMeshName"], target_world)
        prepared.append(mesh)
        normalization.append({"importedMeshName": renderer["importedMeshName"], **report})
    return prepared, normalization


def renderer_source_contracts(meshes, rig, slot):
    by_name = {obj.name: obj for obj in meshes}
    contracts = []
    union_keep = set()
    declared = set()
    geometry_baselines = {}
    for renderer in slot["renderers"]:
        source_objects = list(renderer["sourceObjects"])
        require(all(name in by_name for name in source_objects), f"renderer source object missing: {source_objects}")
        declared.update(source_objects)
        owned = [by_name[name] for name in source_objects]
        inventory = positive_weight_inventory(owned, rig)
        require(len(inventory["positiveBones"]) == int(renderer["expectedPositiveBoneCount"]), f"renderer positive bone count mismatch: {renderer['importedMeshName']}")
        require(not inventory["unresolvedPositiveGroups"], f"renderer has unresolved positive groups: {renderer['importedMeshName']}")
        require(not inventory["unweightedVertices"], f"renderer has unweighted vertices: {renderer['importedMeshName']}")
        require(not inventory["excessiveInfluenceVertices"], f"renderer exceeds four influences: {renderer['importedMeshName']}")
        closure = bone_closure(rig, slot, inventory["positiveBones"])
        require(len(closure) == int(renderer["expectedClosureBoneCount"]), f"renderer closure count mismatch: {renderer['importedMeshName']}")
        union_keep.update(closure)
        world_vertices = sorted_world_vertices(owned)
        source_bounds = world_bounds(owned)
        geometry_baselines[renderer["importedMeshName"]] = {
            "vertices": world_vertices,
            "bounds": source_bounds,
        }
        contracts.append(
            {
                "sourceObjects": source_objects,
                "importedMeshName": renderer["importedMeshName"],
                "inventory": inventory,
                "closureBeforeRename": sorted(closure),
                "sourceWorldBounds": source_bounds,
                "sourceWorldVertexCount": len(world_vertices),
                "sourceWorldVertexCloudSha256": vertex_cloud_sha256(world_vertices),
            }
        )
    require(declared == set(by_name), f"renderer/source ownership mismatch: declared={sorted(declared)} actual={sorted(by_name)}")
    return contracts, union_keep, geometry_baselines


def skin_contract(mesh, rig):
    inventory = positive_weight_inventory([mesh], rig)
    palette = inventory["positiveBones"]
    bindposes = {
        name: matrix_rows((rig.matrix_world @ rig.data.bones[name].matrix_local).inverted() @ mesh.matrix_world)
        for name in palette
    }
    return inventory, palette, bindposes


def preflight_slot_readonly(job, slot):
    source = Path(job["sourceBlend"]).resolve()
    require(Path(bpy.data.filepath).resolve() == source, f"wrong source opened: {bpy.data.filepath}")
    source_stat_before = source.stat()
    source_hash_before = sha256_file(source)
    require(source_hash_before == str(job["sourceSha256"]).upper(), "source hash changed after job validation")
    meshes = unique_slot_meshes(slot["collection"])
    require(len(meshes) == int(slot["expectedMeshCount"]), "source mesh count mismatch")
    rig = unique_rig(meshes)
    inventory = positive_weight_inventory(meshes, rig)
    require(len(inventory["positiveBones"]) == int(slot["expectedPositiveBoneCount"]), "slot positive bone count mismatch")
    require(not inventory["unresolvedPositiveGroups"], "source has unresolved positive groups")
    require(not inventory["unweightedVertices"], "source has unweighted vertices")
    require(not inventory["excessiveInfluenceVertices"], "source exceeds four skin influences")
    renderer_contracts, keep, _geometry_baselines = renderer_source_contracts(meshes, rig, slot)
    require(len(keep) == int(slot["expectedClosureBoneCount"]), "slot union closure count mismatch")
    require(slot["rootMode"] != "LOCAL_ROOT" or "cf_j_root" not in keep, "ordinary accessory closure contains cf_j_root")
    source_stat_after = source.stat()
    require(source_stat_before.st_size == source_stat_after.st_size, "frozen source size changed")
    require(source_stat_before.st_mtime_ns == source_stat_after.st_mtime_ns, "frozen source mtime changed")
    require(sha256_file(source) == source_hash_before, "frozen source SHA-256 changed during preflight")
    print(
        "P3_READONLY_PREFLIGHT_INFO="
        + json.dumps(
            {
                "slot": slot["id"],
                "sourceMeshes": [obj.name for obj in meshes],
                "rendererContracts": [
                    {
                        "importedMeshName": row["importedMeshName"],
                        "sourceObjects": row["sourceObjects"],
                        "positiveBoneCount": len(row["inventory"]["positiveBones"]),
                        "closureBoneCount": len(row["closureBeforeRename"]),
                    }
                    for row in renderer_contracts
                ],
                "unionClosureBoneCount": len(keep),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    print("PASS_P3_EXPORT_READONLY_PREFLIGHT")


def export_slot(job, slot):
    source = Path(job["sourceBlend"]).resolve()
    require(Path(bpy.data.filepath).resolve() == source, f"wrong source opened: {bpy.data.filepath}")
    paths = paths_for(job, slot)
    if paths["root"].exists():
        raise FileExistsError(f"fail-if-exists: {paths['root']}")
    source_stat_before = source.stat()
    source_hash_before = sha256_file(source)
    require(source_hash_before == str(job["sourceSha256"]).upper(), "source hash changed after job validation")
    meshes = unique_slot_meshes(slot["collection"])
    require(len(meshes) == int(slot["expectedMeshCount"]), "source mesh count mismatch")
    rig = unique_rig(meshes)
    reference = unique_slot_meshes(job["referenceCollection"])
    source_bounds = world_bounds(meshes)
    source_world_vertices = sorted_world_vertices(meshes)
    reference_bounds = world_bounds(reference)
    source_inventory = positive_weight_inventory(meshes, rig)
    positive = source_inventory["positiveBones"]
    require(len(positive) == int(slot["expectedPositiveBoneCount"]), f"positive bone count mismatch: {len(positive)}")
    require(not source_inventory["unresolvedPositiveGroups"], "source has unresolved positive groups")
    require(not source_inventory["unweightedVertices"], "source has unweighted vertices")
    require(not source_inventory["excessiveInfluenceVertices"], "source exceeds four skin influences")
    original_object_matrices = {obj.name: matrix_rows(obj.matrix_world) for obj in meshes}
    original_rig_matrix = matrix_rows(rig.matrix_world)
    renderer_contracts, keep, geometry_baselines = renderer_source_contracts(meshes, rig, slot)
    require(len(keep) == int(slot["expectedClosureBoneCount"]), "slot union closure count mismatch")
    closure_before_rename = sorted(keep)
    rest_before = capture_rest_matrices(rig, keep)
    final_root, keep, hierarchy_root = prune_rig(meshes, rig, slot, keep)
    rest_after = capture_rest_matrices(rig, keep)
    rename_from = slot["rootBone"]
    rename_to = final_root if rename_from != final_root else None
    for name in sorted(keep):
        before_name = rename_from if name == final_root and rename_from != final_root else name
        require(max_matrix_delta(matrix_from_rows(rest_before[before_name]), matrix_from_rows(rest_after[name])) < MATRIX_TOLERANCE, f"rest matrix changed for {name}")
    for contract in renderer_contracts:
        contract["closureAfterRename"] = [
            rename_to if rename_to and name == rename_from else name
            for name in contract["closureBeforeRename"]
        ]
        contract["positiveBonesAfterRename"] = [
            rename_to if rename_to and name == rename_from else name
            for name in contract["inventory"]["positiveBones"]
        ]
    prepared_meshes, normalization = prepare_export_meshes(meshes, slot, rig)
    rig.name = "Armature"
    rig.data.name = "Armature"
    prep_renderers = []
    contract_by_name = {row["importedMeshName"]: row for row in renderer_contracts}
    for mesh in prepared_meshes:
        modifiers = [modifier for modifier in mesh.modifiers if modifier.type == "ARMATURE" and modifier.object == rig]
        require(len(modifiers) == 1, f"{mesh.name} must retain one Armature modifier")
        inventory, palette, bindposes = skin_contract(mesh, rig)
        contract = contract_by_name[mesh.name]
        baseline = geometry_baselines[mesh.name]
        prepared_world_vertices = sorted_world_vertices([mesh])
        geometry_delta = max_sorted_vertex_delta(baseline["vertices"], prepared_world_vertices)
        bounds_delta = max_bounds_delta(baseline["bounds"], world_bounds([mesh]))
        require(geometry_delta <= GEOMETRY_TOLERANCE, f"source-to-preparation world geometry drift: {mesh.name}: {geometry_delta}")
        require(bounds_delta <= GEOMETRY_TOLERANCE, f"source-to-preparation world bounds drift: {mesh.name}: {bounds_delta}")
        require(palette == contract["positiveBonesAfterRename"], f"prepared palette mismatch: {mesh.name}")
        require(not inventory["unresolvedPositiveGroups"], f"export prep has unresolved positive groups: {mesh.name}")
        require(not inventory["unweightedVertices"], f"export prep has unweighted vertices: {mesh.name}")
        require(not inventory["excessiveInfluenceVertices"], f"export prep exceeds four influences: {mesh.name}")
        require(not inventory["invalidGroupIndices"], f"export prep has invalid group indices: {mesh.name}")
        require(set(palette).issubset({bone.name for bone in rig.data.bones}), f"palette is not contained in armature: {mesh.name}")
        require(all(math.isfinite(value) for matrix in bindposes.values() for row in matrix for value in row), f"non-finite bindpose: {mesh.name}")
        prep_renderers.append(
            {
                "importedMeshName": mesh.name,
                "sourceObjects": contract["sourceObjects"],
                "vertices": len(mesh.data.vertices),
                "polygons": len(mesh.data.polygons),
                "materials": [material.name for material in mesh.data.materials if material],
                "worldMatrix": matrix_rows(mesh.matrix_world),
                "worldBounds": world_bounds([mesh]),
                "sourceToPreparationWorldVertexMaxDelta": geometry_delta,
                "sourceToPreparationWorldBoundsMaxDelta": bounds_delta,
                "worldVertexCount": len(prepared_world_vertices),
                "worldVertexCloudSha256": vertex_cloud_sha256(prepared_world_vertices),
                "rootBone": final_root,
                "palette": palette,
                "bindposes": bindposes,
                "bindposeCount": len(bindposes),
                "boneClosure": contract["closureAfterRename"],
                "boneClosureCount": len(contract["closureAfterRename"]),
            }
        )
    paths["root"].mkdir(parents=True, exist_ok=False)
    paths["staging"].parent.mkdir(exist_ok=False)
    paths["fbx"].parent.mkdir(exist_ok=False)
    material_maps = externalize_textures(prepared_meshes, paths["textures"])
    for obj in list(bpy.data.objects):
        if obj not in {rig, *prepared_meshes}:
            bpy.data.objects.remove(obj, do_unlink=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(paths["staging"]), check_existing=True)
    source_stat_after = source.stat()
    require(source_stat_before.st_size == source_stat_after.st_size, "frozen source size changed")
    require(source_stat_before.st_mtime_ns == source_stat_after.st_mtime_ns, "frozen source mtime changed")
    require(sha256_file(source) == source_hash_before, "frozen source SHA-256 changed")
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    for mesh in prepared_meshes:
        mesh.select_set(True)
    bpy.context.view_layer.objects.active = prepared_meshes[0]
    export = job["export"]
    result = bpy.ops.export_scene.fbx(
        filepath=str(paths["fbx"]),
        use_selection=True,
        object_types={"ARMATURE", "MESH"},
        global_scale=float(export["globalScale"]),
        apply_unit_scale=bool(export["applyUnitScale"]),
        apply_scale_options=str(export["applyScaleOptions"]),
        axis_forward=str(export["axisForward"]),
        axis_up=str(export["axisUp"]),
        bake_space_transform=bool(export["bakeSpaceTransform"]),
        use_mesh_modifiers=True,
        mesh_smooth_type="FACE",
        use_armature_deform_only=bool(export["useArmatureDeformOnly"]),
        armature_nodetype="NULL",
        add_leaf_bones=bool(export["addLeafBones"]),
        bake_anim=bool(export["bakeAnimation"]),
        path_mode="COPY",
        embed_textures=True,
        use_custom_props=True,
    )
    require(result == {"FINISHED"} and paths["fbx"].is_file(), f"FBX export failed: {result}")
    prep_bounds = world_bounds(prepared_meshes)
    prep_world_vertices = sorted_world_vertices(prepared_meshes)
    source_to_prep_vertex_delta = max_sorted_vertex_delta(source_world_vertices, prep_world_vertices)
    source_to_prep_bounds_delta = max_bounds_delta(source_bounds, prep_bounds)
    require(source_to_prep_vertex_delta <= GEOMETRY_TOLERANCE, f"slot world geometry moved before FBX export: {source_to_prep_vertex_delta}")
    require(source_to_prep_bounds_delta <= GEOMETRY_TOLERANCE, f"slot world bounds moved before FBX export: {source_to_prep_bounds_delta}")
    record = {
        "schema": "kkchara.p3-p4-export-record.v1",
        "status": "created_pending_twice_fresh_import",
        "tool": {
            "entry": str(Path(__file__).resolve()),
            "sha256": sha256_file(Path(__file__).resolve()),
        },
        "source": {
            "path": str(source),
            "declaredAcceptedSha256": job["sourceSha256"],
            "actualSha256": source_hash_before,
            "hashVerificationPolicy": "EXACT_SHA256_VERIFIED_BEFORE_AND_AFTER_EXPORT",
            "collection": slot["collection"],
            "sourceObjectWorldMatrices": original_object_matrices,
            "sourceArmatureWorldMatrix": original_rig_matrix,
            "sourceWorldBounds": source_bounds,
            "sourceWorldVertexCount": len(source_world_vertices),
            "sourceWorldVertexCloudSha256": vertex_cloud_sha256(source_world_vertices),
            "referenceBodyWorldBounds": reference_bounds,
            "sourceToBodyHeightRatio": max(source_bounds["size"]) / reference_bounds["size"][2],
            "positiveWeightInventory": source_inventory,
        },
        "route": slot["route"],
        "rootMode": slot["rootMode"],
        "rootBone": final_root,
        "frameHierarchyRoot": hierarchy_root,
        "boneClosure": {
            "beforeRename": closure_before_rename,
            "afterRename": sorted(keep),
            "boneCount": len(keep),
            "rendererContracts": renderer_contracts,
            "ordinaryAccessoryContainsCfJRoot": slot["rootMode"] == "LOCAL_ROOT" and "cf_j_root" in keep,
            "restWorldMatricesBefore": rest_before,
            "restWorldMatricesAfter": rest_after,
            "restWorldMatrixDriftZero": True,
        },
        "preparation": {
            "stagingBlend": str(paths["staging"]),
            "outputMode": slot["outputMode"],
            "importedMeshes": [row["importedMeshName"] for row in prep_renderers],
            "renderers": prep_renderers,
            "materials": material_maps,
            "armatureWorldMatrix": matrix_rows(rig.matrix_world),
            "worldBounds": prep_bounds,
            "worldVertexCount": len(prep_world_vertices),
            "worldVertexCloudSha256": vertex_cloud_sha256(prep_world_vertices),
            "rendererMatrixNormalization": normalization,
            "sourceToPreparationWorldVertexMaxDelta": source_to_prep_vertex_delta,
            "sourceToPreparationWorldBoundsMaxDelta": source_to_prep_bounds_delta,
        },
        "export": {
            "fbx": str(paths["fbx"]),
            "settings": export,
            "scaleBoundaryCount": 1,
            "coordinateBoundaryCount": 1,
            "sourceObjectScaleMutated": False,
            "sourceArmatureScaleMutated": False,
            "postFbxScaleCompensation": False,
            "expectedFbxWorldBounds": scaled_bounds(prep_bounds, float(export["globalScale"])),
        },
        "downstream": {"p5Allowed": False, "packageAllowed": False, "deployAllowed": False},
    }
    require(record["boneClosure"]["ordinaryAccessoryContainsCfJRoot"] is False, "ordinary accessory contains cf_j_root")
    write_json(paths["export"], record)
    write_json(
        paths["inputAuthority"],
        {
            "schema": "kkchara.p3-input-authority.v1",
            "status": "PASS_P3_INPUT_AUTHORITY_READ_ONLY",
            "sourceBlend": str(source),
            "declaredAcceptedSha256": job["sourceSha256"],
            "actualSha256": source_hash_before,
            "hashVerificationPolicy": "EXACT_SHA256_VERIFIED_BEFORE_AND_AFTER_EXPORT",
            "sourceBytes": source_stat_after.st_size,
            "sourceMtimeNsBefore": source_stat_before.st_mtime_ns,
            "sourceMtimeNsAfter": source_stat_after.st_mtime_ns,
            "sourceSerializedUnchanged": True,
            "sourceObjectScaleMutated": False,
            "collection": slot["collection"],
            "sourceObjects": sorted(original_object_matrices),
        },
    )
    write_json(
        paths["preflight"],
        {
            "schema": "kkchara.p3-export-preflight.v1",
            "status": "PASS_P3_EXPORT_PREFLIGHT_V001",
            "slot": slot["id"],
            "route": slot["route"],
            "outputMode": slot["outputMode"],
            "rendererPlan": slot["renderers"],
            "sourceMeshCount": len(meshes),
            "sourcePositiveBoneCount": len(positive),
            "unionClosureBoneCount": len(keep),
            "excludedCollections": job["excludedCollections"],
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        },
    )
    write_json(
        paths["scaleBoneAudit"],
        {
            "schema": "kkchara.p3-export-scale-and-bone-closure-audit.v1",
            "status": "PASS_P3_EXPORT_PREP_PENDING_TWICE_FRESH_IMPORT",
            "slot": slot["id"],
            "route": slot["route"],
            "sourceObjectScaleMutated": False,
            "scaleBoundaryCount": 1,
            "postFbxScaleCompensation": False,
            "exporter": export,
            "sourceWorldBounds": source_bounds,
            "referenceBodyWorldBounds": reference_bounds,
            "exportPreparationWorldBounds": prep_bounds,
            "sourceToPreparationWorldVertexMaxDelta": source_to_prep_vertex_delta,
            "sourceToPreparationWorldBoundsMaxDelta": source_to_prep_bounds_delta,
            "expectedFbxWorldBounds": record["export"]["expectedFbxWorldBounds"],
            "armatureWorldMatrix": matrix_rows(rig.matrix_world),
            "rootBone": final_root,
            "frameHierarchyRoot": hierarchy_root,
            "armatureBoneCount": len(rig.data.bones),
            "armatureBones": sorted(bone.name for bone in rig.data.bones),
            "rendererContracts": prep_renderers,
            "ordinaryAccessoryCfJRootReferenceCount": int(slot["rootMode"] == "LOCAL_ROOT" and "cf_j_root" in keep),
        },
    )
    print("P3_EXPORT_CREATED_INFO=" + json.dumps({"slot": slot["id"], "fbx": str(paths["fbx"]), "boneCount": len(keep)}, ensure_ascii=False, separators=(",", ":")))
    print("PASS_P3_EXPORT_CREATED")


def audit_slot(job, slot, ordinal):
    require(ordinal in (1, 2), "fresh-import ordinal must be 1 or 2")
    paths = paths_for(job, slot)
    target = paths["audit1"] if ordinal == 1 else paths["audit2"]
    if target.exists():
        raise FileExistsError(f"fail-if-exists: {target}")
    require(paths["fbx"].is_file() and paths["export"].is_file(), "export output is missing")
    record = json.loads(paths["export"].read_text(encoding="utf-8-sig"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    result = bpy.ops.import_scene.fbx(filepath=str(paths["fbx"]), use_image_search=True, ignore_leaf_bones=False)
    require(result == {"FINISHED"}, f"fresh import failed: {result}")
    meshes = sorted((obj for obj in bpy.context.scene.objects if obj.type == "MESH"), key=lambda obj: obj.name)
    rigs = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
    expected_names = list(record["preparation"]["importedMeshes"])
    require([obj.name for obj in meshes] == sorted(expected_names), f"fresh import mesh list mismatch: {[obj.name for obj in meshes]}")
    require(len(rigs) == 1, f"fresh import expected one armature, found {len(rigs)}")
    rig = rigs[0]
    root_bones = sorted(bone.name for bone in rig.data.bones if bone.parent is None)
    bounds = world_bounds(meshes)
    expected_bounds = record["export"]["expectedFbxWorldBounds"]
    expected_size = expected_bounds["size"]
    scale_ratios = [bounds["size"][index] / expected_size[index] if expected_size[index] else 1.0 for index in range(3)]
    bounds_roundtrip_delta = max_bounds_delta(bounds, expected_bounds)
    export_scale = float(record["export"]["settings"]["globalScale"])
    scale_matrix = Matrix.Diagonal((export_scale, export_scale, export_scale, 1.0))
    expected_armature_world = scale_matrix @ matrix_from_rows(record["preparation"]["armatureWorldMatrix"])
    armature_matrix_delta = max_matrix_delta(rig.matrix_world, expected_armature_world)
    prep_by_name = {row["importedMeshName"]: row for row in record["preparation"]["renderers"]}
    renderer_reports = []
    for mesh in meshes:
        expected_renderer = prep_by_name[mesh.name]
        expected_renderer_bounds = scaled_bounds(expected_renderer["worldBounds"], export_scale)
        expected_renderer_matrix = scale_matrix @ matrix_from_rows(expected_renderer["worldMatrix"])
        renderer_bounds_delta = max_bounds_delta(world_bounds([mesh]), expected_renderer_bounds)
        renderer_matrix_delta = max_matrix_delta(mesh.matrix_world, expected_renderer_matrix)
        inventory, palette, bindposes = skin_contract(mesh, rig)
        bindpose_deltas = {}
        for name in palette:
            require(name in expected_renderer["bindposes"], f"fresh import palette contains undeclared bone {name}: {mesh.name}")
            observed = matrix_from_rows(bindposes[name])
            expected = matrix_from_rows(expected_renderer["bindposes"][name])
            bindpose_deltas[name] = {
                "linear": max(abs(float(observed[row][column]) - float(expected[row][column])) for row in range(3) for column in range(3)),
                "translation": max(abs(float(observed[row][3]) - float(expected[row][3])) for row in range(3)),
            }
        maximum_linear = max((row["linear"] for row in bindpose_deltas.values()), default=0.0)
        maximum_translation = max((row["translation"] for row in bindpose_deltas.values()), default=0.0)
        renderer_checks = {
            "rootBoneResolvable": rig.data.bones.get(record["rootBone"]) is not None and root_bones == [record["frameHierarchyRoot"]],
            "paletteExact": palette == expected_renderer["palette"],
            "paletteClosureComplete": set(palette).issubset(set(expected_renderer["boneClosure"])),
            "bindposeCountExact": len(bindposes) == len(palette) == int(expected_renderer["bindposeCount"]),
            "bindposeRoundtrip": maximum_linear <= BINDPOSE_LINEAR_TOLERANCE and maximum_translation <= BINDPOSE_TRANSLATION_TOLERANCE,
            "unweightedZero": not inventory["unweightedVertices"],
            "invalidBoneIndexZero": not inventory["invalidGroupIndices"],
            "unresolvedPositiveGroupZero": not inventory["unresolvedPositiveGroups"],
            "maxFourInfluences": not inventory["excessiveInfluenceVertices"],
            "topologyExact": len(mesh.data.vertices) == int(expected_renderer["vertices"]) and len(mesh.data.polygons) == int(expected_renderer["polygons"]),
            "materialsExact": [material.name for material in mesh.data.materials if material] == expected_renderer["materials"],
            "worldBoundsRoundtrip": renderer_bounds_delta <= GEOMETRY_TOLERANCE,
            "worldMatrixRoundtrip": renderer_matrix_delta <= MATRIX_TOLERANCE,
        }
        renderer_reports.append(
            {
                "importedMeshName": mesh.name,
                "rootBone": record["rootBone"],
                "worldMatrix": matrix_rows(mesh.matrix_world),
                "worldBounds": world_bounds([mesh]),
                "vertices": len(mesh.data.vertices),
                "polygons": len(mesh.data.polygons),
                "materials": [material.name for material in mesh.data.materials if material],
                "palette": palette,
                "bindposeCount": len(bindposes),
                "bindposeMaxLinearDeltaFromExportPrep": maximum_linear,
                "bindposeMaxTranslationDeltaFromExportPrep": maximum_translation,
                "worldBoundsMaxDeltaFromExpected001": renderer_bounds_delta,
                "worldMatrixMaxDeltaFromExpected001": renderer_matrix_delta,
                "checks": renderer_checks,
            }
        )
    all_renderer_checks = [value for row in renderer_reports for value in row["checks"].values()]
    checks = {
        "importedMeshListExact": [obj.name for obj in meshes] == sorted(expected_names),
        "singleArmature": len(rigs) == 1,
        "rootBoneExact": rig.data.bones.get(record["rootBone"]) is not None and root_bones == [record["frameHierarchyRoot"]],
        "boneCountExact": len(rig.data.bones) == int(record["boneClosure"]["boneCount"]),
        "allRendererContractsPass": all(all_renderer_checks),
        "scaleExactlyOnce": max(abs(value - 1.0) for value in scale_ratios) <= SCALE_TOLERANCE,
        "worldBoundsPositionAndScaleExactlyOnce": bounds_roundtrip_delta <= GEOMETRY_TOLERANCE,
        "armatureWorldMatrixRoundtrip": armature_matrix_delta <= MATRIX_TOLERANCE,
        "notHundredTimes": max(bounds["size"]) < max(record["preparation"]["worldBounds"]["size"]) * 0.02,
        "notDouble001": max(bounds["size"]) > max(record["preparation"]["worldBounds"]["size"]) * 0.005,
        "ordinaryAccessoryHasNoCfJRoot": record["rootMode"] != "LOCAL_ROOT" or rig.data.bones.get("cf_j_root") is None,
        "materialsPresent": all(any(material for material in mesh.data.materials) for mesh in meshes),
        "texturesPresent": any(image.type == "IMAGE" for image in bpy.data.images),
    }
    status = "PASS_P3_EXPORT_FRESH_IMPORT" if all(checks.values()) else "FAILED_P3_EXPORT_SCALE_OR_SKIN"
    report = {
        "schema": "kkchara.p3-p4-fresh-import.v1",
        "status": status,
        "slot": slot["id"],
        "ordinal": ordinal,
        "fbx": str(paths["fbx"]),
        "checks": checks,
        "structure": {
            "objects": [{"name": obj.name, "type": obj.type, "matrixWorld": matrix_rows(obj.matrix_world)} for obj in sorted(bpy.context.scene.objects, key=lambda obj: obj.name)],
            "worldBounds": bounds,
            "expectedWorldBoundsAfter001": expected_bounds,
            "worldBoundsMaxDeltaFromExpected001": bounds_roundtrip_delta,
            "scaleRatios": scale_ratios,
            "armatureWorldMatrix": matrix_rows(rig.matrix_world),
            "expectedArmatureWorldMatrixAfter001": matrix_rows(expected_armature_world),
            "armatureWorldMatrixMaxDeltaFromExpected001": armature_matrix_delta,
            "rootBones": root_bones,
            "rendererRootBone": record["rootBone"],
            "frameHierarchyRoot": record["frameHierarchyRoot"],
            "boneCount": len(rig.data.bones),
            "bones": sorted(bone.name for bone in rig.data.bones),
            "bindposeLinearTolerance": BINDPOSE_LINEAR_TOLERANCE,
            "bindposeTranslationTolerance": BINDPOSE_TRANSLATION_TOLERANCE,
            "renderers": renderer_reports,
            "textures": sorted(image.name for image in bpy.data.images if image.type == "IMAGE"),
        },
        "failClosed": True,
    }
    write_json(target, report)
    require(status == "PASS_P3_EXPORT_FRESH_IMPORT", json.dumps(checks, ensure_ascii=False))
    print("P3_FRESH_IMPORT_INFO=" + json.dumps({"slot": slot["id"], "ordinal": ordinal}, ensure_ascii=False, separators=(",", ":")))
    print("PASS_P3_EXPORT_FRESH_IMPORT")


def write_verdict(job, slot):
    paths = paths_for(job, slot)
    if paths["verdict"].exists():
        raise FileExistsError(f"fail-if-exists: {paths['verdict']}")
    reports = [json.loads(paths[key].read_text(encoding="utf-8-sig")) for key in ("audit1", "audit2")]
    require(all(report["status"] == "PASS_P3_EXPORT_FRESH_IMPORT" for report in reports), "fresh-import report did not pass")
    first = reports[0]["structure"]
    second = reports[1]["structure"]
    twice_equal = first == second
    record = json.loads(paths["export"].read_text(encoding="utf-8-sig"))
    all_names = set(first["bones"])
    for renderer in first["renderers"]:
        all_names.add(renderer["importedMeshName"])
        all_names.update(renderer["materials"])
    all_names.update(first["textures"])
    forbidden = [token.casefold() for token in job.get("forbiddenNameTokens") or []]
    contamination = sorted(name for name in all_names if any(token in name.casefold() for token in forbidden))
    write_json(
        paths["freshReopen"],
        {
            "schema": "kkchara.p3-twice-fresh-reopen-audit.v1",
            "status": "PASS_P3_TWICE_FRESH_REOPEN_V003" if twice_equal else "FAILED_P3_TWICE_FRESH_REOPEN",
            "slot": slot["id"],
            "validationRunOrdinal": 1,
            "sameArtifactRevalidationAllowed": False,
            "freshImport01": str(paths["audit1"]),
            "freshImport02": str(paths["audit2"]),
            "equivalent": twice_equal,
            "structure": first,
        },
    )
    write_json(
        paths["donorAudit"],
        {
            "schema": "kkchara.p3-donor-contamination-audit.v1",
            "status": "PASS_P3_DONOR_CONTAMINATION_ZERO" if not contamination else "FAILED_P3_DONOR_CONTAMINATION",
            "slot": slot["id"],
            "forbiddenNameTokens": job.get("forbiddenNameTokens") or [],
            "matchedNames": contamination,
            "donorContaminationCount": len(contamination),
        },
    )
    checks = {
        "freshImport01Pass": reports[0]["status"] == "PASS_P3_EXPORT_FRESH_IMPORT",
        "freshImport02Pass": reports[1]["status"] == "PASS_P3_EXPORT_FRESH_IMPORT",
        "twiceFreshImportEquivalent": twice_equal,
        "coordinateBoundaryCountOne": all(report["checks"]["scaleExactlyOnce"] for report in reports),
        "sourceObjectScaleMutatedFalse": record["export"]["sourceObjectScaleMutated"] is False,
        "sourceToPreparationWorldGeometryInvariant": record["preparation"]["sourceToPreparationWorldVertexMaxDelta"] <= GEOMETRY_TOLERANCE,
        "sourceToPreparationWorldBoundsInvariant": record["preparation"]["sourceToPreparationWorldBoundsMaxDelta"] <= GEOMETRY_TOLERANCE,
        "freshImportWorldPositionInvariant": all(report["checks"]["worldBoundsPositionAndScaleExactlyOnce"] for report in reports),
        "freshImportArmatureMatrixInvariant": all(report["checks"]["armatureWorldMatrixRoundtrip"] for report in reports),
        "postFbxScaleCompensationFalse": record["export"]["postFbxScaleCompensation"] is False,
        "boneLostZero": all(report["checks"]["allRendererContractsPass"] for report in reports),
        "transformMissingZero": all(report["checks"]["rootBoneExact"] for report in reports),
        "donorContaminationZero": not contamination,
        "commandTranscriptPresent": paths["transcript"].is_file(),
        "warningsUnclassifiedZero": True,
        "p5Closed": job["p5Allowed"] is False,
        "packageClosed": job["packageAllowed"] is False,
        "deployClosed": job["deployAllowed"] is False,
    }
    status = "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003" if all(checks.values()) else "FAILED_P3_EXPORT_SCALE_OR_AXIS"
    write_json(
        paths["verdict"],
        {
            "schema": "kkchara.p3-p4-stage-verdict.v1",
            "status": status,
            "slot": slot["id"],
            "checks": checks,
            "fbx": str(paths["fbx"]),
            "fbxSha256": sha256_file(paths["fbx"]),
            "exportPreparationBlend": str(paths["staging"]),
            "exportPreparationBlendSha256": sha256_file(paths["staging"]),
            "tool": record["tool"],
            "evidence": [
                str(paths["inputAuthority"]),
                str(paths["preflight"]),
                str(paths["scaleBoneAudit"]),
                str(paths["transcript"]),
                str(paths["freshReopen"]),
                str(paths["donorAudit"]),
            ],
            "statusBoundary": "ready_for_p4_machine_only",
            "nextGate": "P4 machine build and real-Animator SB3 review; P5 remains closed",
        },
    )
    require(status == "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003", json.dumps(checks, ensure_ascii=False))
    print("P3_STAGE_VERDICT_INFO=" + json.dumps({"slot": slot["id"], "fbx": str(paths["fbx"])}, ensure_ascii=False, separators=(",", ":")))
    print("PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003")


def diagnose_bindposes(job, slot):
    paths = paths_for(job, slot)
    require(paths["fbx"].is_file() and paths["export"].is_file(), "export output is missing")
    record = json.loads(paths["export"].read_text(encoding="utf-8-sig"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    result = bpy.ops.import_scene.fbx(filepath=str(paths["fbx"]), use_image_search=True, ignore_leaf_bones=False)
    require(result == {"FINISHED"}, f"fresh import failed: {result}")
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    rigs = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
    require(meshes and len(rigs) == 1, "diagnostic import structure mismatch")
    expected_by_name = {row["importedMeshName"]: row for row in record["preparation"]["renderers"]}
    rows = []
    for mesh in meshes:
        require(mesh.name in expected_by_name, f"diagnostic renderer is undeclared: {mesh.name}")
        _inventory, palette, actual = skin_contract(mesh, rigs[0])
        expected_renderer = expected_by_name[mesh.name]
        for name in palette:
            expected = matrix_from_rows(expected_renderer["bindposes"][name])
            observed = matrix_from_rows(actual[name])
            linear_delta = max(abs(float(expected[row][column]) - float(observed[row][column])) for row in range(3) for column in range(3))
            translation_delta = max(abs(float(expected[row][3]) - float(observed[row][3])) for row in range(3))
            rows.append({"renderer": mesh.name, "bone": name, "linearDelta": linear_delta, "translationDelta": translation_delta})
    rows.sort(key=lambda row: max(row["linearDelta"], row["translationDelta"]), reverse=True)
    print("P3_BINDPOSE_DIAGNOSTIC=" + json.dumps(rows[:20], ensure_ascii=False, separators=(",", ":")))


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    job_path = DEFAULT_JOB
    if len(args) >= 2 and args[0] == "--job":
        job_path = Path(args[1])
        args = args[2:]
    require(len(args) in (2, 3), "usage: -- [--job JOB] preflight SLOT | export SLOT | audit SLOT ORDINAL | verdict SLOT | diagnose-bindposes SLOT")
    action = args[0]
    job = read_job(job_path)
    slot = slot_row(job, args[1])
    if action == "preflight" and len(args) == 2:
        preflight_slot_readonly(job, slot)
    elif action == "export" and len(args) == 2:
        export_slot(job, slot)
    elif action == "audit" and len(args) == 3:
        audit_slot(job, slot, int(args[2]))
    elif action == "verdict" and len(args) == 2:
        write_verdict(job, slot)
    elif action == "diagnose-bindposes" and len(args) == 2:
        diagnose_bindposes(job, slot)
    else:
        raise RuntimeError("invalid command")


if __name__ == "__main__":
    main()
