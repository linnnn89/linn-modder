"""Single Blender-process candidate lane using immutable matrix-safe export primitives.

No production runner, acceptance validator or verdict writer is patched/called.
The V001 primitive's legacy `declaredAcceptedSha256` key denotes an input byte
pin only in this lane; the enclosing candidate receipt explicitly says no final
visual acceptance. Source .blend files are opened read-only and never saved.
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import time
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "KKCharaP3FbxExporterV004"))
import export_p3_fbx_v004_r002 as evaluation
from candidate_contract import (PASS, RECEIPT_SCHEMA, compare_renderers, compare_rigs,
                                compare_slot_sources, half_weight_policy, normal_alias, on_off_only,
                                required_source_states, slot_source_states, state_map,
                                pinned, read, require, sha256, validate_intake, write_new)

core = evaluation.base
legacy = core.legacy
EXPORT = {"globalScale": 0.01, "applyUnitScale": True, "applyScaleOptions": "FBX_SCALE_NONE",
          "axisForward": "-Z", "axisUp": "Y", "bakeSpaceTransform": False,
          "useArmatureDeformOnly": False, "addLeafBones": False, "bakeAnimation": False}
ROOT_CLOSURE = None
REQUIRED_RIG_BONES = []
_original_bone_closure = legacy.bone_closure
def shared_bone_closure(rig, slot, positive):
    keep = _original_bone_closure(rig, slot, positive)
    if REQUIRED_RIG_BONES:
        require(all(n in rig.data.bones for n in REQUIRED_RIG_BONES), 'Required shared-rig bone missing')
        keep.update(legacy.ancestor_closure_to(rig, REQUIRED_RIG_BONES, slot['rootBone']))
        for n in REQUIRED_RIG_BONES:
            keep.update(legacy.descendants(rig.data.bones[n]))
    return keep
legacy.bone_closure = shared_bone_closure


def edit_rest_snapshot(rig):
    # EditBone is the authored rest definition. Matrix_local is recomposed down
    # the parent chain in float32 when a structural ancestor is added.
    return {b.name: (tuple(b.head), tuple(b.tail), float(b.roll), b.use_connect,
                     b.use_deform, b.parent.name if b.parent else None)
            for b in rig.data.edit_bones}


def require_edit_rest_preserved(rig, before, parent_changes):
    after = edit_rest_snapshot(rig)
    require(all(name in after and after[name][:-1] == value[:-1]
                and after[name][-1] == parent_changes.get(name, value[-1])
                for name, value in before.items()),
            "output ancestor preparation changed authored bone endpoints, roll or connection")


def require_rest_preserved(rig, before, *, edit_definition_proven=False):
    delta = max((abs(before[name][r][c] - float(rig.data.bones[name].matrix_local[r][c]))
                 for name in before for r in range(4) for c in range(4)), default=0.0)
    require(math.isfinite(delta), "nonfinite authored rest after output ancestor preparation")
    for name, matrix in before.items():
        bone = rig.data.bones[name]
        translation = max(abs(matrix[r][3] - float(bone.matrix_local[r][3])) for r in range(3))
        linear = max(abs(matrix[r][c] - float(bone.matrix_local[r][c])) for r in range(3) for c in range(3))
        # Keep translation at 1e-6. Only identical endpoint/roll definitions may
        # receive a depth-bounded float32 recomposition allowance, capped by the
        # existing immutable export primitive's matrix tolerance. Deliberate
        # edits are rejected by the exact EditBone check before serialization.
        linear_limit = min(legacy.MATRIX_TOLERANCE, 64 * (2 ** -23) * (len(bone.parent_recursive) + 1)) if edit_definition_proven else 1e-6
        require(translation <= 1e-6 and linear <= linear_limit,
                f"output ancestor preparation moved authored rest: {name}: translation={translation}, linear={linear}, limit={linear_limit}")
    print("OUTPUT_ANCESTOR_REST_MAX_DELTA=" + str(delta) + "; EXACT_EDIT_REST=" + str(edit_definition_proven))


def pin(path):
    return {"path": str(path), "sha256": sha256(path)}


def digest(value):
    return core.canonical_sha256(value)


def flat_color(material):
    shaders = [n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"] if material.node_tree else []
    if shaders:
        require(len(shaders) == 1 and not shaders[0].inputs["Base Color"].is_linked,
                f"non-texture procedural material needs an explicit bake: {material.name}")
        color = list(shaders[0].inputs["Base Color"].default_value)
        require(not shaders[0].inputs["Alpha"].is_linked, "procedural alpha requires an explicit bake")
        color[3] = float(shaders[0].inputs["Alpha"].default_value)
        return color
    return list(material.diffuse_color)


def prepare_flat_color_textures(meshes):
    converted = []
    seen = set()
    for mesh in meshes:
        for material in mesh.data.materials:
            if material is None or material.name in seen or legacy.base_image(material) is not None:
                continue
            seen.add(material.name)
            rgba = flat_color(material)
            img = bpy.data.images.new("__CANDIDATE_FLAT_" + material.name, width=1, height=1, alpha=True)
            img.colorspace_settings.name = "Linear Rec.709"
            img.pixels[:] = rgba
            material.use_nodes = True
            node = material.node_tree.nodes.new("ShaderNodeTexImage")
            node.name = "mmd_base_tex"
            node.image = img
            converted.append({"material": material.name, "sourceRgbaLinear": rgba, "generatedImage": img.name,
                              "policy": "SOURCE_FLAT_COLOR_ONLY_NO_INVENTED_APPEARANCE"})
    return converted


def prepare_static_shape_keys(meshes, source):
    """Explicit static clothing projection; never bake or discard an active key."""
    if source.get("shapeKeyExportPolicy", "PRESERVE") == "PRESERVE":
        return []
    require(source["shapeKeyExportPolicy"] == "STATIC_BASIS_ONLY", "unknown shape-key policy")
    changes = []
    # Validate the whole selection before changing this disposable in-memory copy.
    for mesh in meshes:
        keys = mesh.data.shape_keys
        if keys is None:
            continue
        require(keys.use_relative, f"absolute shape keys require an explicit bake: {mesh.name}")
        animation = keys.animation_data
        require(animation is None or (animation.action is None and not animation.drivers and not animation.nla_tracks),
                f"animated shape keys cannot use static basis export: {mesh.name}")
        require(all(float(key.value) == 0.0 for key in keys.key_blocks if key != keys.reference_key),
                f"active shape keys cannot use static basis export: {mesh.name}")
        require(all(tuple(v.co) == tuple(k.co) for v, k in zip(mesh.data.vertices, keys.reference_key.data)),
                f"mesh coordinates differ from shape basis: {mesh.name}")
    for mesh in meshes:
        keys = mesh.data.shape_keys
        if keys is None:
            continue
        positions = [tuple(v.co) for v in mesh.data.vertices]
        weights = [[(g.group, float(g.weight)) for g in v.groups] for v in mesh.data.vertices]
        names = [key.name for key in keys.key_blocks]
        mesh.shape_key_clear()
        require(positions == [tuple(v.co) for v in mesh.data.vertices], "static shape projection moved vertices")
        require(weights == [[(g.group, float(g.weight)) for g in v.groups] for v in mesh.data.vertices],
                "static shape projection changed weights")
        changes.append({"object": mesh.name, "removedInactiveKeys": names,
                        "policy": "STATIC_BASIS_ONLY", "positionsUnchanged": True, "weightsUnchanged": True})
    return changes


def material_snapshot(mesh, texture_root):
    rows = []
    for material in mesh.data.materials:
        require(material is not None, f"empty material slot: {mesh.name}")
        images = []
        if material.node_tree:
            for node in material.node_tree.nodes:
                if node.type != "TEX_IMAGE" or node.image is None:
                    continue
                img = node.image
                if img.packed_file:
                    data = bytes(img.packed_file.data)
                else:
                    image_path = Path(bpy.path.abspath(img.filepath))
                    require(image_path.is_file(), f"unresolved source image: {img.name}")
                    data = image_path.read_bytes()
                image_hash = hashlib.sha256(data).hexdigest().upper()
                suffix = Path(img.filepath).suffix.lower() or ".png"
                require(suffix in (".png", ".jpg", ".jpeg", ".tga", ".bmp", ".dds"), f"unsupported image extension: {suffix}")
                target = texture_root / (image_hash + suffix)
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as stream:
                        stream.write(data)
                require(sha256(target) == image_hash, "texture output collision")
                images.append({"node": node.name, "image": img.name, "path": str(target), "sha256": image_hash,
                               "size": list(img.size), "colorSpace": img.colorspace_settings.name})
        row = {"name": material.name, "diffuseColor": list(material.diffuse_color),
               "roughness": float(material.roughness), "useBackfaceCulling": bool(material.use_backface_culling),
               "surfaceRenderMethod": getattr(material, "surface_render_method", None), "textures": images}
        if not images:
            row["flatColorLinear"] = flat_color(material)
        mmd = getattr(material, "mmd_material", None)
        if mmd:
            row["mmd"] = {key: getattr(mmd, key) for key in ("alpha", "shininess", "sphere_texture_type", "is_double_sided") if hasattr(mmd, key)}
            for key in ("diffuse_color", "ambient_color", "specular_color", "edge_color"):
                if hasattr(mmd, key):
                    row["mmd"][key] = list(getattr(mmd, key))
        rows.append(row)
    return rows


def source_renderer(mesh, rig, materials):
    require(all(m.type == "ARMATURE" or not m.show_viewport for m in mesh.modifiers),
            f"candidate source has unowned geometry modifiers: {mesh.name}")
    for vertex in mesh.data.vertices:
        require(all(math.isfinite(g.weight) and g.weight >= 0.0 for g in vertex.groups), "negative/nonfinite source weight")
    row = core.renderer_authority(mesh, rig, mesh.name)
    for key in ("submeshPolygonMembership", "uvLayers"):
        row.pop(key, None)
    h = hashlib.sha256()
    for vertex in mesh.data.vertices:
        h.update(struct.pack("<3f", *vertex.co))
    row.update(geometryFingerprint=h.hexdigest().upper(), worldMatrix=legacy.matrix_rows(mesh.matrix_world),
               materialSourceFingerprint=digest(materials))
    return row


def ensure_external_reference(source):
    reference = source.get("externalReference")
    if reference is None:
        return
    collection = bpy.data.collections.get(source['referenceCollection'])
    require(collection is not None, "declared reference collection missing")
    direct = {o.name for o in collection.objects if o.type == 'MESH'}
    if direct:
        require(direct == set(reference['objects']), "external reference cannot replace an existing different body")
        return
    require(not any(bpy.data.objects.get(name) for name in reference['objects']), "ambiguous external reference object identity")
    path = pinned(reference['blend'])
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        require(set(reference['objects']) <= set(src.objects), "external reference object missing from pinned source")
        dst.objects = list(reference['objects'])
    for obj in dst.objects:
        require(obj is not None and obj.type == 'MESH', "external reference must be a mesh")
        collection.objects.link(obj)
    print('READONLY_EXTERNAL_REFERENCE_LOADED=' + json.dumps(reference, ensure_ascii=False))


def projection(intake, state, slot, output):
    global REQUIRED_RIG_BONES
    REQUIRED_RIG_BONES = slot.get("requiredRigBoneNames", [])
    source = intake["sources"][state]
    ensure_external_reference(source)
    names = slot[state + "Objects"]
    meshes = [bpy.data.objects.get(name) for name in names]
    require(all(m is not None and m.type == "MESH" for m in meshes), f"missing source objects: {names}")
    declared_masks = source.get('exportMaskModifiers', {})
    for mesh in meshes:
        masks = declared_masks.get(mesh.name, [])
        if masks:
            require(all(mesh.modifiers.get(n) is not None and mesh.modifiers[n].type == 'MASK' for n in masks), 'Declared export mask is missing')
            require(all(list(mesh.modifiers).index(mesh.modifiers[n]) < min((i for i,m in enumerate(mesh.modifiers) if m.type=='ARMATURE'),default=999) for n in masks), 'Export mask must precede armature')
            prepare_static_shape_keys([mesh], source)
            mesh.hide_set(False);mesh.hide_viewport=False
            bpy.context.view_layer.objects.active=mesh;mesh.select_set(True)
            for n in masks:
                control_group=mesh.modifiers[n].vertex_group
                bpy.ops.object.modifier_apply(modifier=n)
                if control_group and mesh.vertex_groups.get(control_group):
                    armatures=[m.object for m in mesh.modifiers if m.type=='ARMATURE' and m.object]
                    require(all(control_group not in a.data.bones for a in armatures), 'Mask control group collides with a skin bone')
                    require(not any(getattr(m,'vertex_group',None)==control_group for m in mesh.modifiers), 'Mask control group still referenced')
                    mesh.vertex_groups.remove(mesh.vertex_groups[control_group])
            print('DECLARED_MASK_APPLIED_TO_IN_MEMORY_EXPORT_COPY=' + mesh.name)
    rig = legacy.unique_rig(meshes)
    require(rig.name == source["rigObject"], "unexpected source armature")
    for mesh in meshes:
        for name in source.get('exportMetadataGroups', []):
            group=mesh.vertex_groups.get(name)
            if group:
                require(name not in rig.data.bones and not any(getattr(m,'vertex_group',None)==name for m in mesh.modifiers), 'Metadata group is a live bone/modifier control')
                mesh.vertex_groups.remove(group)
    root = rig.data.bones.get("cf_j_root")
    if root is None and ROOT_CLOSURE is not None:
        require(ROOT_CLOSURE["policy"] == "UNWEIGHTED_OUTPUT_ANCESTORS_KEEP_AUTHORED_WORLD_REST", "unsupported output-root completion")
        rows = read(pinned(ROOT_CLOSURE["nativeHierarchyEvidence"]))
        by_name = {r["name"]: r for r in rows}
        anchors = ROOT_CLOSURE["ancestors"]
        child = ROOT_CLOSURE["authoredRoot"]
        roots = [b.name for b in rig.data.bones if b.parent is None]
        require(roots == [child], f"unrecognized source root: {roots}")
        actual_child = rig.data.bones[child]
        require(actual_child.get("kk_p0_full_path") == by_name[child]["path"], "source root does not belong to declared P0 hierarchy")
        require(by_name[child]["parent"] == anchors[-1], "output ancestor does not match source root parent")
        require(all(rig.data.bones.get(name) is None for name in anchors), "partial/ambiguous source ancestor completion")
        require(all(not any(m.vertex_groups.get(name) for name in anchors) for m in meshes), "missing ancestor has an authored skin group")
        before = {b.name: legacy.matrix_rows(b.matrix_local) for b in rig.data.bones}
        rig.hide_set(False)
        rig.hide_viewport = False
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        edit_before = edit_rest_snapshot(rig)
        previous = None
        for name in anchors:
            row = by_name[name]
            if previous:
                require(row["parent"] == previous.name, "P0 ancestor order differs")
            bone = rig.data.edit_bones.new(name)
            x, y, z = row["position"]
            bone.head = (x, -z, y)
            bone.tail = (x, -z + 0.01, y)
            bone.use_deform = False
            bone.parent = previous
            previous = bone
        rig.data.edit_bones[child].use_connect = False
        rig.data.edit_bones[child].parent = previous
        require_edit_rest_preserved(rig, edit_before, {child: previous.name})
        bpy.ops.object.mode_set(mode="OBJECT")
        require_rest_preserved(rig, before, edit_definition_proven=True)
        root = rig.data.bones.get("cf_j_root")
    require(root is not None, "clothes require the actual cf_j_root bone")
    if root.parent is None:
        # Structural output wrapper only: no positive group, no source resave,
        # and every existing rest matrix must remain exactly the same.
        require(rig.data.bones.get("p_cf_body_00") is None, "ambiguous existing clothes wrapper")
        before = {b.name: legacy.matrix_rows(b.matrix_local) for b in rig.data.bones}
        rig.hide_set(False)
        rig.hide_viewport = False
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        edit_before = edit_rest_snapshot(rig)
        wrapper = rig.data.edit_bones.new("p_cf_body_00")
        wrapper.head = (0.0, 0.0, 0.0)
        wrapper.tail = (0.0, 1.0, 0.0)
        wrapper.use_deform = False
        authored_root = rig.data.edit_bones["cf_j_root"]
        authored_root.use_connect = False
        authored_root.parent = wrapper
        require_edit_rest_preserved(rig, edit_before, {"cf_j_root": wrapper.name})
        bpy.ops.object.mode_set(mode="OBJECT")
        require_rest_preserved(rig, before, edit_definition_proven=True)
        root = rig.data.bones["cf_j_root"]
    collection_name = "__CANDIDATE_DECLARED_" + slot["id"] + "_" + state
    collection = bpy.data.collections.new(collection_name)
    bpy.context.scene.collection.children.link(collection)
    for mesh in meshes:
        collection.objects.link(mesh)
    source_id = slot["id"] + "_" + state
    s = {"id": source_id, "sourceAuthorityId": state, "route": "CLOTHING", "rootMode": "CF_J_ROOT",
         "rootBone": "cf_j_root", "frameHierarchyRoot": root.parent.name,
         "rendererHostMatrixMode": "MATCH_ARMATURE_WORLD", "outputMode": "JOINED_CLOTHES",
         "includeLocalRootSubtree": False, "includePositiveAuxiliarySubtrees": True,
         "outputStem": source_id, "collection": collection_name, "expectedMeshCount": len(meshes),
         "gameCategory": slot["makerSlot"], "slotSemantic": slot["id"], "stateKind": state,
         "renderers": [{"sourceObjects": names, "importedMeshName": "M_Body", "rendererId": "M_Body"}]}
    positive = legacy.positive_weight_inventory(meshes, rig)["positiveBones"]
    unresolved = legacy.positive_weight_inventory(meshes, rig)['unresolvedPositiveGroups']
    require(not unresolved, 'Unresolved source groups in ' + slot['id'] + '/' + state + ': ' + str(unresolved))
    closure = legacy.bone_closure(rig, s, positive)
    for target in (s, s["renderers"][0]):
        target.update(expectedPositiveBoneCount=len(positive), expectedClosureBoneCount=len(closure))
    j = {"schema": "kkchara.p35-candidate-primitive-parameters.v1",
         "sourceAuthorities": [{"id": state, "sourceBlend": source["blend"]["path"],
                                "sourceSha256": source["blend"]["sha256"],
                                "referenceCollection": source["referenceCollection"]}],
         "outputRoot": str(output / "exports"), "slots": [s], "export": EXPORT,
         "forbiddenNameTokens": ["EMA_P1_", "P1_KK_STANDARD_BODY_REFERENCE"],
         "excludedCollections": [source["referenceCollection"]],
         "p5Allowed": False, "packageAllowed": False, "deployAllowed": False}
    return j, s, meshes, rig


def audit_export(j, s, prepared, ordinal):
    projected_job, projected_slot = core.legacy_projection(j, s)
    legacy.audit_slot(projected_job, projected_slot, ordinal)
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    require(len(meshes) == 1, "fresh import must contain one clothing renderer")
    rig = legacy.unique_rig(meshes)
    observed = core.renderer_authority(meshes[0], rig, "M_Body")
    equivalent, metrics = evaluation._physical_skin_closure_equivalence(prepared, observed)
    checks = {"physicalRestBindposeClosure": equivalent}
    for key in ("bonePaletteFingerprint", "positiveWeightFingerprint", "topologyFingerprint", "materialSlots"):
        checks[key] = prepared[key] == observed[key]
    require(all(checks.values()), f"candidate fresh-import failed: {checks}; {metrics}")
    return {"schema": "kkchara.p35-candidate-fresh-import.v1", "ordinal": ordinal,
            "checks": checks, "physicalSkinMetrics": metrics,
            "observedFingerprint": digest(observed), "p3FinalVisualAccepted": False}


def export_state(intake, state, slot, output, snapshot):
    timing = {}
    started = time.perf_counter()
    source = intake["sources"][state]
    bpy.ops.wm.open_mainfile(filepath=source["blend"]["path"], load_ui=False, use_scripts=False)
    timing["sourceOpenSeconds"] = time.perf_counter() - started
    started = time.perf_counter()
    j, s, meshes, rig = projection(intake, state, slot, output)
    evaluated = evaluation.establish_visible_evaluated_source_state(j, s)
    observed = [source_renderer(mesh, rig, material_snapshot(mesh, output / "source-textures")) for mesh in meshes]
    compare_renderers(snapshot["renderers"], observed, True)
    projected_job, projected_slot = core.legacy_projection(j, s)
    shape_projection = prepare_static_shape_keys(meshes, source)
    flat_conversions = prepare_flat_color_textures(meshes)
    # The immutable primitive contains the same preflight checks within export;
    # do not perform an extra source reopen/export merely to repeat them.
    timing["preparationPreflightSeconds"] = time.perf_counter() - started
    started = time.perf_counter()
    legacy.export_slot(projected_job, projected_slot)
    timing["exportAndStagingSaveSeconds"] = time.perf_counter() - started
    paths = legacy.paths_for(projected_job, projected_slot)
    prepared_meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    prepared_rig = legacy.unique_rig(prepared_meshes)
    prepared = core.renderer_authority(prepared_meshes[0], prepared_rig, "M_Body")
    prepared_path = paths["root"] / "evidence" / "candidate-skin-authority.json"
    write_new(prepared_path, {"schema": "kkchara.p35-candidate-skin-authority.v1",
                              "weightAuthority": "FROZEN_P3_RUNTIME_CANDIDATE_UNMODIFIED",
                              "p3FinalVisualAccepted": False, "renderers": [prepared]})
    reports = []
    for ordinal in (1, 2):
        started = time.perf_counter()
        bpy.ops.wm.read_factory_settings(use_empty=True)
        reports.append(audit_export(j, s, prepared, ordinal))
        timing[f"freshImport{ordinal}Seconds"] = time.perf_counter() - started
    require(reports[0]["observedFingerprint"] == reports[1]["observedFingerprint"], "two fresh imports differ")
    technical = paths["root"] / "evidence" / "candidate-technical-evidence.json"
    write_new(technical, {"schema": "kkchara.p35-candidate-technical-evidence.v1", "status": "PASS_TECHNICAL_CANDIDATE",
                          "slot": slot["id"], "state": state, "source": source["blend"], "sourceEvaluation": evaluated,
                          "fbx": pin(paths["fbx"]), "preparedSkin": pin(prepared_path), "freshImports": reports,
                          "sourceUnmodified": True, "p3FinalVisualAccepted": False, "timings": timing,
                          "flatMaterialExportPreparation": flat_conversions,
                          "staticShapeKeyExportPreparation": shape_projection})
    return {"fbx": pin(paths["fbx"]), "technicalEvidence": pin(technical), "preparedSkin": pin(prepared_path),
            "source": source["blend"], "renderer": "M_Body", "reusedNormal": False,
            "timings": timing}, prepared


def main():
    global ROOT_CLOSURE
    start = time.perf_counter()
    job_path = Path(sys.argv[sys.argv.index("--") + 1])
    job = read(job_path)
    if job.get("outputRootClosure"):
        ROOT_CLOSURE = read(pinned(job["outputRootClosure"]))
    require(job.get("explicitRuntimeTestAuthorization") is True, "runtime-test authorization required")
    require(job.get("p3FinalVisualAccepted") is False and job.get("productionAuthority") is False, "candidate only")
    intake = validate_intake(read(pinned(job["intake"])))
    slots = [s for s in intake["slots"] if not job["selectedSlots"] or s["id"] in job["selectedSlots"]]
    output = Path(job["outputRoot"])
    snapshots = {"normal": {}, "half": {}}
    rigs = {}
    timings = {"sourceInventorySeconds": {}, "slots": {}}
    source_states = required_source_states(slots)
    for state in source_states:
        phase = time.perf_counter()
        bpy.ops.wm.open_mainfile(filepath=intake["sources"][state]["blend"]["path"], load_ui=False, use_scripts=False)
        actual_rig = bpy.data.objects.get(intake["sources"][state]["rigObject"])
        require(actual_rig is not None and actual_rig.type == "ARMATURE", "source rig missing")
        rigs[state] = core.rig_rest_fingerprint(actual_rig)[1]
        for slot in slots:
            if state not in slot_source_states(slot):
                continue
            j, s, meshes, rig = projection(intake, state, slot, output)
            evaluation.establish_visible_evaluated_source_state(j, s)
            materials = [material_snapshot(mesh, output / "source-textures") for mesh in meshes]
            snapshots[state][slot["id"]] = {"renderers": [source_renderer(mesh, rig, mats) for mesh, mats in zip(meshes, materials)],
                                           "materials": materials}
        timings["sourceInventorySeconds"][state] = time.perf_counter() - phase
    source_rig_check = (compare_rigs(rigs["normal"], rigs["half"]) if "half" in rigs else
                        {"status": "NORMAL_ONLY_NO_HALF_SOURCE_EVALUATION", "boneCount": len(rigs["normal"]),
                         "halfSourceRead": False, "runtimeRig": "normal"})
    state_checks = {}
    for slot in slots:
        half_snapshot = snapshots["half"].get(slot["id"])
        state_checks[slot["id"]] = compare_slot_sources(slot, snapshots["normal"][slot["id"]]["renderers"],
                                                       half_snapshot["renderers"] if half_snapshot else None)
    write_new(output / "source-candidate-inventory.json", {"schema": "kkchara.p35-candidate-source-inventory.v2",
              "sourceRigCheck": source_rig_check, "stateChecks": state_checks, "states": snapshots,
              "evaluatedSourceStates": list(source_states),
              "materialAuthorityKind": "BLENDER_SOURCE_APPEARANCE_NOT_CANONICAL_UNITY", "p3FinalVisualAccepted": False})
    results = []
    for slot in slots:
        phase = time.perf_counter()
        normal, normal_skin = export_state(intake, "normal", slot, output, snapshots["normal"][slot["id"]])
        if on_off_only(slot):
            half = normal_alias(normal, on_off=True)
            half_skin = normal_skin
        elif state_checks[slot["id"]]["declaredIdenticalVerified"]:
            half = normal_alias(normal, half_source=intake["sources"]["half"]["blend"])
            half_skin = normal_skin
        else:
            half, half_skin = export_state(intake, "half", slot, output, snapshots["half"][slot["id"]])
        map_path = output / "state-maps" / (slot["id"] + ".json")
        write_new(map_path, state_map(normal_skin, half_skin, slot, source_rig_check))
        timings["slots"][slot["id"]] = {"normal": normal["timings"], "half": half["timings"], "totalSeconds": time.perf_counter() - phase}
        results.append({"id": slot["id"], "makerCategory": slot["makerCategory"], "makerSlot": slot["makerSlot"],
                        "sourceGarmentIdentity": slot["id"], "normal": normal, "half": half, "stateMap": pin(map_path),
                        "statePolicy": slot.get("statePolicy", "NORMAL_AND_HALF"),
                        "halfWeightPolicy": half_weight_policy(slot), "onOffOnly": on_off_only(slot)})
    for source in intake["sources"].values():
        pinned(source["blend"])
    timings["totalSeconds"] = time.perf_counter() - start
    write_new(output / "candidate-receipt.json", {"schema": RECEIPT_SCHEMA, "status": PASS, "intake": job["intake"],
        "tool": {"runner": pin(ROOT / "run_candidate.py"), "contract": pin(ROOT / "candidate_contract.py"),
                 "blenderEntry": pin(Path(__file__)), "geometryPrimitive": pin(Path(legacy.__file__)),
                 "skinPrimitive": pin(Path(core.__file__)), "evaluationPrimitive": pin(Path(evaluation.__file__))},
        "slots": results, "sourceRigCheck": source_rig_check, "sourceInventory": pin(output / "source-candidate-inventory.json"),
        "timings": timings, "knownVisualIssues": intake.get("knownVisualIssues", []),
        "p3FinalVisualAccepted": False, "productionAuthority": False, "p4RuntimeTestAllowed": True,
        "deployed": False, "sourceFilesMutated": False, "scaleBoundaryCount": 1, "postFbxScaleCompensation": False,
        "runtimeBindposeValidated": False,
        "outputRootClosure": job.get("outputRootClosure"),
        "outputWrapperPolicy": "ADD_UNWEIGHTED_p_cf_body_00_ONLY_IF_CF_J_ROOT_HAS_NO_PARENT_KEEP_ALL_AUTHORED_REST_MATRICES"})
    print(PASS)


if __name__ == "__main__":
    main()
