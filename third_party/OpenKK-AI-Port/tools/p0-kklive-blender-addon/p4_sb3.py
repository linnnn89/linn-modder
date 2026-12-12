from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any

JOB_SCHEMA_V1 = "kkchara.kklive.p4-sb3-job.v1"
JOB_SCHEMA_V2 = "kkchara.kklive.p4-sb3-job.v2"
JOB_SCHEMA_V3 = "kkchara.kklive.p4-sb3-job.v3"
JOB_SCHEMA_V4 = "kkchara.kklive.p4-sb3-job.v4"
JOB_SCHEMA_V5 = "kkchara.kklive.p4-sb3-job.v5"
CATEGORY_TEMPLATE_SCHEMA = "kkchara.kklive.p4-category-template-authority.v1"
MATERIAL_APPEARANCE_AUTHORITY_SCHEMA = (
    "kkchara.kklive.p4-material-appearance-authority.v1"
)
MATERIAL_APPEARANCE_AUTHORITY_SCHEMA_V2 = (
    "kkchara.kklive.p4-material-appearance-authority.v2"
)
# Backward-compatible public alias used by existing callers and accepted-result jobs.
JOB_SCHEMA = JOB_SCHEMA_V1
SUPPORTED_JOB_SCHEMAS = {
    JOB_SCHEMA_V1,
    JOB_SCHEMA_V2,
    JOB_SCHEMA_V3,
    JOB_SCHEMA_V4,
    JOB_SCHEMA_V5,
}
PASS_STATUS = "PASS_P4_SB3_BUILD_AND_RENDERER_QUICK_CHECK"

GAME_CATEGORIES = {
    "co_top": 105,
    "co_bot": 106,
    "co_bra": 107,
    "co_shorts": 108,
    "co_gloves": 109,
    "co_panst": 110,
    "co_socks": 111,
    "co_shoes": 112,
}

CLOTHING_CATEGORY_LABELS = {
    "co_top": ("Top", "上衣"),
    "co_bot": ("Bottom", "下衣"),
    "co_bra": ("Bra / upper underwear", "上身内衣"),
    "co_shorts": ("Shorts / lower underwear", "下身内衣"),
    "co_gloves": ("Gloves / sleeve carrier", "手套／衣袖承载槽"),
    "co_panst": ("Pantyhose / legwear", "连裤袜／腿部穿着"),
    "co_socks": ("Socks", "袜子"),
    "co_shoes": ("Shoes", "鞋子"),
}


