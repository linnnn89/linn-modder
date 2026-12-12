from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

JOB_SCHEMA = "kkchara.material-appearance-closure-job.v3"
FINGERPRINT_ALGORITHM = "KKLIVE_MATERIAL_CANONICAL_V003_SHA256"
COPY_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_COPY_STAGE_V003"
COPY_FINALIZE_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_COPY_FINALIZE_STAGE_V003_R006"
STAGE_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_APPLY_STAGE_V003"
BIND_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_BIND_STAGE_V003"
CLEANUP_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_CLEANUP_STAGE_V003"
SOURCE_AUDIT_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_SOURCE_BUNDLE_FRESH_AUDIT_V003"
TARGET_AUDIT_PLUGIN_MARKER = "PASS_KKCHARA_APPEARANCE_TARGET_FRESH_AUDIT_V003"
RESULT_STATUS = "PASS_KKCHARA_MATERIAL_APPEARANCE_CLOSURE_BUILT_V003"
RESULT_NAME = "material-appearance-closure-result-v003.json"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006"
REQUIRED_APPEARANCE_PLUGIN_NAME = "KKLiveMaterialAppearanceClosureV003R006R004.dll"
STAGE_KEYS = ("copy", "stage", "bind", "cleanup", "audit")
SAVE_ARGS = (
    'keepBackup=False, backupExtension=".unit-y3d", background=False, '
    "clearMainAsset=True, pathIDsMode=-1, compressionLevel=2, compressionBufferSize=262144"
)
FORBIDDEN = re.compile(r"[,;=|@\t\r\n]")
FATAL_DIAGNOSTIC = re.compile(
    r"(?:\bwarning\b|\bexception\b|\bfail(?:ed|ure)?\b|FAIL_|\berror\b|wrong path|"
    r"\bbone\b.*\blost\b|transform for bone\[.*not found|\bunresolved\b)",
    re.IGNORECASE,
)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _path(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty path")
    return Path(value).expanduser().resolve()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _require_hash(row: dict[str, Any], path_field: str, hash_field: str) -> Path:
    path = _path(row.get(path_field), path_field)
    expected = str(row.get(hash_field, "")).upper()
    if not path.is_file():
        raise FileNotFoundError(f"{path_field} is missing: {path}")
    if not re.fullmatch(r"[0-9A-F]{64}", expected) or _sha256(path) != expected:
        raise ValueError(f"{path_field} hash changed: {path}")
    return path


def _atom(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text or FORBIDDEN.search(text):
        raise ValueError(f"{field} is empty or contains a reserved delimiter")
    return text


def _quote(value: str | Path) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _expected_diagnostics(document: dict[str, Any]) -> dict[str, list[str]]:
    raw = document.get("expectedDiagnostics")
    if not isinstance(raw, dict) or set(raw) != set(STAGE_KEYS):
        raise ValueError("expectedDiagnostics must declare copy/stage/bind/cleanup/audit")
    result: dict[str, list[str]] = {}
    for key in STAGE_KEYS:
        rows = raw[key]
        if not isinstance(rows, list) or any(not isinstance(row, str) or not row.strip() for row in rows):
            raise ValueError(f"expectedDiagnostics.{key} must be an array of exact non-empty lines")
        normalized = [row.strip().strip('"').strip() for row in rows]
        if any(row.startswith("PASS_") or "FAIL_" in row for row in normalized):
            raise ValueError(f"expectedDiagnostics.{key} contains a status marker")
        result[key] = normalized
    return result


def _validate_authority_result(document: dict[str, Any], input_bundle: Path) -> tuple[Path, dict[str, Any]]:
    result_path = _require_hash(document, "inputAuthorityResult", "inputAuthorityResultSha256")
    result = _read_json(result_path)
    expected_status = _atom(document.get("expectedInputAuthorityStatus"), "expectedInputAuthorityStatus")
    if result.get("status") != expected_status:
        raise ValueError("Input authority result status does not match the exact expected status")
    path_field = _atom(document.get("inputAuthorityBundlePathField"), "inputAuthorityBundlePathField")
    hash_field = _atom(document.get("inputAuthorityBundleSha256Field"), "inputAuthorityBundleSha256Field")
    closure_field = _atom(document.get("inputAuthorityMaterialClosureField"), "inputAuthorityMaterialClosureField")
    if _path(result.get(path_field), f"inputAuthorityResult.{path_field}") != input_bundle:
        raise ValueError("Input authority result does not pin the exact input bundle path")
    if str(result.get(hash_field, "")).upper() != _sha256(input_bundle):
        raise ValueError("Input authority result does not pin the exact input bundle hash")
    if result.get(closure_field) is not False:
        raise ValueError("Input authority must prove that exact material closure is still pending")
    return result_path, result


def _validate_p3_bindings(
    document: dict[str, Any], required_authorities: dict[str, dict[str, str]]
) -> tuple[Path, list[dict[str, Any]]]:
    handoff_path = _require_hash(document, "p3MaterialHandoff", "p3MaterialHandoffSha256")
    handoff = _read_json(handoff_path)
    expected_schema = _atom(
        document.get("expectedP3MaterialHandoffSchema"), "expectedP3MaterialHandoffSchema"
    )
    expected_status = _atom(
        document.get("expectedP3MaterialHandoffStatus"), "expectedP3MaterialHandoffStatus"
    )
    if handoff.get("schema") != expected_schema or handoff.get("status") != expected_status:
        raise ValueError("p3MaterialHandoff schema/status does not match the pinned authority contract")
    source_bindings = handoff.get("bindings")
    if not isinstance(source_bindings, list) or not source_bindings:
        raise ValueError("p3MaterialHandoff.bindings must be non-empty")
    handoff_by_semantic: dict[str, dict[str, Any]] = {}
    handoff_keys: set[tuple[str, int, str]] = set()
    for index, item in enumerate(source_bindings):
        if not isinstance(item, dict):
            raise ValueError(f"p3MaterialHandoff.bindings[{index}] must be an object")
        semantic = _atom(
            item.get("semanticMaterialId"),
            f"p3MaterialHandoff.bindings[{index}].semanticMaterialId",
        )
        renderer = _atom(
            item.get("renderer"), f"p3MaterialHandoff.bindings[{index}].renderer"
        )
        material = _atom(
            item.get("material"), f"p3MaterialHandoff.bindings[{index}].material"
        )
        slot = item.get("slotIndex")
        if not isinstance(slot, int) or isinstance(slot, bool) or slot < 0:
            raise ValueError(
                f"p3MaterialHandoff.bindings[{index}].slotIndex must be a non-negative integer"
            )
        key = (renderer, slot, material)
        if semantic in handoff_by_semantic or key in handoff_keys:
            raise ValueError("p3MaterialHandoff.bindings must be one-to-one")
        handoff_by_semantic[semantic] = item
        handoff_keys.add(key)
    declared = document.get("p3SemanticBindings")
    if not isinstance(declared, list) or not declared:
        raise ValueError("p3SemanticBindings must be non-empty")
    semantics: set[str] = set()
    source_keys: set[tuple[str, int, str]] = set()
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(declared):
        if not isinstance(row, dict):
            raise ValueError(f"p3SemanticBindings[{index}] must be an object")
        semantic = _atom(row.get("semanticMaterialId"), "p3SemanticBindings.semanticMaterialId")
        renderer = _atom(row.get("p3Renderer"), "p3SemanticBindings.p3Renderer")
        material = _atom(row.get("p3Material"), "p3SemanticBindings.p3Material")
        slot = row.get("p3SlotIndex")
        if not isinstance(slot, int) or isinstance(slot, bool) or slot < 0:
            raise ValueError("p3SemanticBindings.p3SlotIndex must be a non-negative integer")
        key = (renderer, slot, material)
        if semantic in semantics or key in source_keys:
            raise ValueError("p3SemanticBindings must be one-to-one")
        authority = required_authorities.get(semantic)
        if authority is None:
            raise ValueError(f"P3 semantic binding is not declared by a material source: {semantic}")
        match = handoff_by_semantic.get(semantic)
        if (
            match is None
            or match.get("renderer") != renderer
            or match.get("slotIndex") != slot
            or match.get("material") != material
        ):
            raise ValueError(f"P3 material handoff lacks exact binding authority for semantic {semantic}")
        if match.get("surfaceIntent") != authority["surfaceIntent"]:
            raise ValueError(f"P3 surfaceIntent authority mismatch for semantic {semantic}")
        if match.get("cullAuthority") != authority["cullAuthority"]:
            raise ValueError(f"P3 cullAuthority mismatch for semantic {semantic}")
        semantics.add(semantic)
        source_keys.add(key)
        normalized.append(
            {
                "semanticMaterialId": semantic,
                "p3Renderer": renderer,
                "p3SlotIndex": slot,
                "p3Material": material,
                "surfaceIntent": authority["surfaceIntent"],
                "cullAuthority": authority["cullAuthority"],
            }
        )
    if semantics != set(required_authorities):
        raise ValueError("p3SemanticBindings must cover every semantic material exactly once")
    if semantics != set(handoff_by_semantic):
        raise ValueError(
            "p3SemanticBindings and material sources must exactly cover every P3 handoff semantic"
        )
    return handoff_path, normalized


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    path = path.resolve()
    document = _read_json(path)
    if document.get("schema") != JOB_SCHEMA or document.get("stage") not in {"P4_MATERIAL", "P5_MATERIAL_REPAIR"}:
        raise ValueError("Unsupported material appearance closure job")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("Appearance closure jobs must forbid package and deployment")

    executable = _require_hash(document, "sb3UtilityScriptExe", "sb3UtilityScriptExeSha256")
    copy_plugin = _require_hash(document, "materialCopyPluginDll", "materialCopyPluginDllSha256")
    appearance_plugin = _require_hash(document, "appearancePluginDll", "appearancePluginDllSha256")
    if appearance_plugin.name != REQUIRED_APPEARANCE_PLUGIN_NAME:
        raise ValueError(
            "R006 requires its isolated appearance plugin: "
            f"{REQUIRED_APPEARANCE_PLUGIN_NAME}"
        )
    input_bundle = _require_hash(document, "inputBundle", "inputBundleSha256")
    authority_result_path, _authority_result = _validate_authority_result(document, input_bundle)
    output_bundle = _path(document.get("outputBundle"), "outputBundle")
    evidence = _path(document.get("evidenceRoot"), "evidenceRoot")
    if output_bundle == input_bundle:
        raise ValueError("outputBundle must be a new file")
    if require_outputs_absent and (output_bundle.exists() or evidence.exists()):
        raise FileExistsError("Appearance closure output exists; use a new version")

    sources = document.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("sources must be a non-empty array")
    source_ids: set[str] = set()
    source_names_global: set[str] = set()
    source_name_counts: Counter[str] = Counter()
    source_target_pairs: list[tuple[str, str]] = []
    target_names: set[str] = set()
    target_semantics: dict[str, str] = {}
    normalized_sources: list[dict[str, Any]] = []
    pair_authorities: dict[tuple[str, int], dict[str, Any]] = {}
    for source_index, source in enumerate(sources):
        if not isinstance(source, dict):
            raise ValueError(f"sources[{source_index}] must be an object")
        source_id = _atom(source.get("sourceId"), f"sources[{source_index}].sourceId")
        if source_id in source_ids:
            raise ValueError(f"Duplicate sourceId: {source_id}")
        source_ids.add(source_id)
        source_bundle = _require_hash(source, "sourceBundle", "sourceBundleSha256")
        if source_bundle in {input_bundle, output_bundle}:
            raise ValueError(f"Source bundle must be read-only and distinct: {source_id}")
        materials = source.get("materials")
        if not isinstance(materials, list) or not materials:
            raise ValueError(f"sources[{source_index}].materials must be non-empty")
        source_names: set[str] = set()
        source_path_ids: set[int] = set()
        rows: list[dict[str, Any]] = []
        for row_index, row in enumerate(materials):
            if not isinstance(row, dict):
                raise ValueError(f"sources[{source_index}].materials[{row_index}] must be an object")
            source_name = _atom(row.get("sourceMaterialName"), "sourceMaterialName")
            target_name = _atom(row.get("targetMaterialName"), "targetMaterialName")
            semantic_id = _atom(row.get("semanticMaterialId"), "semanticMaterialId")
            path_id = row.get("sourceMaterialPathId")
            if not isinstance(path_id, int) or isinstance(path_id, bool) or path_id == 0:
                raise ValueError(f"Invalid sourceMaterialPathId for {target_name}")
            if (
                source_name in source_names
                or path_id in source_path_ids
                or target_name in target_names
                or semantic_id in target_semantics.values()
            ):
                raise ValueError(f"Duplicate source, target, or semantic material declaration: {target_name}")
            if row.get("fingerprintAlgorithm") != FINGERPRINT_ALGORITHM:
                raise ValueError(f"Unsupported fingerprintAlgorithm: {target_name}")
            non_texture = str(row.get("nonTextureAppearanceFingerprint", "")).upper()
            full = str(row.get("fullAppearanceFingerprint", "")).upper()
            if not re.fullmatch(r"[0-9A-F]{64}", non_texture) or not re.fullmatch(r"[0-9A-F]{64}", full):
                raise ValueError(f"Material fingerprints must be SHA256: {target_name}")
            surface_intent = row.get("surfaceIntent")
            cull_authority = row.get("cullAuthority")
            if surface_intent not in {
                "OPAQUE_SINGLE_SIDED",
                "OPAQUE_TWO_SIDED",
                "CUTOUT_TWO_SIDED",
                "TRANSPARENT_TWO_SIDED",
            }:
                raise ValueError(f"Invalid surfaceIntent: {target_name}")
            cull_property = str(row.get("cullProperty", "")).strip()
            cull_expected = row.get("cullExpectedValue")
            if surface_intent.endswith("TWO_SIDED"):
                if (
                    cull_authority != "OFF_OR_EXPLICIT_DOUBLE_SIDED"
                    or (cull_property and FORBIDDEN.search(cull_property))
                    or isinstance(cull_expected, bool)
                    or not isinstance(cull_expected, (int, float))
                    or abs(float(cull_expected)) > 0.000001
                ):
                    raise ValueError(f"Two-sided material lacks executable Cull evidence: {target_name}")
            elif cull_authority != "SOURCE_EXACT" or cull_property or cull_expected is not None:
                raise ValueError(
                    f"Single-sided material must use SOURCE_EXACT without guessed Cull evidence: {target_name}"
                )
            texture_mode = row.get("textureMode")
            overrides = row.get("textureOverrides", [])
            if not isinstance(overrides, list):
                raise ValueError(f"textureOverrides must be an array: {target_name}")
            if texture_mode not in {"SOURCE_EXACT", "DECLARED_OVERRIDES"}:
                raise ValueError(f"textureMode is invalid: {target_name}")
            if (texture_mode == "SOURCE_EXACT" and overrides) or (
                texture_mode == "DECLARED_OVERRIDES" and not overrides
            ):
                raise ValueError(f"textureMode and textureOverrides disagree: {target_name}")
            override_rows: list[dict[str, str]] = []
            override_properties: set[str] = set()
            for override in overrides:
                if not isinstance(override, dict):
                    raise ValueError(f"Invalid texture override: {target_name}")
                prop = _atom(override.get("property"), "textureOverrides.property")
                texture = _atom(override.get("targetTextureName"), "textureOverrides.targetTextureName")
                if prop in override_properties:
                    raise ValueError(f"Duplicate texture override property: {target_name} {prop}")
                override_properties.add(prop)
                override_rows.append({"property": prop, "targetTextureName": texture})
            equivalence = str(row.get("appearanceEquivalenceGroup", "")).strip()
            pair = (str(source_bundle).casefold(), path_id)
            current = {
                "sourceMaterialName": source_name,
                "nonTextureAppearanceFingerprint": non_texture,
                "fullAppearanceFingerprint": full,
                "surfaceIntent": surface_intent,
                "cullAuthority": cull_authority,
                "cullProperty": cull_property,
                "cullExpectedValue": cull_expected,
                "appearanceEquivalenceGroup": equivalence,
            }
            prior = pair_authorities.get(pair)
            if prior is not None:
                if not equivalence or prior != current:
                    raise ValueError(
                        "Shared source authority requires one identical explicit appearanceEquivalenceGroup contract"
                    )
            else:
                pair_authorities[pair] = current
            source_names.add(source_name)
            source_names_global.add(source_name)
            source_name_counts[source_name] += 1
            source_target_pairs.append((source_name, target_name))
            source_path_ids.add(path_id)
            target_names.add(target_name)
            target_semantics[target_name] = semantic_id
            rows.append(
                {
                    "sourceMaterialName": source_name,
                    "sourceMaterialPathId": path_id,
                    "targetMaterialName": target_name,
                    "semanticMaterialId": semantic_id,
                    "fingerprintAlgorithm": FINGERPRINT_ALGORITHM,
                    "nonTextureAppearanceFingerprint": non_texture,
                    "fullAppearanceFingerprint": full,
                    "surfaceIntent": surface_intent,
                    "cullAuthority": cull_authority,
                    "cullProperty": cull_property,
                    "cullExpectedValue": None if cull_expected is None else float(cull_expected),
                    "textureMode": texture_mode,
                    "textureOverrides": override_rows,
                    "appearanceEquivalenceGroup": equivalence,
                    "stagingMaterialName": f"__kkappearance_stage_v003_r006_{source_index:04d}_{row_index:04d}",
                }
            )
        normalized_sources.append(
            {
                "sourceId": source_id,
                "sourceBundle": str(source_bundle),
                "sourceBundleSha256": _sha256(source_bundle),
                "materials": rows,
            }
        )
    collision = source_names_global & target_names
    unsafe_collision = {
        name
        for name in collision
        if source_name_counts[name] != 1 or (name, name) not in source_target_pairs
    }
    if unsafe_collision:
        raise ValueError(
            "Source material names collide with another target identity: "
            f"{sorted(unsafe_collision)}"
        )
    all_declared_names = source_names_global | target_names
    staging_names = {
        row["stagingMaterialName"]
        for source in normalized_sources
        for row in source["materials"]
    }
    if len(staging_names) != sum(len(source["materials"]) for source in normalized_sources):
        raise ValueError("Generated staging material names are not unique")
    if staging_names & all_declared_names:
        raise ValueError("Generated staging material names collide with declared material names")

    renderer_rows = document.get("rendererMaterialMappings")
    if not isinstance(renderer_rows, list) or not renderer_rows:
        raise ValueError("rendererMaterialMappings must be non-empty")
    renderers: list[dict[str, Any]] = []
    renderer_keys: set[tuple[str, str]] = set()
    used_materials: set[str] = set()
    for index, row in enumerate(renderer_rows):
        if not isinstance(row, dict):
            raise ValueError(f"rendererMaterialMappings[{index}] must be an object")
        renderer_path = _atom(row.get("rendererPath"), "rendererPath").replace("\\", "/").strip("/")
        renderer_kind = row.get("rendererKind")
        slots = row.get("materialSlots")
        key = (str(renderer_kind), renderer_path)
        if (
            key in renderer_keys
            or renderer_kind not in {"SkinnedMeshRenderer", "MeshRenderer"}
            or not isinstance(slots, list)
            or not slots
        ):
            raise ValueError(f"Invalid renderer mapping: {renderer_path}")
        renderer_keys.add(key)
        material_slots: list[dict[str, Any]] = []
        for slot_index, slot in enumerate(slots):
            if not isinstance(slot, dict) or slot.get("submesh") != slot_index:
                raise ValueError(f"Renderer material slots must cover 0..N-1: {renderer_path}")
            material_name = _atom(slot.get("materialName"), "materialName")
            semantic_id = _atom(slot.get("semanticMaterialId"), "semanticMaterialId")
            if material_name not in target_names or target_semantics[material_name] != semantic_id:
                raise ValueError(
                    f"Renderer semantic material binding is undeclared: {renderer_path} submesh={slot_index}"
                )
            used_materials.add(material_name)
            material_slots.append(
                {"submesh": slot_index, "materialName": material_name, "semanticMaterialId": semantic_id}
            )
        renderers.append(
            {"rendererPath": renderer_path, "rendererKind": renderer_kind, "materialSlots": material_slots}
        )
    if used_materials != target_names:
        raise ValueError("Every declared target material must be used by a renderer")

    required_authorities = {
        row["semanticMaterialId"]: {
            "surfaceIntent": row["surfaceIntent"],
            "cullAuthority": row["cullAuthority"],
        }
        for source in normalized_sources
        for row in source["materials"]
    }
    p3_handoff_path, p3_bindings = _validate_p3_bindings(document, required_authorities)
    return {
        "status": "PASS_KKCHARA_MATERIAL_APPEARANCE_PREFLIGHT_V003",
        "job": str(path),
        "stage": document["stage"],
        "executable": str(executable),
        "copyPlugin": str(copy_plugin),
        "appearancePlugin": str(appearance_plugin),
        "inputBundle": str(input_bundle),
        "inputBundleSha256": _sha256(input_bundle),
        "inputAuthorityResult": str(authority_result_path),
        "inputAuthorityResultSha256": _sha256(authority_result_path),
        "p3MaterialHandoff": str(p3_handoff_path),
        "p3MaterialHandoffSha256": _sha256(p3_handoff_path),
        "p3SemanticBindings": p3_bindings,
        "compatibilityRelease": COMPATIBILITY_RELEASE,
        "sameNameIdentityReplacementCount": sum(
            1 for source, target in source_target_pairs if source == target
        ),
        "outputBundle": str(output_bundle),
        "evidenceRoot": str(evidence),
        "sources": normalized_sources,
        "rendererMaterialMappings": renderers,
        "expectedDiagnostics": _expected_diagnostics(document),
        "materialCount": len(target_names),
        "sourceCount": len(normalized_sources),
        "textureOverrideCount": sum(
            len(row["textureOverrides"]) for source in normalized_sources for row in source["materials"]
        ),
        "semanticMaterialCount": len(target_semantics),
    }


def _override_csv(rows: list[dict[str, Any]]) -> str:
    encoded: list[str] = []
    for row in rows:
        if row["textureOverrides"]:
            slots = "|".join(
                f"{item['property']}@{item['targetTextureName']}" for item in row["textureOverrides"]
            )
            encoded.append(f"{row['targetMaterialName']}={slots}")
    return ";".join(encoded)


def _two_sided_material_count(audit: dict[str, Any]) -> int:
    return sum(
        1
        for source in audit["sources"]
        for row in source["materials"]
        if row["surfaceIntent"].endswith("TWO_SIDED")
    )


def _two_sided_evidence_summary(audit: dict[str, Any]) -> dict[str, Any]:
    material_count = _two_sided_material_count(audit)
    p3_count = sum(
        1
        for row in audit["p3SemanticBindings"]
        if row["surfaceIntent"].endswith("TWO_SIDED")
    )
    if material_count != p3_count:
        raise RuntimeError(
            "Two-sided semantic count drifted between P3 handoff and material authority: "
            f"p3={p3_count} material={material_count}"
        )
    return {
        "p3TwoSidedMaterialCount": p3_count,
        "twoSidedMaterialCount": material_count,
        "twoSidedCullEvidenceVerified": material_count > 0,
    }


def _write_semantic_plans(audit: dict[str, Any], evidence: Path) -> dict[str, Any]:
    renderer_plan = evidence / "renderer-semantic-plan-v003.tsv"
    renderer_lines = ["rendererPath\trendererKind\tsubmesh\tmaterialName\tsemanticMaterialId"]
    for renderer in audit["rendererMaterialMappings"]:
        for slot in renderer["materialSlots"]:
            renderer_lines.append(
                "\t".join(
                    (
                        renderer["rendererPath"],
                        renderer["rendererKind"],
                        str(slot["submesh"]),
                        slot["materialName"],
                        slot["semanticMaterialId"],
                    )
                )
            )
    renderer_plan.write_text("\n".join(renderer_lines) + "\n", encoding="utf-8")

    material_plans: dict[str, Path] = {}
    header = (
        "sourceMaterialName\tsourceMaterialPathId\ttargetMaterialName\tsemanticMaterialId\t"
        "fingerprintAlgorithm\tnonTextureAppearanceFingerprint\tfullAppearanceFingerprint\t"
        "surfaceIntent\tcullAuthority\tcullProperty\tcullExpectedValue"
    )
    for source in audit["sources"]:
        plan = evidence / f"material-semantic-plan-{source['sourceId']}-v003.tsv"
        lines = [header]
        for row in source["materials"]:
            lines.append(
                "\t".join(
                    (
                        row["sourceMaterialName"],
                        str(row["sourceMaterialPathId"]),
                        row["targetMaterialName"],
                        row["semanticMaterialId"],
                        row["fingerprintAlgorithm"],
                        row["nonTextureAppearanceFingerprint"],
                        row["fullAppearanceFingerprint"],
                        row["surfaceIntent"],
                        row["cullAuthority"],
                        row["cullProperty"],
                        "" if row["cullExpectedValue"] is None else format(row["cullExpectedValue"], ".17g"),
                    )
                )
            )
        plan.write_text("\n".join(lines) + "\n", encoding="utf-8")
        material_plans[source["sourceId"]] = plan
    return {"renderer": renderer_plan, "materials": material_plans}


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    output = _quote(audit["outputBundle"])
    evidence = Path(audit["evidenceRoot"])
    scripts: list[dict[str, Any]] = []
    sequence = 1
    for source in audit["sources"]:
        prefix = f"{sequence:02d}"
        primitive_report = evidence / f"{prefix}-copy-{source['sourceId']}-primitive-internal.tsv"
        ids = ",".join(str(row["sourceMaterialPathId"]) for row in source["materials"])
        copied_names = ",".join(row["sourceMaterialName"] for row in source["materials"])
        copy_text = "\n".join(
            [
                'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                f"LoadPlugin({_quote(audit['copyPlugin'])})",
                f"parser=OpenUnity3d(path={output})",
                "unityEditor=Unity3dEditor(parser=parser)",
                f"sourceParser=OpenUnity3d(path={_quote(source['sourceBundle'])})",
                "CopyExactMaterialPathIdsLikeTutorialPasteV002("
                f"targetParser=parser, sourceParser=sourceParser, materialPathIdsCsv={_quote(ids)}, "
                f"reportPath={_quote(primitive_report)})",
                f"unityEditor.SaveUnity3d({SAVE_ARGS})",
                f'Log("{COPY_PLUGIN_MARKER}")',
            ]
        ) + "\n"
        scripts.append(
            {
                "name": f"{prefix}-copy-{source['sourceId']}-v003.sb3.txt",
                "text": copy_text,
                "marker": COPY_PLUGIN_MARKER,
                "diagnosticKind": "copy",
                "reports": [(primitive_report, "PASS_KKLIVE_P4_EXACT_MATERIAL_PASTE_V002")],
            }
        )
        sequence += 1

        prefix = f"{sequence:02d}"
        copy_report = evidence / f"{prefix}-copy-finalize-{source['sourceId']}-v003-r006.tsv"
        shader_report = evidence / f"{prefix}-shader-rehydrate-{source['sourceId']}-v003-r006-r004.tsv"
        prepare_report = evidence / f"{prefix}-prepare-staging-{source['sourceId']}-v003-r006.tsv"
        source_staging = ";".join(
            f"{row['sourceMaterialName']}={row['stagingMaterialName']}" for row in source["materials"]
        )
        identity_targets = ";".join(
            f"{row['sourceMaterialName']}={row['targetMaterialName']}"
            for row in source["materials"]
            if row["sourceMaterialName"] == row["targetMaterialName"]
        )
        finalize_text = "\n".join(
            [
                'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                f"LoadPlugin({_quote(audit['appearancePlugin'])})",
                f"parser=OpenUnity3d(path={output})",
                "unityEditor=Unity3dEditor(parser=parser)",
                f"sourceParser=OpenUnity3d(path={_quote(source['sourceBundle'])})",
                "RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R004("
                f"parser=parser, sourceParser=sourceParser, sourceMaterialPathIdsCsv={_quote(ids)}, "
                f"copiedMaterialNamesCsv={_quote(copied_names)}, reportPath={_quote(shader_report)})",
                "FinalizeExactMaterialCopyEvidenceV003("
                f"parser=parser, copiedMaterialNamesCsv={_quote(copied_names)}, "
                f"primitiveReportPath={_quote(primitive_report)}, reportPath={_quote(copy_report)})",
                "PrepareCopiedAppearanceStagingV003R006("
                f"parser=parser, sourceToStagingCsv={_quote(source_staging)}, "
                f"identitySourceToTargetCsv={_quote(identity_targets)}, "
                f"reportPath={_quote(prepare_report)})",
                f"unityEditor.SaveUnity3d({SAVE_ARGS})",
                f'Log("{COPY_FINALIZE_PLUGIN_MARKER}")',
            ]
        ) + "\n"
        scripts.append(
            {
                "name": f"{prefix}-copy-finalize-stage-{source['sourceId']}-v003-r006.sb3.txt",
                "text": finalize_text,
                "marker": COPY_FINALIZE_PLUGIN_MARKER,
                "diagnosticKind": "copy",
                "reports": [
                    (shader_report, "PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R004"),
                    (copy_report, "PASS_KKLIVE_EXACT_MATERIAL_COPY_V003"),
                    (prepare_report, "PASS_KKLIVE_PREPARE_APPEARANCE_STAGING_V003_R006"),
                ],
            }
        )
        sequence += 1

        prefix = f"{sequence:02d}"
        stage_report = evidence / f"{prefix}-apply-{source['sourceId']}-v003.tsv"
        source_targets = ";".join(
            f"{row['stagingMaterialName']}={row['targetMaterialName']}" for row in source["materials"]
        )
        stage_text = "\n".join(
            [
                'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
                f"LoadPlugin({_quote(audit['appearancePlugin'])})",
                f"parser=OpenUnity3d(path={output})",
                "unityEditor=Unity3dEditor(parser=parser)",
                "ApplyAppearanceMaterialGroupWithoutAnimatorV003("
                f"parser=parser, sourceToTargetCsv={_quote(source_targets)}, "
                f"textureOverridesCsv={_quote(_override_csv(source['materials']))}, "
                f"reportPath={_quote(stage_report)})",
                f"unityEditor.SaveUnity3d({SAVE_ARGS})",
                f'Log("{STAGE_PLUGIN_MARKER}")',
            ]
        ) + "\n"
        scripts.append(
            {
                "name": f"{prefix}-apply-{source['sourceId']}-v003.sb3.txt",
                "text": stage_text,
                "marker": STAGE_PLUGIN_MARKER,
                "diagnosticKind": "stage",
                "reports": [(stage_report, "PASS_KKLIVE_APPLY_APPEARANCE_GROUP_V003")],
            }
        )
        sequence += 1

    prefix = f"{sequence:02d}"
    bind_report = evidence / f"{prefix}-bind-appearance-v003.tsv"
    bind_text = "\n".join(
        [
            'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
            f"LoadPlugin({_quote(audit['appearancePlugin'])})",
            f"parser=OpenUnity3d(path={output})",
            "unityEditor=Unity3dEditor(parser=parser)",
            "BindAppearanceRendererSemanticPlanV003("
            f"parser=parser, rendererPlanTsv={_quote(plans['renderer'])}, reportPath={_quote(bind_report)})",
            f"unityEditor.SaveUnity3d({SAVE_ARGS})",
            f'Log("{BIND_PLUGIN_MARKER}")',
        ]
    ) + "\n"
    scripts.append(
        {
            "name": f"{prefix}-bind-appearance-v003.sb3.txt",
            "text": bind_text,
            "marker": BIND_PLUGIN_MARKER,
            "diagnosticKind": "bind",
            "reports": [(bind_report, "PASS_KKLIVE_APPEARANCE_BIND_V003")],
        }
    )
    sequence += 1

    source_names = sorted(
        {row["stagingMaterialName"] for source in audit["sources"] for row in source["materials"]}
    )
    target_names = sorted(
        {row["targetMaterialName"] for source in audit["sources"] for row in source["materials"]}
    )
    removable_csv = ",".join(source_names)
    target_names_csv = ",".join(target_names)
    prefix = f"{sequence:02d}"
    cleanup_report = evidence / f"{prefix}-cleanup-appearance-v003.tsv"
    shader_finalize_report = evidence / f"{prefix}-finalize-shader-markers-v003-r006-r004.tsv"
    cleanup_text = "\n".join(
        [
            'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
            f"LoadPlugin({_quote(audit['appearancePlugin'])})",
            f"parser=OpenUnity3d(path={output})",
            "unityEditor=Unity3dEditor(parser=parser)",
            "FinalizeRehydratedShaderMarkersV003R006R004("
            f"parser=parser, targetMaterialNamesCsv={_quote(target_names_csv)}, "
            f"reportPath={_quote(shader_finalize_report)})",
            "CleanupObsoleteAppearanceMaterialsV003("
            f"editor=unityEditor, removableMaterialNamesCsv={_quote(removable_csv)}, "
            f"reportPath={_quote(cleanup_report)})",
            f"unityEditor.SaveUnity3d({SAVE_ARGS})",
            f'Log("{CLEANUP_PLUGIN_MARKER}")',
        ]
    ) + "\n"
    scripts.append(
        {
            "name": f"{prefix}-cleanup-appearance-v003.sb3.txt",
            "text": cleanup_text,
            "marker": CLEANUP_PLUGIN_MARKER,
            "diagnosticKind": "cleanup",
            "reports": [
                (shader_finalize_report, "PASS_KKLIVE_SHADER_MARKER_FINALIZE_V003_R006_R004"),
                (cleanup_report, "PASS_KKLIVE_APPEARANCE_CLEANUP_V003"),
            ],
            "shaderFinalizeReport": shader_finalize_report,
        }
    )
    sequence += 1

    source_groups: list[dict[str, Any]] = []
    source_group_by_bundle: dict[str, dict[str, Any]] = {}
    for source in audit["sources"]:
        bundle_key = str(Path(source["sourceBundle"]).resolve()).casefold()
        group = source_group_by_bundle.get(bundle_key)
        if group is None:
            group = {"bundle": source["sourceBundle"], "sources": []}
            source_group_by_bundle[bundle_key] = group
            source_groups.append(group)
        group["sources"].append(source)

    for group_index, group in enumerate(source_groups):
        prefix = f"{sequence:02d}"
        source_audit_lines = [
            'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
            f"LoadPlugin({_quote(audit['appearancePlugin'])})",
            f"parser=OpenUnity3d(path={output})",
            "unityEditor=Unity3dEditor(parser=parser)",
            f"sourceParser=OpenUnity3d(path={_quote(group['bundle'])})",
        ]
        source_audit_reports: list[tuple[Path, str]] = []
        for source in group["sources"]:
            source_report = evidence / f"{prefix}-audit-source-{source['sourceId']}-v003.tsv"
            source_audit_lines.append(
                "AuditAppearanceMaterialSemanticPlanV003("
                "parser=parser, sourceParser=sourceParser, "
                f"materialPlanTsv={_quote(plans['materials'][source['sourceId']])}, "
                f"textureOverridesCsv={_quote(_override_csv(source['materials']))}, "
                f"reportPath={_quote(source_report)})"
            )
            source_audit_reports.append(
                (source_report, "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003")
            )
        source_audit_lines.append(f'Log("{SOURCE_AUDIT_PLUGIN_MARKER}")')
        scripts.append(
            {
                "name": f"{prefix}-fresh-audit-source-bundle-{group_index:03d}-v003.sb3.txt",
                "text": "\n".join(source_audit_lines) + "\n",
                "marker": SOURCE_AUDIT_PLUGIN_MARKER,
                "diagnosticKind": "stage",
                "reports": source_audit_reports,
                "freshAuditKind": "sourceBundle",
                "sourceBundle": group["bundle"],
            }
        )
        sequence += 1

    prefix = f"{sequence:02d}"
    renderer_report = evidence / f"{prefix}-audit-renderers-v003.tsv"
    cleanup_audit_report = evidence / f"{prefix}-audit-cleanup-v003.tsv"
    target_audit_lines = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f"LoadPlugin({_quote(audit['appearancePlugin'])})",
        f"parser=OpenUnity3d(path={output})",
        "unityEditor=Unity3dEditor(parser=parser)",
        "AuditAppearanceRendererSemanticPlanV003("
        f"parser=parser, rendererPlanTsv={_quote(plans['renderer'])}, "
        f"reportPath={_quote(renderer_report)})",
        "AuditAppearanceMaterialCleanupV003("
        f"parser=parser, removableMaterialNamesCsv={_quote(removable_csv)}, "
        f"reportPath={_quote(cleanup_audit_report)})",
        f'Log("{TARGET_AUDIT_PLUGIN_MARKER}")',
    ]
    scripts.append(
        {
            "name": f"{prefix}-fresh-audit-target-v003.sb3.txt",
            "text": "\n".join(target_audit_lines) + "\n",
            "marker": TARGET_AUDIT_PLUGIN_MARKER,
            "diagnosticKind": "audit",
            "reports": [
                (renderer_report, "PASS_KKLIVE_APPEARANCE_RENDERER_AUDIT_V003"),
                (cleanup_audit_report, "PASS_KKLIVE_APPEARANCE_CLEANUP_AUDIT_V003"),
            ],
            "freshAuditKind": "target",
        }
    )
    return scripts


def _normalized_lines(output: str) -> list[str]:
    return [line.strip().strip('"').strip() for line in output.splitlines() if line.strip()]


def _is_diagnostic(line: str) -> bool:
    if "调用的目标发生了异常" in line:
        return True
    if not FATAL_DIAGNOSTIC.search(line):
        return False
    if re.search(r"\bunresolved\b\s*(?:=|:)?\s*0\b", line, re.IGNORECASE):
        return False
    return True


def _validate_stage(
    output: str, returncode: int, marker: str, expected_diagnostics: list[str]
) -> None:
    lines = _normalized_lines(output)
    if returncode != 0:
        raise RuntimeError(f"SB3 stage returned non-zero for marker {marker}: {returncode}")
    if lines.count(marker) != 1:
        raise RuntimeError(f"SB3 stage requires one exact marker line: {marker}")
    extra_pass = [line for line in lines if line.startswith("PASS_") and line != marker]
    if extra_pass:
        raise RuntimeError(f"SB3 stage emitted an extra PASS marker: {extra_pass[0]}")
    counts = Counter(lines)
    expected_counts = Counter(expected_diagnostics)
    for expected, required_count in expected_counts.items():
        if counts[expected] != required_count:
            raise RuntimeError(
                "Expected exact diagnostic multiplicity "
                f"{required_count}, found {counts[expected]}: {expected}"
            )
    expected_set = set(expected_counts)
    residual = [line for line in lines if _is_diagnostic(line) and line not in expected_set]
    if residual:
        raise RuntimeError(f"Unclassified SB3 diagnostic: {residual[0]}")


def _require_report_status(report: Path, status: str) -> None:
    if not report.is_file():
        raise RuntimeError(f"Appearance report is missing: {report}")
    lines = [line.strip() for line in report.read_text(encoding="utf-8-sig").splitlines()]
    expected = f"status={status}"
    if lines.count(expected) != 1:
        raise RuntimeError(f"Appearance report requires one exact status line: {report} {expected}")
    if any(line.startswith("status=FAIL_") for line in lines):
        raise RuntimeError(f"Appearance report contains a FAIL status: {report}")


def _require_positive_report_integer(report: Path, key: str) -> int:
    prefix = f"{key}="
    values = [
        line[len(prefix) :]
        for line in report.read_text(encoding="utf-8-sig").splitlines()
        if line.startswith(prefix)
    ]
    if len(values) != 1:
        raise RuntimeError(f"Appearance report requires one {key} metric: {report}")
    try:
        value = int(values[0])
    except ValueError as exc:
        raise RuntimeError(f"Appearance report has invalid {key}: {report}") from exc
    if value <= 0:
        raise RuntimeError(f"Appearance report requires positive {key}: {report}")
    return value


def _require_shader_finalize_metrics(report: Path) -> tuple[int, list[str]]:
    count = _require_positive_report_integer(report, "uniqueShaderClosureCount")
    marker_pattern = re.compile(
        r"^SHADER marker=__kkappearance_shader_v003_r006_([0-9A-F]{64}) "
        r"pathID=-?[1-9][0-9]* restoredLegacyName=<empty> status=PASS$"
    )
    fingerprints = [
        match.group(1)
        for line in report.read_text(encoding="utf-8-sig").splitlines()
        if (match := marker_pattern.fullmatch(line))
    ]
    if len(fingerprints) != count or len(set(fingerprints)) != count:
        raise RuntimeError(
            f"Shader marker fingerprints do not match uniqueShaderClosureCount: {report}"
        )
    return count, sorted(fingerprints)


def run_job(path: Path) -> dict[str, Any]:
    audit = validate_job(path, require_outputs_absent=True)
    output_bundle = Path(audit["outputBundle"])
    evidence = Path(audit["evidenceRoot"])
    output_bundle.parent.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=False)
    shutil.copy2(audit["inputBundle"], output_bundle)
    plans = _write_semantic_plans(audit, evidence)
    scripts = _build_scripts(audit, plans)
    stage_records: list[dict[str, Any]] = []
    for stage in scripts:
        script = evidence / stage["name"]
        log = script.with_suffix("").with_suffix(".log")
        script.write_text(stage["text"], encoding="utf-8")
        completed = subprocess.run([audit["executable"], str(script)], capture_output=True, check=False)
        combined = "\n".join(
            value.decode("utf-8", errors="replace")
            for value in (completed.stdout, completed.stderr)
            if value
        )
        log.write_text(combined, encoding="utf-8")
        _validate_stage(
            combined,
            completed.returncode,
            stage["marker"],
            audit["expectedDiagnostics"][stage["diagnosticKind"]],
        )
        for report, status in stage["reports"]:
            _require_report_status(report, status)
        stage_record = {
            "script": str(script),
            "log": str(log),
            "marker": stage["marker"],
            "reportCount": len(stage["reports"]),
        }
        for key in ("freshAuditKind", "sourceBundle"):
            if key in stage:
                stage_record[key] = stage[key]
        stage_records.append(stage_record)

    if _sha256(Path(audit["inputBundle"])) != audit["inputBundleSha256"]:
        raise RuntimeError("Input bundle changed during exact material closure")
    for source in audit["sources"]:
        if _sha256(Path(source["sourceBundle"])) != source["sourceBundleSha256"]:
            raise RuntimeError(f"Appearance source changed during material closure: {source['sourceId']}")
    shader_finalize_reports = [
        stage["shaderFinalizeReport"]
        for stage in scripts
        if "shaderFinalizeReport" in stage
    ]
    if len(shader_finalize_reports) != 1:
        raise RuntimeError("Exact material closure requires one shader marker finalization report")
    unique_shader_closure_count, shader_closure_fingerprints = _require_shader_finalize_metrics(
        shader_finalize_reports[0]
    )
    source_fresh_audit_process_count = sum(
        1 for stage in scripts if stage.get("freshAuditKind") == "sourceBundle"
    )
    target_fresh_audit_process_count = sum(
        1 for stage in scripts if stage.get("freshAuditKind") == "target"
    )
    if source_fresh_audit_process_count <= 0 or target_fresh_audit_process_count != 1:
        raise RuntimeError("Fresh audit process partition is incomplete")
    two_sided_evidence = _two_sided_evidence_summary(audit)
    result = {
        **audit,
        "status": RESULT_STATUS,
        "outputBundleSha256": _sha256(output_bundle),
        "freshReopenCount": source_fresh_audit_process_count
        + target_fresh_audit_process_count,
        "independentFreshAuditProcessCount": source_fresh_audit_process_count
        + target_fresh_audit_process_count,
        "sourceBundleFreshAuditProcessCount": source_fresh_audit_process_count,
        "targetFreshAuditProcessCount": target_fresh_audit_process_count,
        "allSemanticMaterialFreshAuditsExecuted": True,
        "fingerprintAlgorithm": FINGERPRINT_ALGORITHM,
        "semanticMaterialAuthorityVerified": True,
        "rendererPathKindSubmeshSemanticsVerified": True,
        **two_sided_evidence,
        "sourceAndObsoleteMaterialCleanupVerified": True,
        "uniqueLocalShaderClosureCount": unique_shader_closure_count,
        "localShaderClosureFingerprints": shader_closure_fingerprints,
        "shaderClosureFingerprintDedupVerified": True,
        "inputAuthorityAndP3MaterialHandoffVerified": True,
        "animatorOpenedByAppearancePlugin": False,
        "rendererBundleRegisterForUpdate": False,
        "stages": stage_records,
        "rendererSemanticPlan": str(plans["renderer"]),
        "materialSemanticPlans": {key: str(value) for key, value in plans["materials"].items()},
        "packageAllowed": False,
        "deployAllowed": False,
    }
    result_path = evidence / RESULT_NAME
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply V003 semantic exact material authority without AnimatorEditor."
    )
    parser.add_argument("job", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    result = validate_job(args.job) if args.validate_only else run_job(args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
