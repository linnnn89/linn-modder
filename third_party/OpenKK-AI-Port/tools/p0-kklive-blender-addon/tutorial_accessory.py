from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from .tutorial_clothing import (
    _SAVE_ARGS,
    _check_hashes,
    _logged_value,
    _path,
    _quote,
    _read_dynamic_owners,
    _read_implant_roots,
    _read_json,
    _reject_donor_vocabulary,
    _require_file,
    _require_new_root,
    _run_script,
    _sha256,
    _write_p4_structure_authority_result,
    _validated_allowed_warnings,
)

P4_ACCESSORY_JOB_SCHEMA_V1 = "kkchara.kklive.p4-accessory-job.v1"
P4_ACCESSORY_JOB_SCHEMA_V2 = "kkchara.kklive.p4-accessory-job.v2"
P4_ACCESSORY_JOB_SCHEMA_V3 = "kkchara.kklive.p4-accessory-job.v3"
P4_ACCESSORY_JOB_SCHEMA = P4_ACCESSORY_JOB_SCHEMA_V3
P5_ACCESSORY_JOB_SCHEMA = "kkchara.kklive.p5-accessory-job.v1"
PASS_P4_ACCESSORY_PREFLIGHT = "PASS_KKLIVE_P4_ACCESSORY_JOB_PREFLIGHT"
PASS_P5_ACCESSORY_PREFLIGHT = "PASS_KKLIVE_P5_ACCESSORY_JOB_PREFLIGHT"

P4_ACCESSORY_STAGE_MARKERS = {
    "01_clone_native_accessory_templates.sb3.txt": "PASS_P4_ACCESSORY_NATIVE_TEMPLATE_CLONE",
    "02_structure_mesh_textures.sb3.txt": "PASS_P4_ACCESSORY_STRUCTURE_TEXTURES",
    "03_fresh_reopen_texture_probe.sb3.txt": "PASS_P4_ACCESSORY_TEXTURE_FRESH_REOPEN",
    "04_fresh_reopen_materials.sb3.txt": "PASS_P4_ACCESSORY_MATERIALS",
    "05_fresh_reopen_bind_submeshes.sb3.txt": "PASS_P4_ACCESSORY_SUBMESH_BIND",
    "06_fresh_reopen_normals.sb3.txt": "PASS_P4_ACCESSORY_NORMALS_TANGENTS",
    "07_fresh_reopen_accessory_lifecycle.sb3.txt": "PASS_P42_ACCESSORY_LIFECYCLE_BIND",
    "08_one_fresh_reopen_audit.sb3.txt": "PASS_P4_ACCESSORY_ONE_FRESH_REOPEN_AUDIT",
}

P5_ACCESSORY_STAGE_MARKERS = {
    "01_build_accessory_p5.sb3.txt": "PASS_P5_ACCESSORY_BUILD",
    "02_one_fresh_reopen_accessory_p5_audit.sb3.txt": "PASS_P5_ACCESSORY_ONE_FRESH_REOPEN_AUDIT",
}

ACCESSORY_CATEGORIES = {
    "ao_hair": 121,
    "ao_head": 122,
    "ao_face": 123,
    "ao_neck": 124,
    "ao_body": 125,
    "ao_waist": 126,
    "ao_leg": 127,
    "ao_arm": 128,
    "ao_hand": 129,
    "ao_kokan": 130,
}
ACCESSORY_ROUTES = {
    "ACCESSORY_STATIC",
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
    "ACCESSORY_CLOTHES",
}
SELF_CONTAINED_DYNAMIC_ROUTES = {
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
}


def _ascii_token(value: Any, field: str) -> str:
    token = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", token):
        raise ValueError(f"{field} must be non-empty ASCII without spaces")
    return token


def _main_ab(document: dict[str, Any]) -> Path:
    raw = str(document.get("mainABRelativePath", "")).replace("\\", "/").strip("/")
    if not re.fullmatch(r"chara/[A-Za-z0-9_./-]+\.unity3d", raw):
        raise ValueError("mainABRelativePath must be an ASCII chara/.../*.unity3d path")
    if ".." in raw.split("/"):
        raise ValueError("mainABRelativePath cannot escape abdata")
    return Path(*raw.split("/"))


def _p4_paths(document: dict[str, Any]) -> dict[str, Path]:
    root = _path(document.get("outputRoot"), "outputRoot")
    stem = _ascii_token(document.get("outputStem"), "outputStem")
    final = root / "abdata" / _main_ab(document)
    bundle = final.parent
    return {
        "root": root,
        "bundle": bundle,
        "scripts": root / "automation",
        "reports": root / "reports",
        "logs": root / "logs",
        "stage01": bundle / f"{stem}_01_accessory_templates.unity3d",
        "stage02": bundle / f"{stem}_02_accessory_structure_textures.unity3d",
        "stage03": bundle / f"{stem}_03_accessory_materials.unity3d",
        "stage04": bundle / f"{stem}_04_accessory_material_bound.unity3d",
        "stage05": bundle / f"{stem}_05_accessory_normals.unity3d",
        "final": final,
    }


def _input_key(item_id: str, field: str) -> str:
    return f"item.{item_id}.{field}"


def _declared_p4_inputs(document: dict[str, Any]) -> dict[str, Path]:
    paths = {
        key: _path(document.get(key), key)
        for key in (
            "sb3UtilityScriptExe",
            "tutorialSourcePluginDll",
            "templateClonePluginDll",
            "accessoryRuntimePluginDll",
            "emptyTemplate",
            "templateMaterialDonorBundle",
        )
    }
    for index, item in enumerate(document.get("items") or []):
        item_id = _ascii_token(item.get("id"), f"items[{index}].id")
        paths[_input_key(item_id, "donorBundle")] = _path(item.get("donorBundle"), f"items[{index}].donorBundle")
        paths[_input_key(item_id, "fbx")] = _path(item.get("fbx"), f"items[{index}].fbx")
    return paths


def _renderer_result_path(renderer: dict[str, Any]) -> str:
    explicit = str(renderer.get("resultRendererPath", "")).strip("/")
    if explicit:
        return explicit
    source = str(renderer.get("targetFramePath", "")).strip("/")
    parent = source.rsplit("/", 1)[0] if "/" in source else ""
    name = str(renderer.get("targetRendererName", "")).strip()
    return f"{parent}/{name}" if parent else name


def _path_is_under_n_move(path: str) -> bool:
    clean = path.replace("\\", "/").strip("/")
    return clean == "N_move" or clean.startswith("N_move/")