def _path(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty path")
    return Path(value).expanduser().resolve()


def _read_json(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return document


def _require_file(path: Path, field: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"{field} is missing: {path}")


def _require_new_file(path: Path, field: str) -> None:
    if path.exists():
        raise FileExistsError(f"{field} already exists; refusing a repeated P4 gate: {path}")


def _sb3_quote(value: Path | str) -> str:
    return str(value).replace("\\", "\\").replace('"', '\\"')


def _output_paths(document: dict[str, Any]) -> dict[str, Path]:
    output = document.get("output")
    if not isinstance(output, dict):
        raise ValueError("output must be an object")
    return {
        key: _path(output.get(key), f"output.{key}")
        for key in ("buildLog", "probeScript", "probeLog", "rendererReport", "summaryJson")
    }


def _material_pipeline_paths(document: dict[str, Any]) -> dict[str, Path]:
    pipeline = document.get("materialPipeline")
    if not isinstance(pipeline, dict):
        raise ValueError("materialPipeline must be an object")
    return {
        key: _path(pipeline.get(key), f"materialPipeline.{key}")
        for key in (
            "copyScript",
            "copyLog",
            "bindScript",
            "bindLog",
            "cleanupScript",
            "cleanupLog",
            "cleanupReport",
        )
    }


def validate_job(
    document: dict[str, Any],
    *,
    verify_files: bool = True,
    require_outputs_absent: bool = True,
    require_build_script: bool = True,
) -> dict[str, Any]:
    job_schema = document.get("schema")
    if job_schema not in SUPPORTED_JOB_SCHEMAS:
        raise ValueError(f"Unsupported P4 SB3 job schema: {document.get('schema')!r}")
    execution_policy = document.get("executionPolicy")
    if execution_policy not in {"BUILD_NEW_VERSION", "READ_EXISTING_ACCEPTED_RESULT_ONLY"}:
        raise ValueError("executionPolicy must be BUILD_NEW_VERSION or READ_EXISTING_ACCEPTED_RESULT_ONLY")
    if require_outputs_absent and execution_policy != "BUILD_NEW_VERSION":
        raise ValueError("A read-only accepted-result job cannot run or preflight a new build")
    if document.get("stage") != "P4":
        raise ValueError("P4 SB3 job stage must be P4")
    if document.get("producer") != "SB3UtilityScript.exe":
        raise ValueError("P4 unity3d producer must be SB3UtilityScript.exe")
    if document.get("unityProducerAllowed") is not False:
        raise ValueError("Unity production must be explicitly disabled for this P4 route")
    if document.get("requiredPose") != "CANONICAL_T_POSE":
        raise ValueError("P4 input must be the frozen canonical T-pose handoff")
    if document.get("fbxAxisBoundary") != "BAKE_SPACE_TRANSFORM_ONCE":
        raise ValueError("P4 FBX must use the single BAKE_SPACE_TRANSFORM_ONCE boundary")
    if document.get("fbxBakeSpaceTransform") is not True:
        raise ValueError("fbxBakeSpaceTransform must be true; otherwise garments can be horizontal in SB3")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P4 build jobs cannot package or deploy")

    executable = _path(document.get("sb3UtilityScriptExe"), "sb3UtilityScriptExe")
    build_script = _path(document.get("buildScript"), "buildScript")
    target = _path(document.get("targetUnity3d"), "targetUnity3d")
    authority_path = _path(document.get("p4BuildAuthority"), "p4BuildAuthority")
    probe = document.get("rendererProbe")
    if not isinstance(probe, dict):
        raise ValueError("rendererProbe must be an object")
    probe_plugin = _path(probe.get("pluginDll"), "rendererProbe.pluginDll")
    roots = probe.get("rootNames")
    if not isinstance(roots, list) or not roots or any(not isinstance(row, str) or not row for row in roots):
        raise ValueError("rendererProbe.rootNames must contain exact non-empty root names")
    if len(set(roots)) != len(roots):
        raise ValueError("rendererProbe.rootNames contains duplicates")

    expected = document.get("expected")
    if not isinstance(expected, dict):
        raise ValueError("expected must be an object")
    expected_renderer_count = int(expected.get("rendererCount", 0))
    if expected_renderer_count <= 0:
        raise ValueError("expected.rendererCount must be positive")
    if expected.get("rootBoneName") != "cf_j_root":
        raise ValueError("expected.rootBoneName must be cf_j_root")
    if expected.get("missingBoneCount") != 0 or expected.get("rootBoneMismatchCount") != 0:
        raise ValueError("P4 quick-check expectations must require zero missing/rootBone mismatches")
    forbidden_tokens = expected.get("forbiddenBoneNameTokens")
    if not isinstance(forbidden_tokens, list) or not forbidden_tokens:
        raise ValueError("expected.forbiddenBoneNameTokens must be a non-empty list")
    if "afu" not in {str(token).casefold() for token in forbidden_tokens}:
        raise ValueError("expected.forbiddenBoneNameTokens must include afu")
    rotation_tolerance = float(expected.get("maxFrameRotationDeviation", 0.01))
    scale_tolerance = float(expected.get("maxFrameScaleDeviation", 0.01))
    if not (0.0 < rotation_tolerance <= 0.01 and 0.0 < scale_tolerance <= 0.01):
        raise ValueError("P4 Renderer transform tolerances must be in (0, 0.01]")

    fbx_inputs = document.get("fbxInputs")
    if not isinstance(fbx_inputs, list) or not fbx_inputs:
        raise ValueError("fbxInputs must list the exact canonical T-pose FBXs")
    fbx_paths = [_path(row, f"fbxInputs[{index}]") for index, row in enumerate(fbx_inputs)]
    slot_owners: list[dict[str, Any]] = []
    if job_schema in {JOB_SCHEMA_V2, JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        raw_slot_owners = document.get("slotOwners")
        if not isinstance(raw_slot_owners, list) or not raw_slot_owners:
            raise ValueError("P4 SB3 v2/v3/v4/v5 requires a non-empty slotOwners array")
        semantic_ids: set[str] = set()
        game_categories: set[str] = set()
        owner_roots: set[str] = set()
        owner_fbx_inputs: set[Path] = set()
        renderer_names: set[str] = set()
        for index, owner in enumerate(raw_slot_owners):
            if not isinstance(owner, dict):
                raise ValueError(f"slotOwners[{index}] must be an object")
            semantic_id = owner.get("semanticId")
            display_name = owner.get("displayName")
            category = owner.get("gameCategory")
            category_no = owner.get("categoryNo")
            root_name = owner.get("rootName")
            owner_renderers = owner.get("rendererNames")
            renderer_mappings: list[dict[str, Any]] = []
            if not isinstance(semantic_id, str) or not semantic_id:
                raise ValueError(f"slotOwners[{index}].semanticId must be non-empty")
            if semantic_id in semantic_ids:
                raise ValueError(f"Duplicate slot semanticId: {semantic_id}")
            semantic_ids.add(semantic_id)
            if not isinstance(display_name, str) or not display_name:
                raise ValueError(f"slotOwners[{index}].displayName must be non-empty")
            if category not in GAME_CATEGORIES or category_no != GAME_CATEGORIES[category]:
                raise ValueError(
                    f"slotOwners[{index}] category pair is invalid: {category!r}/{category_no!r}"
                )
            if category in game_categories:
                raise ValueError(f"Duplicate game clothing category: {category}")
            game_categories.add(category)
            if not isinstance(root_name, str) or not root_name or "afu" in root_name.casefold():
                raise ValueError(f"slotOwners[{index}].rootName must be a target-owned name")
            if root_name in owner_roots:
                raise ValueError(f"Duplicate slot rootName: {root_name}")
            owner_roots.add(root_name)
            owner_fbx = _path(owner.get("fbxInput"), f"slotOwners[{index}].fbxInput")
            if owner_fbx in owner_fbx_inputs:
                raise ValueError(f"Duplicate slot FBX input: {owner_fbx}")
            owner_fbx_inputs.add(owner_fbx)
            template_authority = _path(
                owner.get("categoryTemplateAuthority"),
                f"slotOwners[{index}].categoryTemplateAuthority",
            )
            if not isinstance(owner_renderers, list) or not owner_renderers:
                raise ValueError(f"slotOwners[{index}].rendererNames must be non-empty")
            if len(set(owner_renderers)) != len(owner_renderers):
                raise ValueError(f"slotOwners[{index}].rendererNames contains duplicates")
            for renderer_name in owner_renderers:
                if not isinstance(renderer_name, str) or not renderer_name:
                    raise ValueError(f"slotOwners[{index}] contains an invalid renderer name")
                if "afu" in renderer_name.casefold():
                    raise ValueError(f"Donor renderer name is forbidden in a slot owner: {renderer_name}")
                if renderer_name in renderer_names:
                    raise ValueError(f"Renderer is assigned to multiple P4 slots: {renderer_name}")
                renderer_names.add(renderer_name)
            if job_schema in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
                raw_mappings = owner.get("rendererMappings")
                if not isinstance(raw_mappings, list) or not raw_mappings:
                    raise ValueError(f"slotOwners[{index}].rendererMappings must be non-empty")
                mapping_renderers: set[str] = set()
                source_mesh_indices: set[int] = set()
                for mapping_index, mapping in enumerate(raw_mappings):
                    if not isinstance(mapping, dict):
                        raise ValueError(
                            f"slotOwners[{index}].rendererMappings[{mapping_index}] must be an object"
                        )
                    renderer_name = mapping.get("rendererName")
                    target_frame_name = mapping.get("targetFrameName")
                    source_mesh_index = mapping.get("sourceMeshIndex")
                    if renderer_name not in owner_renderers:
                        raise ValueError(
                            f"slotOwners[{index}].rendererMappings[{mapping_index}] references an "
                            f"undeclared renderer: {renderer_name!r}"
                        )
                    if renderer_name in mapping_renderers:
                        raise ValueError(
                            f"slotOwners[{index}] maps renderer more than once: {renderer_name}"
                        )
                    mapping_renderers.add(renderer_name)
                    if target_frame_name != renderer_name:
                        raise ValueError(
                            f"slotOwners[{index}].rendererMappings[{mapping_index}].targetFrameName "
                            "must equal the target-owned rendererName"
                        )
                    if (
                        isinstance(source_mesh_index, bool)
                        or not isinstance(source_mesh_index, int)
                        or source_mesh_index < 0
                    ):
                        raise ValueError(
                            f"slotOwners[{index}].rendererMappings[{mapping_index}].sourceMeshIndex "
                            "must be a non-negative integer"
                        )
                    if source_mesh_index in source_mesh_indices:
                        raise ValueError(
                            f"slotOwners[{index}] reuses source Meshes[{source_mesh_index}]"
                        )
                    source_mesh_indices.add(source_mesh_index)
                    renderer_mappings.append(
                        {
                            "rendererName": renderer_name,
                            "targetFrameName": target_frame_name,
                            "sourceMeshIndex": source_mesh_index,
                        }
                    )
                if mapping_renderers != set(owner_renderers):
                    raise ValueError(
                        f"slotOwners[{index}] rendererMappings must cover rendererNames exactly once"
                    )
                expected_indices = set(range(len(owner_renderers)))
                if source_mesh_indices != expected_indices:
                    raise ValueError(
                        f"slotOwners[{index}] sourceMeshIndex set must be contiguous: "
                        f"{sorted(source_mesh_indices)} != {sorted(expected_indices)}"
                    )
            if verify_files:
                _require_file(owner_fbx, f"slotOwners[{index}].fbxInput")
                _require_file(template_authority, f"slotOwners[{index}].categoryTemplateAuthority")
                if job_schema in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
                    template = _read_json(template_authority)
                    if template.get("schema") != CATEGORY_TEMPLATE_SCHEMA:
                        raise ValueError(
                            f"slotOwners[{index}] category template schema must be "
                            f"{CATEGORY_TEMPLATE_SCHEMA}"
                        )
                    if template.get("gameCategory") != category or template.get("categoryNo") != category_no:
                        raise ValueError(
                            f"slotOwners[{index}] category template does not match {category}/{category_no}"
                        )
                    if template.get("templateKind") != "SAME_CATEGORY_STRUCTURE_ONLY":
                        raise ValueError(
                            f"slotOwners[{index}] category template must be structure-only"
                        )
                    if template.get("payloadReuseAllowed") is not False:
                        raise ValueError(
                            f"slotOwners[{index}] category template must forbid payload reuse"
                        )
                    if template.get("pathIdReuseAllowed") is not False:
                        raise ValueError(
                            f"slotOwners[{index}] category template must forbid PathID reuse"
                        )
                    required_nodes = template.get("requiredSystemNodes")
                    if not isinstance(required_nodes, list) or not {
                        "cf_j_root",
                        "cf_o_root",
                        "clothes_00",
                    }.issubset(set(required_nodes)):
                        raise ValueError(
                            f"slotOwners[{index}] category template lacks required system nodes"
                        )
                    if template.get("status") != "PASS_P4_SAME_CATEGORY_TEMPLATE_AUTHORITY":
                        raise ValueError(
                            f"slotOwners[{index}] category template is not accepted for structure use"
                        )
            appearance_authority: Path | None = None
            material_application_report: Path | None = None
            material_copy_report: Path | None = None
            material_preload_report: Path | None = None
            material_bind_report: Path | None = None
            material_fresh_audit_report: Path | None = None
            renderer_material_mappings: list[dict[str, Any]] = []
            if job_schema in {JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
                appearance_authority = _path(
                    owner.get("appearanceAuthority"),
                    f"slotOwners[{index}].appearanceAuthority",
                )
                if job_schema == JOB_SCHEMA_V4:
                    material_application_report = _path(
                        owner.get("materialApplicationReport"),
                        f"slotOwners[{index}].materialApplicationReport",
                    )
                else:
                    material_copy_report = _path(
                        owner.get("materialCopyReport"),
                        f"slotOwners[{index}].materialCopyReport",
                    )
                    material_preload_report = _path(
                        owner.get("materialPreloadReport"),
                        f"slotOwners[{index}].materialPreloadReport",
                    )
                    material_bind_report = _path(
                        owner.get("materialBindReport"),
                        f"slotOwners[{index}].materialBindReport",
                    )
                material_fresh_audit_report = _path(
                    owner.get("materialFreshAuditReport"),
                    f"slotOwners[{index}].materialFreshAuditReport",
                )
                raw_material_mappings = owner.get("rendererMaterialMappings")
                if not isinstance(raw_material_mappings, list) or not raw_material_mappings:
                    raise ValueError(
                        f"slotOwners[{index}].rendererMaterialMappings must be non-empty"
                    )
                mapped_material_renderers: set[str] = set()
                mapped_material_names: set[str] = set()
                for material_index, material_mapping in enumerate(raw_material_mappings):
                    if not isinstance(material_mapping, dict):
                        raise ValueError(
                            f"slotOwners[{index}].rendererMaterialMappings[{material_index}] "
                            "must be an object"
                        )
                    renderer_name = material_mapping.get("rendererName")
                    material_names = material_mapping.get("materialNames")
                    if renderer_name not in owner_renderers:
                        raise ValueError(
                            f"slotOwners[{index}].rendererMaterialMappings[{material_index}] "
                            f"references an undeclared renderer: {renderer_name!r}"
                        )
                    if renderer_name in mapped_material_renderers:
                        raise ValueError(
                            f"slotOwners[{index}] maps renderer materials more than once: "
                            f"{renderer_name}"
                        )
                    mapped_material_renderers.add(renderer_name)
                    if (
                        not isinstance(material_names, list)
                        or not material_names
                        or any(not isinstance(name, str) or not name for name in material_names)
                    ):
                        raise ValueError(
                            f"slotOwners[{index}].rendererMaterialMappings[{material_index}] "
                            "materialNames must be a non-empty string array"
                        )
                    if len(set(material_names)) != len(material_names):
                        raise ValueError(
                            f"slotOwners[{index}] renderer {renderer_name} repeats a material slot"
                        )
                    if any("afu" in name.casefold() for name in material_names):
                        raise ValueError(
                            f"slotOwners[{index}] contains a donor material name: {material_names}"
                        )
                    mapped_material_names.update(material_names)
                    renderer_material_mappings.append(
                        {
                            "rendererName": renderer_name,
                            "materialNames": tuple(material_names),
                        }
                    )
                if mapped_material_renderers != set(owner_renderers):
                    raise ValueError(
                        f"slotOwners[{index}] rendererMaterialMappings must cover "
                        "rendererNames exactly once"
                    )
                if verify_files:
                    _require_file(
                        appearance_authority,
                        f"slotOwners[{index}].appearanceAuthority",
                    )
                    authority = _read_json(appearance_authority)
                    expected_authority_schema = (
                        MATERIAL_APPEARANCE_AUTHORITY_SCHEMA
                        if job_schema == JOB_SCHEMA_V4
                        else MATERIAL_APPEARANCE_AUTHORITY_SCHEMA_V2
                    )
                    if authority.get("schema") != expected_authority_schema:
                        raise ValueError(
                            f"slotOwners[{index}] appearance authority schema must be "
                            f"{expected_authority_schema}"
                        )
                    if authority.get("mode") != "TARGET_APPEARANCE_ONLY":
                        raise ValueError(
                            f"slotOwners[{index}] appearance authority must be appearance-only"
                        )
                    if authority.get("structuralTemplateAppearanceReuseAllowed") is not False:
                        raise ValueError(
                            f"slotOwners[{index}] must forbid structural-template appearance reuse"
                        )
                    if authority.get("status") != "PASS_P4_TARGET_APPEARANCE_AUTHORITY":
                        raise ValueError(
                            f"slotOwners[{index}] target appearance authority is not accepted"
                        )
                    source_bundle = _path(
                        authority.get("sourceBundle"),
                        f"slotOwners[{index}].appearanceAuthority.sourceBundle",
                    )
                    _require_file(
                        source_bundle,
                        f"slotOwners[{index}].appearanceAuthority.sourceBundle",
                    )
                    source_root = authority.get("sourceRootName")
                    if not isinstance(source_root, str) or not source_root:
                        raise ValueError(
                            f"slotOwners[{index}] appearance authority sourceRootName is missing"
                        )
                    authority_materials = authority.get("materials")
                    if not isinstance(authority_materials, list) or not authority_materials:
                        raise ValueError(
                            f"slotOwners[{index}] appearance authority materials are missing"
                        )
                    authority_material_names: set[str] = set()
                    authority_material_path_ids: set[int] = set()
                    for authority_material in authority_materials:
                        if not isinstance(authority_material, dict):
                            raise ValueError(
                                f"slotOwners[{index}] appearance authority material must be an object"
                            )
                        material_name = authority_material.get("materialName")
                        main_texture_token = authority_material.get("mainTextureToken")
                        normal_map_policy = authority_material.get("normalMapPolicy")
                        source_material_path_id = authority_material.get("sourceMaterialPathId")
                        if (
                            not isinstance(material_name, str)
                            or not material_name
                            or "afu" in material_name.casefold()
                        ):
                            raise ValueError(
                                f"slotOwners[{index}] appearance authority material name is invalid"
                            )
                        if not isinstance(main_texture_token, str) or not main_texture_token:
                            raise ValueError(
                                f"slotOwners[{index}] material {material_name} lacks mainTextureToken"
                            )
                        if normal_map_policy not in {
                            "TARGET_AUTHORITY_EXACT",
                            "INTENTIONAL_EMPTY",
                        }:
                            raise ValueError(
                                f"slotOwners[{index}] material {material_name} has invalid "
                                "normalMapPolicy"
                            )
                        if material_name in authority_material_names:
                            raise ValueError(
                                f"slotOwners[{index}] appearance authority repeats {material_name}"
                            )
                        authority_material_names.add(material_name)
                        if job_schema == JOB_SCHEMA_V5:
                            if (
                                isinstance(source_material_path_id, bool)
                                or not isinstance(source_material_path_id, int)
                                or source_material_path_id == 0
                            ):
                                raise ValueError(
                                    f"slotOwners[{index}] material {material_name} requires a nonzero "
                                    "sourceMaterialPathId"
                                )
                            if source_material_path_id in authority_material_path_ids:
                                raise ValueError(
                                    f"slotOwners[{index}] repeats source Material PathID "
                                    f"{source_material_path_id}"
                                )
                            authority_material_path_ids.add(source_material_path_id)
                    if not mapped_material_names.issubset(authority_material_names):
                        raise ValueError(
                            f"slotOwners[{index}] renderer material mapping is outside the "
                            "target appearance authority"
                        )
                    if job_schema == JOB_SCHEMA_V5 and mapped_material_names != authority_material_names:
                        raise ValueError(
                            f"slotOwners[{index}] v5 renderer material mapping must consume the "
                            "appearance authority exactly"
                        )
            slot_owners.append(
                {
                    "semanticId": semantic_id,
                    "displayName": display_name,
                    "gameCategory": category,
                    "categoryNo": category_no,
                    "rootName": root_name,
                    "fbxInput": owner_fbx,
                    "categoryTemplateAuthority": template_authority,
                    "rendererNames": tuple(owner_renderers),
                    "rendererMappings": tuple(renderer_mappings),
                    "appearanceAuthority": appearance_authority,
                    "rendererMaterialMappings": tuple(renderer_material_mappings),
                    "materialApplicationReport": material_application_report,
                    "materialCopyReport": material_copy_report,
                    "materialPreloadReport": material_preload_report,
                    "materialBindReport": material_bind_report,
                    "materialFreshAuditReport": material_fresh_audit_report,
                }
            )
        if owner_roots != set(roots):
            raise ValueError("slotOwners rootName set must exactly equal rendererProbe.rootNames")
        if owner_fbx_inputs != set(fbx_paths):
            raise ValueError("slotOwners fbxInput set must exactly equal fbxInputs")
        if len(renderer_names) != expected_renderer_count:
            raise ValueError(
                "slotOwners renderer coverage must exactly equal expected.rendererCount: "
                f"{len(renderer_names)} != {expected_renderer_count}"
            )
    if job_schema in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        builder = document.get("structureBuilder")
        if not isinstance(builder, dict):
            raise ValueError("P4 SB3 v3 requires a structureBuilder object")
        if builder.get("mode") != "GENERATE_SB3_SCRIPT_FROM_EXPLICIT_MAPPINGS":
            raise ValueError("structureBuilder.mode is unsupported")
        if builder.get("allGameCategoriesSupported") is not True:
            raise ValueError("structureBuilder must declare allGameCategoriesSupported=true")
        opener_plugin = _path(builder.get("openerPluginDll"), "structureBuilder.openerPluginDll")
        if builder.get("replaceNormals") != "Replace" or builder.get("replaceBones") != "Replace":
            raise ValueError("structureBuilder must replace normals and bones")
        if builder.get("targetFullMesh") is not True:
            raise ValueError("structureBuilder.targetFullMesh must be true")
        if builder.get("saveUnity3dCount") != 1:
            raise ValueError("structureBuilder must save the unity3d exactly once")
        if verify_files:
            _require_file(opener_plugin, "structureBuilder.openerPluginDll")
    if job_schema in {JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        material_builder = document.get("materialBuilder")
        if not isinstance(material_builder, dict):
            raise ValueError("P4 SB3 v4/v5 requires a materialBuilder object")
        required_mode = (
            "CATEGORY_STRUCTURE_TARGET_APPEARANCE_SPLIT"
            if job_schema == JOB_SCHEMA_V4
            else "TUTORIAL_COPY_SAVE_REOPEN_BIND_CLEAN_FRESH"
        )
        if material_builder.get("mode") != required_mode:
            raise ValueError("materialBuilder.mode is unsupported")
        if material_builder.get("templateAppearanceReuseAllowed") is not False:
            raise ValueError("materialBuilder must forbid category-template appearance reuse")
        if (
            material_builder.get("materialNameCollisionPolicy")
            != "REUSE_ONLY_IF_EXACT_TARGET_AUTHORITY_MATCH"
        ):
            raise ValueError("materialBuilder material collision policy is unsafe")
        if material_builder.get("compareSavedPropertiesExact") is not True:
            raise ValueError("materialBuilder must compare saved material properties exactly")
        if job_schema == JOB_SCHEMA_V5:
            required_material_builder = {
                "copyByExactSourcePathId": True,
                "saveAfterCopy": True,
                "preloadBeforeAnimator": True,
                "registerRendererForBundleUpdate": False,
                "removeObsoleteWithoutAnimator": True,
                "freshReopenCount": 1,
            }
            for key, required in required_material_builder.items():
                if material_builder.get(key) != required:
                    raise ValueError(f"materialBuilder.{key} must be {required!r}")
        material_plugin = _path(
            material_builder.get("pluginDll"),
            "materialBuilder.pluginDll",
        )
        if verify_files:
            _require_file(material_plugin, "materialBuilder.pluginDll")
        if job_schema == JOB_SCHEMA_V5:
            _material_pipeline_paths(document)
    outputs = _output_paths(document)

    if verify_files:
        required_files = [
            (executable, "sb3UtilityScriptExe"),
            (target, "targetUnity3d"),
            (authority_path, "p4BuildAuthority"),
            (probe_plugin, "rendererProbe.pluginDll"),
        ]
        if require_build_script:
            required_files.append((build_script, "buildScript"))
        for value, field in required_files:
            _require_file(value, field)
        for index, fbx_path in enumerate(fbx_paths):
            _require_file(fbx_path, f"fbxInputs[{index}]")

        authority = _read_json(authority_path)
        authority_required = {
            "stage": "P4",
            "requiredProducer": "SB3UtilityScript.exe",
            "sb3Only": True,
            "unityProducerAllowed": False,
            "requiredPose": "CANONICAL_T_POSE",
            "fbxAxisBoundary": "BAKE_SPACE_TRANSFORM_ONCE",
            "fbxBakeSpaceTransform": True,
            "packageAllowed": False,
            "deployAllowed": False,
        }
        for key, required in authority_required.items():
            if authority.get(key) != required:
                raise ValueError(f"P4 build authority mismatch for {key}: {authority.get(key)!r}")

        if require_build_script:
            script_text = build_script.read_text(encoding="utf-8-sig")
            if "SaveUnity3d(" not in script_text or "ReplaceMeshRenderer(" not in script_text:
                raise ValueError("SB3 build script lacks SaveUnity3d/ReplaceMeshRenderer")
            if str(target) not in script_text:
                raise ValueError("SB3 build script does not target the declared unity3d")
            for fbx_path in fbx_paths:
                if str(fbx_path) not in script_text:
                    raise ValueError(f"SB3 build script does not import declared FBX: {fbx_path}")
            if job_schema == JOB_SCHEMA_V4:
                if "ApplyTargetAppearanceMaterials(" not in script_text:
                    raise ValueError("P4 SB3 v4 build script lacks target appearance replay")
                for index, owner in enumerate(slot_owners):
                    authority = _read_json(owner["appearanceAuthority"])
                    source_bundle = _path(
                        authority.get("sourceBundle"),
                        f"slotOwners[{index}].appearanceAuthority.sourceBundle",
                    )
                    if str(source_bundle) not in script_text:
                        raise ValueError(
                            f"P4 SB3 v4 build script does not open appearance source: "
                            f"{source_bundle}"
                        )
            if job_schema == JOB_SCHEMA_V5:
                if "ApplyTargetAppearanceMaterials(" in script_text:
                    raise ValueError("P4 SB3 v5 structure script must not perform one-shot material replay")
                if "CopyExactMaterialPathIdsLikeTutorialPasteV002(" in script_text:
                    raise ValueError("P4 SB3 v5 material copy must run after the structure save")
                pipeline_paths = _material_pipeline_paths(document)
                for key in ("copyScript", "bindScript", "cleanupScript"):
                    _require_file(pipeline_paths[key], f"materialPipeline.{key}")

    if require_outputs_absent:
        all_output_paths = set(outputs.values())
        for key, value in outputs.items():
            _require_new_file(value, f"output.{key}")
        for index, owner in enumerate(slot_owners):
            if owner["materialApplicationReport"] is not None:
                if owner["materialApplicationReport"] in all_output_paths:
                    raise ValueError("P4 report output paths must be unique")
                all_output_paths.add(owner["materialApplicationReport"])
                _require_new_file(
                    owner["materialApplicationReport"],
                    f"slotOwners[{index}].materialApplicationReport",
                )
            if owner["materialFreshAuditReport"] is not None:
                if owner["materialFreshAuditReport"] in all_output_paths:
                    raise ValueError("P4 report output paths must be unique")
                all_output_paths.add(owner["materialFreshAuditReport"])
                _require_new_file(
                    owner["materialFreshAuditReport"],
                    f"slotOwners[{index}].materialFreshAuditReport",
                )
            for key in ("materialCopyReport", "materialPreloadReport", "materialBindReport"):
                if owner[key] is not None:
                    if owner[key] in all_output_paths:
                        raise ValueError("P4 report output paths must be unique")
                    all_output_paths.add(owner[key])
                    _require_new_file(owner[key], f"slotOwners[{index}].{key}")
        if job_schema == JOB_SCHEMA_V5:
            pipeline_outputs = _material_pipeline_paths(document)
            for key in ("copyLog", "bindLog", "cleanupLog", "cleanupReport"):
                value = pipeline_outputs[key]
                if value in all_output_paths:
                    raise ValueError("P4 material pipeline paths must be unique")
                all_output_paths.add(value)
                _require_new_file(value, f"materialPipeline.{key}")

    return {
        "status": "PASS_P4_SB3_JOB_PREFLIGHT",
        "rootCount": len(roots),
        "fbxCount": len(fbx_paths),
        "expectedRendererCount": expected_renderer_count,
        "slotOwnerCount": len(slot_owners),
        "slotRendererCoverage": sum(len(owner["rendererNames"]) for owner in slot_owners),
        "supportedGameCategories": dict(GAME_CATEGORIES),
        "automaticStructureScript": job_schema in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5},
        "targetAppearanceMaterialAuthority": job_schema in {JOB_SCHEMA_V4, JOB_SCHEMA_V5},
        "tutorialMaterialPastePipeline": job_schema == JOB_SCHEMA_V5,
        "freshReopenCount": 1 if job_schema == JOB_SCHEMA_V5 else None,
        "sb3UtilityGuiMustBeClosed": False,
        "axisBoundary": "BAKE_SPACE_TRANSFORM_ONCE",
        "rotationTolerance": rotation_tolerance,
        "scaleTolerance": scale_tolerance,
    }


def validate_job_path(
    path: Path | str,
    *,
    verify_files: bool = True,
    require_outputs_absent: bool = True,
    require_build_script: bool = True,
) -> dict[str, Any]:
    return validate_job(
        _read_json(Path(path).resolve()),
        verify_files=verify_files,
        require_outputs_absent=require_outputs_absent,
        require_build_script=require_build_script,
    )


def make_structure_build_script(document: dict[str, Any]) -> str:
    """Generate deterministic SB3 P4 structure; v5 defers materials to staged scripts."""

    if document.get("schema") not in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        raise ValueError("Automatic structure script generation requires a P4 SB3 v3/v4/v5 job")
    validate_job(
        document,
        verify_files=False,
        require_outputs_absent=False,
        require_build_script=False,
    )
    target = _path(document["targetUnity3d"], "targetUnity3d")
    opener_plugin = _path(
        document["structureBuilder"]["openerPluginDll"],
        "structureBuilder.openerPluginDll",
    )
    lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f'LoadPlugin("{_sb3_quote(opener_plugin)}")',
    ]
    if document.get("schema") == JOB_SCHEMA_V4:
        material_plugin = _path(
            document["materialBuilder"]["pluginDll"],
            "materialBuilder.pluginDll",
        )
        lines.append(f'LoadPlugin("{_sb3_quote(material_plugin)}")')
    lines.extend([
        f'parser = OpenUnity3d(path="{_sb3_quote(target)}")',
        "unityEditor = Unity3dEditor(parser=parser)",
        "",
    ])
    replacement_count = 0
    for slot_index, owner in enumerate(document["slotOwners"]):
        prefix = f"slot{slot_index:02d}"
        root_name = owner["rootName"]
        fbx_input = _path(owner["fbxInput"], f"slotOwners[{slot_index}].fbxInput")
        lines.extend(
            (
                f'{prefix}Editor = OpenAnimatorEditorByName(parser=parser, '
                f'name="{_sb3_quote(root_name)}")',
                f'{prefix}Fbx = ImportFbx(path="{_sb3_quote(fbx_input)}", averageNormals=True, '
                "negateQuaternionFlips=True, forceTypeSampled=True)",
                f"{prefix}Workspace = ImportedEditor({prefix}Fbx)",
            )
        )
        for mapping_index, mapping in enumerate(owner["rendererMappings"]):
            frame_var = f"{prefix}Frame{mapping_index:02d}"
            target_frame = mapping["targetFrameName"]
            source_mesh_index = mapping["sourceMeshIndex"]
            lines.extend(
                (
                    f'{frame_var} = {prefix}Editor.GetFrameId(name="{_sb3_quote(target_frame)}")',
                    f"{prefix}Editor.ReplaceMeshRenderer("
                    f"mesh={prefix}Workspace.Meshes[{source_mesh_index}], frameId={frame_var}, "
                    'merge=False, normals="Replace", bones="Replace", targetFullMesh=True)',
                )
            )
            replacement_count += 1
        if document.get("schema") == JOB_SCHEMA_V4:
            appearance_authority_path = _path(
                owner["appearanceAuthority"],
                f"slotOwners[{slot_index}].appearanceAuthority",
            )
            appearance_authority = _read_json(appearance_authority_path)
            source_bundle = _path(
                appearance_authority["sourceBundle"],
                f"slotOwners[{slot_index}].appearanceAuthority.sourceBundle",
            )
            source_root = appearance_authority["sourceRootName"]
            assignments = ";".join(
                f"{mapping['rendererName']}={'|'.join(mapping['materialNames'])}"
                for mapping in owner["rendererMaterialMappings"]
            )
            application_report = _path(
                owner["materialApplicationReport"],
                f"slotOwners[{slot_index}].materialApplicationReport",
            )
            lines.extend(
                (
                    f'{prefix}AppearanceParser = OpenUnity3d(path="{_sb3_quote(source_bundle)}")',
                    f'{prefix}AppearanceEditor = OpenAnimatorEditorByName('
                    f'parser={prefix}AppearanceParser, name="{_sb3_quote(source_root)}")',
                    f'ApplyTargetAppearanceMaterials(editor={prefix}Editor, '
                    f'appearanceEditor={prefix}AppearanceEditor, '
                    f'assignmentsCsv="{_sb3_quote(assignments)}", '
                    f'reportPath="{_sb3_quote(application_report)}")',
                )
            )
        lines.append("")
    if replacement_count != int(document["expected"]["rendererCount"]):
        raise ValueError("Generated replacement count does not equal expected.rendererCount")
    lines.append(
        "unityEditor.SaveUnity3d(keepBackup=False, backupExtension=\".unit-y3d\", "
        "background=False, clearMainAsset=True, pathIDsMode=-1, compressionLevel=2, "
        "compressionBufferSize=262144)"
    )
    lines.append("")
    return "\n".join(lines)


def _owner_material_inputs(
    document: dict[str, Any], slot_index: int, owner: dict[str, Any]
) -> tuple[Path, str, str, str]:
    authority_path = _path(
        owner["appearanceAuthority"],
        f"slotOwners[{slot_index}].appearanceAuthority",
    )
    authority = _read_json(authority_path)
    source_bundle = _path(
        authority["sourceBundle"],
        f"slotOwners[{slot_index}].appearanceAuthority.sourceBundle",
    )
    material_path_ids = ",".join(
        str(material["sourceMaterialPathId"]) for material in authority["materials"]
    )
    material_textures = ";".join(
        f"{material['materialName']}={material['mainTextureToken']}"
        for material in authority["materials"]
    )
    renderer_materials = ";".join(
        f"{mapping['rendererName']}={'|'.join(mapping['materialNames'])}"
        for mapping in owner["rendererMaterialMappings"]
    )
    return source_bundle, material_path_ids, material_textures, renderer_materials


def make_material_stage_scripts(document: dict[str, Any]) -> dict[str, str]:
    """Generate the v5 copy/save, reopen/bind/save, and cleanup/save SB3 scripts."""

    if document.get("schema") != JOB_SCHEMA_V5:
        raise ValueError("Staged material script generation requires a P4 SB3 v5 job")
    validate_job(
        document,
        verify_files=False,
        require_outputs_absent=False,
        require_build_script=False,
    )
    target = _path(document["targetUnity3d"], "targetUnity3d")
    opener_plugin = _path(
        document["structureBuilder"]["openerPluginDll"],
        "structureBuilder.openerPluginDll",
    )
    material_plugin = _path(
        document["materialBuilder"]["pluginDll"],
        "materialBuilder.pluginDll",
    )
    pipeline = _material_pipeline_paths(document)
    save_line = (
        'unityEditor.SaveUnity3d(keepBackup=False, backupExtension=".unit-y3d", '
        'background=False, clearMainAsset=True, pathIDsMode=-1, compressionLevel=2, '
        'compressionBufferSize=262144)'
    )

    copy_lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f'LoadPlugin("{_sb3_quote(material_plugin)}")',
        f'parser = OpenUnity3d(path="{_sb3_quote(target)}")',
        "unityEditor = Unity3dEditor(parser=parser)",
        "",
    ]
    bind_lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f'LoadPlugin("{_sb3_quote(opener_plugin)}")',
        f'LoadPlugin("{_sb3_quote(material_plugin)}")',
        f'parser = OpenUnity3d(path="{_sb3_quote(target)}")',
        "unityEditor = Unity3dEditor(parser=parser)",
        "",
    ]

    owner_inputs: list[tuple[Path, str, str, str]] = []
    for slot_index, owner in enumerate(document["slotOwners"]):
        prefix = f"slot{slot_index:02d}"
        source_bundle, material_path_ids, material_textures, renderer_materials = (
            _owner_material_inputs(document, slot_index, owner)
        )
        owner_inputs.append(
            (source_bundle, material_path_ids, material_textures, renderer_materials)
        )
        copy_report = _path(
            owner["materialCopyReport"],
            f"slotOwners[{slot_index}].materialCopyReport",
        )
        copy_lines.extend(
            (
                f'{prefix}SourceParser = OpenUnity3d(path="{_sb3_quote(source_bundle)}")',
                "CopyExactMaterialPathIdsLikeTutorialPasteV002("
                f"targetParser=parser, sourceParser={prefix}SourceParser, "
                f'materialPathIdsCsv="{_sb3_quote(material_path_ids)}", '
                f'reportPath="{_sb3_quote(copy_report)}")',
                "",
            )
        )

        preload_report = _path(
            owner["materialPreloadReport"],
            f"slotOwners[{slot_index}].materialPreloadReport",
        )
        material_names = ",".join(
            entry.split("=", 1)[0] for entry in material_textures.split(";")
        )
        bind_lines.extend(
            (
                "PreloadCopiedMaterialsBeforeAnimatorV002("
                f"parser=parser, materialNamesCsv=\"{_sb3_quote(material_names)}\", "
                f'reportPath="{_sb3_quote(preload_report)}")',
            )
        )

    copy_lines.extend((save_line, ""))
    bind_lines.append("")
    for slot_index, owner in enumerate(document["slotOwners"]):
        prefix = f"slot{slot_index:02d}"
        _source_bundle, _path_ids, material_textures, renderer_materials = owner_inputs[slot_index]
        bind_report = _path(
            owner["materialBindReport"],
            f"slotOwners[{slot_index}].materialBindReport",
        )
        bind_lines.extend(
            (
                f'{prefix}Editor = OpenAnimatorEditorByName(parser=parser, '
                f'name="{_sb3_quote(owner["rootName"])}")',
                "BindCopiedMaterialsToRenderersV002("
                f"editor={prefix}Editor, unityEditor=unityEditor, "
                f'materialTextureCsv="{_sb3_quote(material_textures)}", '
                f'rendererMaterialsCsv="{_sb3_quote(renderer_materials)}", '
                f'reportPath="{_sb3_quote(bind_report)}")',
                "",
            )
        )
    bind_lines.extend((save_line, ""))

    cleanup_lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f'LoadPlugin("{_sb3_quote(material_plugin)}")',
        f'parser = OpenUnity3d(path="{_sb3_quote(target)}")',
        "unityEditor = Unity3dEditor(parser=parser)",
        "RemoveObsoleteCopiedMaterialCollisionsV002("
        f'editor=unityEditor, reportPath="{_sb3_quote(pipeline["cleanupReport"])}")',
        save_line,
        "",
    ]
    return {
        "copyScript": "\n".join(copy_lines),
        "bindScript": "\n".join(bind_lines),
        "cleanupScript": "\n".join(cleanup_lines),
    }


