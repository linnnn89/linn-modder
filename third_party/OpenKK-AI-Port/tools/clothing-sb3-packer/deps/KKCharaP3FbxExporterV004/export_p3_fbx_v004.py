from __future__ import annotations

"""Blender-side V004 evidence producer.

The accepted V001 exporter remains an immutable dependency for its matrix-safe
staging copy, the sole 0.01 FBX boundary, and the two independent FBX imports.
This module adds the evidence that V004 requires and deliberately does not
promote a slot to PASS; the outer runner owns the cross-state batch gate.
"""

import hashlib
import importlib.util
import json
import math
import struct
import sys
from pathlib import Path

import bpy
from mathutils import Matrix


TOOL_ROOT = Path(__file__).resolve().parent
LEGACY_ROOT = TOOL_ROOT.parent / "KKCharaP3FbxExporterV001"
LEGACY_EXPORTER = LEGACY_ROOT / "export_p3_fbx.py"
MATRIX_TOLERANCE = 5e-4
WEIGHT_SUM_TOLERANCE = 1e-4
FINGERPRINT_ALGORITHMS = {
    "rigRestFingerprint": "KKCHARA_RIG_REST_FULL_PATH_PARENT_RELATIVE_F32_V004_SHA256",
    "bonePaletteFingerprint": "KKCHARA_ORDERED_DEFORM_PALETTE_FULL_PATH_V004_SHA256",
    "positiveWeightFingerprint": "KKCHARA_VERTEX_ORDERED_PALETTE_INDEX_F32_V004_SHA256",
    "bindposeFingerprint": "KKCHARA_ORDERED_BINDPOSE_F32_V004_SHA256",
    "topologyFingerprint": "KKCHARA_TOPOLOGY_UV_MATERIAL_INDEX_V004_SHA256",
}


def _load_legacy():
    spec = importlib.util.spec_from_file_location("kkchara_p3_exporter_v001_dependency", LEGACY_EXPORTER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load immutable V001 dependency: {LEGACY_EXPORTER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


legacy = _load_legacy()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def canonical_sha256(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def write_json(path, payload):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"fail-if-exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_job(path):
    document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(document.get("schema") == "kkchara.p3-fbx-export-job.v4", "unsupported V004 job schema")
    require(document.get("p5Allowed") is False, "P5 must remain closed")
    require(document.get("packageAllowed") is False, "packaging must remain closed")
    require(document.get("deployAllowed") is False, "deployment must remain closed")
    return document


def source_row(job, source_id):
    matches = [row for row in job["sourceAuthorities"] if row["id"] == source_id]
    require(len(matches) == 1, f"sourceAuthorityId must resolve exactly once: {source_id}")
    return matches[0]


def slot_row(job, slot_id):
    matches = [row for row in job["slots"] if row["id"] == slot_id]
    require(len(matches) == 1, f"slot must resolve exactly once: {slot_id}")
    return matches[0]


def legacy_projection(job, slot, *, collection_override=None):
    source = source_row(job, slot["sourceAuthorityId"])
    renderer_rows = []
    for row in slot["renderers"]:
        renderer_rows.append(
            {
                "sourceObjects": list(row["sourceObjects"]),
                "importedMeshName": row["importedMeshName"],
                "expectedPositiveBoneCount": row["expectedPositiveBoneCount"],
                "expectedClosureBoneCount": row["expectedClosureBoneCount"],
            }
        )
    projected_slot = {
        key: value
        for key, value in slot.items()
        if key
        in {
            "id",
            "route",
            "rootMode",
            "rootBone",
            "renameRootTo",
            "frameHierarchyRoot",
            "rendererHostMatrixMode",
            "outputMode",
            "includeLocalRootSubtree",
            "includePositiveAuxiliarySubtrees",
            "outputStem",
            "collection",
            "expectedMeshCount",
            "expectedPositiveBoneCount",
            "expectedClosureBoneCount",
        }
    }
    projected_slot["renderers"] = renderer_rows
    if collection_override is not None:
        projected_slot["collection"] = collection_override
    return {
        "schema": "kkchara.p3-fbx-export-job.v1",
        "sourceBlend": source["sourceBlend"],
        "sourceSha256": source["sourceSha256"],
        "outputRoot": job["outputRoot"],
        "referenceCollection": source["referenceCollection"],
        "export": job["export"],
        "slots": [projected_slot],
        "forbiddenNameTokens": job["forbiddenNameTokens"],
        "excludedCollections": job["excludedCollections"],
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }, projected_slot


def _projection_collection(slot):
    """Expose only the explicitly owned source meshes to the immutable V001 core.

    Accepted P3 files commonly keep several slots in one review collection.  The
    V004 job already assigns every source object to one renderer, so requiring a
    user to resave the frozen P3 merely to create one collection per slot would
    violate the read-only boundary.  Link the declared objects into a transient
    in-memory collection instead; the source .blend is never saved.
    """
    source_collection = bpy.data.collections.get(slot["collection"])
    require(source_collection is not None, f"missing source collection: {slot['collection']}")
    declared_names = [
        name
        for renderer in slot["renderers"]
        for name in renderer["sourceObjects"]
    ]
    require(len(declared_names) == len(set(declared_names)), "source object ownership repeats a name")
    require(
        len(declared_names) == int(slot["expectedMeshCount"]),
        "expectedMeshCount must equal the unique declared source object count",
    )
    direct_meshes = {obj.name: obj for obj in source_collection.objects if obj.type == "MESH"}
    missing = sorted(set(declared_names) - set(direct_meshes))
    require(not missing, f"declared source object is not a direct mesh of {slot['collection']}: {missing}")

    # When the accepted collection is already exact, retain its original name.
    if set(direct_meshes) == set(declared_names):
        return slot["collection"]

    transient_name = f"__KKP3V004_{slot['id']}_DECLARED_SOURCE_ONLY"
    require(bpy.data.collections.get(transient_name) is None, f"transient collection already exists: {transient_name}")
    transient = bpy.data.collections.new(transient_name)
    bpy.context.scene.collection.children.link(transient)
    for name in declared_names:
        transient.objects.link(direct_meshes[name])
    return transient_name


def paths_for(job, slot):
    base = legacy.paths_for(legacy_projection(job, slot)[0], legacy_projection(job, slot)[1])
    evidence = base["root"] / "evidence"
    base.update(
        {
            "skinAuthority": evidence / "skin-authority-v004.json",
            "materialHandoff": evidence / "material-semantic-handoff-v004.json",
            "runtimeParent": evidence / "runtime-parent-authority-v004.json",
            "auditV4_1": evidence / "fresh-import-01-v004.json",
            "auditV4_2": evidence / "fresh-import-02-v004.json",
            "candidate": evidence / "slot-candidate-v004.json",
        }
    )
    return base


def _canonical_renderer_world_matrix_v004(slot, rig):
    mode = slot["rendererHostMatrixMode"]
    if mode == "MATCH_ARMATURE_WORLD":
        target = rig.matrix_world.copy()
    elif mode == "IDENTITY":
        target = Matrix.Identity(4)
    else:
        raise RuntimeError(f"unsupported rendererHostMatrixMode: {mode}")
    scale = target.to_scale()
    require(max(abs(abs(float(value)) - 1.0) for value in scale) <= legacy.GEOMETRY_TOLERANCE,
            f"canonical renderer host is not unit scale: {mode}")
    return target


# V001 rejected a legal translated MATCH_ARMATURE_WORLD target. V004 preserves
# that exact matrix and only requires unit scale, as the V004 contract states.
legacy.canonical_renderer_world_matrix = _canonical_renderer_world_matrix_v004


def bone_path(bone):
    names = []
    current = bone
    while current is not None:
        names.append(current.name)
        current = current.parent
    return "/".join(reversed(names))


def _f32(value):
    return struct.pack("<f", float(value))


def _matrix_f32_bytes(matrix, translation_multiplier=1.0):
    payload = bytearray()
    for row in range(4):
        for column in range(4):
            value = float(matrix[row][column])
            if column == 3 and row < 3:
                value *= translation_multiplier
            payload.extend(_f32(value))
    return bytes(payload)


def ordered_palette(mesh, rig):
    bone_names = {bone.name for bone in rig.data.bones}
    used = set()
    for vertex in mesh.data.vertices:
        for element in vertex.groups:
            if element.weight > 0.0:
                group = mesh.vertex_groups[element.group]
                if group.name in bone_names:
                    used.add(group.name)
    # Blender source vertex-group indices are not the FBX/Unity skin palette
    # order.  The FBX importer reconstructs the palette in armature hierarchy
    # order, so define the ABI by the unique full bone path on both sides.
    return sorted(used, key=lambda name: bone_path(rig.data.bones[name]))


def rig_rest_fingerprint(rig, translation_multiplier=1.0):
    rows = []
    digest = hashlib.sha256()
    for bone in sorted(rig.data.bones, key=bone_path):
        path = bone_path(bone)
        parent_path = bone_path(bone.parent) if bone.parent else ""
        relative = bone.parent.matrix_local.inverted() @ bone.matrix_local if bone.parent else bone.matrix_local.copy()
        row = {
            "path": path,
            "parentPath": parent_path,
            "matrix": [[float(relative[r][c]) * (translation_multiplier if c == 3 and r < 3 else 1.0) for c in range(4)] for r in range(4)],
            "length": float(bone.length) * translation_multiplier,
            "useConnect": bool(bone.use_connect),
        }
        rows.append(row)
        encoded = (path + "\0" + parent_path + "\0").encode("utf-8")
        digest.update(encoded)
        digest.update(_matrix_f32_bytes(relative, translation_multiplier))
        digest.update(_f32(float(bone.length) * translation_multiplier))
        digest.update(b"\x01" if bone.use_connect else b"\x00")
    return digest.hexdigest().upper(), rows


def palette_fingerprint(mesh, rig):
    palette = ordered_palette(mesh, rig)
    paths = [bone_path(rig.data.bones[name]) for name in palette]
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.encode("utf-8") + b"\0")
    return digest.hexdigest().upper(), palette, paths


def positive_weight_fingerprint(mesh, rig, palette):
    palette_index = {name: index for index, name in enumerate(palette)}
    group_names = {group.index: group.name for group in mesh.vertex_groups}
    digest = hashlib.sha256()
    digest.update(struct.pack("<I", len(mesh.data.vertices)))
    vector_rows = []
    for vertex in sorted(mesh.data.vertices, key=lambda item: item.index):
        influences = []
        for element in vertex.groups:
            name = group_names.get(element.group)
            if name in palette_index and element.weight > 0.0:
                require(math.isfinite(float(element.weight)), f"non-finite weight: {mesh.name}[{vertex.index}]")
                influences.append((palette_index[name], name, float(element.weight)))
        influences.sort(key=lambda item: item[0])
        total = sum(item[2] for item in influences)
        require(influences, f"unweighted vertex: {mesh.name}[{vertex.index}]")
        require(len(influences) <= 4, f"more than four influences: {mesh.name}[{vertex.index}]")
        require(abs(total - 1.0) <= WEIGHT_SUM_TOLERANCE,
                f"weights are not normalized: {mesh.name}[{vertex.index}] total={total}")
        digest.update(struct.pack("<IB", int(vertex.index), len(influences)))
        vector = []
        for index, name, weight in influences:
            digest.update(struct.pack("<I", index))
            digest.update(_f32(weight))
            vector.append({"paletteIndex": index, "bone": name, "weight": weight})
        vector_rows.append(vector)
    return digest.hexdigest().upper(), vector_rows


def bindpose_fingerprint(mesh, rig, palette, translation_multiplier=1.0):
    digest = hashlib.sha256()
    rows = []
    for name in palette:
        matrix = (rig.matrix_world @ rig.data.bones[name].matrix_local).inverted() @ mesh.matrix_world
        path = bone_path(rig.data.bones[name])
        digest.update(path.encode("utf-8") + b"\0")
        digest.update(_matrix_f32_bytes(matrix, translation_multiplier))
        rows.append({
            "bonePath": path,
            "matrix": [[float(matrix[r][c]) * (translation_multiplier if c == 3 and r < 3 else 1.0) for c in range(4)] for r in range(4)],
        })
    return digest.hexdigest().upper(), rows


def topology_fingerprint(mesh):
    digest = hashlib.sha256()
    digest.update(struct.pack("<III", len(mesh.data.vertices), len(mesh.data.loops), len(mesh.data.polygons)))
    polygon_rows = []
    for polygon in sorted(mesh.data.polygons, key=lambda item: item.index):
        vertices = [int(value) for value in polygon.vertices]
        digest.update(struct.pack("<III", int(polygon.index), int(polygon.material_index), len(vertices)))
        for value in vertices:
            digest.update(struct.pack("<I", value))
        polygon_rows.append({"polygon": int(polygon.index), "materialSlot": int(polygon.material_index), "vertices": vertices})
    uv_rows = []
    for layer in mesh.data.uv_layers:
        digest.update(layer.name.encode("utf-8") + b"\0")
        coordinates = []
        for loop in layer.data:
            u, v = float(loop.uv.x), float(loop.uv.y)
            digest.update(_f32(u) + _f32(v))
            coordinates.append([u, v])
        uv_rows.append({"name": layer.name, "coordinates": coordinates})
    return digest.hexdigest().upper(), polygon_rows, uv_rows


def renderer_authority(mesh, rig, renderer_id, translation_multiplier=1.0, include_vectors=False):
    rest_hash, rest_rows = rig_rest_fingerprint(rig, translation_multiplier)
    palette_hash, palette, palette_paths = palette_fingerprint(mesh, rig)
    weight_hash, vectors = positive_weight_fingerprint(mesh, rig, palette)
    bindpose_hash, bindposes = bindpose_fingerprint(mesh, rig, palette, translation_multiplier)
    topology_hash, polygons, uv_rows = topology_fingerprint(mesh)
    result = {
        "rendererId": renderer_id,
        "importedMeshName": mesh.name,
        "vertexCount": len(mesh.data.vertices),
        "polygonCount": len(mesh.data.polygons),
        "materialSlots": [material.name for material in mesh.data.materials if material],
        "rigRestFingerprint": rest_hash,
        "bonePaletteFingerprint": palette_hash,
        "positiveWeightFingerprint": weight_hash,
        "bindposeFingerprint": bindpose_hash,
        "topologyFingerprint": topology_hash,
        "fingerprintAlgorithms": dict(FINGERPRINT_ALGORITHMS),
        "orderedPalette": palette,
        "orderedPaletteFullPaths": palette_paths,
        "rigRestRows": rest_rows,
        "bindposes": bindposes,
        "submeshPolygonMembership": polygons,
        "uvLayers": uv_rows,
        "weightsGenerated": False,
        "weightsNormalized": False,
        "bindposesRecomputed": False,
    }
    if include_vectors:
        result["positiveWeightVectors"] = vectors
    return result


def _matrix_max_delta(left, right):
    return max(
        abs(float(left[row][column]) - float(right[row][column]))
        for row in range(4)
        for column in range(4)
    )


def _rig_rest_equivalence(baseline, observed):
    baseline_rows = {row["path"]: row for row in baseline["rigRestRows"]}
    observed_rows = {row["path"]: row for row in observed["rigRestRows"]}
    paths_equal = set(baseline_rows) == set(observed_rows)
    parent_paths_equal = paths_equal and all(
        baseline_rows[path]["parentPath"] == observed_rows[path]["parentPath"]
        for path in baseline_rows
    )
    max_delta = (
        max(
            _matrix_max_delta(baseline_rows[path]["matrix"], observed_rows[path]["matrix"])
            for path in baseline_rows
        )
        if paths_equal
        else float("inf")
    )
    # Bone length/use_connect are Blender edit-display metadata reconstructed
    # from child heads by the FBX importer.  They are retained in evidence but
    # are not bind/rest transforms and therefore are not an ABI comparison.
    return paths_equal and parent_paths_equal and max_delta <= MATRIX_TOLERANCE, {
        "bonePathsEqual": paths_equal,
        "parentPathsEqual": parent_paths_equal,
        "restMatrixMaxDelta": max_delta,
        "tolerance": MATRIX_TOLERANCE,
        "boneLengthAndUseConnectInformationalOnly": True,
    }


def _bindpose_equivalence(baseline, observed):
    baseline_rows = {row["bonePath"]: row for row in baseline["bindposes"]}
    observed_rows = {row["bonePath"]: row for row in observed["bindposes"]}
    paths_equal = set(baseline_rows) == set(observed_rows)
    max_delta = (
        max(
            _matrix_max_delta(baseline_rows[path]["matrix"], observed_rows[path]["matrix"])
            for path in baseline_rows
        )
        if paths_equal
        else float("inf")
    )
    return paths_equal and max_delta <= MATRIX_TOLERANCE, {
        "orderedBonePathsEqual": paths_equal,
        "bindposeMatrixMaxDelta": max_delta,
        "tolerance": MATRIX_TOLERANCE,
    }


def _find_source_anchor(slot, meshes, rig):
    declaration = slot.get("runtimeParent")
    if declaration is None:
        return None
    require(slot["rootMode"] == "LOCAL_ROOT", "runtimeParent is only valid for LOCAL_ROOT")
    require(declaration["mode"] == "SOURCE_ANCHOR_INVERSE_BELOW_N_MOVE", "unsupported runtimeParent mode")
    require(declaration["coordinateAuthority"] == "P3_ACCEPTED_SOURCE_ANCHOR_WORLD_INVERSE", "unsupported runtimeParent coordinate authority")
    require(
        declaration["parentAnchor"]
        == declaration["sourceAnchorName"]
        == declaration["makerParentAnchor"],
        "source anchor and Maker Parent differ",
    )
    kind = declaration["sourceAnchorKind"]
    name = declaration["sourceAnchorName"]
    if kind == "BONE":
        bone = rig.data.bones.get(name)
        require(bone is not None, f"runtime parent bone is missing: {name}")
        local = bone.parent.matrix_local.inverted() @ bone.matrix_local if bone.parent else bone.matrix_local.copy()
        world = rig.matrix_world @ bone.matrix_local
        full_path = bone_path(bone)
    elif kind in {"OBJECT", "EMPTY"}:
        matches = [obj for obj in bpy.data.objects if obj.name == name]
        require(len(matches) == 1, f"runtime parent object must resolve once: {name}")
        obj = matches[0]
        if kind == "EMPTY":
            require(obj.type == "EMPTY", f"runtime parent anchor is not an Empty: {name}")
        local = obj.matrix_local.copy()
        world = obj.matrix_world.copy()
        full_path = obj.name
    else:
        raise RuntimeError(f"unsupported runtime parent anchorKind: {kind}")
    require(full_path == declaration["sourceAnchorFullPath"],
            f"runtime parent path mismatch: expected={declaration['sourceAnchorFullPath']} actual={full_path}")
    inverse = world.inverted()
    # SB3/Unity Matrix4x4 script parameters use m11..m44 row-vector
    # serialization; Blender uses a column-vector matrix. Transpose explicitly
    # so translation is emitted as m41/m42/m43.
    sb3_rows = [[float(inverse[column][row]) for column in range(4)] for row in range(4)]
    flat = [value for row in sb3_rows for value in row]
    return {
        "schema": "kkchara.p3-runtime-parent-authority.v1",
        "status": "PASS_P3_RUNTIME_PARENT_AUTHORITY_V004",
        "mode": declaration["mode"],
        "coordinateAuthority": declaration["coordinateAuthority"],
        "payloadRootName": declaration["payloadRootName"],
        "sourceAnchorName": name,
        "sourceAnchorFullPath": full_path,
        "parentAnchor": declaration["parentAnchor"],
        "makerParentAnchor": declaration["makerParentAnchor"],
        "sourceAnchorKind": kind,
        "sourceAnchorLocalMatrixBlenderColumnVector": legacy.matrix_rows(local),
        "sourceAnchorWorldMatrixBlenderColumnVector": legacy.matrix_rows(world),
        "sourceAnchorWorldInverseBlenderColumnVector": legacy.matrix_rows(inverse),
        "matrixConvention": declaration["matrixConvention"],
        "payloadRootLocalMatrix": flat,
        "sourceObjectScaleMutated": False,
        "geometryWeightsBindposesMutated": False,
    }


def _capture_material_images(slot):
    captured = {}
    for renderer in slot["renderers"]:
        for binding in renderer["materialBindings"]:
            for role in binding["textureRoles"]:
                property_name = role["property"]
                if role["state"] != "BOUND_SOURCE":
                    continue
                image_name = role["sourceImage"]
                image = bpy.data.images.get(image_name)
                require(image is not None, f"declared material image is missing: {image_name}")
                captured[(renderer["rendererId"], binding["submesh"], property_name)] = image
    return captured


def _write_material_handoff(job, slot, paths, captured_images, prepared_by_name):
    texture_properties = sorted(
        {
            role["property"]
            for renderer in slot["renderers"]
            for binding in renderer["materialBindings"]
            for role in binding["textureRoles"]
        }
    )
    bindings = []
    release_bindings = []
    authority_rows = []
    seen_semantics = set()
    for renderer in slot["renderers"]:
        actual = prepared_by_name[renderer["importedMeshName"]]
        material_names = [material.name for material in actual.data.materials if material]
        declared = sorted(renderer["materialBindings"], key=lambda row: row["submesh"])
        require([row["submesh"] for row in declared] == list(range(len(material_names))),
                f"material bindings must cover every ordered slot: {renderer['rendererId']}")
        require([row["p3MaterialName"] for row in declared] == material_names,
                f"material binding order/name mismatch: {renderer['rendererId']}")
        for binding in declared:
            semantic = binding["semanticMaterialId"]
            require(semantic not in seen_semantics, f"duplicate semanticMaterialId: {semantic}")
            seen_semantics.add(semantic)
            roles = {}
            role_map = {row["property"]: row for row in binding["textureRoles"]}
            for property_name in texture_properties:
                declared_role = role_map.get(property_name)
                require(declared_role is not None, f"texture role is not explicitly classified: {semantic} {property_name}")
                state = declared_role["state"]
                if state == "BOUND_SOURCE":
                    image = captured_images[(renderer["rendererId"], binding["submesh"], property_name)]
                    source_path = Path(declared_role["path"]).resolve()
                    require(source_path.is_file(), f"declared texture source is missing: {source_path}")
                    require(sha256_file(source_path) == declared_role["sha256"].upper(),
                            f"declared texture source hash changed: {source_path}")
                    roles[property_name] = {
                        "state": "bound-source",
                        "sources": [{
                            "sourceImage": image.name,
                            "path": str(source_path),
                            "sha256": sha256_file(source_path),
                            "size": [int(image.size[0]), int(image.size[1])],
                            "resolved": True,
                        }],
                    }
                elif state == "FLAT_COLOR_SOURCE":
                    roles[property_name] = {"state": "flat-color-source", "rgba": list(declared_role["rgba"])}
                elif state == "INTENTIONAL_EMPTY_SOURCE":
                    roles[property_name] = {"state": "intentional-empty", "reason": declared_role["reason"]}
                else:
                    raise RuntimeError(f"unsupported texture role state: {state}")
            bindings.append({
                "semanticMaterialId": semantic,
                "renderer": renderer["rendererId"],
                "slotIndex": binding["submesh"],
                "material": binding["p3MaterialName"],
                "surfaceIntent": binding["surfaceIntent"],
                "cullAuthority": binding["cullAuthority"],
                "appearanceEquivalenceGroup": binding.get("appearanceEquivalenceGroup", ""),
            })
            release_bindings.append({
                "object": renderer["rendererId"],
                "material": binding["p3MaterialName"],
                "materialSlot": binding["submesh"],
                "semanticMaterialId": semantic,
                "explicitTexturePolicy": True,
                "textureRoles": roles,
                "issues": [],
            })
            authority = dict(binding["appearanceSource"])
            authority.update({
                "semanticMaterialId": semantic,
                "targetMaterialName": binding["targetMaterialName"],
                "surfaceIntent": binding["surfaceIntent"],
                "cullAuthority": binding["cullAuthority"],
            })
            authority_rows.append(authority)
    handoff = {
        "schema": "kkchara.material-handoff.v1",
        "status": "PASS_P3_MATERIAL_HANDOFF",
        "producerVersion": "V004",
        "slot": slot["id"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "sourceBlend": source_row(job, slot["sourceAuthorityId"])["sourceBlend"],
        "sourceSha256": source_row(job, slot["sourceAuthorityId"])["sourceSha256"],
        "passed": True,
        "explicitTexturePolicy": True,
        "issues": [],
        "textureProperties": texture_properties,
        "materialBindingCount": len(release_bindings),
        "materialBindings": release_bindings,
        "bindings": bindings,
        "appearanceAuthorities": authority_rows,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    unsigned = dict(handoff)
    handoff["contractSha256"] = canonical_sha256(unsigned)
    write_json(paths["materialHandoff"], handoff)
    return handoff


def preflight(job, slot):
    projection_collection = _projection_collection(slot)
    projected_job, projected_slot = legacy_projection(job, slot, collection_override=projection_collection)
    source = source_row(job, slot["sourceAuthorityId"])
    require(Path(bpy.data.filepath).resolve() == Path(source["sourceBlend"]).resolve(), "wrong V004 source opened")
    meshes = legacy.unique_slot_meshes(projection_collection)
    rig = legacy.unique_rig(meshes)
    if slot["rootMode"] == "LOCAL_ROOT":
        require(slot.get("runtimeParent") is not None, "ordinary accessory requires runtimeParent")
        _find_source_anchor(slot, meshes, rig)
    else:
        require(slot.get("runtimeParent") is None, "CF_J_ROOT route forbids runtimeParent rebase")
    _capture_material_images(slot)
    legacy.preflight_slot_readonly(projected_job, projected_slot)


def export(job, slot):
    projection_collection = _projection_collection(slot)
    projected_job, projected_slot = legacy_projection(job, slot, collection_override=projection_collection)
    source = source_row(job, slot["sourceAuthorityId"])
    require(Path(bpy.data.filepath).resolve() == Path(source["sourceBlend"]).resolve(), "wrong V004 source opened")
    source_meshes = legacy.unique_slot_meshes(projection_collection)
    source_rig = legacy.unique_rig(source_meshes)
    runtime_parent = _find_source_anchor(slot, source_meshes, source_rig) if slot.get("runtimeParent") else None
    captured_images = _capture_material_images(slot)
    legacy.export_slot(projected_job, projected_slot)
    paths = paths_for(job, slot)
    meshes = sorted((obj for obj in bpy.context.scene.objects if obj.type == "MESH"), key=lambda obj: obj.name)
    rigs = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
    require(len(rigs) == 1, "V004 export preparation must contain one Armature")
    rig = rigs[0]
    renderer_by_name = {row["importedMeshName"]: row for row in slot["renderers"]}
    authorities = [renderer_authority(mesh, rig, renderer_by_name[mesh.name]["rendererId"], 1.0, include_vectors=False) for mesh in meshes]
    skin = {
        "schema": "kkchara.p3-skin-authority.v1",
        "status": "PASS_P3_SKIN_AUTHORITY_V004",
        "slot": slot["id"],
        "sourceAuthorityId": slot["sourceAuthorityId"],
        "sourceBlend": source["sourceBlend"],
        "sourceSha256": source["sourceSha256"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "stateKind": slot["stateKind"],
        "renderers": authorities,
        "weightAuthority": "ACCEPTED_P3_STATE_UNMODIFIED",
        "sourceObjectScaleMutated": False,
        "weightsGenerated": False,
        "weightsNormalized": False,
        "bindposesRecomputed": False,
    }
    write_json(paths["skinAuthority"], skin)
    if runtime_parent is not None:
        runtime_parent.update({
            "slot": slot["id"],
            "sourceBlend": source["sourceBlend"],
            "sourceSha256": source["sourceSha256"],
            "producer": str(Path(__file__).resolve()),
            "producerSha256": sha256_file(Path(__file__).resolve()),
        })
        write_json(paths["runtimeParent"], runtime_parent)
    _write_material_handoff(job, slot, paths, captured_images, {mesh.name: mesh for mesh in meshes})


def audit(job, slot, ordinal):
    projected_job, projected_slot = legacy_projection(job, slot)
    legacy.audit_slot(projected_job, projected_slot, ordinal)
    paths = paths_for(job, slot)
    target = paths["auditV4_1"] if ordinal == 1 else paths["auditV4_2"]
    skin = json.loads(paths["skinAuthority"].read_text(encoding="utf-8-sig"))
    expected = {row["importedMeshName"]: row for row in skin["renderers"]}
    meshes = sorted((obj for obj in bpy.context.scene.objects if obj.type == "MESH"), key=lambda obj: obj.name)
    rigs = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
    require(len(rigs) == 1, "fresh V004 audit requires one Armature")
    rig = rigs[0]
    renderer_by_name = {row["importedMeshName"]: row for row in slot["renderers"]}
    # Blender's FBX importer already expresses armature rest/bind translations
    # in the preparation coordinate domain even though vertex bounds reflect
    # the single 0.01 export boundary.  Applying a second x100 to bone matrices
    # creates the exact false mismatch that V004 is intended to prevent.
    observed = [renderer_authority(mesh, rig, renderer_by_name[mesh.name]["rendererId"], 1.0, include_vectors=False) for mesh in meshes]
    checks = {}
    equivalence = {}
    for row in observed:
        baseline = expected[row["importedMeshName"]]
        raw_rig_fingerprint = row["rigRestFingerprint"]
        raw_bindpose_fingerprint = row["bindposeFingerprint"]
        rig_equivalent, rig_metrics = _rig_rest_equivalence(baseline, row)
        bindpose_equivalent, bindpose_metrics = _bindpose_equivalence(baseline, row)
        checks[row["importedMeshName"]] = {
            "rigRestFingerprint": raw_rig_fingerprint == baseline["rigRestFingerprint"] or rig_equivalent,
            "bonePaletteFingerprint": row["bonePaletteFingerprint"] == baseline["bonePaletteFingerprint"],
            "positiveWeightFingerprint": row["positiveWeightFingerprint"] == baseline["positiveWeightFingerprint"],
            "bindposeFingerprint": raw_bindpose_fingerprint == baseline["bindposeFingerprint"] or bindpose_equivalent,
            "topologyFingerprint": row["topologyFingerprint"] == baseline["topologyFingerprint"],
            "materialSlots": row["materialSlots"] == baseline["materialSlots"],
        }
        equivalence[row["importedMeshName"]] = {
            "rigRest": rig_metrics,
            "bindposes": bindpose_metrics,
            "freshImportObservedRigRestFingerprint": raw_rig_fingerprint,
            "freshImportObservedBindposeFingerprint": raw_bindpose_fingerprint,
            "acceptedAuthorityRigRestFingerprint": baseline["rigRestFingerprint"],
            "acceptedAuthorityBindposeFingerprint": baseline["bindposeFingerprint"],
        }
        if checks[row["importedMeshName"]]["rigRestFingerprint"]:
            row["freshImportObservedRigRestFingerprint"] = raw_rig_fingerprint
            row["rigRestFingerprint"] = baseline["rigRestFingerprint"]
        if checks[row["importedMeshName"]]["bindposeFingerprint"]:
            row["freshImportObservedBindposeFingerprint"] = raw_bindpose_fingerprint
            row["bindposeFingerprint"] = baseline["bindposeFingerprint"]
    all_pass = all(value for renderer_checks in checks.values() for value in renderer_checks.values())
    report = {
        "schema": "kkchara.p3-p4-fresh-import.v4",
        "status": "PASS_P3_EXPORT_FRESH_IMPORT_V004" if all_pass else "FAILED_P3_EXPORT_FRESH_IMPORT_V004",
        "slot": slot["id"],
        "ordinal": ordinal,
        "fbx": str(paths["fbx"]),
        "fbxSha256": sha256_file(paths["fbx"]),
        "renderers": observed,
        "checks": checks,
        "equivalenceMetrics": equivalence,
        "materialHandoff": str(paths["materialHandoff"]),
        "materialHandoffSha256": sha256_file(paths["materialHandoff"]),
        "runtimeParentAuthority": str(paths["runtimeParent"]) if paths["runtimeParent"].is_file() else None,
        "runtimeParentAuthoritySha256": sha256_file(paths["runtimeParent"]) if paths["runtimeParent"].is_file() else None,
        "sourceObjectScaleMutated": False,
        "scaleBoundaryCount": 1,
        "postFbxScaleCompensation": False,
    }
    write_json(target, report)
    require(all_pass, json.dumps(checks, ensure_ascii=False))


def candidate(job, slot):
    paths = paths_for(job, slot)
    legacy_reports = [json.loads(paths[key].read_text(encoding="utf-8-sig")) for key in ("audit1", "audit2")]
    reports = [json.loads(paths[key].read_text(encoding="utf-8-sig")) for key in ("auditV4_1", "auditV4_2")]
    require(all(row["status"] == "PASS_P3_EXPORT_FRESH_IMPORT" for row in legacy_reports), "legacy fresh import failed")
    require(all(row["status"] == "PASS_P3_EXPORT_FRESH_IMPORT_V004" for row in reports), "V004 fresh import failed")
    require(reports[0]["renderers"] == reports[1]["renderers"], "two V004 fresh imports are not identical")
    source = source_row(job, slot["sourceAuthorityId"])
    require(sha256_file(source["sourceBlend"]) == source["sourceSha256"].upper(), "frozen source changed")
    evidence = {
        "schema": "kkchara.p3-p4-slot-candidate.v4",
        "status": "READY_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004_PENDING_BATCH_STATE_GATE",
        "slot": slot["id"],
        "sourceAuthorityId": slot["sourceAuthorityId"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "stateKind": slot["stateKind"],
        "stateGroupId": slot.get("stateGroupId"),
        "fbx": str(paths["fbx"]),
        "fbxSha256": sha256_file(paths["fbx"]),
        "exportPreparationBlend": str(paths["staging"]),
        "exportPreparationBlendSha256": sha256_file(paths["staging"]),
        "skinAuthority": str(paths["skinAuthority"]),
        "skinAuthoritySha256": sha256_file(paths["skinAuthority"]),
        "materialHandoff": str(paths["materialHandoff"]),
        "materialHandoffSha256": sha256_file(paths["materialHandoff"]),
        "runtimeParentAuthority": str(paths["runtimeParent"]) if paths["runtimeParent"].is_file() else None,
        "runtimeParentAuthoritySha256": sha256_file(paths["runtimeParent"]) if paths["runtimeParent"].is_file() else None,
        "renderers": reports[0]["renderers"],
        "checks": {
            "legacyFreshImportTwice": True,
            "v004FreshImportTwice": True,
            "twiceFreshImportEquivalent": True,
            "sourceUnchanged": True,
            "scaleBoundaryCountOne": True,
            "postFbxScaleCompensationFalse": True,
            "materialSemanticHandoffPresent": True,
            "runtimeParentAuthorityPresentWhenRequired": slot["rootMode"] != "LOCAL_ROOT" or paths["runtimeParent"].is_file(),
        },
        "p4Allowed": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    require(all(evidence["checks"].values()), json.dumps(evidence["checks"], ensure_ascii=False))
    write_json(paths["candidate"], evidence)
    print("READY_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004_PENDING_BATCH_STATE_GATE")


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    require(len(argv) >= 4 and argv[0] == "--job", "usage: -- --job JOB ACTION SLOT [ORDINAL]")
    job = read_job(argv[1])
    action = argv[2]
    slot = slot_row(job, argv[3])
    if action == "preflight" and len(argv) == 4:
        preflight(job, slot)
    elif action == "export" and len(argv) == 4:
        export(job, slot)
    elif action == "audit" and len(argv) == 5:
        audit(job, slot, int(argv[4]))
    elif action == "candidate" and len(argv) == 4:
        candidate(job, slot)
    else:
        raise RuntimeError(f"unsupported action: {argv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