def validate_p4_accessory_job(
    document: dict[str, Any], *, verify_files: bool = True, require_output_absent: bool = True
) -> dict[str, Any]:
    schema = document.get("schema")
    if schema not in {P4_ACCESSORY_JOB_SCHEMA_V1, P4_ACCESSORY_JOB_SCHEMA_V2, P4_ACCESSORY_JOB_SCHEMA_V3} or document.get("stage") != "P4.1/P4.2":
        raise ValueError("Unsupported P4 accessory job")
    if document.get("executionPolicy") != "BUILD_NEW_VERSION":
        raise ValueError("executionPolicy must be BUILD_NEW_VERSION")
    if document.get("producer") != "SB3UtilityScript.exe" or document.get("unityProducerAllowed") is not False:
        raise ValueError("Accessory P4 requires SB3UtilityScript.exe and unityProducerAllowed=false")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P4 accessory job must forbid packaging and deployment")

    inputs = _declared_p4_inputs(document)
    if inputs["sb3UtilityScriptExe"].name.casefold() != "sb3utilityscript.exe":
        raise ValueError("sb3UtilityScriptExe must point to SB3UtilityScript.exe")
    paths = _p4_paths(document)
    if require_output_absent:
        _require_new_root(paths["root"])

    normal = document.get("normalApplication")
    if (
        not isinstance(normal, dict)
        or normal.get("calculateNormals") is not True
        or normal.get("calculateTangents") is not True
    ):
        raise ValueError("Accessory P4 requires CalculateNormals and CalculateTangents")
    if float(normal.get("threshold", 0)) != -1.0:
        raise ValueError("Accessory P4 normal threshold must be -1")

    items = document.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty array")
    if len(items) != 1:
        raise ValueError("The strong native-template clone path requires exactly one accessory root per P4 bundle")
    if int(document.get("templateMaterialDonorPathID", 0)) == 0:
        raise ValueError("templateMaterialDonorPathID must be non-zero")
    template_material_name = str(document.get("templateMaterialName", "")).strip()
    if not template_material_name:
        raise ValueError("templateMaterialName must be non-empty")
    ids: set[str] = set()
    roots: set[str] = set()
    all_materials: set[str] = set()
    material_semantics: dict[str, str] = {}
    all_textures: set[str] = set()
    route_counts = {route: 0 for route in sorted(ACCESSORY_ROUTES)}
    renderer_count = 0

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"items[{index}] must be an object")
        item_id = _ascii_token(item.get("id"), f"items[{index}].id")
        root = _ascii_token(item.get("targetRootName"), f"items[{index}].targetRootName")
        if item_id in ids or root in roots:
            raise ValueError("Accessory item ids and targetRootNames must be globally unique")
        ids.add(item_id)
        roots.add(root)
        route = str(item.get("route", ""))
        if route not in ACCESSORY_ROUTES:
            raise ValueError(f"items[{index}].route is invalid")
        route_counts[route] += 1
        category = str(item.get("gameCategory", ""))
        if category not in ACCESSORY_CATEGORIES or int(item.get("categoryNo", -1)) != ACCESSORY_CATEGORIES[category]:
            raise ValueError(f"items[{index}] gameCategory/categoryNo pair is invalid")
        if not str(item.get("parentAnchor", "")).strip():
            raise ValueError(f"items[{index}].parentAnchor must be non-empty")
        runtime_parent: dict[str, Any] | None = None
        if schema in {P4_ACCESSORY_JOB_SCHEMA_V2, P4_ACCESSORY_JOB_SCHEMA_V3}:
            runtime_parent = item.get("runtimeParent")
            if not isinstance(runtime_parent, dict):
                raise ValueError(f"items[{index}].runtimeParent is required by the v2 runtime contract")
            if runtime_parent.get("mode") != "SOURCE_ANCHOR_INVERSE_BELOW_N_MOVE":
                raise ValueError("runtimeParent.mode must be SOURCE_ANCHOR_INVERSE_BELOW_N_MOVE")
            if runtime_parent.get("coordinateAuthority") != "P3_ACCEPTED_SOURCE_ANCHOR_WORLD_INVERSE":
                raise ValueError("runtimeParent.coordinateAuthority must name the accepted P3 source anchor inverse")
            if str(runtime_parent.get("makerParentAnchor", "")) != str(item["parentAnchor"]):
                raise ValueError("runtimeParent.makerParentAnchor must equal the Maker list Parent")
            if str(runtime_parent.get("sourceAnchorName", "")) != str(item["parentAnchor"]):
                raise ValueError("runtimeParent.sourceAnchorName must equal the Maker list Parent")
            payload_root = _ascii_token(runtime_parent.get("payloadRootName"), "runtimeParent.payloadRootName")
            if payload_root != "__kk_runtime_parent_rebase":
                raise ValueError("runtimeParent.payloadRootName must use the canonical __kk_runtime_parent_rebase name")
            matrix = runtime_parent.get("payloadRootLocalMatrix")
            if (
                not isinstance(matrix, list)
                or len(matrix) != 16
                or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) for value in matrix)
            ):
                raise ValueError("runtimeParent.payloadRootLocalMatrix must contain 16 finite numbers")
            if max(abs(float(matrix[i]) - (1.0 if i in {0, 5, 10, 15} else 0.0)) for i in range(16)) <= 1e-8:
                raise ValueError("runtimeParent.payloadRootLocalMatrix cannot be an unproven identity placeholder")
            authority_path = _path(runtime_parent.get("authorityFile"), "runtimeParent.authorityFile")
            authority_hash = str(runtime_parent.get("authoritySha256", "")).upper()
            if not re.fullmatch(r"[0-9A-F]{64}", authority_hash):
                raise ValueError("runtimeParent.authoritySha256 must be a 64-character SHA256")
            inputs[_input_key(item_id, "runtimeParentAuthority")] = authority_path
        if int(item.get("donorRootComponentIndex", -1)) < 0:
            raise ValueError(f"items[{index}].donorRootComponentIndex must be non-negative")
        if not str(item.get("donorRootName", "")).strip():
            raise ValueError(f"items[{index}].donorRootName must be non-empty")
        if item.get("nMovePath") != "N_move":
            raise ValueError("Native accessory roots require the exact N_move transform")

        for field in ("donorPruneFramePaths", "removeFramePaths", "importFrames"):
            if not isinstance(item.get(field), list):
                raise ValueError(f"items[{index}].{field} must be an array")
        for prune_path in item["donorPruneFramePaths"]:
            clean_prune = str(prune_path).replace("\\", "/").strip("/")
            if clean_prune == "N_move" or not _path_is_under_n_move(clean_prune):
                raise ValueError("Accessory donor pruning must target a child of N_move")
        for remove_path in item["removeFramePaths"]:
            clean_remove = str(remove_path).replace("\\", "/").strip("/")
            if clean_remove == "N_move" or not _path_is_under_n_move(clean_remove):
                raise ValueError("Accessory donor frame removal must be a child of N_move")
        for frame in item["importFrames"]:
            if not isinstance(frame, dict) or int(frame.get("importedFrameIndex", -1)) < 0:
                raise ValueError("importFrames require a non-negative importedFrameIndex")
            if not _path_is_under_n_move(str(frame.get("destinationParentPath", ""))):
                raise ValueError("Imported accessory frames must attach under N_move")

        renderers = item.get("renderers")
        if not isinstance(renderers, list) or not renderers:
            raise ValueError(f"items[{index}].renderers must be non-empty")
        renderer_paths: set[str] = set()
        renderer_source_paths: set[str] = set()
        renderer_names: set[str] = set()
        referenced_materials: set[str] = set()
        referenced_semantics: dict[str, str] = {}
        for renderer_index, renderer in enumerate(renderers):
            if not isinstance(renderer, dict):
                raise ValueError("renderer entries must be objects")
            if int(renderer.get("importedMeshIndex", -1)) < 0:
                raise ValueError("renderer importedMeshIndex must be non-negative")
            source_path = str(renderer.get("targetFramePath", ""))
            renderer_source_paths.add(source_path.replace("\\", "/").strip("/"))
            result_path = _renderer_result_path(renderer)
            if not _path_is_under_n_move(source_path) or not _path_is_under_n_move(result_path):
                raise ValueError("Accessory renderers must remain under N_move")
            name = str(renderer.get("targetRendererName", "")).strip()
            if not name or name in renderer_names or result_path in renderer_paths:
                raise ValueError("Renderer names and result paths must be unique within an item")
            renderer_names.add(name)
            renderer_paths.add(result_path)
            if renderer.get("expectedKind") not in {"MeshRenderer", "SkinnedMeshRenderer"}:
                raise ValueError("renderer expectedKind is invalid")
            if renderer.get("targetFullMesh") is not False:
                raise ValueError("Accessory tutorial replacement requires targetFullMesh=false")
            submeshes = renderer.get("submeshMaterials")
            if not isinstance(submeshes, list) or not submeshes:
                raise ValueError("renderer submeshMaterials must be non-empty")
            indices = [int(row.get("submesh", -1)) for row in submeshes]
            if indices != list(range(len(indices))):
                raise ValueError("renderer submeshMaterials must cover 0..N-1 in order")
            for row in submeshes:
                material_name = str(row.get("materialName", ""))
                referenced_materials.add(material_name)
                if schema == P4_ACCESSORY_JOB_SCHEMA_V3:
                    semantic_id = str(row.get("semanticMaterialId", ""))
                    if not semantic_id:
                        raise ValueError("Accessory v3 requires semanticMaterialId on every submesh")
                    prior = referenced_semantics.get(material_name)
                    if prior is not None and prior != semantic_id:
                        raise ValueError("One accessory material cannot have multiple semantic identities")
                    referenced_semantics[material_name] = semantic_id
            renderer_count += 1

        textures = item.get("textures")
        if not isinstance(textures, list) or not textures:
            raise ValueError("Accessory item textures must be non-empty")
        item_textures: set[str] = set()
        for texture in textures:
            name = str(texture.get("assetName", "")).strip()
            if not name or name in all_textures or int(texture.get("importedTextureIndex", -1)) < 0:
                raise ValueError("Texture asset names must be globally unique and indices non-negative")
            item_textures.add(name)
            all_textures.add(name)

        materials = item.get("materials")
        if not isinstance(materials, list) or not materials:
            raise ValueError("Accessory item materials must be non-empty")
        item_materials: set[str] = set()
        for material in materials:
            name = str(material.get("materialName", "")).strip()
            template_name = str(material.get("templateMaterialName", "")).strip()
            texture_name = str(material.get("textureAssetName", "")).strip()
            if not name or name in all_materials or not template_name:
                raise ValueError("Output material names must be globally unique and template-material names must be non-empty")
            if template_name != template_material_name:
                raise ValueError("Every accessory material must derive from the pinned templateMaterialName")
            if texture_name not in item_textures or int(material.get("mainTexSlotIndex", -1)) < 0:
                raise ValueError("Every material must use an item texture and non-negative MainTex index")
            if schema == P4_ACCESSORY_JOB_SCHEMA_V3:
                semantic_id = str(material.get("semanticMaterialId", ""))
                if not semantic_id or semantic_id in material_semantics.values():
                    raise ValueError("Accessory v3 requires one unique semanticMaterialId per material")
                if referenced_semantics.get(name) != semantic_id:
                    raise ValueError("Accessory material semantic identity must match every submesh binding")
                material_semantics[name] = semantic_id
            item_materials.add(name)
            all_materials.add(name)
        if referenced_materials != item_materials:
            raise ValueError("Every declared material must be used, and every submesh material must be declared")

        lifecycle = item.get("lifecycle")
        if not isinstance(lifecycle, dict):
            raise ValueError("lifecycle must be an object")
        normal_paths = list(lifecycle.get("normalRendererPaths") or [])
        alpha_paths = list(lifecycle.get("alphaRendererPaths") or [])
        hair_paths = list(lifecycle.get("hairRendererPaths") or [])
        if set(normal_paths) & set(alpha_paths):
            raise ValueError("ChaAccessory rendNormal and rendAlpha must not overlap")
        if set(normal_paths) | set(alpha_paths) != renderer_paths:
            raise ValueError("ChaAccessory normal/alpha arrays must cover every renderer exactly once")
        if any(path not in renderer_paths for path in hair_paths):
            raise ValueError("ChaCustomHair renderer paths must be a subset of item renderers")
        requires_hair = lifecycle.get("requireChaCustomHair") is True
        if route == "ACCESSORY_HAIR" and not hair_paths:
            raise ValueError("ACCESSORY_HAIR requires non-empty rendHair")
        if route != "ACCESSORY_HAIR" and requires_hair:
            raise ValueError("Only ACCESSORY_HAIR may require ChaCustomHairComponent")

        forbidden_values = [root, *renderer_names, *item_materials]
        _reject_donor_vocabulary(forbidden_values, f"items[{index}] target vocabulary")
        if route != "ACCESSORY_CLOTHES" and any(
            "cf_j_root" in value for value in renderer_source_paths | renderer_paths
        ):
            raise ValueError("Ordinary accessory routes must not import or reference cf_j_root")
        if runtime_parent is not None:
            payload_prefix = f"N_move/{runtime_parent['payloadRootName']}/"
            if any(not path.startswith(payload_prefix) for path in renderer_paths):
                raise ValueError("Every v2 runtime Renderer result path must stay below the rebased payload root")
            lifecycle_paths = set(normal_paths) | set(alpha_paths) | set(hair_paths)
            if any(not path.startswith(payload_prefix) for path in lifecycle_paths):
                raise ValueError("Every v2 lifecycle Renderer path must stay below the rebased payload root")

    material_source_count = 0
    if schema == P4_ACCESSORY_JOB_SCHEMA_V3:
        material_contract = document.get("materialContract")
        if not isinstance(material_contract, dict):
            raise ValueError("Accessory v3 requires materialContract")
        if material_contract.get("mode") != "STRUCTURE_PLACEHOLDERS_THEN_EXACT_APPEARANCE_CLOSURE_V003":
            raise ValueError("Accessory v3 requires ExactMaterialClosureV003")
        if material_contract.get("templateMaterialAppearanceIsFinal") is not False:
            raise ValueError("Accessory template material appearance cannot be final")
        if material_contract.get("appearanceClosureRequiredBeforeP4Acceptance") is not True:
            raise ValueError("Accessory exact appearance closure is mandatory before P4 acceptance")
        p3_handoff = _path(material_contract.get("p3MaterialHandoff"), "materialContract.p3MaterialHandoff")
        p3_handoff_hash = str(material_contract.get("p3MaterialHandoffSha256", "")).upper()
        if not re.fullmatch(r"[0-9A-F]{64}", p3_handoff_hash):
            raise ValueError("materialContract.p3MaterialHandoffSha256 must be SHA256")
        source_map = material_contract.get("sourceMap")
        if not isinstance(source_map, list) or not source_map:
            raise ValueError("Accessory materialContract.sourceMap must be non-empty")
        source_pairs: dict[tuple[str, int], tuple[str, str]] = {}
        covered: set[str] = set()
        for source_index, row in enumerate(source_map):
            if not isinstance(row, dict):
                raise ValueError("Accessory material sourceMap entries must be objects")
            target = str(row.get("targetMaterialName", ""))
            semantic_id = str(row.get("semanticMaterialId", ""))
            if target not in material_semantics or target in covered or material_semantics[target] != semantic_id:
                raise ValueError("Accessory material sourceMap must cover each semantic target exactly once")
            source_bundle = _path(row.get("sourceBundle"), "materialContract.sourceMap.sourceBundle")
            source_hash = str(row.get("sourceBundleSha256", "")).upper()
            if not re.fullmatch(r"[0-9A-F]{64}", source_hash):
                raise ValueError("Accessory material sourceBundleSha256 must be SHA256")
            source_name = str(row.get("sourceMaterialName", ""))
            source_path_id = row.get("sourceMaterialPathId")
            if not source_name or isinstance(source_path_id, bool) or not isinstance(source_path_id, int) or source_path_id == 0:
                raise ValueError("Accessory material authority requires source name and nonzero PathID")
            for fingerprint in ("nonTextureAppearanceFingerprint", "fullAppearanceFingerprint"):
                if not re.fullmatch(r"[0-9A-Fa-f]{64}", str(row.get(fingerprint, ""))):
                    raise ValueError(f"Accessory material authority {fingerprint} must be SHA256")
            surface_intent = row.get("surfaceIntent")
            if surface_intent not in {"OPAQUE_SINGLE_SIDED", "OPAQUE_TWO_SIDED", "CUTOUT_TWO_SIDED", "TRANSPARENT_TWO_SIDED"}:
                raise ValueError("Accessory material surfaceIntent is invalid")
            cull_authority = row.get("cullAuthority")
            cull_property = str(row.get("cullProperty", ""))
            cull_expected = row.get("cullExpectedValue")
            if surface_intent.endswith("TWO_SIDED") and (
                cull_authority != "OFF_OR_EXPLICIT_DOUBLE_SIDED"
                or not cull_property
                or isinstance(cull_expected, bool)
                or not isinstance(cull_expected, (int, float))
            ):
                raise ValueError("Accessory two-sided material requires executable Cull-off authority")
            overrides = row.get("textureOverrides", [])
            if not isinstance(overrides, list):
                raise ValueError("Accessory material textureOverrides must be an array")
            texture_mode = row.get("textureMode")
            if texture_mode not in {"SOURCE_EXACT", "DECLARED_OVERRIDES"}:
                raise ValueError("Accessory material textureMode is invalid")
            if (texture_mode == "SOURCE_EXACT" and overrides) or (
                texture_mode == "DECLARED_OVERRIDES" and not overrides
            ):
                raise ValueError("Accessory material textureMode and textureOverrides disagree")
            properties: set[str] = set()
            for override in overrides:
                if not isinstance(override, dict):
                    raise ValueError("Accessory material textureOverrides entries must be objects")
                prop = str(override.get("property", ""))
                texture = str(override.get("targetTextureName", ""))
                if not prop or prop in properties or texture not in all_textures:
                    raise ValueError("Accessory textureOverrides must use unique properties and declared textures")
                properties.add(prop)
            pair = (str(source_bundle).casefold(), source_path_id)
            equivalence = str(row.get("appearanceEquivalenceGroup", ""))
            if pair in source_pairs:
                prior_semantic, prior_equivalence = source_pairs[pair]
                if not equivalence or equivalence != prior_equivalence:
                    raise ValueError(
                        f"Accessory semantic materials {prior_semantic}/{semantic_id} cannot silently share one source"
                    )
            else:
                source_pairs[pair] = (semantic_id, equivalence)
            if verify_files:
                _require_file(source_bundle, "materialContract.sourceMap.sourceBundle")
                if _sha256(source_bundle) != source_hash:
                    raise ValueError("Accessory material appearance source bundle hash changed")
            covered.add(target)
        if covered != set(material_semantics):
            raise ValueError("Accessory material sourceMap does not cover all target materials")
        if verify_files:
            _require_file(p3_handoff, "materialContract.p3MaterialHandoff")
            if _sha256(p3_handoff) != p3_handoff_hash:
                raise ValueError("Accessory P3 material handoff hash changed")
        material_source_count = len(source_map)

    allowed_warnings = _validated_allowed_warnings(
        document, P4_ACCESSORY_STAGE_MARKERS, stage_label="P4 accessory"
    )
    if verify_files:
        for field, path in inputs.items():
            _require_file(path, field)
        _check_hashes(document, inputs)
    return {
        "status": PASS_P4_ACCESSORY_PREFLIGHT,
        "schema": schema,
        "itemCount": len(items),
        "rendererCount": renderer_count,
        "textureCount": len(all_textures),
        "materialCount": len(all_materials),
        "routeCounts": route_counts,
        "multiRootBundle": len(items) > 1,
        "ordinaryAccessoryUsesCfJRoot": False,
        "runtimeParentRebaseRequired": schema in {P4_ACCESSORY_JOB_SCHEMA_V2, P4_ACCESSORY_JOB_SCHEMA_V3},
        "sb3StaticPositionAloneCanPass": schema == P4_ACCESSORY_JOB_SCHEMA_V1,
        "materialSemanticBindingCount": len(material_semantics),
        "materialSourceAuthorityCount": material_source_count,
        "exactAppearanceClosureRequired": schema == P4_ACCESSORY_JOB_SCHEMA_V3,
        "templateMaterialAppearanceAcceptedAsFinal": False if schema == P4_ACCESSORY_JOB_SCHEMA_V3 else None,
        "allowedWarningStageCount": len(allowed_warnings),
        "paths": {key: str(value) for key, value in paths.items()},
    }