def prepare_structure_job(path: Path | str) -> dict[str, Any]:
    """Write new v3/v4 scripts or the complete v5 staged SB3 script set."""

    job_path = Path(path).resolve()
    document = _read_json(job_path)
    if document.get("schema") not in {JOB_SCHEMA_V3, JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        raise ValueError("Structure preparation requires kkchara.kklive.p4-sb3-job.v3/v4/v5")
    build_script = _path(document.get("buildScript"), "buildScript")
    _require_new_file(build_script, "buildScript")
    if document.get("schema") == JOB_SCHEMA_V5:
        pipeline = _material_pipeline_paths(document)
        for key in ("copyScript", "bindScript", "cleanupScript"):
            _require_new_file(pipeline[key], f"materialPipeline.{key}")
    preflight = validate_job(
        document,
        verify_files=True,
        require_outputs_absent=True,
        require_build_script=False,
    )
    build_script.parent.mkdir(parents=True, exist_ok=True)
    build_script.write_text(make_structure_build_script(document), encoding="utf-8")
    material_scripts: dict[str, str] = {}
    if document.get("schema") == JOB_SCHEMA_V5:
        material_scripts = make_material_stage_scripts(document)
        pipeline = _material_pipeline_paths(document)
        for key, script_text in material_scripts.items():
            script_path = pipeline[key]
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text(script_text, encoding="utf-8")
    return {
        "status": "PASS_P4_ALL_CATEGORY_STRUCTURE_SCRIPT_PREPARED",
        "job": str(job_path),
        "buildScript": str(build_script),
        "supportedGameCategories": dict(GAME_CATEGORIES),
        "activeGameCategories": [owner["gameCategory"] for owner in document["slotOwners"]],
        "slotOwnerCount": preflight["slotOwnerCount"],
        "rendererReplacementCount": preflight["slotRendererCoverage"],
        "targetAppearanceMaterialAuthority": preflight["targetAppearanceMaterialAuthority"],
        "tutorialMaterialPastePipeline": preflight["tutorialMaterialPastePipeline"],
        "materialStageScripts": (
            {key: str(_material_pipeline_paths(document)[key]) for key in material_scripts}
            if material_scripts
            else {}
        ),
        "sb3UtilityGuiMustBeClosed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def make_probe_script(document: dict[str, Any]) -> str:
    probe = document["rendererProbe"]
    roots = "|".join(probe["rootNames"])
    report = _output_paths(document)["rendererReport"]
    target = _path(document["targetUnity3d"], "targetUnity3d")
    plugin = _path(probe["pluginDll"], "rendererProbe.pluginDll")
    lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f'LoadPlugin("{_sb3_quote(plugin)}")',
    ]
    if document.get("schema") in {JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        material_plugin = _path(
            document["materialBuilder"]["pluginDll"],
            "materialBuilder.pluginDll",
        )
        lines.append(f'LoadPlugin("{_sb3_quote(material_plugin)}")')
    lines.extend(
        (
            f'parser = OpenUnity3d(path="{_sb3_quote(target)}")',
            (
                'WriteRendererFrameBoneReport(parser=parser, '
                f'rootNames="{roots}", outputPath="{_sb3_quote(report)}")'
            ),
        )
    )
    if document.get("schema") == JOB_SCHEMA_V4:
        for slot_index, owner in enumerate(document["slotOwners"]):
            prefix = f"audit{slot_index:02d}"
            appearance_authority = _read_json(
                _path(
                    owner["appearanceAuthority"],
                    f"slotOwners[{slot_index}].appearanceAuthority",
                )
            )
            source_bundle = _path(
                appearance_authority["sourceBundle"],
                f"slotOwners[{slot_index}].appearanceAuthority.sourceBundle",
            )
            source_root = appearance_authority["sourceRootName"]
            assignments = ";".join(
                f"{mapping['rendererName']}={'|'.join(mapping['materialNames'])}"
                for mapping in owner["rendererMaterialMappings"]
            )
            material_report = _path(
                owner["materialFreshAuditReport"],
                f"slotOwners[{slot_index}].materialFreshAuditReport",
            )
            lines.extend(
                (
                    f'{prefix}AppearanceParser = OpenUnity3d(path="{_sb3_quote(source_bundle)}")',
                    'WriteFreshTargetAppearanceAudit('
                    f'parser=parser, rootName="{_sb3_quote(owner["rootName"])}", '
                    f'appearanceParser={prefix}AppearanceParser, '
                    f'appearanceRootName="{_sb3_quote(source_root)}", '
                    f'assignmentsCsv="{_sb3_quote(assignments)}", '
                    f'reportPath="{_sb3_quote(material_report)}")',
                )
            )
    if document.get("schema") == JOB_SCHEMA_V5:
        for slot_index, owner in enumerate(document["slotOwners"]):
            prefix = f"audit{slot_index:02d}"
            _source_bundle, _path_ids, material_textures, renderer_materials = (
                _owner_material_inputs(document, slot_index, owner)
            )
            material_report = _path(
                owner["materialFreshAuditReport"],
                f"slotOwners[{slot_index}].materialFreshAuditReport",
            )
            lines.extend(
                (
                    f'{prefix}Editor = OpenAnimatorEditorByName('
                    f'parser=parser, name="{_sb3_quote(owner["rootName"])}")',
                    "WriteFreshCopiedMaterialClosureAuditV002("
                    f"editor={prefix}Editor, "
                    f'materialTextureCsv="{_sb3_quote(material_textures)}", '
                    f'rendererMaterialsCsv="{_sb3_quote(renderer_materials)}", '
                    f'reportPath="{_sb3_quote(material_report)}")',
                )
            )
    lines.append("")
    return "\n".join(lines)


def _parse_vector(text: str, size: int, field: str) -> tuple[float, ...]:
    parts = text.strip().split(",")
    if len(parts) != size:
        raise ValueError(f"Malformed {field}: {text!r}")
    values = tuple(float(part) for part in parts)
    if any(not math.isfinite(value) for value in values):
        raise ValueError(f"Non-finite {field}: {text!r}")
    return values


def parse_renderer_report(text: str, expected: dict[str, Any]) -> dict[str, Any]:
    summaries: dict[str, int] = {}
    for name, value in re.findall(r"^SUMMARY\s+(\w+)=(\d+)\s*$", text, flags=re.MULTILINE):
        summaries[name] = int(value)
    required_summary = (
        "totalRenderers",
        "totalMissingBones",
        "totalAfuNamedBones",
        "totalRootBoneMismatch",
    )
    missing = [name for name in required_summary if name not in summaries]
    if missing:
        raise ValueError(f"Renderer report lacks summary fields: {missing}")

    renderer_count = int(expected["rendererCount"])
    if summaries["totalRenderers"] != renderer_count:
        raise ValueError(
            f"Renderer count mismatch: {summaries['totalRenderers']} != {renderer_count}"
        )
    if summaries["totalMissingBones"] != int(expected["missingBoneCount"]):
        raise ValueError("Renderer report contains missing bones")
    if summaries["totalRootBoneMismatch"] != int(expected["rootBoneMismatchCount"]):
        raise ValueError("Renderer report contains non-local or non-cf_j_root root bones")
    if summaries["totalAfuNamedBones"] != 0:
        raise ValueError("Renderer report contains Afu-named bones")

    rotations = [
        _parse_vector(value, 4, "frameLocalRotation")
        for value in re.findall(r"^frameLocalRotation=(.+)$", text, flags=re.MULTILINE)
    ]
    scales = [
        _parse_vector(value, 3, "frameLocalScale")
        for value in re.findall(r"^frameLocalScale=(.+)$", text, flags=re.MULTILINE)
    ]
    if len(rotations) != renderer_count or len(scales) != renderer_count:
        raise ValueError("Renderer report does not contain one transform record per renderer")

    rotation_deviations = []
    for quaternion in rotations:
        positive = math.sqrt(sum((value - target) ** 2 for value, target in zip(quaternion, (0, 0, 0, 1))))
        negative = math.sqrt(sum((value - target) ** 2 for value, target in zip(quaternion, (0, 0, 0, -1))))
        rotation_deviations.append(min(positive, negative))
    scale_deviations = [max(abs(value - 1.0) for value in scale) for scale in scales]
    maximum_rotation = max(rotation_deviations, default=0.0)
    maximum_scale = max(scale_deviations, default=0.0)
    if maximum_rotation > float(expected["maxFrameRotationDeviation"]):
        raise ValueError(
            "Renderer local rotation is not identity; FBX axis may not be baked and clothing can be horizontal"
        )
    if maximum_scale > float(expected["maxFrameScaleDeviation"]):
        raise ValueError("Renderer local scale is not unit scale")

    return {
        "status": "PASS_P4_SB3_RENDERER_QUICK_CHECK",
        **summaries,
        "maximumFrameRotationDeviation": maximum_rotation,
        "maximumFrameScaleDeviation": maximum_scale,
        "horizontalPlacementRisk": False,
    }


def _run_sb3(executable: Path, script: Path, log: Path) -> subprocess.CompletedProcess[str]:
    log.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(executable), str(script)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    combined = result.stdout + ("\n" if result.stdout and result.stderr else "") + result.stderr
    log.write_text(combined, encoding="utf-8")
    if result.returncode != 0:
        raise RuntimeError(f"SB3UtilityScript failed with exit code {result.returncode}; log: {log}")
    lowered = combined.lower()
    if "non-identity transformation" in lowered or "non identity transformation" in lowered:
        raise RuntimeError(f"SB3 reported a non-identity transform; horizontal-placement risk: {log}")
    return result


def run_job(path: Path | str) -> dict[str, Any]:
    job_path = Path(path).resolve()
    document = _read_json(job_path)
    preflight = validate_job(document, verify_files=True, require_outputs_absent=True)
    executable = _path(document["sb3UtilityScriptExe"], "sb3UtilityScriptExe")
    build_script = _path(document["buildScript"], "buildScript")
    target = _path(document["targetUnity3d"], "targetUnity3d")
    outputs = _output_paths(document)
    for output_path in outputs.values():
        output_path.parent.mkdir(parents=True, exist_ok=True)
    if document.get("schema") in {JOB_SCHEMA_V4, JOB_SCHEMA_V5}:
        for index, owner in enumerate(document["slotOwners"]):
            if document.get("schema") == JOB_SCHEMA_V4:
                _path(
                    owner["materialApplicationReport"],
                    f"slotOwners[{index}].materialApplicationReport",
                ).parent.mkdir(parents=True, exist_ok=True)
            else:
                for key in (
                    "materialCopyReport",
                    "materialPreloadReport",
                    "materialBindReport",
                ):
                    _path(owner[key], f"slotOwners[{index}].{key}").parent.mkdir(
                        parents=True, exist_ok=True
                    )
            _path(
                owner["materialFreshAuditReport"],
                f"slotOwners[{index}].materialFreshAuditReport",
            ).parent.mkdir(parents=True, exist_ok=True)
    pipeline: dict[str, Path] = {}
    if document.get("schema") == JOB_SCHEMA_V5:
        pipeline = _material_pipeline_paths(document)
        for pipeline_path in pipeline.values():
            pipeline_path.parent.mkdir(parents=True, exist_ok=True)

    _run_sb3(executable, build_script, outputs["buildLog"])
    if not target.is_file() or target.stat().st_size == 0:
        raise RuntimeError(f"SB3 build did not leave a non-empty unity3d: {target}")
    if document.get("schema") == JOB_SCHEMA_V5:
        _run_sb3(executable, pipeline["copyScript"], pipeline["copyLog"])
        _run_sb3(executable, pipeline["bindScript"], pipeline["bindLog"])
        _run_sb3(executable, pipeline["cleanupScript"], pipeline["cleanupLog"])
        _require_file(pipeline["cleanupReport"], "materialPipeline.cleanupReport")
        cleanup_text = pipeline["cleanupReport"].read_text(encoding="utf-8-sig")
        if "status=PASS_KKLIVE_P4_REMOVE_OBSOLETE_MATERIALS_V002" not in cleanup_text:
            raise RuntimeError("P4 v5 obsolete-material cleanup did not pass")

    outputs["probeScript"].write_text(make_probe_script(document), encoding="utf-8")
    _run_sb3(executable, outputs["probeScript"], outputs["probeLog"])
    _require_file(outputs["rendererReport"], "output.rendererReport")
    renderer = parse_renderer_report(
        outputs["rendererReport"].read_text(encoding="utf-8-sig"),
        document["expected"],
    )
    material_appearance: list[dict[str, Any]] = []
    if document.get("schema") == JOB_SCHEMA_V4:
        for index, owner in enumerate(document["slotOwners"]):
            application_report = _path(
                owner["materialApplicationReport"],
                f"slotOwners[{index}].materialApplicationReport",
            )
            fresh_report = _path(
                owner["materialFreshAuditReport"],
                f"slotOwners[{index}].materialFreshAuditReport",
            )
            _require_file(
                application_report,
                f"slotOwners[{index}].materialApplicationReport",
            )
            _require_file(
                fresh_report,
                f"slotOwners[{index}].materialFreshAuditReport",
            )
            application_text = application_report.read_text(encoding="utf-8-sig")
            fresh_text = fresh_report.read_text(encoding="utf-8-sig")
            if "status=PASS_P4_TARGET_APPEARANCE_APPLIED" not in application_text:
                raise RuntimeError(
                    f"Target appearance application did not pass for {owner['semanticId']}"
                )
            if "status=PASS_P4_TARGET_APPEARANCE_AUDIT" not in fresh_text:
                raise RuntimeError(
                    f"Fresh target appearance audit did not pass for {owner['semanticId']}"
                )
            material_appearance.append(
                {
                    "semanticId": owner["semanticId"],
                    "gameCategory": owner["gameCategory"],
                    "applicationReport": str(application_report),
                    "freshAuditReport": str(fresh_report),
                    "status": "PASS_TARGET_APPEARANCE_NOT_TEMPLATE_APPEARANCE",
                }
            )
    if document.get("schema") == JOB_SCHEMA_V5:
        for index, owner in enumerate(document["slotOwners"]):
            report_specs = (
                (
                    "copyReport",
                    "materialCopyReport",
                    "PASS_KKLIVE_P4_EXACT_MATERIAL_PASTE_V002",
                ),
                (
                    "preloadReport",
                    "materialPreloadReport",
                    "PASS_KKLIVE_P4_PRELOAD_COPIED_MATERIALS_V002",
                ),
                (
                    "bindReport",
                    "materialBindReport",
                    "PASS_KKLIVE_P4_BIND_COPIED_MATERIALS_V002",
                ),
                (
                    "freshAuditReport",
                    "materialFreshAuditReport",
                    "PASS_KKLIVE_P4_FRESH_MATERIAL_CLOSURE_V002",
                ),
            )
            checked_reports: dict[str, str] = {}
            for result_key, owner_key, status_token in report_specs:
                report_path = _path(owner[owner_key], f"slotOwners[{index}].{owner_key}")
                _require_file(report_path, f"slotOwners[{index}].{owner_key}")
                if f"status={status_token}" not in report_path.read_text(encoding="utf-8-sig"):
                    raise RuntimeError(
                        f"P4 v5 {owner_key} did not pass for {owner['semanticId']}"
                    )
                checked_reports[result_key] = str(report_path)
            material_appearance.append(
                {
                    "semanticId": owner["semanticId"],
                    "gameCategory": owner["gameCategory"],
                    **checked_reports,
                    "cleanupReport": str(pipeline["cleanupReport"]),
                    "freshReopenCount": 1,
                    "status": "PASS_TUTORIAL_COPY_SAVE_REOPEN_BIND_CLEAN_FRESH",
                }
            )
    summary = {
        "schema": (
            "kkchara.kklive.p4-sb3-result.v2"
            if document.get("schema") == JOB_SCHEMA_V5
            else "kkchara.kklive.p4-sb3-result.v1"
        ),
        "status": PASS_STATUS,
        "job": str(job_path),
        "producer": "SB3UtilityScript.exe",
        "targetUnity3d": str(target),
        "pose": "CANONICAL_T_POSE",
        "axisBoundary": "BAKE_SPACE_TRANSFORM_ONCE",
        "fbxBakeSpaceTransform": True,
        "preflight": preflight,
        "rendererQuickCheck": renderer,
        "materialAppearanceQuickCheck": material_appearance,
        "slotOwners": [
            {
                "semanticId": owner.get("semanticId"),
                "displayName": owner.get("displayName"),
                "gameCategory": owner.get("gameCategory"),
                "categoryNo": owner.get("categoryNo"),
                "rootName": owner.get("rootName"),
                "rendererNames": owner.get("rendererNames"),
            }
            for owner in document.get("slotOwners", [])
        ],
        "manualSb3RendererReviewRequired": True,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    outputs["summaryJson"].write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary
