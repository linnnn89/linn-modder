from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from state_authority_v010 import (
    validate_default_reuse_state_authority,
    validate_independent_state_authority,
    validate_recorded_default_reuse_state_audit,
    validate_recorded_independent_state_audit,
)
from release_identity_v010 import (
    MANIFEST_PATH as V010_MANIFEST_PATH,
    file_descriptor as _release_file_descriptor,
    verify_release_manifest,
)


P4_JOB_SCHEMA_V1 = "kkchara.kklive.p4-tutorial-job.v1"
P4_JOB_SCHEMA_V2 = "kkchara.kklive.p4-tutorial-job.v2"
P4_JOB_SCHEMA_V3 = "kkchara.kklive.p4-tutorial-job.v3.v010"
P4_JOB_SCHEMA_V4 = "kkchara.kklive.p4-tutorial-job.v4.v010"
P4_JOB_SCHEMA = P4_JOB_SCHEMA_V4
P4_STRUCTURE_SCHEMA_V3 = "kkchara.kklive.p4-structure-authority-result.v3.v010"
P4_STRUCTURE_SCHEMA_V4 = "kkchara.kklive.p4-structure-authority-result.v4.v010"
P4_STRUCTURE_STATUS_V3 = "READY_KKLIVE_P4_V3_CLOSED_STRUCTURE_AUTHORITY_V010"
P4_STRUCTURE_STATUS_V4 = "READY_KKLIVE_P4_V4_CLOSED_STRUCTURE_AUTHORITY_V010"
STRUCTURE_VARIANT_V3 = "DEFAULT_REUSE"
STRUCTURE_VARIANT_V4 = "EXPLICIT_INDEPENDENT"
STATE_POLICY_DEFAULT = "DEFAULT_REUSE_FULL_STATE_UNMODIFIED"
STATE_POLICY_INDEPENDENT = "EXPLICIT_INDEPENDENT_ACCEPTED_P3"
_INDEPENDENT_TOP_LEVEL_FIELDS = {
    "stateRigMapAuditPluginDll",
}
_INDEPENDENT_HASH_FIELDS = {
    "stateRigMapAuditPluginDll",
}
_INDEPENDENT_STATE_CONTRACT_FIELDS = {
    "p3IndependentAcceptance",
}
_R005_RELEASE_FIELDS = {
    "p3R005ReleaseManifest",
    "p3R005ReleaseAttestation",
    "normalSkinAuthority",
    "runtimeRigAuthorityStateField",
}
P3_MATERIAL_HANDOFF_SCHEMA = "kkchara.material-handoff.v1"
P3_MATERIAL_HANDOFF_STATUS = "PASS_P3_MATERIAL_HANDOFF"
P5_JOB_SCHEMA = "kkchara.kklive.p5-tutorial-job.v2"
P5_SB3_SCHEMA_ROUTE_QUARANTINE = (
    "QUARANTINED_P5_SB3_SCHEMA_ONLY_RUNTIME_REHYDRATION: "
    "BuildTutorialBoneImplantsFromSchemaV003 can pass offline PPtr audits while the game restores "
    "BoneImplantProcess.trfSrc/trfDst as null. Use "
    "<OPENKK_ROOT>/tools/KKCharaUnityP5ImplantV001/build_p5_implant.py."
)
PASS_P4_PREFLIGHT = "PASS_KKLIVE_P4_TUTORIAL_JOB_PREFLIGHT"
PASS_P5_PREFLIGHT = "PASS_KKLIVE_P5_TUTORIAL_JOB_PREFLIGHT"
SB3_STAGE_RUNNER_CONTRACT = "kkchara.kklive.sb3-stage-runner.v2"

P4_STAGE_MARKERS = {
    "01_clone_template.sb3.txt": "PASS_P4_TUTORIAL_TEMPLATE_CLONE",
    "02_structure_mesh_textures.sb3.txt": "PASS_P4_TUTORIAL_STRUCTURE_TEXTURES",
    "03_fresh_reopen_texture_probe.sb3.txt": "PASS_P4_TUTORIAL_TEXTURE_FRESH_REOPEN",
    "04_fresh_reopen_materials.sb3.txt": "PASS_P4_TUTORIAL_MATERIALS",
    "05_fresh_reopen_bind_submeshes.sb3.txt": "PASS_P4_TUTORIAL_SUBMESH_BIND",
    "06_fresh_reopen_normals.sb3.txt": "PASS_P4_TUTORIAL_NORMALS_TANGENTS",
    "07_fresh_reopen_p42_lifecycle.sb3.txt": "PASS_P42_TUTORIAL_LIFECYCLE_BIND",
    "08_one_fresh_reopen_audit.sb3.txt": "PASS_P4_TUTORIAL_ONE_FRESH_REOPEN_AUDIT",
}

P5_STAGE_MARKERS = {
    "01_build_implant_only.sb3.txt": "PASS_P5_TUTORIAL_IMPLANT_BUILD",
    "02_fresh_reopen_implant_audit.sb3.txt": "PASS_P5_TUTORIAL_IMPLANT_FRESH",
    "03_build_dynamic.sb3.txt": "PASS_P5_TUTORIAL_DYNAMIC_BUILD",
    "04_one_fresh_reopen_final_audit.sb3.txt": "PASS_P5_TUTORIAL_FINAL_FRESH",
}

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

_SAVE_ARGS = (
    'keepBackup=False, backupExtension=".unit-y3d", background=False, '
    "clearMainAsset=True, pathIDsMode=-1, compressionLevel=2, "
    "compressionBufferSize=262144"
)
_FORBIDDEN_DONOR_TOKENS = ("afu", "qz_", "qds_", "wb_", "gd1", "yja", "yjb", "yjc")
_FORBIDDEN_WARNING_ALLOWLIST_FRAGMENTS = (
    "wrong path",
    "failed to load monobehaviour",
    "no clone method",
    "missing template component",
    "invocation exception",
    "\u8c03\u7528\u7684\u76ee\u6807\u53d1\u751f\u4e86\u5f02\u5e38",
    "transform for bone[",
    "not found",
    "bone lost",
    "unresolved",
    "pathid=0",
    "pathid = 0",
)
_CLOTHES_RENDERER_FIELDS = (
    "rendNormal01",
    "rendNormal02",
    "rendAlpha01",
    "rendAlpha02",
)