def validate_p4_accessory_job_path(path: Path, **kwargs: Any) -> dict[str, Any]:
    return validate_p4_accessory_job(_read_json(path.resolve()), **kwargs)


def _base(*extra: str) -> list[str]:
    return ['LoadPlugin(PluginDirectory+"UnityPlugin.dll")', *extra]


def _csv(paths: list[str]) -> str:
    return ";".join(str(path).replace("\\", "/").strip("/") for path in paths)


def _matrix_arguments(values: list[int | float]) -> str:
    names = (
        "m11", "m12", "m13", "m14", "m21", "m22", "m23", "m24",
        "m31", "m32", "m33", "m34", "m41", "m42", "m43", "m44",
    )
    return ", ".join(f"{name}={float(value):.9g}" for name, value in zip(names, values))


def make_p4_accessory_scripts(document: dict[str, Any]) -> dict[str, str]:
    validate_p4_accessory_job(document, verify_files=False, require_output_absent=False)
    paths = _p4_paths(document)
    source_plugin = _quote(_path(document["tutorialSourcePluginDll"], "tutorialSourcePluginDll"))
    template_clone_plugin = _quote(_path(document["templateClonePluginDll"], "templateClonePluginDll"))
    runtime_plugin = _quote(_path(document["accessoryRuntimePluginDll"], "accessoryRuntimePluginDll"))
    template_material_donor = _quote(
        _path(document["templateMaterialDonorBundle"], "templateMaterialDonorBundle")
    )
    items = document["items"]
    scripts: dict[str, list[str]] = {}

    clone = _base(
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"targetParser=OpenUnity3d(path={_quote(document['emptyTemplate'])})",
        "targetEditor=Unity3dEditor(parser=targetParser)",
    )
    for index, item in enumerate(items):
        clone.extend(
            [
                f"donorParser{index}=OpenUnity3d(path={_quote(item['donorBundle'])})",
                f"donorEditor{index}=Unity3dEditor(parser=donorParser{index})",
                f"PrehydrateAccessoryMonoBehavioursV004(sourceEditor=donorEditor{index})",
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=donorEditor{index}, "
                    f"sourceComponentIndex={int(item['donorRootComponentIndex'])}, "
                    f"expectedRootName={_quote(item['donorRootName'])})"
                ),
                f"donorAnimator{index}=OpenAccessoryAnimatorByRootNameV001(parser=donorParser{index}, rootName={_quote(item['donorRootName'])})",
            ]
        )
        for prune_path in sorted(item["donorPruneFramePaths"], key=lambda value: value.count("/"), reverse=True):
            clone.append(
                f"RemoveAccessoryFrameByPathV001(editor=donorAnimator{index}, framePath={_quote(prune_path)})"
            )
        clone.extend(
            [
                (
                    f"BindAccessoryLifecycleV002(editor=donorAnimator{index}, route=\"ACCESSORY_STATIC\", "
                    f"nMovePath=\"N_move\", normalRendererPaths=\"\", alphaRendererPaths=\"\", "
                    f"hairRendererPaths=\"\", requireChaCustomHair=False, "
                    f"reportTsv={_quote(paths['reports'] / ('donor_pruned_' + item['id'] + '.tsv'))})"
                ),
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=donorEditor{index}, "
                    f"sourceComponentIndex=-1, expectedRootName={_quote(item['donorRootName'])})"
                ),
                (
                    f"CloneTutorialGameObjectClosureV002(sourceEditor=donorEditor{index}, "
                    f"sourceComponentIndex=-1, targetEditor=targetEditor, "
                    f"expectedRootName={_quote(item['donorRootName'])})"
                ),
                (
                    f"RenameAccessoryRootV004(targetEditor=targetEditor, "
                    f"expectedSourceRootName={_quote(item['donorRootName'])}, "
                    f"targetRootName={_quote(item['targetRootName'])})"
                ),
                (
                    f"NormalizeAccessoryCategoryRootV011(targetEditor=targetEditor, "
                    f"targetRootName={_quote(item['targetRootName'])})"
                ),
            ]
        )
    clone.extend(
        [
            f"templateMaterialParser=OpenUnity3d(path={template_material_donor})",
            (
                f"CloneAccessoryTemplateMaterialShellV008(targetParser=targetParser, "
                f"sourceParser=templateMaterialParser, "
                f"sourceMaterialPathID={int(document['templateMaterialDonorPathID'])}, "
                f"expectedMaterialName={_quote(document['templateMaterialName'])}, "
                f"reportTsv={_quote(paths['reports'] / 'template_material_shell.tsv')})"
            ),
        ]
    )
    clone.extend(
        [
            f"targetEditor.SaveUnity3d(path={_quote(paths['stage01'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_ACCESSORY_NATIVE_TEMPLATE_CLONE")',
        ]
    )
    scripts["01_clone_native_accessory_templates.sb3.txt"] = clone

    structure = _base(
        'LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
        'LoadPlugin(PluginDirectory+"SB3UtilityFBX.dll")',
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage01'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
        f"rendererSchemaParser=OpenUnity3d(path={template_material_donor})",
        "rendererSchemaEditor=Unity3dEditor(parser=rendererSchemaParser)",
        "MergeAccessoryRendererTypeDefinitionsV010(targetEditor=unityEditor, schemaEditor=rendererSchemaEditor)",
    )
    for index, item in enumerate(items):
        structure.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor{index}=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
                f"NormalizeAccessoryNMoveV002(editor=accessoryEditor{index})",
                f"StripAccessoryP5ComponentsV001(editor=accessoryEditor{index})",
                f"fbx{index}=ImportFbx(path={_quote(item['fbx'])}, averageNormals=False, negateQuaternionFlips=False, forceTypeSampled=False)",
                f"workspace{index}=ImportedEditor(fbx{index})",
            ]
        )
        for remove_path in sorted(item["removeFramePaths"], key=lambda value: value.count("/"), reverse=True):
            structure.append(
                f"RemoveAccessoryFrameByPathV001(editor=accessoryEditor{index}, framePath={_quote(remove_path)})"
            )
        for frame in item["importFrames"]:
            structure.extend(
                [
                    "unityEditor.BeginTransfer()",
                    (
                        f"AddAccessoryImportedFrameV001(editor=accessoryEditor{index}, "
                        f"workspace=workspace{index}, importedFrameIndex={int(frame['importedFrameIndex'])}, "
                        f"destinationParentPath={_quote(frame['destinationParentPath'])})"
                    ),
                    "unityEditor.EndTransfer()",
                ]
            )
        for renderer in item["renderers"]:
            structure.append(
                f"ReplaceAccessoryRendererV002(editor=accessoryEditor{index}, workspace=workspace{index}, "
                f"importedMeshIndex={int(renderer['importedMeshIndex'])}, targetFramePath={_quote(renderer['targetFramePath'])}, "
                f"targetRendererName={_quote(renderer['targetRendererName'])}, merge={str(bool(renderer['merge']))}, "
                f"targetFullMesh=False, expectedKind={_quote(renderer['expectedKind'])})"
            )
        for texture in item["textures"]:
            structure.extend(
                [
                    f'SetProperty(obj=workspace{index}.Imported.TextureList[{int(texture["importedTextureIndex"])}], name="Name", value={_quote(texture["fileName"])})',
                    f"accessoryEditor{index}.AddTexture(image=workspace{index}.Imported.TextureList[{int(texture['importedTextureIndex'])}])",
                ]
            )
        if document["schema"] in {P4_ACCESSORY_JOB_SCHEMA_V2, P4_ACCESSORY_JOB_SCHEMA_V3}:
            runtime_parent = item["runtimeParent"]
            structure.append(
                f"RebaseAccessoryPayloadToRuntimeParentV012(editor=accessoryEditor{index}, "
                f'nMovePath="N_move", payloadRootName={_quote(runtime_parent["payloadRootName"])}, '
                f"makerParentAnchor={_quote(runtime_parent['makerParentAnchor'])}, "
                f"sourceAnchorName={_quote(runtime_parent['sourceAnchorName'])}, "
                f"{_matrix_arguments(runtime_parent['payloadRootLocalMatrix'])}, "
                f"reportTsv={_quote(paths['reports'] / ('runtime_parent_' + item['id'] + '_presave.tsv'))})"
            )
    structure.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage02'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_ACCESSORY_STRUCTURE_TEXTURES")',
        ]
    )
    scripts["02_structure_mesh_textures.sb3.txt"] = structure

    texture_rows = [(item, texture) for item in items for texture in item["textures"]]
    probe = _base(
        f"parser=OpenUnity3d(path={_quote(paths['stage02'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "unityEditor.GetAssetNames(filter=True)",
    )
    for index, (_item, texture) in enumerate(texture_rows):
        probe.extend(
            [
                f'Log("ACCESSORY_TEXTURE_COMPONENT_{index}")',
                f'Log(unityEditor.ComponentIndex(name={_quote(texture["assetName"])}, clsIDname="Texture2D"))',
            ]
        )
    probe.append('Log("PASS_P4_ACCESSORY_TEXTURE_FRESH_REOPEN")')
    scripts["03_fresh_reopen_texture_probe.sb3.txt"] = probe

    texture_order = {texture["assetName"]: index for index, (_item, texture) in enumerate(texture_rows)}
    materials = _base(
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage02'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
        "unityEditor.GetAssetNames(filter=True)",
    )
    for item_index, item in enumerate(items):
        materials.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor{item_index}=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
            ]
        )
        for material_index, material in enumerate(item["materials"]):
            token = f"__ACCESSORY_TEXTURE_EDITOR_INDEX_{texture_order[material['textureAssetName']]}__"
            variable = f"{item_index}_{material_index}"
            materials.extend(
                [
                    f'templateComponent{variable}=unityEditor.ComponentIndex(name={_quote(material["templateMaterialName"])}, clsIDname="Material")',
                    f"templateAsset{variable}=unityEditor.LoadWhenNeeded(componentIndex=templateComponent{variable})",
                    f"accessoryEditor{item_index}.AddMaterialToEditor(material=templateAsset{variable})",
                    f"sourceMaterial{variable}=accessoryEditor{item_index}.GetMaterialId(name={_quote(material['templateMaterialName'])})",
                    f"accessoryEditor{item_index}.CopyMaterial(id=sourceMaterial{variable})",
                    f"copyId{variable}=accessoryEditor{item_index}.GetMaterialId(name={_quote(material['templateMaterialName'] + '_Copy')})",
                    f"accessoryEditor{item_index}.SetMaterialName(id=copyId{variable}, name={_quote(material['materialName'])})",
                    (
                        f"accessoryEditor{item_index}.SetMaterialTexture(id=copyId{variable}, "
                        f"index={int(material['mainTexSlotIndex'])}, editor=unityEditor, texIndex={token})"
                    ),
                ]
            )
    materials.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage03'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_ACCESSORY_MATERIALS")',
        ]
    )
    scripts["04_fresh_reopen_materials.sb3.template.txt"] = materials

    bind = _base(
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage03'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
        "unityEditor.GetAssetNames(filter=True)",
    )
    for item_index, item in enumerate(items):
        bind.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor{item_index}=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
            ]
        )
        for material_index, material in enumerate(item["materials"]):
            variable = f"{item_index}_{material_index}"
            bind.extend(
                [
                    f'materialComponent{variable}=unityEditor.ComponentIndex(name={_quote(material["materialName"])}, clsIDname="Material")',
                    f"materialAsset{variable}=unityEditor.LoadWhenNeeded(componentIndex=materialComponent{variable})",
                    f"accessoryEditor{item_index}.AddMaterialToEditor(material=materialAsset{variable})",
                ]
            )
        for renderer_index, renderer in enumerate(item["renderers"]):
            bind.append(
                f"meshId{item_index}_{renderer_index}=accessoryEditor{item_index}.GetMeshRendererId(name={_quote(renderer['targetRendererName'])})"
            )
            for row in renderer["submeshMaterials"]:
                bind.extend(
                    [
                        f"materialId{item_index}_{renderer_index}_{int(row['submesh'])}=accessoryEditor{item_index}.GetMaterialId(name={_quote(row['materialName'])})",
                        (
                            f"accessoryEditor{item_index}.SetSubMeshMaterial(meshId=meshId{item_index}_{renderer_index}, "
                            f"subMeshId={int(row['submesh'])}, material=materialId{item_index}_{renderer_index}_{int(row['submesh'])})"
                        ),
                    ]
                )
    bind.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage04'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_ACCESSORY_SUBMESH_BIND")',
        ]
    )
    scripts["05_fresh_reopen_bind_submeshes.sb3.txt"] = bind

    normals = _base(
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage04'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
    )
    for item_index, item in enumerate(items):
        normals.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor{item_index}=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
            ]
        )
        for renderer_index, renderer in enumerate(item["renderers"]):
            normals.extend(
                [
                    f"meshId{item_index}_{renderer_index}=accessoryEditor{item_index}.GetMeshRendererId(name={_quote(renderer['targetRendererName'])})",
                    f"accessoryEditor{item_index}.CalculateNormals(id=meshId{item_index}_{renderer_index}, threshold=-1)",
                    f"accessoryEditor{item_index}.CalculateTangents(id=meshId{item_index}_{renderer_index})",
                ]
            )
    normals.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage05'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_ACCESSORY_NORMALS_TANGENTS")',
        ]
    )
    scripts["06_fresh_reopen_normals.sb3.txt"] = normals

    lifecycle = _base(
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage05'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
    )
    for item in items:
        config = item["lifecycle"]
        lifecycle.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
                (
                    f"BindAccessoryLifecycleV002(editor=accessoryEditor, route={_quote(item['route'])}, "
                    f'nMovePath="N_move", normalRendererPaths={_quote(_csv(config["normalRendererPaths"]))}, '
                    f"alphaRendererPaths={_quote(_csv(config['alphaRendererPaths']))}, "
                    f"hairRendererPaths={_quote(_csv(config['hairRendererPaths']))}, "
                    f"requireChaCustomHair={str(bool(config['requireChaCustomHair']))}, "
                    f"reportTsv={_quote(paths['reports'] / ('p42_' + item['id'] + '_presave.tsv'))})"
                ),
            ]
        )
    lifecycle.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['final'])}, {_SAVE_ARGS})",
            'Log("PASS_P42_ACCESSORY_LIFECYCLE_BIND")',
        ]
    )
    scripts["07_fresh_reopen_accessory_lifecycle.sb3.txt"] = lifecycle

    audit = _base(
        f"LoadPlugin({source_plugin})",
        f"LoadPlugin({runtime_plugin})",
        f"LoadPlugin({template_clone_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['final'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "PrehydrateAccessoryMonoBehavioursV004(sourceEditor=unityEditor)",
    )
    for item_index, item in enumerate(items):
        config = item["lifecycle"]
        audit.extend(
            [
                (
                    f"PreloadTutorialGameObjectClosureV002(sourceEditor=unityEditor, sourceComponentIndex=-1, "
                    f"expectedRootName={_quote(item['targetRootName'])})"
                ),
                f"accessoryEditor{item_index}=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['targetRootName'])})",
                (
                    f"AuditAccessoryP4V002(editor=accessoryEditor{item_index}, route={_quote(item['route'])}, "
                    f'nMovePath="N_move", normalRendererPaths={_quote(_csv(config["normalRendererPaths"]))}, '
                    f"alphaRendererPaths={_quote(_csv(config['alphaRendererPaths']))}, "
                    f"hairRendererPaths={_quote(_csv(config['hairRendererPaths']))}, "
                    f"requireChaCustomHair={str(bool(config['requireChaCustomHair']))}, "
                    f"reportTsv={_quote(paths['reports'] / ('p42_' + item['id'] + '_fresh.tsv'))})"
                ),
            ]
        )
        for renderer_index, renderer in enumerate(item["renderers"]):
            audit.append(
                f"AuditTutorialMeshNormalsV001(editor=accessoryEditor{item_index}, rendererName={_quote(renderer['targetRendererName'])}, reportTsv={_quote(paths['reports'] / ('p4_' + item['id'] + '_renderer_' + str(renderer_index) + '_normals.tsv'))})"
            )
        if document["schema"] in {P4_ACCESSORY_JOB_SCHEMA_V2, P4_ACCESSORY_JOB_SCHEMA_V3}:
            runtime_parent = item["runtimeParent"]
            renderer_paths = [_renderer_result_path(renderer) for renderer in item["renderers"]]
            audit.append(
                f"AuditAccessoryRuntimeParentRebaseV012(editor=accessoryEditor{item_index}, "
                f'nMovePath="N_move", payloadRootName={_quote(runtime_parent["payloadRootName"])}, '
                f"makerParentAnchor={_quote(runtime_parent['makerParentAnchor'])}, "
                f"sourceAnchorName={_quote(runtime_parent['sourceAnchorName'])}, "
                f"rendererPaths={_quote(_csv(renderer_paths))}, "
                f"{_matrix_arguments(runtime_parent['payloadRootLocalMatrix'])}, "
                f"reportTsv={_quote(paths['reports'] / ('runtime_parent_' + item['id'] + '_fresh.tsv'))})"
            )
    audit.append('Log("PASS_P4_ACCESSORY_ONE_FRESH_REOPEN_AUDIT")')
    scripts["08_one_fresh_reopen_audit.sb3.txt"] = audit
    return {name: "\n".join(lines) + "\n" for name, lines in scripts.items()}


