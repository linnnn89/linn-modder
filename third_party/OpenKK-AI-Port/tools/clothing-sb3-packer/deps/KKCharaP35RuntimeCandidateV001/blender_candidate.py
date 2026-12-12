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
                                pinned, read, require, sha256, validate_intake, write_new)

core = evaluation.base
legacy = core.legacy
EXPORT = {"globalScale": 0.01, "applyUnitScale": True, "applyScaleOptions": "FBX_SCALE_NONE",
          "axisForward": "-Z", "axisUp": "Y", "bakeSpaceTransform": False,
          "useArmatureDeformOnly": False, "addLeafBones": False, "bakeAnimation": False}
ROOT_CLOSURE = None


def require_rest_preserved(rig, before):
    delta = max((abs(before[name][r][c] - float(rig.data.bones[name].matrix_local[r][c]))
                 for name in before for r in range(4) for c in range(4)), default=0.0)
    # Entering/exiting Blender Edit Mode serializes f32 bone bases. This is a
    # bounded serialization check, not permission to reorient authored bones.
    require(math.isfinite(delta) and delta <= 1e-6, f"output ancestor preparation moved authored rest: {delta}")
    print("OUTPUT_ANCESTOR_REST_MAX_DELTA=" + str(delta))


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


def projection(intake, state, slot, output):
    source = intake["sources"][state]
    names = slot[state + "Objects"]
    meshes = [bpy.data.objects.get(name) for name in names]
    require(all(m is not None and m.type == "MESH" for m in meshes), f"missing source objects: {names}")
    rig = legacy.unique_rig(meshes)
    require(rig.name == source["rigObject"], "unexpected source armature")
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
        bpy.ops.object.mode_set(mode="OBJECT")
        require_rest_preserved(rig, before)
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
        wrapper = rig.data.edit_bones.new("p_cf_body_00")
        wrapper.head = (0.0, 0.0, 0.0)
        wrapper.tail = (0.0, 1.0, 0.0)
        wrapper.use_deform = False
        authored_root = rig.data.edit_bones["cf_j_root"]
        authored_root.use_connect = False
        authored_root.parent = wrapper
        bpy.ops.object.mode_set(mode="OBJECT")
        require_rest_preserved(rig, before)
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
    bpy.ops.wm.open_mainfile(filepath=source["blend"]["path"], load_ui=False)
    timing["sourceOpenSeconds"] = time.perf_counter() - started
    started = time.perf_counter()
    j, s, meshes, rig = projection(intake, state, slot, output)
    evaluated = evaluation.establish_visible_evaluated_source_state(j, s)
    observed = [source_renderer(mesh, rig, material_snapshot(mesh, output / "source-textures")) for mesh in meshes]
    compare_renderers(snapshot["renderers"], observed, True)
    projected_job, projected_slot = core.legacy_projection(j, s)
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
                          "flatMaterialExportPreparation": flat_conversions})
    return {"fbx": pin(paths["fbx"]), "technicalEvidence": pin(technical), "preparedSkin": pin(prepared_path),
            "source": source["blend"], "renderer": "M_Body", "reusedNormal": False,
            "timings": timing}, prepared