def _path(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty path")
    return Path(value).expanduser().resolve()


def _read_json(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return document


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _quote(value: str | Path) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _require_file(path: Path, field: str) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"{field} is missing: {path}")


def _validate_template_target_path(value: Any, field: str) -> str:
    """Validate P4 template routing without assigning it to P3 authority."""
    target = str(value or "").replace("\\", "/").strip("/")
    parts = target.split("/") if target else []
    if (
        not target
        or any(not part or part in {".", ".."} for part in parts)
        or parts[0] != "cf_o_root"
    ):
        raise ValueError(f"{field} must be a normalized frame path below cf_o_root")
    return target


def _validate_p3_material_handoff(
    path: Path,
    expected_hash: str,
    *,
    game_category: str,
    renderers: list[dict[str, Any]],
    source_map_by_target: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Join P4 semantic rows to the fields actually owned by P3 V004.

    P4 ``targetFramePath`` is deliberately absent from this join.  It belongs
    to the template structure and is resolved by the SB3 structure/fresh-open
    stages, while P3 owns renderer/material-slot/semantic identity.
    """
    _require_file(path, "materialContract.p3MaterialHandoff")
    if _sha256(path) != expected_hash:
        raise ValueError("P3 material handoff hash changed")
    handoff = _read_json(path)
    if handoff.get("schema") != P3_MATERIAL_HANDOFF_SCHEMA:
        raise ValueError("P3 material handoff schema is not kkchara.material-handoff.v1")
    if handoff.get("status") != P3_MATERIAL_HANDOFF_STATUS or handoff.get("passed") is not True:
        raise ValueError("P3 material handoff is not a passed V004 authority")
    if handoff.get("gameCategory") != game_category:
        raise ValueError("P3 material handoff gameCategory does not match the P4 slot")
    issues = handoff.get("issues")
    if not isinstance(issues, list) or issues:
        raise ValueError("P3 material handoff contains unresolved issues")

    bindings = handoff.get("bindings")
    material_bindings = handoff.get("materialBindings")
    appearance_authorities = handoff.get("appearanceAuthorities")
    if not isinstance(bindings, list) or not bindings:
        raise ValueError("P3 material handoff bindings must be a non-empty array")
    if not isinstance(material_bindings, list) or not material_bindings:
        raise ValueError("P3 material handoff materialBindings must be a non-empty array")
    if not isinstance(appearance_authorities, list) or not appearance_authorities:
        raise ValueError("P3 material handoff appearanceAuthorities must be a non-empty array")
    if int(handoff.get("materialBindingCount", -1)) != len(bindings):
        raise ValueError("P3 material handoff materialBindingCount does not match bindings")

    by_semantic: dict[str, dict[str, Any]] = {}
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict):
            raise ValueError(f"P3 material handoff bindings[{index}] must be an object")
        semantic_id = str(binding.get("semanticMaterialId", ""))
        renderer_id = str(binding.get("renderer", ""))
        material_name = str(binding.get("material", ""))
        slot_index = binding.get("slotIndex")
        if (
            not semantic_id
            or semantic_id in by_semantic
            or not renderer_id
            or not material_name
            or isinstance(slot_index, bool)
            or not isinstance(slot_index, int)
            or slot_index < 0
        ):
            raise ValueError("P3 material handoff bindings require unique semantic/renderer/slot/material authority")
        by_semantic[semantic_id] = binding

    material_binding_keys: set[tuple[str, str, int, str]] = set()
    for index, binding in enumerate(material_bindings):
        if not isinstance(binding, dict):
            raise ValueError(f"P3 material handoff materialBindings[{index}] must be an object")
        slot_index = binding.get("materialSlot")
        if isinstance(slot_index, bool) or not isinstance(slot_index, int):
            raise ValueError("P3 materialBindings.materialSlot must be an integer")
        key = (
            str(binding.get("semanticMaterialId", "")),
            str(binding.get("object", "")),
            slot_index,
            str(binding.get("material", "")),
        )
        if not all((key[0], key[1], key[3])) or key in material_binding_keys:
            raise ValueError("P3 materialBindings contain an empty or duplicate authority row")
        material_binding_keys.add(key)

    appearance_by_semantic: dict[str, dict[str, Any]] = {}
    for index, authority in enumerate(appearance_authorities):
        if not isinstance(authority, dict):
            raise ValueError(f"P3 material handoff appearanceAuthorities[{index}] must be an object")
        semantic_id = str(authority.get("semanticMaterialId", ""))
        if not semantic_id or semantic_id in appearance_by_semantic:
            raise ValueError("P3 appearanceAuthorities require unique semanticMaterialId values")
        appearance_by_semantic[semantic_id] = authority

    required_semantics: set[str] = set()
    renderer_ids: set[str] = set()
    appearance_fields = (
        "sourceBundleSha256",
        "sourceMaterialName",
        "sourceMaterialPathId",
        "nonTextureAppearanceFingerprint",
        "fullAppearanceFingerprint",
        "surfaceIntent",
        "cullAuthority",
        "textureMode",
    )
    for renderer in renderers:
        for row in renderer["submeshMaterials"]:
            semantic_id = str(row.get("semanticMaterialId", ""))
            binding = by_semantic.get(semantic_id)
            authority = appearance_by_semantic.get(semantic_id)
            if binding is None or authority is None:
                raise ValueError(f"P3 material handoff lacks semantic authority: {semantic_id}")
            if int(binding["slotIndex"]) != int(row["submesh"]):
                raise ValueError(f"P3 material handoff slotIndex mismatch for semantic: {semantic_id}")
            renderer_id = str(binding["renderer"])
            renderer_ids.add(renderer_id)
            expected_material_binding = (
                semantic_id,
                renderer_id,
                int(binding["slotIndex"]),
                str(binding["material"]),
            )
            if expected_material_binding not in material_binding_keys:
                raise ValueError(f"P3 materialBindings disagree with bindings for semantic: {semantic_id}")
            p4_authority = source_map_by_target[str(row["materialName"])]
            if str(authority.get("targetMaterialName", "")) != str(row["materialName"]):
                raise ValueError(f"P3 target material name mismatch for semantic: {semantic_id}")
            for semantic_field in ("surfaceIntent", "cullAuthority"):
                if binding.get(semantic_field) != p4_authority.get(semantic_field):
                    raise ValueError(
                        f"P3/P4 semantic binding mismatch for {semantic_id}: {semantic_field}"
                    )
            if Path(str(authority.get("sourceBundle", ""))).resolve() != Path(
                str(p4_authority.get("sourceBundle", ""))
            ).resolve():
                raise ValueError(f"P3/P4 appearance source bundle mismatch for semantic: {semantic_id}")
            for appearance_field in appearance_fields:
                left = authority.get(appearance_field)
                right = p4_authority.get(appearance_field)
                if appearance_field.endswith("Sha256") or appearance_field.endswith("Fingerprint"):
                    left = str(left or "").upper()
                    right = str(right or "").upper()
                if left != right:
                    raise ValueError(
                        f"P3/P4 appearance authority mismatch for {semantic_id}: {appearance_field}"
                    )
            required_semantics.add(semantic_id)

    return {
        "schema": handoff["schema"],
        "status": handoff["status"],
        "gameCategory": handoff["gameCategory"],
        "semanticMaterialCount": len(required_semantics),
        "rendererAuthorities": sorted(renderer_ids),
        "targetFramePathAuthority": "P4_TEMPLATE_STRUCTURE_NOT_P3_MATERIAL_HANDOFF",
    }


def _require_new_root(path: Path) -> None:
    if path.exists():
        raise FileExistsError(f"outputRoot already exists; use a new version: {path}")
    raw = str(path)
    if " " in raw or any(ord(char) > 127 for char in raw):
        raise ValueError("outputRoot must be ASCII and contain no spaces")


def _check_hashes(document: dict[str, Any], paths: dict[str, Path]) -> None:
    hashes = document.get("sha256")
    if not isinstance(hashes, dict):
        raise ValueError("sha256 must be an object")
    for field, path in paths.items():
        expected = str(hashes.get(field, "")).upper()
        if not re.fullmatch(r"[0-9A-F]{64}", expected):
            raise ValueError(f"sha256.{field} must be a 64-character SHA256")
        actual = _sha256(path)
        if actual != expected:
            raise ValueError(f"sha256 mismatch for {field}: expected={expected} actual={actual}")


def _closed_input_descriptor(role: str, path_value: Any, hash_value: Any) -> dict[str, Any]:
    path = _path(path_value, role)
    _require_file(path, role)
    expected = str(hash_value or "")
    if not re.fullmatch(r"[0-9A-F]{64}", expected):
        raise ValueError(f"{role} must use uppercase SHA256")
    actual = _sha256(path)
    if actual != expected:
        raise ValueError(f"{role} source bytes changed")
    return {
        "role": role,
        "path": str(path),
        "sha256": actual,
        "bytes": path.stat().st_size,
    }


def _collect_p4_source_input_closure(document: dict[str, Any]) -> list[dict[str, Any]]:
    """Enumerate every file-bearing P4 input with an exact role and byte pin."""

    hashes = document.get("sha256")
    if not isinstance(hashes, dict):
        raise ValueError("sha256 must be an object")
    rows: list[dict[str, Any]] = []
    fixed_fields = [
        "sb3UtilityScriptExe",
        "tutorialSourcePluginDll",
        "templateClonePluginDll",
        "lifecyclePluginDll",
        "donorBundle",
        "emptyTemplate",
        "lifecyclePlanTsv",
    ]
    if document.get("schema") == P4_JOB_SCHEMA_V4:
        fixed_fields.append("stateRigMapAuditPluginDll")
    for field in fixed_fields:
        rows.append(_closed_input_descriptor(f"job.{field}", document.get(field), hashes.get(field)))
    fbx_inputs = document.get("fbxInputs")
    if not isinstance(fbx_inputs, list) or not fbx_inputs:
        raise ValueError("fbxInputs must be non-empty for source closure")
    for entry in fbx_inputs:
        if not isinstance(entry, dict):
            raise ValueError("fbxInputs source closure row is invalid")
        rows.append(
            _closed_input_descriptor(
                f"fbxInputs.{entry.get('id')}",
                entry.get("path"),
                entry.get("sha256"),
            )
        )
    slot = document.get("slot")
    state = slot.get("stateRigContract") if isinstance(slot, dict) else None
    if not isinstance(state, dict):
        raise ValueError("stateRigContract is missing from source closure")
    for field in (
        "p3R005ReleaseManifest",
        "p3R005ReleaseAttestation",
        "p3BatchAuthority",
        "p3StateRigAuthority",
        "p3IndependentAcceptance",
        "normalSkinAuthority",
        "halfOffSkinAuthority",
    ):
        descriptor = state.get(field)
        if descriptor is None:
            continue
        if not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256"}:
            raise ValueError(f"stateRigContract.{field} source descriptor is not closed")
        rows.append(
            _closed_input_descriptor(
                f"stateRigContract.{field}",
                descriptor.get("path"),
                descriptor.get("sha256"),
            )
        )
    renderers = slot.get("rendererMappings") if isinstance(slot, dict) else None
    if not isinstance(renderers, list):
        raise ValueError("rendererMappings is missing from source closure")
    for index, renderer in enumerate(renderers):
        skin = renderer.get("skinAuthority") if isinstance(renderer, dict) else None
        if isinstance(skin, dict) and skin.get("weightTransferAuthorityFile") is not None:
            rows.append(
                _closed_input_descriptor(
                    f"rendererMappings.{index}.weightTransferAuthorityFile",
                    skin.get("weightTransferAuthorityFile"),
                    skin.get("weightTransferAuthoritySha256"),
                )
            )
    material = document.get("materialContract")
    if not isinstance(material, dict):
        raise ValueError("materialContract is missing from source closure")
    rows.append(
        _closed_input_descriptor(
            "materialContract.p3MaterialHandoff",
            material.get("p3MaterialHandoff"),
            material.get("p3MaterialHandoffSha256"),
        )
    )
    source_map = material.get("sourceMap")
    if not isinstance(source_map, list):
        raise ValueError("materialContract.sourceMap is missing from source closure")
    for index, row in enumerate(source_map):
        if not isinstance(row, dict):
            raise ValueError("material source closure row is invalid")
        semantic = str(row.get("semanticMaterialId", index))
        rows.append(
            _closed_input_descriptor(
                f"materialContract.sourceMap.{semantic}",
                row.get("sourceBundle"),
                row.get("sourceBundleSha256"),
            )
        )
    roles = [row["role"] for row in rows]
    if len(roles) != len(set(roles)):
        raise ValueError("P4 source input roles are not unique")
    return rows


def _reject_donor_vocabulary(values: list[str], field: str) -> None:
    for value in values:
        leaf = value.replace("\\", "/").rsplit("/", 1)[-1].casefold()
        if any(token in leaf for token in _FORBIDDEN_DONOR_TOKENS):
            raise ValueError(f"{field} contains donor-private vocabulary: {value}")


def _final_renderer_path(renderer: dict[str, Any]) -> str:
    target = str(renderer["targetFramePath"]).strip("/")
    parent = target.rsplit("/", 1)[0] if "/" in target else ""
    name = str(renderer["targetRendererName"])
    return f"{parent}/{name}" if parent else name


def _normalized_p4_contract(document: dict[str, Any]) -> dict[str, Any]:
    schema = document.get("schema")
    slot = document.get("slot")
    if not isinstance(slot, dict):
        raise ValueError("slot must be an object")
    if schema == P4_JOB_SCHEMA_V1:
        expected = document.get("expected") or {}
        fbx_path = document.get("fbx")
        fbx_hash = (document.get("sha256") or {}).get("fbx")
        renderer = {
            "stateField": "rendNormal01",
            "fbxInput": "primary",
            "importedMeshIndex": slot.get("importedMeshIndex"),
            "targetFramePath": slot.get("targetFramePath"),
            "targetRendererName": slot.get("targetRendererName"),
            "expectedSubmeshCount": expected.get("submeshCount"),
            "submeshMaterials": document.get("submeshMaterials"),
        }
        textures = [
            {**texture, "fbxInput": "primary"}
            for texture in (document.get("textures") or [])
        ]
        return {
            "schema": schema,
            "fbxInputs": [
                {"id": "primary", "path": fbx_path, "sha256": fbx_hash}
            ],
            "rigFbxInput": "primary",
            "renderers": [renderer],
            "textures": textures,
        }
    if schema in {P4_JOB_SCHEMA_V2, P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        return {
            "schema": schema,
            "fbxInputs": document.get("fbxInputs"),
            "rigFbxInput": slot.get("rigFbxInput"),
            "renderers": slot.get("rendererMappings"),
            "textures": document.get("textures"),
        }
    raise ValueError(f"Unsupported P4 tutorial schema: {schema!r}")


def _read_lifecycle_rows(path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    header = "assetId\tassetKind\townerPath\tcomponentClass\tfieldName\tmode\trendererPaths"
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not raw.strip() or raw.startswith("#"):
            continue
        if raw == header:
            continue
        columns = raw.split("\t")
        if len(columns) != 7:
            raise ValueError(f"lifecyclePlanTsv line {number} must have seven columns")
        rows.append(dict(zip(header.split("\t"), columns)))
    return rows


def _validate_v2_lifecycle_plan(
    path: Path, slot: dict[str, Any], renderers: list[dict[str, Any]]
) -> None:
    rows = [
        row
        for row in _read_lifecycle_rows(path)
        if row["ownerPath"] == str(slot["templateRootName"])
        and row["componentClass"] == "ChaClothesComponent"
    ]
    by_field: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_field.setdefault(row["fieldName"], []).append(row)
    if set(by_field) != set(_CLOTHES_RENDERER_FIELDS):
        raise ValueError(
            "V2 CLOTHES lifecycle plan must cover rendNormal01/rendNormal02/rendAlpha01/rendAlpha02 exactly"
        )
    for field in _CLOTHES_RENDERER_FIELDS:
        field_rows = by_field[field]
        if len(field_rows) != 1:
            raise ValueError(f"lifecyclePlanTsv requires exactly one {field} row")
        row = field_rows[0]
        expected_paths = [
            _final_renderer_path(renderer)
            for renderer in renderers
            if renderer["stateField"] == field
        ]
        if expected_paths:
            if row["mode"] != "SET" or row["rendererPaths"].split(";") != expected_paths:
                raise ValueError(
                    f"lifecyclePlanTsv {field} must SET the ordered current Renderer paths"
                )
        elif row["mode"] != "CLEAR" or row["rendererPaths"]:
            raise ValueError(f"lifecyclePlanTsv {field} must be CLEAR when no Renderer is declared")


def _validated_allowed_warnings(
    document: dict[str, Any],
    stage_markers: dict[str, str] = P4_STAGE_MARKERS,
    *,
    stage_label: str = "P4",
) -> dict[str, list[dict[str, Any]]]:
    raw = document.get("allowedWarnings")
    if not isinstance(raw, dict):
        raise ValueError("allowedWarnings must be an explicit object (use {} when none are allowed)")
    unknown_stages = sorted(set(raw) - set(stage_markers))
    if unknown_stages:
        raise ValueError(
            f"allowedWarnings contains unknown {stage_label} stage(s): {', '.join(unknown_stages)}"
        )
    result: dict[str, list[dict[str, Any]]] = {}
    for stage, entries in raw.items():
        if not isinstance(entries, list):
            raise ValueError(f"allowedWarnings.{stage} must be an array")
        seen: set[str] = set()
        normalized: list[dict[str, Any]] = []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError(f"allowedWarnings.{stage}[{index}] must be an object")
            exact = entry.get("exact")
            reason = entry.get("reason")
            count = entry.get("count")
            if not isinstance(exact, str) or not exact or exact != exact.strip() or "\n" in exact or "\r" in exact:
                raise ValueError(f"allowedWarnings.{stage}[{index}].exact must be one normalized line")
            if not re.match(r"^warning(?:!|:)\s*", exact, flags=re.IGNORECASE):
                raise ValueError(f"allowedWarnings.{stage}[{index}].exact must be a Warning line")
            folded = exact.casefold()
            if any(fragment in folded for fragment in _FORBIDDEN_WARNING_ALLOWLIST_FRAGMENTS):
                raise ValueError(f"allowedWarnings.{stage}[{index}] attempts to allowlist a fatal condition")
            if re.search(r"\bexception\b", exact, flags=re.IGNORECASE):
                raise ValueError(f"allowedWarnings.{stage}[{index}] attempts to allowlist an exception")
            if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
                raise ValueError(f"allowedWarnings.{stage}[{index}].count must be a positive integer")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"allowedWarnings.{stage}[{index}].reason must be non-empty")
            if exact in seen:
                raise ValueError(f"allowedWarnings.{stage} contains duplicate exact text: {exact}")
            seen.add(exact)
            normalized.append({"exact": exact, "count": count, "reason": reason.strip()})
        result[stage] = normalized
    return result


def _p4_paths(document: dict[str, Any]) -> dict[str, Path]:
    root = _path(document.get("outputRoot"), "outputRoot")
    stem = str(document.get("outputStem", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", stem):
        raise ValueError("outputStem must be non-empty ASCII without spaces")
    category = str(document["slot"]["gameCategory"])
    bundle = root / "abdata" / "chara" / category
    scripts = root / "automation"
    reports = root / "reports"
    logs = root / "logs"
    return {
        "root": root,
        "bundle": bundle,
        "scripts": scripts,
        "reports": reports,
        "logs": logs,
        "stage01": bundle / f"{stem}_01_template.unity3d",
        "stage02": bundle / f"{stem}_02_structure_textures.unity3d",
        "stage03": bundle / f"{stem}_03_materials.unity3d",
        "stage04": bundle / f"{stem}_04_material_bound.unity3d",
        "stage05": bundle / f"{stem}_05_normals.unity3d",
        "final": bundle / f"{stem}_06_p42_lifecycle_final.unity3d",
    }


def _validate_structure_variant_job(document: dict[str, Any], contract: dict[str, Any]) -> dict[str, str]:
    """Close the job schema to exactly one state-policy/result ABI."""

    schema = contract["schema"]
    if schema not in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        return {"structureVariant": "LEGACY", "statePolicy": "LEGACY"}
    slot = document.get("slot")
    state = slot.get("stateRigContract") if isinstance(slot, dict) else None
    if not isinstance(state, dict):
        raise ValueError("slot.stateRigContract is required")
    policy = state.get("halfOffWeightPolicy")
    hashes = document.get("sha256")
    if not isinstance(hashes, dict):
        raise ValueError("sha256 must be an object")
    if schema == P4_JOB_SCHEMA_V3:
        if policy != STATE_POLICY_DEFAULT:
            raise ValueError("P4 V3 is closed to DEFAULT_REUSE_FULL_STATE_UNMODIFIED")
        forbidden_top = sorted(_INDEPENDENT_TOP_LEVEL_FIELDS & set(document))
        forbidden_hash = sorted(_INDEPENDENT_HASH_FIELDS & set(hashes))
        forbidden_state = sorted(_INDEPENDENT_STATE_CONTRACT_FIELDS & set(state))
        if forbidden_top or forbidden_hash or forbidden_state or "independentStateAuthorityAudit" in document:
            raise ValueError(
                "P4 V3 DEFAULT_REUSE forbids independent-only job fields/audit: "
                f"top={forbidden_top}, sha256={forbidden_hash}, state={forbidden_state}"
            )
        missing_common = sorted(_R005_RELEASE_FIELDS - set(state))
        half_rows = [
            row
            for row in slot.get("rendererMappings", [])
            if isinstance(row, dict) and row.get("stateField") == "rendNormal02"
        ]
        required_state = {"p3BatchAuthority", "p3StateRigAuthority", "halfOffSkinAuthority", "stateGroupId"}
        if half_rows:
            missing_route = sorted(required_state - set(state))
            if state.get("singleStateAuthorityMode") is not None:
                raise ValueError("P4 V3 multi-state DEFAULT_REUSE cannot claim single-state authority")
        else:
            missing_route = [] if state.get("singleStateAuthorityMode") == "R005_NORMAL_SKIN_AUTHORITY_EXACT" else ["singleStateAuthorityMode"]
            unexpected = sorted(required_state & set(state))
            if unexpected:
                raise ValueError(f"P4 V3 single-state closure contains multi-state fields: {unexpected}")
        if missing_common or missing_route:
            raise ValueError(f"P4 V3 DEFAULT_REUSE lacks R005 authority closure: common={missing_common}, route={missing_route}")
        descriptor_fields = set(_R005_RELEASE_FIELDS) - {"runtimeRigAuthorityStateField"}
        if half_rows:
            descriptor_fields |= {"p3BatchAuthority", "p3StateRigAuthority", "halfOffSkinAuthority"}
        for field in sorted(descriptor_fields):
            descriptor = state.get(field)
            if not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256"}:
                raise ValueError(f"stateRigContract.{field} must be one closed path+sha256 descriptor")
            if not str(descriptor.get("path", "")).strip() or not re.fullmatch(r"[0-9A-F]{64}", str(descriptor.get("sha256", ""))):
                raise ValueError(f"stateRigContract.{field} descriptor is invalid")
        return {"structureVariant": STRUCTURE_VARIANT_V3, "statePolicy": STATE_POLICY_DEFAULT}
    if policy != STATE_POLICY_INDEPENDENT:
        raise ValueError("P4 V4 is closed to EXPLICIT_INDEPENDENT_ACCEPTED_P3")
    missing_top = sorted(_INDEPENDENT_TOP_LEVEL_FIELDS - set(document))
    missing_hash = sorted(_INDEPENDENT_HASH_FIELDS - set(hashes))
    required_independent = _R005_RELEASE_FIELDS | _INDEPENDENT_STATE_CONTRACT_FIELDS | {
        "p3BatchAuthority",
        "p3StateRigAuthority",
        "halfOffSkinAuthority",
        "stateGroupId",
    }
    missing_state = sorted(required_independent - set(state))
    if missing_top or missing_hash or missing_state:
        raise ValueError(
            "P4 V4 independent route lacks closed authority pins: "
            f"top={missing_top}, sha256={missing_hash}, state={missing_state}"
        )
    for field in (
        "p3R005ReleaseManifest",
        "p3R005ReleaseAttestation",
        "p3BatchAuthority",
        "p3StateRigAuthority",
        "p3IndependentAcceptance",
        "normalSkinAuthority",
        "halfOffSkinAuthority",
    ):
        descriptor = state.get(field)
        if not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256"}:
            raise ValueError(f"stateRigContract.{field} must be one closed path+sha256 descriptor")
        if not str(descriptor.get("path", "")).strip() or not re.fullmatch(
            r"[0-9A-F]{64}", str(descriptor.get("sha256", ""))
        ):
            raise ValueError(f"stateRigContract.{field} descriptor is invalid")
    return {"structureVariant": STRUCTURE_VARIANT_V4, "statePolicy": STATE_POLICY_INDEPENDENT}


def validate_p4_job(
    document: dict[str, Any], *, verify_files: bool = True, require_output_absent: bool = True
) -> dict[str, Any]:
    contract = _normalized_p4_contract(document)
    if document.get("stage") != "P4.1/P4.2":
        raise ValueError("stage must be P4.1/P4.2")
    if document.get("executionPolicy") != "BUILD_NEW_VERSION":
        raise ValueError("executionPolicy must be BUILD_NEW_VERSION")
    if document.get("producer") != "SB3UtilityScript.exe" or document.get("unityProducerAllowed") is not False:
        raise ValueError("Tutorial P4 requires SB3UtilityScript.exe and unityProducerAllowed=false")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P4 job must forbid packaging and deployment")

    variant = _validate_structure_variant_job(document, contract)

    inputs = {
        key: _path(document.get(key), key)
        for key in (
            "sb3UtilityScriptExe",
            "tutorialSourcePluginDll",
            "templateClonePluginDll",
            "lifecyclePluginDll",
            "donorBundle",
            "emptyTemplate",
            "lifecyclePlanTsv",
        )
    }
    if contract["schema"] == P4_JOB_SCHEMA_V4:
        inputs["stateRigMapAuditPluginDll"] = _path(
            document.get("stateRigMapAuditPluginDll"), "stateRigMapAuditPluginDll"
        )
    if contract["schema"] == P4_JOB_SCHEMA_V1:
        inputs["fbx"] = _path(document.get("fbx"), "fbx")
    if inputs["sb3UtilityScriptExe"].name.casefold() != "sb3utilityscript.exe":
        raise ValueError("sb3UtilityScriptExe must point to SB3UtilityScript.exe")
    paths = _p4_paths(document)
    if require_output_absent:
        _require_new_root(paths["root"])

    slot = document["slot"]
    category = str(slot.get("gameCategory", ""))
    if category not in GAME_CATEGORIES or int(slot.get("categoryNo", -1)) != GAME_CATEGORIES[category]:
        raise ValueError("slot gameCategory/categoryNo pair is invalid")
    for field in (
        "templateRootName",
        "donorRigFrameName",
        "templateMaterialName",
    ):
        if not str(slot.get(field, "")).strip():
            raise ValueError(f"slot.{field} must be non-empty")
    if slot.get("donorRigFrameName") != "cf_j_root":
        raise ValueError("Tutorial P4 must replace the template cf_j_root")
    for field in (
        "donorRootComponentIndex",
        "targetRootComponentIndex",
        "importedRigFrameIndex",
        "mainTexSlotIndex",
    ):
        if int(slot.get(field, -1)) < 0:
            raise ValueError(f"slot.{field} must be a non-negative integer")
    donor_renderer_names = slot.get("donorRendererNames")
    if not isinstance(donor_renderer_names, list) or not donor_renderer_names:
        raise ValueError("slot.donorRendererNames must enumerate every donor renderer in removal order")
    if any(not isinstance(name, str) or not name.strip() for name in donor_renderer_names):
        raise ValueError("slot.donorRendererNames entries must be non-empty strings")

    fbx_inputs = contract["fbxInputs"]
    if not isinstance(fbx_inputs, list) or not fbx_inputs:
        raise ValueError("fbxInputs must be a non-empty array")
    fbx_by_id: dict[str, dict[str, Any]] = {}
    fbx_paths: dict[str, Path] = {}
    for index, entry in enumerate(fbx_inputs):
        if not isinstance(entry, dict):
            raise ValueError(f"fbxInputs[{index}] must be an object")
        input_id = str(entry.get("id", "")).strip()
        if not input_id or not re.fullmatch(r"[A-Za-z0-9_.-]+", input_id) or input_id in fbx_by_id:
            raise ValueError("fbxInputs require unique non-empty ASCII ids")
        path = _path(entry.get("path"), f"fbxInputs[{index}].path")
        expected_hash = str(entry.get("sha256", "")).upper()
        if (
            contract["schema"] in {P4_JOB_SCHEMA_V2, P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4} or verify_files
        ) and not re.fullmatch(r"[0-9A-F]{64}", expected_hash):
            raise ValueError(f"fbxInputs[{index}].sha256 must be a 64-character SHA256")
        fbx_by_id[input_id] = entry
        fbx_paths[input_id] = path
    if str(contract["rigFbxInput"]) not in fbx_by_id:
        raise ValueError("slot.rigFbxInput must reference a declared fbxInputs id")

    renderers = contract["renderers"]
    if not isinstance(renderers, list) or not renderers:
        raise ValueError("slot.rendererMappings must be a non-empty array")
    target_names: list[str] = []
    target_paths: list[str] = []
    material_sources: dict[str, str] = {}
    total_submesh_count = 0
    p3_handoff_audit: dict[str, Any] | None = None
    for index, renderer in enumerate(renderers):
        if not isinstance(renderer, dict):
            raise ValueError(f"rendererMappings[{index}] must be an object")
        state_field = str(renderer.get("stateField", ""))
        if state_field not in _CLOTHES_RENDERER_FIELDS:
            raise ValueError(f"rendererMappings[{index}].stateField is invalid")
        if str(renderer.get("fbxInput", "")) not in fbx_by_id:
            raise ValueError(f"rendererMappings[{index}].fbxInput is not declared")
        if int(renderer.get("importedMeshIndex", -1)) < 0:
            raise ValueError(f"rendererMappings[{index}].importedMeshIndex must be non-negative")
        target_path = _validate_template_target_path(
            renderer.get("targetFramePath"), f"rendererMappings[{index}].targetFramePath"
        )
        target_name = str(renderer.get("targetRendererName", "")).strip()
        if not target_name:
            raise ValueError(f"rendererMappings[{index}] requires targetRendererName")
        if target_path in target_paths or target_name in target_names:
            raise ValueError("Renderer target paths and names must be unique")
        if target_name in donor_renderer_names:
            raise ValueError("Current targetRendererName cannot equal a donor renderer name")
        target_paths.append(target_path)
        target_names.append(target_name)
        submesh_count = int(renderer.get("expectedSubmeshCount", 0))
        rows = renderer.get("submeshMaterials")
        if submesh_count <= 0 or not isinstance(rows, list) or len(rows) != submesh_count:
            raise ValueError(
                f"rendererMappings[{index}].submeshMaterials must equal expectedSubmeshCount"
            )
        if [int(row.get("submesh", -1)) for row in rows] != list(range(submesh_count)):
            raise ValueError(f"rendererMappings[{index}] must cover submeshes 0..N-1 in order")
        total_submesh_count += submesh_count
        for row in rows:
            material_name = str(row.get("materialName", ""))
            texture_name = str(row.get("textureAssetName", ""))
            if not material_name or not texture_name:
                raise ValueError("Every submesh material requires materialName and textureAssetName")
            prior = material_sources.setdefault(material_name, texture_name)
            if prior != texture_name:
                raise ValueError(
                    f"Material {material_name} cannot map to different textures across Renderers"
                )
    if not any(renderer["stateField"] == "rendNormal01" for renderer in renderers):
        raise ValueError("CLOTHES requires at least one rendNormal01 Renderer")
    _reject_donor_vocabulary(target_names + list(material_sources) + [str(document.get("outputStem", ""))], "target names")

    animator_policy = str(document.get("animatorPolicy", ""))
    if animator_policy not in {
        "TEMPLATE_EXACT",
        "REQUIRED_FOR_SB3_REVIEW",
        "RUNTIME_NO_ANIMATOR_AFTER_REVIEW",
    }:
        raise ValueError("animatorPolicy is invalid")
    if animator_policy != "TEMPLATE_EXACT":
        raise ValueError(
            "The SB3 tutorial builder can preserve TEMPLATE_EXACT only; real-Animator review or post-review runtime removal requires its dedicated accepted producer"
        )

    textures = contract["textures"]
    if not isinstance(textures, list) or not textures:
        raise ValueError("textures must be a non-empty array")
    texture_names: set[str] = set()
    for index, texture in enumerate(textures):
        if not isinstance(texture, dict):
            raise ValueError(f"textures[{index}] must be an object")
        name = str(texture.get("assetName", ""))
        if (
            not name
            or name in texture_names
            or int(texture.get("importedTextureIndex", -1)) < 0
            or str(texture.get("fbxInput", "")) not in fbx_by_id
        ):
            raise ValueError(
                "textures require unique assetName, declared fbxInput, and non-negative importedTextureIndex"
            )
        texture_names.add(name)
    expected = document.get("expected")
    if not isinstance(expected, dict):
        raise ValueError("expected must be an object")
    template_renderer_count = int(expected.get("templateRendererCount", 0))
    if template_renderer_count <= 0 or template_renderer_count != len(donor_renderer_names):
        raise ValueError(
            "expected.templateRendererCount must be positive and equal slot.donorRendererNames length"
        )
    if contract["schema"] in {P4_JOB_SCHEMA_V2, P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        if int(expected.get("rendererCount", 0)) != len(renderers):
            raise ValueError("expected.rendererCount must equal rendererMappings length")
        if int(expected.get("totalSubmeshCount", 0)) != total_submesh_count:
            raise ValueError("expected.totalSubmeshCount must equal all Renderer submeshes")
    elif int(expected.get("submeshCount", 0)) != total_submesh_count:
        raise ValueError("expected.submeshCount must equal the V1 Renderer submesh count")
    if any(texture_name not in texture_names for texture_name in material_sources.values()):
        raise ValueError("Every submesh material must reference a declared textureAssetName")

    half_off_count = 0
    material_semantic_count = 0
    independent_state_audit: dict[str, Any] | None = None
    default_state_audit: dict[str, Any] | None = None
    if contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        state_contract = slot.get("stateRigContract")
        if not isinstance(state_contract, dict):
            raise ValueError("slot.stateRigContract is required by P4 tutorial v3")
        if state_contract.get("mode") != "ONE_RIG_FROM_REND_NORMAL01":
            raise ValueError("stateRigContract.mode must be ONE_RIG_FROM_REND_NORMAL01")
        if str(state_contract.get("normalRigFbxInput", "")) != str(contract["rigFbxInput"]):
            raise ValueError("stateRigContract.normalRigFbxInput must equal slot.rigFbxInput")
        if state_contract.get("halfOffRigImportAllowed") is not False:
            raise ValueError("stateRigContract must forbid a second half-off rig import")
        half_policy = state_contract.get("halfOffWeightPolicy")
        if half_policy not in {
            "DEFAULT_REUSE_FULL_STATE_UNMODIFIED",
            "EXPLICIT_INDEPENDENT_ACCEPTED_P3",
        }:
            raise ValueError("stateRigContract.halfOffWeightPolicy is invalid")
        normal_renderers = [row for row in renderers if row["stateField"] == "rendNormal01"]
        if not normal_renderers:
            raise ValueError("P4 tutorial v3 requires at least one rendNormal01 authority Renderer")
        normal_by_name = {row["targetRendererName"]: row for row in normal_renderers}
        normal_renderer = normal_renderers[0]
        normal_skin = normal_renderer.get("skinAuthority")
        if not isinstance(normal_skin, dict):
            raise ValueError("rendNormal01 requires skinAuthority")
        for fingerprint in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint"):
            if not re.fullmatch(r"[0-9A-Fa-f]{64}", str(normal_skin.get(fingerprint, ""))):
                raise ValueError(f"rendNormal01 skinAuthority.{fingerprint} must be SHA256")
        for normal_row in normal_renderers:
            row_skin = normal_row.get("skinAuthority")
            if not isinstance(row_skin, dict) or row_skin.get("weightAuthority") != "ACCEPTED_P3_STATE_UNMODIFIED":
                raise ValueError("Every rendNormal01 weightAuthority must be ACCEPTED_P3_STATE_UNMODIFIED")
        for index, renderer in enumerate(renderers):
            state_kind = renderer.get("stateKind")
            expected_kind = "NORMAL" if renderer["stateField"] == "rendNormal01" else (
                "HALF_OFF" if renderer["stateField"] == "rendNormal02" else "ALPHA"
            )
            if state_kind != expected_kind:
                raise ValueError(f"rendererMappings[{index}].stateKind does not match stateField")
            skin = renderer.get("skinAuthority")
            if not isinstance(skin, dict):
                raise ValueError(f"rendererMappings[{index}].skinAuthority is required")
            for fingerprint in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint"):
                if not re.fullmatch(r"[0-9A-Fa-f]{64}", str(skin.get(fingerprint, ""))):
                    raise ValueError(f"rendererMappings[{index}].skinAuthority.{fingerprint} must be SHA256")
            if half_policy == "DEFAULT_REUSE_FULL_STATE_UNMODIFIED":
                if skin["rigRestFingerprint"].upper() != normal_skin["rigRestFingerprint"].upper():
                    raise ValueError("Default-reuse clothing states must share the rendNormal01 rig rest authority")
                if skin["bonePaletteFingerprint"].upper() != normal_skin["bonePaletteFingerprint"].upper():
                    raise ValueError("Default-reuse clothing states must share the rendNormal01 bone palette")
            if renderer["stateField"] == "rendNormal02":
                half_off_count += 1
                if half_policy == "DEFAULT_REUSE_FULL_STATE_UNMODIFIED":
                    if skin.get("weightAuthority") != "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED":
                        raise ValueError("Default half-off states must reuse full-state weights unmodified")
                    source_renderer = normal_by_name.get(str(skin.get("weightSourceRenderer", "")))
                    if source_renderer is None:
                        raise ValueError("Half-off weightSourceRenderer must name a rendNormal01 Renderer")
                    source_skin = source_renderer["skinAuthority"]
                    if skin["positiveWeightFingerprint"].upper() != source_skin["positiveWeightFingerprint"].upper():
                        raise ValueError("Default half-off positive weights must exactly match their rendNormal01 source")
                    transfer_path = _path(skin.get("weightTransferAuthorityFile"), "weightTransferAuthorityFile")
                    transfer_hash = str(skin.get("weightTransferAuthoritySha256", "")).upper()
                    if not re.fullmatch(r"[0-9A-F]{64}", transfer_hash):
                        raise ValueError("weightTransferAuthoritySha256 must be SHA256")
                    if verify_files:
                        _require_file(transfer_path, "weightTransferAuthorityFile")
                        if _sha256(transfer_path) != transfer_hash:
                            raise ValueError("Half-off weight-transfer authority hash changed")
                elif skin.get("weightAuthority") != "EXPLICIT_INDEPENDENT_ACCEPTED_P3":
                    raise ValueError("Independent half-off weights require explicit accepted-P3 authority")

        if half_policy == "EXPLICIT_INDEPENDENT_ACCEPTED_P3":
            if contract["schema"] != P4_JOB_SCHEMA_V4:
                raise ValueError("Explicit independent state authority requires P4 tutorial job v4")
            independent_state_audit = validate_independent_state_authority(
                document,
                verify_files=verify_files,
            )
            if independent_state_audit is None:
                raise ValueError("Explicit independent state authority audit was not produced")
        else:
            default_state_audit = validate_default_reuse_state_authority(
                document,
                verify_files=verify_files,
            )
            if default_state_audit is None:
                raise ValueError("DEFAULT_REUSE file-backed state authority audit was not produced")

        material_contract = document.get("materialContract")
        if not isinstance(material_contract, dict):
            raise ValueError("materialContract is required by P4 tutorial v3")
        if material_contract.get("mode") != "STRUCTURE_PLACEHOLDERS_THEN_EXACT_APPEARANCE_CLOSURE_V003":
            raise ValueError("materialContract.mode must require ExactMaterialClosureV003")
        if material_contract.get("templateMaterialAppearanceIsFinal") is not False:
            raise ValueError("The category template material appearance cannot be final")
        if material_contract.get("appearanceClosureRequiredBeforeP4Acceptance") is not True:
            raise ValueError("Exact appearance closure must be required before P4 acceptance")
        p3_handoff = _path(material_contract.get("p3MaterialHandoff"), "materialContract.p3MaterialHandoff")
        p3_handoff_hash = str(material_contract.get("p3MaterialHandoffSha256", "")).upper()
        if not re.fullmatch(r"[0-9A-F]{64}", p3_handoff_hash):
            raise ValueError("materialContract.p3MaterialHandoffSha256 must be SHA256")
        source_map = material_contract.get("sourceMap")
        if not isinstance(source_map, list) or not source_map:
            raise ValueError("materialContract.sourceMap must be non-empty")
        by_target: dict[str, dict[str, Any]] = {}
        source_pairs: dict[tuple[str, int], tuple[str, str]] = {}
        semantic_ids: set[str] = set()
        for index, row in enumerate(source_map):
            if not isinstance(row, dict):
                raise ValueError(f"materialContract.sourceMap[{index}] must be an object")
            target = str(row.get("targetMaterialName", ""))
            semantic_id = str(row.get("semanticMaterialId", ""))
            if target not in material_sources or target in by_target or not semantic_id or semantic_id in semantic_ids:
                raise ValueError("materialContract requires one unique semantic authority per target material")
            semantic_ids.add(semantic_id)
            source_bundle = _path(row.get("sourceBundle"), "materialContract.sourceMap.sourceBundle")
            source_hash = str(row.get("sourceBundleSha256", "")).upper()
            if not re.fullmatch(r"[0-9A-F]{64}", source_hash):
                raise ValueError("material sourceBundleSha256 must be SHA256")
            if verify_files:
                _require_file(source_bundle, "materialContract.sourceMap.sourceBundle")
                if _sha256(source_bundle) != source_hash:
                    raise ValueError("Material appearance source bundle hash changed")
            source_name = str(row.get("sourceMaterialName", ""))
            source_path_id = row.get("sourceMaterialPathId")
            if not source_name or not isinstance(source_path_id, int) or isinstance(source_path_id, bool) or source_path_id == 0:
                raise ValueError("Every material authority requires source material name and nonzero PathID")
            for fingerprint in ("nonTextureAppearanceFingerprint", "fullAppearanceFingerprint"):
                if not re.fullmatch(r"[0-9A-Fa-f]{64}", str(row.get(fingerprint, ""))):
                    raise ValueError(f"material authority {fingerprint} must be SHA256")
            surface_intent = row.get("surfaceIntent")
            if surface_intent not in {"OPAQUE_SINGLE_SIDED", "OPAQUE_TWO_SIDED", "CUTOUT_TWO_SIDED", "TRANSPARENT_TWO_SIDED"}:
                raise ValueError("material authority surfaceIntent is invalid")
            cull_authority = row.get("cullAuthority")
            cull_property = str(row.get("cullProperty", ""))
            cull_expected = row.get("cullExpectedValue")
            if surface_intent.endswith("TWO_SIDED") and (
                cull_authority != "OFF_OR_EXPLICIT_DOUBLE_SIDED"
                or not cull_property
                or isinstance(cull_expected, bool)
                or not isinstance(cull_expected, (int, float))
            ):
                raise ValueError("Two-sided surface intent requires executable Cull-off/double-sided authority")
            overrides = row.get("textureOverrides", [])
            if not isinstance(overrides, list):
                raise ValueError("material authority textureOverrides must be an array")
            texture_mode = row.get("textureMode")
            if texture_mode not in {"SOURCE_EXACT", "DECLARED_OVERRIDES"}:
                raise ValueError("material authority textureMode is invalid")
            if (texture_mode == "SOURCE_EXACT" and overrides) or (
                texture_mode == "DECLARED_OVERRIDES" and not overrides
            ):
                raise ValueError("material authority textureMode and textureOverrides disagree")
            override_properties: set[str] = set()
            for override in overrides:
                if not isinstance(override, dict):
                    raise ValueError("material authority textureOverrides entries must be objects")
                prop = str(override.get("property", ""))
                texture = str(override.get("targetTextureName", ""))
                if not prop or prop in override_properties or texture not in texture_names:
                    raise ValueError("material authority textureOverrides must use unique properties and declared target textures")
                override_properties.add(prop)
            pair = (str(source_bundle).casefold(), source_path_id)
            equivalence = str(row.get("appearanceEquivalenceGroup", ""))
            if pair in source_pairs:
                prior_semantic, prior_equivalence = source_pairs[pair]
                if not equivalence or equivalence != prior_equivalence:
                    raise ValueError(
                        f"Semantically distinct materials {prior_semantic}/{semantic_id} cannot silently share one appearance source"
                    )
            else:
                source_pairs[pair] = (semantic_id, equivalence)
            by_target[target] = row
        if set(by_target) != set(material_sources):
            raise ValueError("materialContract.sourceMap must cover every target material exactly once")
        for renderer in renderers:
            for row in renderer["submeshMaterials"]:
                semantic_id = str(row.get("semanticMaterialId", ""))
                authority = by_target.get(str(row["materialName"]))
                if authority is None or semantic_id != authority["semanticMaterialId"]:
                    raise ValueError("Every submesh must bind the matching P3 semantic material authority")
                material_semantic_count += 1
        if verify_files:
            p3_handoff_audit = _validate_p3_material_handoff(
                p3_handoff,
                p3_handoff_hash,
                game_category=category,
                renderers=renderers,
                source_map_by_target=by_target,
            )

    normal = document.get("normalApplication")
    if not isinstance(normal, dict) or normal.get("calculateNormals") is not True or normal.get("calculateTangents") is not True:
        raise ValueError("Tutorial P4 requires CalculateNormals and CalculateTangents")
    if float(normal.get("threshold", 0)) != -1.0:
        raise ValueError("Tutorial normal threshold must be -1")

    lifecycle = document.get("lifecycle")
    if not isinstance(lifecycle, dict) or lifecycle.get("mode") not in {
        "CLOTHES",
        "ACCESSORY",
        "HAIR_ACCESSORY",
        "NATIVE_HAIR",
    }:
        raise ValueError("lifecycle.mode is invalid")
    if category.startswith("co_") and lifecycle.get("mode") != "CLOTHES":
        raise ValueError("Native clothing categories require lifecycle.mode=CLOTHES")

    allowed_warnings = _validated_allowed_warnings(document)

    if verify_files:
        for field, path in inputs.items():
            _require_file(path, field)
        _check_hashes(document, inputs)
        for input_id, path in fbx_paths.items():
            _require_file(path, f"fbxInputs.{input_id}")
            actual_hash = _sha256(path)
            expected_hash = str(fbx_by_id[input_id]["sha256"]).upper()
            if actual_hash != expected_hash:
                raise ValueError(
                    f"sha256 mismatch for fbxInputs.{input_id}: expected={expected_hash} actual={actual_hash}"
                )
        if contract["schema"] in {P4_JOB_SCHEMA_V2, P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4} and lifecycle["mode"] == "CLOTHES":
            _validate_v2_lifecycle_plan(inputs["lifecyclePlanTsv"], slot, renderers)
    default_reuse_audit: dict[str, Any] | None = None
    if contract["schema"] == P4_JOB_SCHEMA_V3:
        if default_state_audit is None:
            raise ValueError("P4 V3 lacks a file-backed DEFAULT_REUSE audit")
        default_reuse_audit = {
            **default_state_audit,
            "statePolicy": STATE_POLICY_DEFAULT,
            "halfOffRendererCount": half_off_count,
            "independentStateAuthorityAuditAbsent": independent_state_audit is None,
        }
    p3_r005_closure = (
        independent_state_audit.get("p3R005AuthorityClosure")
        if isinstance(independent_state_audit, dict)
        else default_reuse_audit.get("p3R005AuthorityClosure")
        if isinstance(default_reuse_audit, dict)
        else None
    )
    return {
        "status": PASS_P4_PREFLIGHT,
        "schema": contract["schema"],
        **variant,
        "category": category,
        "rendererCount": len(renderers),
        "fbxInputCount": len(fbx_inputs),
        "submeshCount": total_submesh_count,
        "uniqueMaterialCount": len(material_sources),
        "textureCount": len(textures),
        "templateRendererCount": template_renderer_count,
        "allowedWarningCount": sum(len(entries) for entries in allowed_warnings.values()),
        "templateCloneRequired": True,
        "replaceMeshMerge": True,
        "targetFullMesh": False,
        "lifecycleMode": lifecycle["mode"],
        "animatorPolicy": animator_policy,
        "virtualAnimatorUsedForSerializedEvidence": False,
        "halfOffRendererCount": half_off_count,
        "singleRigForAllStates": contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4},
        "independentStateAuthorityAudit": independent_state_audit,
        "defaultReuseStateAuthorityAudit": default_reuse_audit,
        "p3R005AuthorityClosure": p3_r005_closure,
        "materialSemanticBindingCount": material_semantic_count,
        "p3MaterialHandoffAudit": p3_handoff_audit,
        "targetFramePathAuthority": "P4_TEMPLATE_STRUCTURE_AND_FRESH_REOPEN",
        "exactAppearanceClosureRequired": contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4},
        "templateMaterialAppearanceAcceptedAsFinal": False if contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4} else None,
        "paths": {key: str(value) for key, value in paths.items()},
    }


def validate_p4_job_path(path: Path, **kwargs: Any) -> dict[str, Any]:
    return validate_p4_job(_read_json(path.resolve()), **kwargs)


def make_p4_scripts(document: dict[str, Any]) -> dict[str, str]:
    preflight = validate_p4_job(document, verify_files=False, require_output_absent=False)
    contract = _normalized_p4_contract(document)
    paths = _p4_paths(document)
    slot = document["slot"]
    fbx_inputs = contract["fbxInputs"]
    fbx_index_by_id = {entry["id"]: index for index, entry in enumerate(fbx_inputs)}
    renderers = contract["renderers"]
    textures = contract["textures"]
    unique_materials: list[dict[str, Any]] = []
    material_by_name: dict[str, dict[str, Any]] = {}
    for renderer in renderers:
        for row in renderer["submeshMaterials"]:
            name = str(row["materialName"])
            if name not in material_by_name:
                material_by_name[name] = row
                unique_materials.append(row)
    source_plugin = _quote(_path(document["tutorialSourcePluginDll"], "tutorialSourcePluginDll"))
    clone_plugin = _quote(_path(document["templateClonePluginDll"], "templateClonePluginDll"))
    lifecycle_plugin = _quote(_path(document["lifecyclePluginDll"], "lifecyclePluginDll"))
    lifecycle_plan = _quote(_path(document["lifecyclePlanTsv"], "lifecyclePlanTsv"))
    independent_state_audit = preflight.get("independentStateAuthorityAudit")
    mapped_state_plugin = (
        _quote(_path(document["stateRigMapAuditPluginDll"], "stateRigMapAuditPluginDll"))
        if independent_state_audit is not None
        else None
    )

    def base(*extra: str) -> list[str]:
        return [
            'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
            f"LoadPlugin({clone_plugin})",
            *extra,
        ]

    preload = (
        "PreloadTutorialGameObjectClosureV002("
        "sourceEditor=unityEditor, "
        f"sourceComponentIndex={int(slot['targetRootComponentIndex'])}, "
        f"expectedRootName={_quote(slot['templateRootName'])})"
    )

    scripts: dict[str, list[str]] = {}
    scripts["01_clone_template.sb3.txt"] = base(
        f"donorParser=OpenUnity3d(path={_quote(document['donorBundle'])})",
        "donorEditor=Unity3dEditor(parser=donorParser)",
        f"targetParser=OpenUnity3d(path={_quote(document['emptyTemplate'])})",
        "targetEditor=Unity3dEditor(parser=targetParser)",
        f"CloneTutorialGameObjectClosureV002(sourceEditor=donorEditor, sourceComponentIndex={int(slot['donorRootComponentIndex'])}, targetEditor=targetEditor, expectedRootName={_quote(slot['templateRootName'])})",
        f"targetEditor.SaveUnity3d(path={_quote(paths['stage01'])}, {_SAVE_ARGS})",
        f"freshParser=OpenUnity3d(path={_quote(paths['stage01'])})",
        f"AuditTutorialTemplateCloneByRootNameV002(parser=freshParser, rootName={_quote(slot['templateRootName'])}, requiredRootBehaviourClass=\"ChaClothesComponent\", reportTsv={_quote(paths['reports'] / 'p4_template_clone_fresh.tsv')})",
        'Log("PASS_P4_TUTORIAL_TEMPLATE_CLONE")',
    )

    structure = base(
        'LoadPlugin(PluginDirectory+"SB3UtilityPlugins.dll")',
        'LoadPlugin(PluginDirectory+"SB3UtilityFBX.dll")',
        f"parser=OpenUnity3d(path={_quote(paths['stage01'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(slot['targetRootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
    )
    for index, fbx_input in enumerate(fbx_inputs):
        structure.extend(
            [
                f"fbx{index}=ImportFbx(path={_quote(fbx_input['path'])}, averageNormals=False, negateQuaternionFlips=False, forceTypeSampled=False)",
                f"workspace{index}=ImportedEditor(fbx{index})",
            ]
        )
    for index, renderer_name in enumerate(slot["donorRendererNames"]):
        structure.extend(
            [
                f"donorRenderer{index}=animatorEditor.GetMeshRendererId(name={_quote(renderer_name)})",
                f"animatorEditor.RemoveMeshRenderer(id=donorRenderer{index})",
            ]
        )
    structure.extend(
        [
            f"donorRig=animatorEditor.GetFrameId(name={_quote(slot['donorRigFrameName'])})",
            "animatorEditor.RemoveFrame(id=donorRig)",
            "unityEditor.BeginTransfer()",
            f"animatorEditor.AddFrame(srcFrame=workspace{fbx_index_by_id[contract['rigFbxInput']]}.Frames[{int(slot['importedRigFrameIndex'])}], destParentId=0)",
            "unityEditor.EndTransfer()",
        ]
    )
    for index, renderer in enumerate(renderers):
        workspace_index = fbx_index_by_id[renderer["fbxInput"]]
        structure.extend(
            [
                f"targetFrame{index}=animatorEditor.GetFrameIdByPath(path={_quote(renderer['targetFramePath'])})",
                f"meshId{index}=animatorEditor.ReplaceMeshRenderer(mesh=workspace{workspace_index}.Meshes[{int(renderer['importedMeshIndex'])}], frameId=targetFrame{index}, merge=True, normals=\"Replace\", bones=\"Replace\", targetFullMesh=False)",
                f"animatorEditor.SetFrameName(id=targetFrame{index}, name={_quote(renderer['targetRendererName'])})",
            ]
        )
    for texture in textures:
        workspace_index = fbx_index_by_id[texture["fbxInput"]]
        structure.extend(
            [
                f"SetProperty(obj=workspace{workspace_index}.Imported.TextureList[{int(texture['importedTextureIndex'])}], name=\"Name\", value={_quote(texture['fileName'])})",
                f"animatorEditor.AddTexture(image=workspace{workspace_index}.Imported.TextureList[{int(texture['importedTextureIndex'])}])",
            ]
        )
    structure.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage02'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_TUTORIAL_STRUCTURE_TEXTURES")',
        ]
    )
    scripts["02_structure_mesh_textures.sb3.txt"] = structure

    texture_probe = base(
        f"parser=OpenUnity3d(path={_quote(paths['stage02'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        "unityEditor.GetAssetNames(filter=True)",
    )
    for index, texture in enumerate(textures):
        texture_probe.extend(
            [
                f'Log("TEXTURE_COMPONENT_{index}")',
                f"Log(unityEditor.ComponentIndex(name={_quote(texture['assetName'])}, clsIDname=\"Texture2D\"))",
            ]
        )
    texture_probe.extend(
        [
            'Log("TEMPLATE_MATERIAL_COMPONENT")',
            f"Log(unityEditor.ComponentIndex(name={_quote(slot['templateMaterialName'])}, clsIDname=\"Material\"))",
        ]
    )
    texture_probe.append('Log("PASS_P4_TUTORIAL_TEXTURE_FRESH_REOPEN")')
    scripts["03_fresh_reopen_texture_probe.sb3.txt"] = texture_probe

    materials = base(
        f"parser=OpenUnity3d(path={_quote(paths['stage02'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        "unityEditor.GetAssetNames(filter=True)",
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(slot['targetRootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
        f"templateMaterialComponent=unityEditor.ComponentIndex(name={_quote(slot['templateMaterialName'])}, clsIDname=\"Material\")",
        "templateMaterialAsset=unityEditor.LoadWhenNeeded(componentIndex=templateMaterialComponent)",
        "animatorEditor.AddMaterialToEditor(material=templateMaterialAsset)",
        f"sourceMaterial=animatorEditor.GetMaterialId(name={_quote(slot['templateMaterialName'])})",
    )
    texture_order = {texture["assetName"]: index for index, texture in enumerate(textures)}
    for row in unique_materials:
        token = f"__TEXTURE_EDITOR_INDEX_{texture_order[row['textureAssetName']]}__"
        materials.extend(
            [
                "animatorEditor.CopyMaterial(id=sourceMaterial)",
                f"copyId=animatorEditor.GetMaterialId(name={_quote(slot['templateMaterialName'] + '_Copy')})",
                f"animatorEditor.SetMaterialName(id=copyId, name={_quote(row['materialName'])})",
                f"animatorEditor.SetMaterialTexture(id=copyId, index={int(slot['mainTexSlotIndex'])}, editor=unityEditor, texIndex={token})",
            ]
        )
    materials.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage03'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_TUTORIAL_MATERIALS")',
        ]
    )
    scripts["04_fresh_reopen_materials.sb3.template.txt"] = materials

    bind = base(
        f"parser=OpenUnity3d(path={_quote(paths['stage03'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        "unityEditor.GetAssetNames(filter=True)",
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(slot['targetRootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
    )
    for row in unique_materials:
        bind.extend(
            [
                f"materialComponent=unityEditor.ComponentIndex(name={_quote(row['materialName'])}, clsIDname=\"Material\")",
                "materialAsset=unityEditor.LoadWhenNeeded(componentIndex=materialComponent)",
                "animatorEditor.AddMaterialToEditor(material=materialAsset)",
            ]
        )
    for renderer_index, renderer in enumerate(renderers):
        bind.append(
            f"meshId{renderer_index}=animatorEditor.GetMeshRendererId(name={_quote(renderer['targetRendererName'])})"
        )
        for row in renderer["submeshMaterials"]:
            bind.extend(
                [
                    f"materialId=animatorEditor.GetMaterialId(name={_quote(row['materialName'])})",
                    f"animatorEditor.SetSubMeshMaterial(meshId=meshId{renderer_index}, subMeshId={int(row['submesh'])}, material=materialId)",
                ]
            )
    bind.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage04'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_TUTORIAL_SUBMESH_BIND")',
        ]
    )
    scripts["05_fresh_reopen_bind_submeshes.sb3.txt"] = bind

    normals = base(
        f"parser=OpenUnity3d(path={_quote(paths['stage04'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(slot['targetRootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
    )
    for renderer_index, renderer in enumerate(renderers):
        normals.extend(
            [
                f"meshId{renderer_index}=animatorEditor.GetMeshRendererId(name={_quote(renderer['targetRendererName'])})",
                f"animatorEditor.CalculateNormals(id=meshId{renderer_index}, threshold=-1)",
                f"animatorEditor.CalculateTangents(id=meshId{renderer_index})",
            ]
        )
    normals.extend(
        [
            f"unityEditor.SaveUnity3d(path={_quote(paths['stage05'])}, {_SAVE_ARGS})",
            'Log("PASS_P4_TUTORIAL_NORMALS_TANGENTS")',
        ]
    )
    scripts["06_fresh_reopen_normals.sb3.txt"] = normals

    lifecycle_report = paths["reports"] / "p42_lifecycle_presave.tsv"
    scripts["07_fresh_reopen_p42_lifecycle.sb3.txt"] = base(
        f"LoadPlugin({lifecycle_plugin})",
        f"parser=OpenUnity3d(path={_quote(paths['stage05'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"BindTutorialP42LifecycleByRootNameV002(parser=parser, rootName={_quote(slot['templateRootName'])}, planTsv={lifecycle_plan}, reportTsv={_quote(lifecycle_report)})",
        f"unityEditor.SaveUnity3d(path={_quote(paths['final'])}, {_SAVE_ARGS})",
        'Log("PASS_P42_TUTORIAL_LIFECYCLE_BIND")',
    )

    lifecycle_audit = paths["reports"] / "p42_lifecycle_fresh.tsv"
    final_audit = base(
        f"LoadPlugin({source_plugin})",
        f"LoadPlugin({lifecycle_plugin})",
        *([f"LoadPlugin({mapped_state_plugin})"] if mapped_state_plugin is not None else []),
        f"parser=OpenUnity3d(path={_quote(paths['final'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"AuditTutorialP42LifecycleByRootNameV002(parser=parser, rootName={_quote(slot['templateRootName'])}, planTsv={lifecycle_plan}, reportTsv={_quote(lifecycle_audit)})",
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(slot['targetRootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
    )
    final_audit.extend(
        [
            'Log("FINAL_EDITOR_MATERIAL_COUNT")',
            "Log(animatorEditor.Materials.Count)",
        ]
    )
    for index, row in enumerate(unique_materials):
        final_audit.extend(
            [
                f"materialId{index}=animatorEditor.GetMaterialId(name={_quote(row['materialName'])})",
                f'Log("FINAL_MATERIAL_ID_{index}")',
                f"Log(materialId{index})",
                f'Log("FINAL_MATERIAL_NAME_{index}")',
                f"Log(animatorEditor.Materials[materialId{index}].m_Name)",
                f'Log("FINAL_MATERIAL_TEXTURE_{index}")',
                f"Log(animatorEditor.Materials[materialId{index}].m_SavedProperties.m_TexEnvs[{int(slot['mainTexSlotIndex'])}].Value.m_Texture.instance.m_Name)",
            ]
        )
    for renderer_index, renderer in enumerate(renderers):
        normal_report = paths["reports"] / f"p4_normals_fresh_{renderer_index:02d}.tsv"
        final_audit.extend(
            [
                f"meshId{renderer_index}=animatorEditor.GetMeshRendererId(name={_quote(renderer['targetRendererName'])})",
                f'Log("FINAL_RENDERER_{renderer_index}_MATERIAL_COUNT")',
                f"Log(animatorEditor.Meshes[meshId{renderer_index}].m_Materials.Count)",
            ]
        )
        for row in renderer["submeshMaterials"]:
            submesh = int(row["submesh"])
            final_audit.extend(
                [
                    f'Log("FINAL_RENDERER_{renderer_index}_SUBMESH_MATERIAL_{submesh}")',
                    f"Log(animatorEditor.Meshes[meshId{renderer_index}].m_Materials[{submesh}].instance.m_Name)",
                ]
            )
        final_audit.append(
            f"AuditTutorialMeshNormalsV001(editor=animatorEditor, rendererName={_quote(renderer['targetRendererName'])}, reportTsv={_quote(normal_report)})"
        )
    if independent_state_audit is not None:
        normal_renderer = next(row for row in renderers if row["stateField"] == "rendNormal01")
        half_renderer = next(row for row in renderers if row["stateField"] == "rendNormal02")
        mapping_csv = ",".join(str(value) for value in independent_state_audit["halfToNormalPaletteIndexMap"])
        mapped_report = paths["reports"] / "p4_mapped_half_runtime_rig_fresh.tsv"
        final_audit.append(
            "AuditMappedHalfRendererPaletteV001("
            f"parser=parser, rootName={_quote(slot['templateRootName'])}, "
            f"normalRendererPath={_quote(_final_renderer_path(normal_renderer))}, "
            f"halfRendererPath={_quote(_final_renderer_path(half_renderer))}, "
            f"halfToNormalMapCsv={_quote(mapping_csv)}, reportTsv={_quote(mapped_report)})"
        )
    final_audit.append('Log("PASS_P4_TUTORIAL_ONE_FRESH_REOPEN_AUDIT")')
    scripts["08_one_fresh_reopen_audit.sb3.txt"] = final_audit
    return {name: "\n".join(lines) + "\n" for name, lines in scripts.items()}


def prepare_p4_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p4_job(document, verify_files=True, require_output_absent=True)
    paths = _p4_paths(document)
    for key in ("scripts", "reports", "logs", "bundle"):
        paths[key].mkdir(parents=True, exist_ok=False)
    scripts = make_p4_scripts(document)
    for name, content in scripts.items():
        (paths["scripts"] / name).write_text(content, encoding="utf-8")
    manifest = paths["root"] / "prepared-p4-tutorial-job.json"
    manifest.write_text(json.dumps({"job": str(path.resolve()), "audit": audit}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**audit, "status": "PASS_KKLIVE_P4_TUTORIAL_SCRIPTS_PREPARED", "scriptCount": len(scripts), "manifest": str(manifest)}


def _normalized_output_lines(output: str) -> list[str]:
    return [line.strip().strip('"').strip() for line in output.splitlines()]


def _fatal_sb3_output_line(lines: list[str]) -> str | None:
    mono_recovery_proven = any(
        line in {
            "TEMPLATE_CLONE_V002_FRESH_REOPEN_AUDIT_OK",
        }
        or line.startswith("TEMPLATE_CLONE_V002_PRELOAD_PASS ")
        for line in lines
    )
    fatal_fragments = (
        "wrong path",
        "failed to load monobehaviour",
        "no clone method",
        "missing template component",
        "调用的目标发生了异常",
    )
    for line in lines:
        folded = line.casefold()
        if not line:
            continue
        if re.match(r"^warning(?:!|:)\s*", line, flags=re.IGNORECASE):
            return line
        if "failed to load monobehaviour" in folded and mono_recovery_proven:
            continue
        if any(fragment in folded for fragment in fatal_fragments):
            return line
        if re.search(r"\bexception\b", line, flags=re.IGNORECASE):
            return line
        if "transform for bone[" in folded and "not found" in folded:
            return line
        if re.search(r"\bbone\b.*\blost\b", line, flags=re.IGNORECASE):
            return line
        if "unresolved" in folded and not re.search(
            r"\bunresolved\b\s*(?:=|:)?\s*0\b", line, flags=re.IGNORECASE
        ):
            return line
    return None


def _validate_sb3_stage_output(
    output: str,
    returncode: int,
    expected_marker: str,
    allowed_warnings: list[dict[str, Any]] | None = None,
) -> None:
    if returncode != 0:
        raise RuntimeError(f"SB3UtilityScript returned non-zero exit code {returncode}")
    lines = _normalized_output_lines(output)
    accepted_warning_lines: set[str] = set()
    for entry in allowed_warnings or []:
        exact = str(entry["exact"])
        expected_count = int(entry["count"])
        actual_count = lines.count(exact)
        if actual_count != expected_count:
            raise RuntimeError(
                f"Allowed warning count mismatch for {exact!r}: expected={expected_count} actual={actual_count}"
            )
        accepted_warning_lines.add(exact)
    unclassified_lines = [line for line in lines if line not in accepted_warning_lines]
    fatal_line = _fatal_sb3_output_line(unclassified_lines)
    if fatal_line is not None:
        raise RuntimeError(f"SB3UtilityScript emitted fatal or unclassified warning: {fatal_line}")
    pass_lines = [line for line in lines if line.startswith("PASS_")]
    marker_count = pass_lines.count(expected_marker)
    unexpected = [line for line in pass_lines if line != expected_marker]
    if marker_count != 1:
        raise RuntimeError(
            f"Expected exactly one exact stage marker {expected_marker}, found {marker_count}"
        )
    if unexpected:
        raise RuntimeError(f"Unexpected PASS marker(s): {', '.join(unexpected)}")


def _run_script(
    executable: Path,
    script: Path,
    log_dir: Path,
    expected_marker: str,
    allowed_warnings: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], str]:
    result = subprocess.run(
        [str(executable), str(script)],
        cwd=str(executable.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    output = result.stdout.decode("mbcs", errors="replace")
    log = log_dir / f"{script.stem}.log"
    log.write_text(output, encoding="utf-8")
    try:
        _validate_sb3_stage_output(
            output, result.returncode, expected_marker, allowed_warnings=allowed_warnings
        )
    except RuntimeError as error:
        raise RuntimeError(f"SB3 tutorial stage failed: {script}; {error}; see {log}") from error
    return {
        "script": str(script),
        "log": str(log),
        "returnCode": result.returncode,
        "expectedMarker": expected_marker,
        "runnerContract": SB3_STAGE_RUNNER_CONTRACT,
        "acceptedWarnings": allowed_warnings or [],
    }, output


def _run_scripts(
    executable: Path,
    script_dir: Path,
    log_dir: Path,
    stage_markers: dict[str, str],
) -> list[dict[str, Any]]:
    scripts = sorted(script_dir.glob("*.sb3.txt"))
    actual_names = {script.name for script in scripts}
    expected_names = set(stage_markers)
    unknown = sorted(actual_names - expected_names)
    missing = sorted(expected_names - actual_names)
    if unknown:
        raise RuntimeError(f"Unknown SB3 tutorial stage script(s): {', '.join(unknown)}")
    if missing:
        raise RuntimeError(f"Missing SB3 tutorial stage script(s): {', '.join(missing)}")
    return [
        _run_script(executable, script, log_dir, stage_markers[script.name])[0]
        for script in scripts
    ]


def _logged_value(output: str, label: str) -> str:
    lines = [line.strip().strip('"') for line in output.splitlines()]
    matches = [index for index, line in enumerate(lines) if line == label]
    if len(matches) != 1:
        raise RuntimeError(f"SB3 output requires exactly one label {label}, found {len(matches)}")
    index = matches[0]
    if index + 1 >= len(lines):
        raise RuntimeError(f"SB3 output label has no value: {label}")
    return lines[index + 1]


_P4_JOB_AUDIT_FIELDS = {
    "structureVariant",
    "statePolicy",
    "category",
    "rendererCount",
    "fbxInputCount",
    "submeshCount",
    "uniqueMaterialCount",
    "textureCount",
    "templateRendererCount",
    "allowedWarningCount",
    "templateCloneRequired",
    "replaceMeshMerge",
    "targetFullMesh",
    "lifecycleMode",
    "animatorPolicy",
    "virtualAnimatorUsedForSerializedEvidence",
    "halfOffRendererCount",
    "singleRigForAllStates",
    "independentStateAuthorityAudit",
    "defaultReuseStateAuthorityAudit",
    "p3R005AuthorityClosure",
    "materialSemanticBindingCount",
    "p3MaterialHandoffAudit",
    "targetFramePathAuthority",
    "exactAppearanceClosureRequired",
    "templateMaterialAppearanceAcceptedAsFinal",
    "paths",
}
_P4_RECEIPT_FIELDS = _P4_JOB_AUDIT_FIELDS | {
    "schema",
    "status",
    "resultMarker",
    "finalBundle",
    "finalBundleSha256",
    "finalBundleBytes",
    "finalMaterialClosureVerified",
    "p5Allowed",
    "requiresExactMaterialClosure",
    "stages",
    "packageAllowed",
    "deployAllowed",
    "p4JobAuthority",
    "toolReleaseManifest",
    "toolEntry",
    "sourceInputClosure",
}


def _validate_closed_file_descriptor(
    value: Any,
    label: str,
    *,
    verify_files: bool,
    expected_path: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256", "bytes"}:
        raise ValueError(f"{label} must be one closed path+sha256+bytes descriptor")
    raw_path = str(value.get("path", ""))
    path = _path(raw_path, f"{label}.path")
    if raw_path != str(path):
        raise ValueError(f"{label}.path must be canonical without aliases")
    if expected_path is not None and path != expected_path.resolve():
        raise ValueError(f"{label}.path points to another authority")
    digest = str(value.get("sha256", ""))
    if not re.fullmatch(r"[0-9A-F]{64}", digest):
        raise ValueError(f"{label}.sha256 must be uppercase SHA256")
    if type(value.get("bytes")) is not int or int(value["bytes"]) < 0:
        raise ValueError(f"{label}.bytes is invalid")
    if verify_files:
        _require_file(path, label)
        if _sha256(path) != digest or path.stat().st_size != value["bytes"]:
            raise ValueError(f"{label} bytes changed")
    return path, value


def _write_p4_structure_authority_result(
    result_path: Path,
    schema: str,
    payload: dict[str, Any],
    *,
    job_path: Path,
    job_document: dict[str, Any],
) -> dict[str, str]:
    if result_path.exists():
        raise FileExistsError(f"P4 structure authority result already exists: {result_path}")
    final_bundle = _path(payload.get("finalBundle"), "finalBundle")
    if not final_bundle.is_file():
        raise FileNotFoundError(f"P4 structure authority final bundle is missing: {final_bundle}")
    if payload.get("finalMaterialClosureVerified") is not False:
        raise ValueError("P4 v3 structure authority must keep exact material closure pending")
    release = verify_release_manifest(V010_MANIFEST_PATH)
    document = {
        **payload,
        "schema": schema,
        "finalBundle": str(final_bundle),
        "finalBundleSha256": _sha256(final_bundle),
        "finalBundleBytes": final_bundle.stat().st_size,
        "p4JobAuthority": _release_file_descriptor(job_path.resolve()),
        "toolReleaseManifest": release["manifest"],
        "toolEntry": release["entry"],
        "sourceInputClosure": _collect_p4_source_input_closure(job_document),
        "packageAllowed": False,
        "deployAllowed": False,
    }
    validate_p4_structure_authority_result(document, verify_files=True)
    result_path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "authorityResult": str(result_path),
        "authorityResultSha256": _sha256(result_path),
    }


def validate_p4_structure_authority_result(
    document: dict[str, Any], *, verify_files: bool = True
) -> dict[str, Any]:
    """Reopen a closed V010 result and re-prove tool, job, source, and bundle authority."""

    if set(document) != _P4_RECEIPT_FIELDS:
        missing = sorted(_P4_RECEIPT_FIELDS - set(document))
        extra = sorted(set(document) - _P4_RECEIPT_FIELDS)
        raise ValueError(f"P4 V010 receipt fields are not closed: missing={missing}, extra={extra}")

    schema = document.get("schema")
    pairs = {
        P4_STRUCTURE_SCHEMA_V3: (
            P4_STRUCTURE_STATUS_V3,
            STRUCTURE_VARIANT_V3,
            STATE_POLICY_DEFAULT,
        ),
        P4_STRUCTURE_SCHEMA_V4: (
            P4_STRUCTURE_STATUS_V4,
            STRUCTURE_VARIANT_V4,
            STATE_POLICY_INDEPENDENT,
        ),
    }
    if schema not in pairs:
        raise ValueError("Unsupported P4 structure authority result schema")
    status, variant, policy = pairs[schema]
    if document.get("status") != status or document.get("resultMarker") != status:
        raise ValueError("P4 structure receipt schema/status/marker are mixed")
    if document.get("structureVariant") != variant or document.get("statePolicy") != policy:
        raise ValueError("P4 structure receipt variant/policy are mixed")
    independent = document.get("independentStateAuthorityAudit")
    default = document.get("defaultReuseStateAuthorityAudit")
    closure = document.get("p3R005AuthorityClosure")
    if not isinstance(closure, dict) or closure.get("verified") is not True:
        raise ValueError("P4 V010 receipt lacks closed P3 R005 release authority")
    p3_reopen: dict[str, Any]
    if schema == P4_STRUCTURE_SCHEMA_V3:
        if independent is not None:
            raise ValueError("P4 V3 receipt cannot contain independent authority/audit")
        if not isinstance(default, dict) or default.get("passed") is not True:
            raise ValueError("P4 V3 receipt lacks file-backed DEFAULT_REUSE authority audit")
        if default.get("p3R005AuthorityClosure") != closure:
            raise ValueError("P4 V3 receipt R005 closure disagrees with DEFAULT_REUSE audit")
        for field in (
            "rigRestFingerprintEqualityVerified",
            "bonePaletteFingerprintEqualityVerified",
            "positiveWeightFingerprintEqualityVerified",
            "independentStateAuthorityAuditAbsent",
            "exactAuthorityComparisonPassed",
        ):
            if default.get(field) is not True:
                raise ValueError(f"P4 V3 DEFAULT_REUSE audit lacks {field}")
        p3_reopen = (
            validate_recorded_default_reuse_state_audit(default, verify_files=True)
            if verify_files
            else {"verified": True, "singleState": default.get("singleState") is True}
        )
    else:
        if default is not None:
            raise ValueError("P4 V4 receipt cannot contain DEFAULT_REUSE audit")
        if not isinstance(independent, dict) or independent.get("mappingAuditPassed") is not True:
            raise ValueError("P4 V4 receipt lacks independent mapped-state audit")
        if independent.get("p3R005AuthorityClosure") != closure:
            raise ValueError("P4 V4 receipt R005 closure disagrees with the independent audit")
        if independent.get("paletteRelation") != "SUBSET_MAPPED_BY_FULL_BONE_PATH_PRESERVE_HALF_ORDER":
            raise ValueError("P4 V4 receipt palette relation changed")
        mapping = independent.get("halfToNormalPaletteIndexMap")
        if not isinstance(mapping, list) or not mapping or any(type(value) is not int for value in mapping):
            raise ValueError("P4 V4 receipt lacks the complete half-to-normal palette map")
        for field, expected in (
            ("normalRuntimeRigOnly", True),
            ("secondSkeletonImported", False),
            ("weightsGenerated", False),
            ("weightsNormalized", False),
            ("bindposesRecomputed", False),
        ):
            if independent.get(field) is not expected:
                raise ValueError(f"P4 V4 independent audit violates {field}")
        for descriptor_field in (
            "p3BatchAuthority",
            "p3StateRigAuthority",
            "p3IndependentAcceptance",
            "normalSkinAuthority",
            "halfOffSkinAuthority",
        ):
            descriptor = independent.get(descriptor_field)
            if not isinstance(descriptor, dict) or not str(descriptor.get("path", "")) or not re.fullmatch(
                r"[0-9A-Fa-f]{64}", str(descriptor.get("sha256", ""))
            ):
                raise ValueError(f"P4 V4 receipt lacks pinned {descriptor_field}")
        p3_reopen = (
            validate_recorded_independent_state_audit(
                independent,
                verify_files=True,
            )
            if verify_files
            else {"verified": True, "mappingCount": len(mapping)}
        )
    if p3_reopen.get("verified") is not True:
        raise ValueError("P4 V010 recorded P3 authority did not reopen")

    if document.get("finalMaterialClosureVerified") is not False or document.get("requiresExactMaterialClosure") is not True:
        raise ValueError("P4 V010 structure receipt must keep ExactMaterial closure pending")
    if document.get("p5Allowed") is not False or document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P4 V010 receipt crossed its stage boundary")
    if not isinstance(document.get("stages"), list) or not document["stages"]:
        raise ValueError("P4 V010 receipt lacks executed stage records")

    job_path, _ = _validate_closed_file_descriptor(
        document.get("p4JobAuthority"),
        "p4JobAuthority",
        verify_files=verify_files,
    )
    release = verify_release_manifest(V010_MANIFEST_PATH) if verify_files else None
    if verify_files:
        if document.get("toolReleaseManifest") != release["manifest"]:
            raise ValueError("P4 receipt tool release manifest identity changed")
        if document.get("toolEntry") != release["entry"]:
            raise ValueError("P4 receipt tool entry identity changed")
    else:
        _validate_closed_file_descriptor(document.get("toolReleaseManifest"), "toolReleaseManifest", verify_files=False)
        _validate_closed_file_descriptor(document.get("toolEntry"), "toolEntry", verify_files=False)

    if verify_files:
        job = _read_json(job_path)
        expected_job_schema = P4_JOB_SCHEMA_V3 if schema == P4_STRUCTURE_SCHEMA_V3 else P4_JOB_SCHEMA_V4
        if job.get("schema") != expected_job_schema:
            raise ValueError("P4 receipt job/result schema pairing changed")
        fresh = validate_p4_job(job, verify_files=True, require_output_absent=False)
        for field in _P4_JOB_AUDIT_FIELDS:
            if document.get(field) != fresh.get(field):
                raise ValueError(f"P4 receipt field no longer matches reopened job authority: {field}")
        expected_sources = _collect_p4_source_input_closure(job)
        if document.get("sourceInputClosure") != expected_sources:
            raise ValueError("P4 receipt sourceInputClosure changed or is incomplete")
        final_bundle = _p4_paths(job)["final"].resolve()
    else:
        sources = document.get("sourceInputClosure")
        if not isinstance(sources, list) or not sources:
            raise ValueError("P4 receipt sourceInputClosure must be non-empty")
        roles: set[str] = set()
        for index, row in enumerate(sources):
            if not isinstance(row, dict) or set(row) != {"role", "path", "sha256", "bytes"}:
                raise ValueError(f"sourceInputClosure[{index}] is not closed")
            role = str(row.get("role", ""))
            if not role or role in roles:
                raise ValueError("sourceInputClosure roles are missing or duplicated")
            roles.add(role)
            _validate_closed_file_descriptor({key: row[key] for key in ("path", "sha256", "bytes")}, f"sourceInputClosure.{role}", verify_files=False)
        final_bundle = _path(document.get("finalBundle"), "finalBundle")
    raw_final = str(document.get("finalBundle", ""))
    if raw_final != str(final_bundle):
        raise ValueError("P4 receipt finalBundle path is not the job-owned canonical output")
    digest = str(document.get("finalBundleSha256", ""))
    if not re.fullmatch(r"[0-9A-F]{64}", digest) or type(document.get("finalBundleBytes")) is not int:
        raise ValueError("P4 receipt final bundle identity is invalid")
    if verify_files:
        _require_file(final_bundle, "finalBundle")
        if _sha256(final_bundle) != digest or final_bundle.stat().st_size != document["finalBundleBytes"]:
            raise ValueError("P4 receipt final bundle bytes changed")
    return {
        "schema": schema,
        "status": status,
        "resultMarker": status,
        "structureVariant": variant,
        "statePolicy": policy,
        "pairingVerified": True,
        "closedSchemaVerified": True,
        "toolReleaseVerified": verify_files,
        "jobAuthorityReopened": verify_files,
        "sourceInputClosureVerified": verify_files,
        "finalBundleVerified": verify_files,
        "p3AuthorityReopened": p3_reopen.get("verified") is True,
        "sourceInputCount": len(document.get("sourceInputClosure", [])),
        "finalBundleBytes": document.get("finalBundleBytes"),
    }


def run_p4_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    contract = _normalized_p4_contract(document)
    renderers = contract["renderers"]
    unique_materials: list[dict[str, Any]] = []
    seen_materials: set[str] = set()
    for renderer in renderers:
        for row in renderer["submeshMaterials"]:
            if row["materialName"] not in seen_materials:
                seen_materials.add(row["materialName"])
                unique_materials.append(row)
    audit = validate_p4_job(document, verify_files=True, require_output_absent=False)
    paths = _p4_paths(document)
    if not (paths["root"] / "prepared-p4-tutorial-job.json").is_file():
        raise FileNotFoundError("Prepare the tutorial P4 job before running it")
    if any(paths[key].exists() for key in ("stage01", "stage02", "stage03", "stage04", "stage05", "final")):
        raise FileExistsError("A P4 stage output already exists; create a new job version")
    executable = _path(document["sb3UtilityScriptExe"], "sb3UtilityScriptExe")
    allowed_warnings = _validated_allowed_warnings(document)
    results: list[dict[str, Any]] = []
    for name in (
        "01_clone_template.sb3.txt",
        "02_structure_mesh_textures.sb3.txt",
        "03_fresh_reopen_texture_probe.sb3.txt",
    ):
        record, output = _run_script(
            executable,
            paths["scripts"] / name,
            paths["logs"],
            P4_STAGE_MARKERS[name],
            allowed_warnings.get(name, []),
        )
        results.append(record)
        if name.startswith("03_"):
            probe_output = output
    template_path = paths["scripts"] / "04_fresh_reopen_materials.sb3.template.txt"
    material_text = template_path.read_text(encoding="utf-8")
    template_material_component = int(_logged_value(probe_output, "TEMPLATE_MATERIAL_COMPONENT"))
    if template_material_component < 0:
        raise RuntimeError(
            f"Fresh reopen did not expose template Material {document['slot']['templateMaterialName']}"
        )
    for index, _texture in enumerate(contract["textures"]):
        component_index = int(_logged_value(probe_output, f"TEXTURE_COMPONENT_{index}"))
        if component_index < 0:
            raise RuntimeError(f"Fresh reopen did not expose Texture2D index {index}")
        material_text = material_text.replace(
            f"__TEXTURE_EDITOR_INDEX_{index}__", str(-component_index - 1)
        )
    if "__TEXTURE_EDITOR_INDEX_" in material_text:
        raise RuntimeError("Unresolved Texture2D editor index token in material script")
    material_script = paths["scripts"] / "04_fresh_reopen_materials.sb3.txt"
    if material_script.exists():
        raise FileExistsError(f"Resolved material script already exists: {material_script}")
    material_script.write_text(material_text, encoding="utf-8")
    for name in (
        "04_fresh_reopen_materials.sb3.txt",
        "05_fresh_reopen_bind_submeshes.sb3.txt",
        "06_fresh_reopen_normals.sb3.txt",
        "07_fresh_reopen_p42_lifecycle.sb3.txt",
        "08_one_fresh_reopen_audit.sb3.txt",
    ):
        record, _output = _run_script(
            executable,
            paths["scripts"] / name,
            paths["logs"],
            P4_STAGE_MARKERS[name],
            allowed_warnings.get(name, []),
        )
        results.append(record)
        if name.startswith("08_"):
            final_audit_output = _output
    if not paths["final"].is_file():
        raise RuntimeError("Tutorial P4 final bundle was not created")
    expected_material_count = len(unique_materials)
    actual_count = int(_logged_value(final_audit_output, "FINAL_EDITOR_MATERIAL_COUNT"))
    if actual_count != expected_material_count:
        raise RuntimeError(
            f"Final fresh reopen FINAL_EDITOR_MATERIAL_COUNT mismatch: expected={expected_material_count} actual={actual_count}"
        )
    for index, row in enumerate(unique_materials):
        material_id = int(_logged_value(final_audit_output, f"FINAL_MATERIAL_ID_{index}"))
        if material_id < 0:
            raise RuntimeError(f"Final fresh reopen did not expose material index {index}")
        expected_material = str(row["materialName"])
        label = f"FINAL_MATERIAL_NAME_{index}"
        actual_material = _logged_value(final_audit_output, label)
        if actual_material != expected_material:
            raise RuntimeError(
                f"Final fresh reopen {label} mismatch: expected={expected_material} actual={actual_material}"
            )
        expected_texture = str(row["textureAssetName"])
        actual_texture = _logged_value(final_audit_output, f"FINAL_MATERIAL_TEXTURE_{index}")
        if actual_texture != expected_texture:
            raise RuntimeError(
                f"Final fresh reopen material texture mismatch at {index}: expected={expected_texture} actual={actual_texture}"
            )
    for renderer_index, renderer in enumerate(renderers):
        expected_count = int(renderer["expectedSubmeshCount"])
        label = f"FINAL_RENDERER_{renderer_index}_MATERIAL_COUNT"
        actual_count = int(_logged_value(final_audit_output, label))
        if actual_count != expected_count:
            raise RuntimeError(
                f"Final fresh reopen {label} mismatch: expected={expected_count} actual={actual_count}"
            )
        for row in renderer["submeshMaterials"]:
            submesh = int(row["submesh"])
            label = f"FINAL_RENDERER_{renderer_index}_SUBMESH_MATERIAL_{submesh}"
            actual_material = _logged_value(final_audit_output, label)
            expected_material = str(row["materialName"])
            if actual_material != expected_material:
                raise RuntimeError(
                    f"Final fresh reopen {label} mismatch: expected={expected_material} actual={actual_material}"
                )
    if contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        status = (
            P4_STRUCTURE_STATUS_V4
            if contract["schema"] == P4_JOB_SCHEMA_V4
            else P4_STRUCTURE_STATUS_V3
        )
        material_closed = False
    else:
        status = "PASS_KKLIVE_P4_TUTORIAL_OFFLINE"
        material_closed = True
    result = {
        **audit,
        "status": status,
        "resultMarker": status,
        "finalBundle": str(paths["final"]),
        "finalMaterialClosureVerified": material_closed,
        "p5Allowed": False if contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4} else None,
        "requiresExactMaterialClosure": contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4},
        "stages": results,
    }
    if contract["schema"] in {P4_JOB_SCHEMA_V3, P4_JOB_SCHEMA_V4}:
        authority_version = "v4" if contract["schema"] == P4_JOB_SCHEMA_V4 else "v3"
        authority = _write_p4_structure_authority_result(
            paths["root"] / f"p4-structure-authority-result-{authority_version}.json",
            P4_STRUCTURE_SCHEMA_V4 if contract["schema"] == P4_JOB_SCHEMA_V4 else P4_STRUCTURE_SCHEMA_V3,
            result,
            job_path=path.resolve(),
            job_document=document,
        )
        result.update(authority)
    return result


def _read_implant_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        columns = line.split("\t")
        if len(columns) != 2 or not columns[0] or not columns[1]:
            raise ValueError("implantMappingTsv requires sourcePath<TAB>destinationPath")
        if columns[0] in roots:
            raise ValueError(f"Duplicate implant source root: {columns[0]}")
        roots.add(columns[0])
    if not roots:
        raise ValueError("implantMappingTsv contains no roots")
    return roots


def _read_dynamic_owners(path: Path) -> tuple[set[str], set[str]]:
    roots: set[str] = set()
    owners: set[str] = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("dynamicRootPath\timplantSourcePath\t"):
            continue
        columns = line.split("\t")
        if len(columns) != 26:
            raise ValueError("dynamicPlanTsv requires the tutorial 26-column schema")
        if columns[0] in roots:
            raise ValueError(f"Duplicate DynamicBone root: {columns[0]}")
        roots.add(columns[0])
        owners.add(columns[1])
    if not roots:
        raise ValueError("dynamicPlanTsv contains no DynamicBone roots")
    return roots, owners


def validate_p5_job(
    document: dict[str, Any], *, verify_files: bool = True, require_output_absent: bool = True
) -> dict[str, Any]:
    if document.get("schema") != P5_JOB_SCHEMA or document.get("stage") != "P5":
        raise ValueError("Unsupported P5 tutorial job")
    raise RuntimeError(P5_SB3_SCHEMA_ROUTE_QUARANTINE)
    if document.get("executionPolicy") != "BUILD_NEW_VERSION":
        raise ValueError("executionPolicy must be BUILD_NEW_VERSION")
    if document.get("packageAllowed") is not False or document.get("deployAllowed") is not False:
        raise ValueError("P5 job must forbid packaging and deployment")
    paths = {
        key: _path(document.get(key), key)
        for key in (
            "sb3UtilityScriptExe",
            "tutorialSourcePluginDll",
            "templateClonePluginDll",
            "inputP42Bundle",
            "implantSchemaBundle",
            "implantMappingTsv",
        )
    }
    dynamic_value = document.get("dynamicPlanTsv")
    if dynamic_value:
        paths["dynamicPlanTsv"] = _path(dynamic_value, "dynamicPlanTsv")
        paths["dynamicSchemaBundle"] = _path(
            document.get("dynamicSchemaBundle"), "dynamicSchemaBundle"
        )
        paths["dynamicSubsetPluginDll"] = _path(
            document.get("dynamicSubsetPluginDll"), "dynamicSubsetPluginDll"
        )
    output_root = _path(document.get("outputRoot"), "outputRoot")
    if require_output_absent:
        _require_new_root(output_root)
    category = str(document.get("gameCategory", ""))
    if category not in GAME_CATEGORIES:
        raise ValueError("gameCategory is invalid")
    stem = str(document.get("outputStem", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", stem):
        raise ValueError("outputStem must be non-empty ASCII without spaces")
    template_root_name = str(document.get("templateRootName", "")).strip()
    if not template_root_name or any(ord(char) > 127 for char in template_root_name):
        raise ValueError("templateRootName must be non-empty ASCII")
    if verify_files:
        for field, value in paths.items():
            _require_file(value, field)
        _check_hashes(document, paths)
    implants = _read_implant_roots(paths["implantMappingTsv"]) if paths["implantMappingTsv"].is_file() else set()
    dynamic_roots: set[str] = set()
    dynamic_owners: set[str] = set()
    if "dynamicPlanTsv" in paths and paths["dynamicPlanTsv"].is_file():
        dynamic_roots, dynamic_owners = _read_dynamic_owners(paths["dynamicPlanTsv"])
        if not dynamic_owners.issubset(implants):
            raise ValueError("Every DynamicBone owner must reference an Implant source root")
    _reject_donor_vocabulary(list(implants | dynamic_roots), "P5 plans")
    method = str(document.get("dynamicBuildMethod", "BuildTutorialDynamicBonesFromSchemaV012"))
    if dynamic_owners != implants and method == "BuildTutorialDynamicBonesFromSchemaV008":
        raise ValueError("V008 incorrectly requires every Implant to be Dynamic; use a subset-capable new plugin method")
    if dynamic_roots and method != "BuildTutorialDynamicBonesFromSchemaV012":
        raise ValueError("Current KKLive P5 requires BuildTutorialDynamicBonesFromSchemaV012")
    for field in ("rootComponentIndex", "implantSchemaTypeIndex"):
        if int(document.get(field, -1)) < 0:
            raise ValueError(f"{field} must be non-negative")
    if dynamic_value and int(document.get("dynamicSchemaTypeIndex", -1)) < 0:
        raise ValueError("dynamicSchemaTypeIndex must be non-negative when dynamicPlanTsv is present")
    allowed_warnings = _validated_allowed_warnings(
        document, P5_STAGE_MARKERS, stage_label="P5"
    )
    return {
        "status": PASS_P5_PREFLIGHT,
        "implantCount": len(implants),
        "dynamicCount": len(dynamic_roots),
        "implantNotDynamicCount": len(implants - dynamic_owners),
        "dynamicIsImplantSubset": dynamic_owners.issubset(implants),
        "allowedWarningCount": sum(len(entries) for entries in allowed_warnings.values()),
        "templateClonePreloadRequired": True,
        "templateRootName": template_root_name,
        "outputRoot": str(output_root),
    }


def validate_p5_job_path(path: Path, **kwargs: Any) -> dict[str, Any]:
    return validate_p5_job(_read_json(path.resolve()), **kwargs)


def make_p5_scripts(document: dict[str, Any]) -> dict[str, str]:
    validate_p5_job(document, verify_files=False, require_output_absent=False)
    root = _path(document["outputRoot"], "outputRoot")
    scripts = root / "automation"
    reports = root / "reports"
    bundle = root / "abdata" / "chara" / str(document["gameCategory"])
    stem = str(document["outputStem"])
    implant_bundle = bundle / f"{stem}_01_p5_implant_only.unity3d"
    final_bundle = bundle / f"{stem}_02_p5_dynamic_final.unity3d"
    plugin = _quote(document["tutorialSourcePluginDll"])
    clone_plugin = _quote(document["templateClonePluginDll"])
    mapping = _quote(document["implantMappingTsv"])
    common = [
        'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
        f"LoadPlugin({clone_plugin})",
        f"LoadPlugin({plugin})",
    ]
    preload = (
        "PreloadTutorialGameObjectClosureV002("
        "sourceEditor=unityEditor, "
        f"sourceComponentIndex={int(document['rootComponentIndex'])}, "
        f"expectedRootName={_quote(document['templateRootName'])})"
    )
    build = [
        *common,
        f"parser=OpenUnity3d(path={_quote(document['inputP42Bundle'])})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(document['rootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
        f"schemaParser=OpenUnity3d(path={_quote(document['implantSchemaBundle'])})",
        f"PreloadFullTypeMonoScriptRefsV005(parser=schemaParser, reportTsv={_quote(reports / 'implant_schema_preload.tsv')})",
        "schemaEditor=Unity3dEditor(parser=schemaParser)",
        f"BuildTutorialBoneImplantsFromSchemaV003(editor=animatorEditor, schemaEditor=schemaEditor, schemaTypeIndex={int(document['implantSchemaTypeIndex'])}, mappingTsv={mapping}, reportTsv={_quote(reports / 'implant_presave.tsv')})",
        f"unityEditor.SaveUnity3d(path={_quote(implant_bundle)}, {_SAVE_ARGS})",
        'Log("PASS_P5_TUTORIAL_IMPLANT_BUILD")',
    ]
    audit = [
        *common,
        f"parser=OpenUnity3d(path={_quote(implant_bundle)})",
        "unityEditor=Unity3dEditor(parser=parser)",
        preload,
        f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(document['rootComponentIndex'])})",
        "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
        f"AuditTutorialBoneImplantsV001(editor=animatorEditor, mappingTsv={mapping}, reportTsv={_quote(reports / 'implant_fresh.tsv')})",
        f"AuditTutorialP5DonorContaminationV012(editor=animatorEditor, requireDynamic=False, reportTsv={_quote(reports / 'p5_implant_donor_zero.tsv')})",
        'Log("PASS_P5_TUTORIAL_IMPLANT_FRESH")',
    ]
    result = {
        "01_build_implant_only.sb3.txt": "\n".join(build) + "\n",
        "02_fresh_reopen_implant_audit.sb3.txt": "\n".join(audit) + "\n",
    }
    if document.get("dynamicPlanTsv"):
        dynamic = _quote(document["dynamicPlanTsv"])
        method = str(document.get("dynamicBuildMethod", "BuildTutorialDynamicBonesFromSchemaV012"))
        subset_plugin = _quote(document["dynamicSubsetPluginDll"])
        dynamic_common = [*common, f"LoadPlugin({subset_plugin})"]
        dynamic_build = [
            *dynamic_common,
            f"parser=OpenUnity3d(path={_quote(implant_bundle)})",
            "unityEditor=Unity3dEditor(parser=parser)",
            preload,
            f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(document['rootComponentIndex'])})",
            "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
            f"schemaParser=OpenUnity3d(path={_quote(document['dynamicSchemaBundle'])})",
            f"PreloadFullTypeMonoScriptRefsV005(parser=schemaParser, reportTsv={_quote(reports / 'dynamic_schema_preload.tsv')})",
            "schemaEditor=Unity3dEditor(parser=schemaParser)",
            f"{method}(editor=animatorEditor, schemaEditor=schemaEditor, schemaTypeIndex={int(document['dynamicSchemaTypeIndex'])}, implantMappingTsv={mapping}, dynamicPlanTsv={dynamic}, reportTsv={_quote(reports / 'dynamic_presave.tsv')})",
            f"unityEditor.SaveUnity3d(path={_quote(final_bundle)}, {_SAVE_ARGS})",
            'Log("PASS_P5_TUTORIAL_DYNAMIC_BUILD")',
        ]
        final_audit = [
            *common,
            f"parser=OpenUnity3d(path={_quote(final_bundle)})",
            "unityEditor=Unity3dEditor(parser=parser)",
            preload,
            f"virtualAnimator=unityEditor.OpenVirtualAnimator(componentIndex={int(document['rootComponentIndex'])})",
            "animatorEditor=AnimatorEditor(parser=virtualAnimator)",
            f"AuditTutorialP5RuntimeV009(editor=animatorEditor, implantMappingTsv={mapping}, dynamicPlanTsv={dynamic}, reportTsv={_quote(reports / 'p5_final_fresh.tsv')})",
            f"AuditTutorialP5DonorContaminationV012(editor=animatorEditor, requireDynamic=True, reportTsv={_quote(reports / 'p5_donor_zero.tsv')})",
            'Log("PASS_P5_TUTORIAL_FINAL_FRESH")',
        ]
        result["03_build_dynamic.sb3.txt"] = "\n".join(dynamic_build) + "\n"
        result["04_one_fresh_reopen_final_audit.sb3.txt"] = "\n".join(final_audit) + "\n"
    return result


def prepare_p5_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p5_job(document, verify_files=True, require_output_absent=True)
    root = _path(document["outputRoot"], "outputRoot")
    for subdir in ("automation", "reports", "logs", f"abdata/chara/{document['gameCategory']}"):
        (root / subdir).mkdir(parents=True, exist_ok=False)
    scripts = make_p5_scripts(document)
    for name, content in scripts.items():
        (root / "automation" / name).write_text(content, encoding="utf-8")
    manifest = root / "prepared-p5-tutorial-job.json"
    manifest.write_text(json.dumps({"job": str(path.resolve()), "audit": audit}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {**audit, "status": "PASS_KKLIVE_P5_TUTORIAL_SCRIPTS_PREPARED", "scriptCount": len(scripts), "manifest": str(manifest)}


def run_p5_job(path: Path) -> dict[str, Any]:
    document = _read_json(path.resolve())
    audit = validate_p5_job(document, verify_files=True, require_output_absent=False)
    root = _path(document["outputRoot"], "outputRoot")
    if not (root / "prepared-p5-tutorial-job.json").is_file():
        raise FileNotFoundError("Prepare the tutorial P5 job before running it")
    bundle = root / "abdata" / "chara" / str(document["gameCategory"])
    stem = str(document["outputStem"])
    expected_outputs = [bundle / f"{stem}_01_p5_implant_only.unity3d"]
    if document.get("dynamicPlanTsv"):
        expected_outputs.append(bundle / f"{stem}_02_p5_dynamic_final.unity3d")
    if any(output.exists() for output in expected_outputs):
        raise FileExistsError("A P5 stage output already exists; create a new job version")
    active_markers = {
        name: P5_STAGE_MARKERS[name]
        for name in (
            "01_build_implant_only.sb3.txt",
            "02_fresh_reopen_implant_audit.sb3.txt",
        )
    }
    if document.get("dynamicPlanTsv"):
        for name in (
            "03_build_dynamic.sb3.txt",
            "04_one_fresh_reopen_final_audit.sb3.txt",
        ):
            active_markers[name] = P5_STAGE_MARKERS[name]
    script_dir = root / "automation"
    actual_names = {script.name for script in script_dir.glob("*.sb3.txt")}
    expected_names = set(active_markers)
    unknown = sorted(actual_names - expected_names)
    missing = sorted(expected_names - actual_names)
    if unknown:
        raise RuntimeError(f"Unknown SB3 tutorial stage script(s): {', '.join(unknown)}")
    if missing:
        raise RuntimeError(f"Missing SB3 tutorial stage script(s): {', '.join(missing)}")
    executable = _path(document["sb3UtilityScriptExe"], "sb3UtilityScriptExe")
    allowed_warnings = _validated_allowed_warnings(
        document, P5_STAGE_MARKERS, stage_label="P5"
    )
    results = []
    for name in active_markers:
        record, _output = _run_script(
            executable,
            script_dir / name,
            root / "logs",
            active_markers[name],
            allowed_warnings.get(name, []),
        )
        results.append(record)
    missing_outputs = [str(output) for output in expected_outputs if not output.is_file()]
    if missing_outputs:
        raise RuntimeError(f"P5 stage output was not created: {', '.join(missing_outputs)}")
    final_bundle = expected_outputs[-1]
    required_reports = [
        root / "reports" / "implant_presave.tsv",
        root / "reports" / "implant_fresh.tsv",
        root / "reports" / "p5_implant_donor_zero.tsv",
    ]
    if document.get("dynamicPlanTsv"):
        required_reports.extend(
            [
                root / "reports" / "dynamic_presave.tsv",
                root / "reports" / "p5_final_fresh.tsv",
                root / "reports" / "p5_donor_zero.tsv",
            ]
        )
    missing_reports = [str(report) for report in required_reports if not report.is_file()]
    if missing_reports:
        raise RuntimeError(f"P5 fresh-reopen report was not created: {', '.join(missing_reports)}")
    return {
        **audit,
        "status": "PASS_KKLIVE_P5_TUTORIAL_OFFLINE",
        "finalBundle": str(final_bundle),
        "stages": results,
    }