def prepare_p4_accessory_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p4_accessory_job(document, verify_files=True, require_output_absent=True)
    paths = _p4_paths(document)
    for directory in (paths["scripts"], paths["reports"], paths["logs"], paths["bundle"]):
        directory.mkdir(parents=True, exist_ok=False)
    scripts = make_p4_accessory_scripts(document)
    for name, content in scripts.items():
        (paths["scripts"] / name).write_text(content, encoding="utf-8")
    manifest = paths["root"] / "prepared-p4-accessory-job.json"
    manifest.write_text(
        json.dumps({"job": str(path.resolve()), "audit": audit}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        **audit,
        "status": "PASS_KKLIVE_P4_ACCESSORY_SCRIPTS_PREPARED",
        "scriptCount": len(scripts),
        "manifest": str(manifest),
    }


def run_p4_accessory_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p4_accessory_job(document, verify_files=True, require_output_absent=False)
    paths = _p4_paths(document)
    if not (paths["root"] / "prepared-p4-accessory-job.json").is_file():
        raise FileNotFoundError("Prepare the accessory P4 job before running it")
    if any(paths[key].exists() for key in ("stage01", "stage02", "stage03", "stage04", "stage05", "final")):
        raise FileExistsError("An accessory P4 stage output already exists; create a new job version")
    executable = _path(document["sb3UtilityScriptExe"], "sb3UtilityScriptExe")
    allowed_warnings = _validated_allowed_warnings(
        document, P4_ACCESSORY_STAGE_MARKERS, stage_label="P4 accessory"
    )
    results: list[dict[str, Any]] = []
    probe_output = ""
    for name in (
        "01_clone_native_accessory_templates.sb3.txt",
        "02_structure_mesh_textures.sb3.txt",
        "03_fresh_reopen_texture_probe.sb3.txt",
    ):
        record, output = _run_script(
            executable,
            paths["scripts"] / name,
            paths["logs"],
            P4_ACCESSORY_STAGE_MARKERS[name],
            allowed_warnings.get(name),
        )
        results.append(record)
        if name.startswith("03_"):
            probe_output = output
    template_path = paths["scripts"] / "04_fresh_reopen_materials.sb3.template.txt"
    material_text = template_path.read_text(encoding="utf-8")
    texture_count = sum(len(item["textures"]) for item in document["items"])
    for index in range(texture_count):
        component_index = int(_logged_value(probe_output, f"ACCESSORY_TEXTURE_COMPONENT_{index}"))
        if component_index < 0:
            raise RuntimeError(f"Fresh reopen did not expose accessory Texture2D index {index}")
        material_text = material_text.replace(f"__ACCESSORY_TEXTURE_EDITOR_INDEX_{index}__", str(-component_index - 1))
    if "__ACCESSORY_TEXTURE_EDITOR_INDEX_" in material_text:
        raise RuntimeError("Unresolved accessory Texture2D editor index token")
    material_script = paths["scripts"] / "04_fresh_reopen_materials.sb3.txt"
    if material_script.exists():
        raise FileExistsError(f"Resolved material script already exists: {material_script}")
    material_script.write_text(material_text, encoding="utf-8")
    for name in (
        "04_fresh_reopen_materials.sb3.txt",
        "05_fresh_reopen_bind_submeshes.sb3.txt",
        "06_fresh_reopen_normals.sb3.txt",
        "07_fresh_reopen_accessory_lifecycle.sb3.txt",
        "08_one_fresh_reopen_audit.sb3.txt",
    ):
        record, _output = _run_script(
            executable,
            paths["scripts"] / name,
            paths["logs"],
            P4_ACCESSORY_STAGE_MARKERS[name],
            allowed_warnings.get(name),
        )
        results.append(record)
    if not paths["final"].is_file():
        raise RuntimeError("Accessory P4 final bundle was not created")
    if document.get("schema") == P4_ACCESSORY_JOB_SCHEMA_V3:
        status = "READY_KKLIVE_P4_ACCESSORY_V3_STRUCTURE_PLACEHOLDER_FOR_EXACT_APPEARANCE_CLOSURE"
        material_closed = False
    else:
        status = "PASS_KKLIVE_P4_ACCESSORY_OFFLINE"
        material_closed = True
    result = {
        **audit,
        "status": status,
        "finalBundle": str(paths["final"]),
        "finalMaterialClosureVerified": material_closed,
        "p5Allowed": False if document.get("schema") == P4_ACCESSORY_JOB_SCHEMA_V3 else None,
        "stages": results,
    }
    if document.get("schema") == P4_ACCESSORY_JOB_SCHEMA_V3:
        authority = _write_p4_structure_authority_result(
            paths["root"] / "p4-accessory-structure-authority-result-v3.json",
            "kkchara.kklive.p4-accessory-structure-authority-result.v3",
            result,
        )
        result.update(authority)
    return result


def _p5_paths(document: dict[str, Any]) -> dict[str, Path]:
    root = _path(document.get("outputRoot"), "outputRoot")
    final = root / "abdata" / _main_ab(document)
    return {
        "root": root,
        "bundle": final.parent,
        "scripts": root / "automation",
        "reports": root / "reports",
        "logs": root / "logs",
        "final": final,
    }


def _declared_p5_inputs(document: dict[str, Any]) -> dict[str, Path]:
    paths = {
        key: _path(document.get(key), key)
        for key in (
            "sb3UtilityScriptExe",
            "tutorialSourcePluginDll",
            "accessoryRuntimePluginDll",
            "inputP42Bundle",
            "schemaBundle",
        )
    }
    for index, item in enumerate(document.get("items") or []):
        item_id = _ascii_token(item.get("id"), f"items[{index}].id")
        if item.get("dynamicPlanTsv"):
            paths[_input_key(item_id, "dynamicPlanTsv")] = _path(
                item["dynamicPlanTsv"], f"items[{index}].dynamicPlanTsv"
            )
        if item.get("implantMappingTsv"):
            paths[_input_key(item_id, "implantMappingTsv")] = _path(
                item["implantMappingTsv"], f"items[{index}].implantMappingTsv"
            )
    return paths


def validate_p5_accessory_job(
    document: dict[str, Any], *, verify_files: bool = True, require_output_absent: bool = True
) -> dict[str, Any]:
    if document.get("schema") != P5_ACCESSORY_JOB_SCHEMA or document.get("stage") != "P5":
        raise ValueError("Unsupported P5 accessory job")
    if document.get("executionPolicy") != "BUILD_NEW_VERSION":
        raise ValueError("executionPolicy must be BUILD_NEW_VERSION")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P5 accessory job must forbid packaging and deployment")
    inputs = _declared_p5_inputs(document)
    if inputs["sb3UtilityScriptExe"].name.casefold() != "sb3utilityscript.exe":
        raise ValueError("sb3UtilityScriptExe must point to SB3UtilityScript.exe")
    paths = _p5_paths(document)
    if require_output_absent:
        _require_new_root(paths["root"])
    if int(document.get("dynamicSchemaTypeIndex", -1)) < 0:
        raise ValueError("dynamicSchemaTypeIndex must be non-negative")

    items = document.get("items")
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty array")
    ids: set[str] = set()
    roots: set[str] = set()
    dynamic_count = 0
    implant_count = 0
    static_count = 0
    for index, item in enumerate(items):
        item_id = _ascii_token(item.get("id"), f"items[{index}].id")
        root_name = _ascii_token(item.get("rootName"), f"items[{index}].rootName")
        if item_id in ids or root_name in roots:
            raise ValueError("P5 accessory item ids and root names must be unique")
        ids.add(item_id)
        roots.add(root_name)
        route = str(item.get("route", ""))
        if route not in ACCESSORY_ROUTES:
            raise ValueError(f"items[{index}].route is invalid")
        dynamic_path = inputs.get(_input_key(item_id, "dynamicPlanTsv"))
        implant_path = inputs.get(_input_key(item_id, "implantMappingTsv"))
        if route == "ACCESSORY_STATIC":
            static_count += 1
            if dynamic_path or implant_path:
                raise ValueError("ACCESSORY_STATIC must not declare P5 components")
        elif route in SELF_CONTAINED_DYNAMIC_ROUTES:
            if dynamic_path is None or implant_path is not None:
                raise ValueError("Self-contained accessory DynamicBone requires a dynamic plan and forbids implants")
            if dynamic_path.is_file():
                dynamic_roots, owners = _read_dynamic_owners(dynamic_path)
                if owners != {"N_move"}:
                    raise ValueError("Self-contained accessory DynamicBone scope column must be 'N_move'")
                if any(not _path_is_under_n_move(root) for root in dynamic_roots):
                    raise ValueError("Self-contained DynamicBone roots must stay under N_move")
                dynamic_count += len(dynamic_roots)
        else:
            if implant_path is None:
                raise ValueError("ACCESSORY_CLOTHES requires implantMappingTsv")
            if int(document.get("implantSchemaTypeIndex", -1)) < 0:
                raise ValueError("ACCESSORY_CLOTHES requires non-negative implantSchemaTypeIndex")
            if implant_path.is_file():
                implants = _read_implant_roots(implant_path)
                implant_count += len(implants)
                if dynamic_path and dynamic_path.is_file():
                    dynamic_roots, owners = _read_dynamic_owners(dynamic_path)
                    if not owners.issubset(implants):
                        raise ValueError("ACCESSORY_CLOTHES DynamicBone owners must be Implant roots")
                    dynamic_count += len(dynamic_roots)
        _reject_donor_vocabulary([root_name], f"items[{index}] rootName")

    if verify_files:
        for field, path in inputs.items():
            _require_file(path, field)
        _check_hashes(document, inputs)
    return {
        "status": PASS_P5_ACCESSORY_PREFLIGHT,
        "itemCount": len(items),
        "staticCount": static_count,
        "dynamicCount": dynamic_count,
        "implantCount": implant_count,
        "selfContainedAccessoryDynamic": True,
        "ordinaryAccessoryUsesImplant": False,
        "paths": {key: str(value) for key, value in paths.items()},
    }


def validate_p5_accessory_job_path(path: Path, **kwargs: Any) -> dict[str, Any]:
    return validate_p5_accessory_job(_read_json(path.resolve()), **kwargs)


def make_p5_accessory_scripts(document: dict[str, Any]) -> dict[str, str]:
    validate_p5_accessory_job(document, verify_files=False, require_output_absent=False)
    paths = _p5_paths(document)
    runtime_plugin = _quote(_path(document["accessoryRuntimePluginDll"], "accessoryRuntimePluginDll"))
    source_plugin = _quote(_path(document["tutorialSourcePluginDll"], "tutorialSourcePluginDll"))
    build = _base(
        f"LoadPlugin({source_plugin})",
        f"LoadPlugin({runtime_plugin})",
        f"parser=OpenUnity3d(path={_quote(document['inputP42Bundle'])})",
        f"schemaParser=OpenUnity3d(path={_quote(document['schemaBundle'])})",
        "schemaEditor=Unity3dEditor(parser=schemaParser)",
    )
    for item in document["items"]:
        build.append(
            f"accessoryEditor=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['rootName'])})"
        )
        route = item["route"]
        if route == "ACCESSORY_STATIC":
            build.append(
                f"AuditAccessoryP5NoneV001(editor=accessoryEditor, reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_none_presave.tsv'))})"
            )
        elif route in SELF_CONTAINED_DYNAMIC_ROUTES:
            build.append(
                f"BuildAccessoryDynamicBonesFromSchemaV001(editor=accessoryEditor, schemaEditor=schemaEditor, "
                f"schemaTypeIndex={int(document['dynamicSchemaTypeIndex'])}, dynamicPlanTsv={_quote(item['dynamicPlanTsv'])}, "
                f"reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_dynamic_presave.tsv'))})"
            )
        else:
            build.append(
                f"BuildTutorialBoneImplantsFromSchemaV002(editor=accessoryEditor, schemaEditor=schemaEditor, "
                f"schemaTypeIndex={int(document['implantSchemaTypeIndex'])}, mappingTsv={_quote(item['implantMappingTsv'])}, "
                f"reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_implant_presave.tsv'))})"
            )
            if item.get("dynamicPlanTsv"):
                build.append(
                    f"BuildAccessoryClothesDynamicBonesFromSchemaV001(editor=accessoryEditor, schemaEditor=schemaEditor, "
                    f"schemaTypeIndex={int(document['dynamicSchemaTypeIndex'])}, implantMappingTsv={_quote(item['implantMappingTsv'])}, "
                    f"dynamicPlanTsv={_quote(item['dynamicPlanTsv'])}, "
                    f"reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_dynamic_presave.tsv'))})"
                )
    build.extend(
        [
            "unityEditor=Unity3dEditor(parser=parser)",
            f"unityEditor.SaveUnity3d(path={_quote(paths['final'])}, {_SAVE_ARGS})",
            'Log("PASS_P5_ACCESSORY_BUILD")',
        ]
    )

    audit = _base(
        f"LoadPlugin({source_plugin})",
        f"LoadPlugin({runtime_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['final'])})",
    )
    for item in document["items"]:
        audit.append(
            f"accessoryEditor=OpenAccessoryAnimatorByRootNameV001(parser=parser, rootName={_quote(item['rootName'])})"
        )
        route = item["route"]
        if route == "ACCESSORY_STATIC":
            audit.append(
                f"AuditAccessoryP5NoneV001(editor=accessoryEditor, reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_none_fresh.tsv'))})"
            )
        elif route in SELF_CONTAINED_DYNAMIC_ROUTES:
            audit.append(
                f"AuditAccessoryDynamicBonesV001(editor=accessoryEditor, dynamicPlanTsv={_quote(item['dynamicPlanTsv'])}, reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_dynamic_fresh.tsv'))})"
            )
        else:
            dynamic_plan = item.get("dynamicPlanTsv", "")
            audit.append(
                f"AuditAccessoryClothesP5V001(editor=accessoryEditor, implantMappingTsv={_quote(item['implantMappingTsv'])}, "
                f"dynamicPlanTsv={_quote(dynamic_plan)}, reportTsv={_quote(paths['reports'] / ('p5_' + item['id'] + '_fresh.tsv'))})"
            )
    audit.append('Log("PASS_P5_ACCESSORY_ONE_FRESH_REOPEN_AUDIT")')
    return {
        "01_build_accessory_p5.sb3.txt": "\n".join(build) + "\n",
        "02_one_fresh_reopen_accessory_p5_audit.sb3.txt": "\n".join(audit) + "\n",
    }


def prepare_p5_accessory_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p5_accessory_job(document, verify_files=True, require_output_absent=True)
    paths = _p5_paths(document)
    for directory in (paths["scripts"], paths["reports"], paths["logs"], paths["bundle"]):
        directory.mkdir(parents=True, exist_ok=False)
    scripts = make_p5_accessory_scripts(document)
    for name, content in scripts.items():
        (paths["scripts"] / name).write_text(content, encoding="utf-8")
    manifest = paths["root"] / "prepared-p5-accessory-job.json"
    manifest.write_text(
        json.dumps({"job": str(path.resolve()), "audit": audit}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        **audit,
        "status": "PASS_KKLIVE_P5_ACCESSORY_SCRIPTS_PREPARED",
        "scriptCount": len(scripts),
        "manifest": str(manifest),
    }


def run_p5_accessory_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p5_accessory_job(document, verify_files=True, require_output_absent=False)
    paths = _p5_paths(document)
    if not (paths["root"] / "prepared-p5-accessory-job.json").is_file():
        raise FileNotFoundError("Prepare the accessory P5 job before running it")
    if paths["final"].exists():
        raise FileExistsError("Accessory P5 final output already exists; create a new job version")
    executable = _path(document["sb3UtilityScriptExe"], "sb3UtilityScriptExe")
    results = []
    for name in (
        "01_build_accessory_p5.sb3.txt",
        "02_one_fresh_reopen_accessory_p5_audit.sb3.txt",
    ):
        record, _output = _run_script(
            executable,
            paths["scripts"] / name,
            paths["logs"],
            P5_ACCESSORY_STAGE_MARKERS[name],
        )
        results.append(record)
    if not paths["final"].is_file():
        raise RuntimeError("Accessory P5 final bundle was not created")
    return {
        **audit,
        "status": "PASS_KKLIVE_P5_ACCESSORY_OFFLINE",
        "finalBundle": str(paths["final"]),
        "stages": results,
    }