def state_map(normal, half):
    normal_rest = {r["path"]: r for r in normal["rigRestRows"]}
    half_rest = {r["path"]: r for r in half["rigRestRows"]}
    require(set(half_rest) <= set(normal_rest), "half export hierarchy not contained in normal rig")
    compare_rigs([normal_rest[k] for k in half_rest], list(half_rest.values()))
    a = {r["bonePath"]: r["matrix"] for r in normal["bindposes"]}
    b = {r["bonePath"]: r["matrix"] for r in half["bindposes"]}
    require(set(b) <= set(a), "half exported palette is not a subset of normal")
    delta = max((abs(a[k][r][c] - b[k][r][c]) for k in b for r in range(4) for c in range(4)), default=0)
    require(delta <= 0.001, f"half/normal bindposes differ: {delta}")
    palette = normal["orderedPaletteFullPaths"]
    return {"schema": "kkchara.p35-candidate-state-map.v1", "runtimeRig": "normal",
            "halfToNormalPaletteIndices": [palette.index(k) for k in half["orderedPaletteFullPaths"]],
            "halfBoneFullPaths": half["orderedPaletteFullPaths"], "bindposeMaxDelta": delta,
            "normalTopologyFingerprint": normal["topologyFingerprint"], "halfTopologyFingerprint": half["topologyFingerprint"],
            "normalWeightsFingerprint": normal["positiveWeightFingerprint"], "halfWeightsFingerprint": half["positiveWeightFingerprint"],
            "p3FinalVisualAccepted": False}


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
    for state in ("normal", "half"):
        phase = time.perf_counter()
        bpy.ops.wm.open_mainfile(filepath=intake["sources"][state]["blend"]["path"], load_ui=False)
        actual_rig = bpy.data.objects.get(intake["sources"][state]["rigObject"])
        require(actual_rig is not None and actual_rig.type == "ARMATURE", "source rig missing")
        rigs[state] = core.rig_rest_fingerprint(actual_rig)[1]
        for slot in slots:
            j, s, meshes, rig = projection(intake, state, slot, output)
            evaluation.establish_visible_evaluated_source_state(j, s)
            materials = [material_snapshot(mesh, output / "source-textures") for mesh in meshes]
            snapshots[state][slot["id"]] = {"renderers": [source_renderer(mesh, rig, mats) for mesh, mats in zip(meshes, materials)],
                                           "materials": materials}
        timings["sourceInventorySeconds"][state] = time.perf_counter() - phase
    source_rig_check = compare_rigs(rigs["normal"], rigs["half"])
    state_checks = {}
    for slot in slots:
        state_checks[slot["id"]] = compare_renderers(snapshots["normal"][slot["id"]]["renderers"],
                                                      snapshots["half"][slot["id"]]["renderers"],
                                                      slot["relation"] == "IDENTICAL_GEOMETRY_WEIGHTS_TRANSFORMS")
    write_new(output / "source-candidate-inventory.json", {"schema": "kkchara.p35-candidate-source-inventory.v1",
              "sourceRigCheck": source_rig_check, "stateChecks": state_checks, "states": snapshots,
              "materialAuthorityKind": "BLENDER_SOURCE_APPEARANCE_NOT_CANONICAL_UNITY", "p3FinalVisualAccepted": False})
    results = []
    for slot in slots:
        phase = time.perf_counter()
        normal, normal_skin = export_state(intake, "normal", slot, output, snapshots["normal"][slot["id"]])
        if state_checks[slot["id"]]["declaredIdenticalVerified"]:
            half = {**normal, "reusedNormal": True, "source": intake["sources"]["half"]["blend"], "timings": {"identicalReuseSeconds": 0.0}}
            half_skin = normal_skin
        else:
            half, half_skin = export_state(intake, "half", slot, output, snapshots["half"][slot["id"]])
        map_path = output / "state-maps" / (slot["id"] + ".json")
        write_new(map_path, state_map(normal_skin, half_skin))
        timings["slots"][slot["id"]] = {"normal": normal["timings"], "half": half["timings"], "totalSeconds": time.perf_counter() - phase}
        results.append({"id": slot["id"], "makerCategory": slot["makerCategory"], "makerSlot": slot["makerSlot"],
                        "sourceGarmentIdentity": slot["id"], "normal": normal, "half": half, "stateMap": pin(map_path)})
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
        "outputRootClosure": job.get("outputRootClosure"),
        "outputWrapperPolicy": "ADD_UNWEIGHTED_p_cf_body_00_ONLY_IF_CF_J_ROOT_HAS_NO_PARENT_KEEP_ALL_AUTHORED_REST_MATRICES"})
    print(PASS)


if __name__ == "__main__":
    main()
