from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping


JOB_SCHEMA = "kkchara.p3-fbx-export-job.v4"
SLOT_VERDICT_SCHEMA = "kkchara.p3-p4-stage-verdict.v4"
SLOT_PASS = "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004"
BATCH_SCHEMA = "kkchara.p3-p4-fbx-export-batch.v4"
BATCH_PASS = "PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004"
STATE_AUTHORITY_SCHEMA = "kkchara.p3-state-rig-authority.v4"
STATE_AUTHORITY_PASS = "PASS_P3_STATE_RIG_CONTRACT_V004"
RUNTIME_PARENT_PASS = "PASS_P3_RUNTIME_PARENT_AUTHORITY_V004"
MATERIAL_HANDOFF_PASS = "PASS_P3_MATERIAL_HANDOFF"
INDEPENDENT_ACCEPTANCE_SCHEMA = "kkchara.p3-independent-state-acceptance.v1"
INDEPENDENT_ACCEPTANCE_STATUS = "EXPLICIT_INDEPENDENT_ACCEPTED_P3"

STRICT_MODE = "STRICT_PRODUCTION"
RAPID_MODE = "RAPID_RUNTIME_ITERATION"
DEFAULT_REUSE = "DEFAULT_REUSE_FULL_STATE_UNMODIFIED"
EXPLICIT_INDEPENDENT = "EXPLICIT_INDEPENDENT_ACCEPTED_P3"

HASH_RE = re.compile(r"^[0-9A-F]{64}$")
ATOM_RE = re.compile(r"^[A-Za-z0-9_.-]+$")

CLOTHES_ROUTES = {"CLOTHES", "ACCESSORY_CLOTHES"}
LOCAL_ACCESSORY_ROUTES = {
    "ACCESSORY_STATIC",
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
}
ROUTES = CLOTHES_ROUTES | LOCAL_ACCESSORY_ROUTES

CLOTHING_CATEGORY_BY_SEMANTIC = {
    "FULL_UPPER_OUTFIT": "co_top",
    "TIGHT_PANTS": "co_bot",
    "SKIRT_OR_BOTTOM": "co_bot",
    "BRA": "co_bra",
    "UNDERWEAR": "co_shorts",
    "GLOVES": "co_gloves",
    "PANTYHOSE": "co_panst",
    "SOCKS": "co_socks",
    "SHOES": "co_shoes",
}
ACCESSORY_CATEGORIES = {
    "ao_hair",
    "ao_head",
    "ao_face",
    "ao_neck",
    "ao_body",
    "ao_waist",
    "ao_leg",
    "ao_arm",
    "ao_hand",
    "ao_kokan",
}
SURFACE_INTENTS = {
    "OPAQUE_SINGLE_SIDED",
    "OPAQUE_TWO_SIDED",
    "CUTOUT_TWO_SIDED",
    "TRANSPARENT_TWO_SIDED",
}
CULL_AUTHORITIES = {"SOURCE_EXACT", "OFF_OR_EXPLICIT_DOUBLE_SIDED"}
TEXTURE_STATES = {"BOUND_SOURCE", "FLAT_COLOR_SOURCE", "INTENTIONAL_EMPTY_SOURCE"}
WEIGHT_AUTHORITIES = {
    "ACCEPTED_P3_STATE_UNMODIFIED",
    "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED",
    EXPLICIT_INDEPENDENT,
}


class ContractError(ValueError):
    """A fail-closed V004 contract violation."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def _object(value: Any, label: str) -> dict[str, Any]:
    _require(isinstance(value, dict), f"{label} must be an object")
    return value


def _closed(value: Mapping[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(value) - allowed)
    _require(not unknown, f"{label} contains unsupported field(s): {', '.join(unknown)}")


def _array(value: Any, label: str, *, nonempty: bool = False) -> list[Any]:
    _require(isinstance(value, list), f"{label} must be an array")
    if nonempty:
        _require(bool(value), f"{label} must not be empty")
    return value


def _atom(value: Any, label: str) -> str:
    text = str(value or "").strip()
    _require(bool(text) and ATOM_RE.fullmatch(text) is not None, f"{label} must be an ASCII identifier")
    return text


def _text(value: Any, label: str) -> str:
    text = str(value or "").strip()
    _require(bool(text), f"{label} must be non-empty")
    return text


def _hash(value: Any, label: str) -> str:
    text = str(value or "").upper()
    _require(HASH_RE.fullmatch(text) is not None, f"{label} must be a 64-character SHA-256")
    return text


def sha256_file(path: Path) -> str:
    path = Path(path)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def canonical_sha256(obj: Any) -> str:
    payload = json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def json_pointer_get(document: Any, pointer: str) -> Any:
    if pointer == "":
        return document
    _require(isinstance(pointer, str) and pointer.startswith("/"), "JSON pointer must be empty or start with '/'")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            _require(token != "-" and token.isdigit(), f"JSON pointer array token is invalid: {token!r}")
            index = int(token)
            _require(index < len(current), f"JSON pointer array index is out of range: {index}")
            current = current[index]
        elif isinstance(current, dict):
            _require(token in current, f"JSON pointer member is missing: {token!r}")
            current = current[token]
        else:
            raise ContractError(f"JSON pointer traverses a scalar at {token!r}")
    return current


def _validate_exact_file(path_value: Any, hash_value: Any, label: str, verify_files: bool) -> Path:
    path = Path(_text(path_value, f"{label}.path")).resolve()
    expected = _hash(hash_value, f"{label}.sha256")
    if verify_files:
        _require(path.is_file(), f"{label} is missing: {path}")
        _require(sha256_file(path) == expected, f"{label} SHA-256 mismatch: {path}")
    return path


def _without_contract_hash(document: Mapping[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(dict(document))
    result.pop("contractSha256", None)
    return result


def _attach_contract_hash(document: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(document)
    result["contractSha256"] = canonical_sha256(result)
    return result


def _validate_recorded_contract_hash(document: Mapping[str, Any], label: str) -> str:
    recorded = _hash(document.get("contractSha256"), f"{label}.contractSha256")
    actual = canonical_sha256(_without_contract_hash(document))
    _require(recorded == actual, f"{label} contractSha256 mismatch")
    return actual


def _unique(rows: Iterable[Mapping[str, Any]], field: str, label: str) -> dict[str, Mapping[str, Any]]:
    result: dict[str, Mapping[str, Any]] = {}
    for index, row in enumerate(rows):
        value = _atom(row.get(field), f"{label}[{index}].{field}")
        _require(value not in result, f"{label} repeats {field}={value}")
        result[value] = row
    return result


def _validate_source_authorities(job: Mapping[str, Any], verify_files: bool) -> dict[str, Mapping[str, Any]]:
    rows = [_object(row, f"sourceAuthorities[{index}]") for index, row in enumerate(_array(job.get("sourceAuthorities"), "sourceAuthorities", nonempty=True))]
    sources = _unique(rows, "id", "sourceAuthorities")
    for source_id, row in sources.items():
        _closed(row, {"id", "sourceBlend", "sourceSha256", "referenceCollection", "p3Acceptance"}, f"sourceAuthorities[{source_id}]")
        _validate_exact_file(row.get("sourceBlend"), row.get("sourceSha256"), f"sourceAuthorities[{source_id}].sourceBlend", verify_files)
        _text(row.get("referenceCollection"), f"sourceAuthorities[{source_id}].referenceCollection")
        acceptance = _object(row.get("p3Acceptance"), f"sourceAuthorities[{source_id}].p3Acceptance")
        _closed(
            acceptance,
            {"path", "sha256", "normalizedStatus", "authorityStatus", "sourceSha256JsonPointer"},
            f"sourceAuthorities[{source_id}].p3Acceptance",
        )
        _require(
            acceptance.get("normalizedStatus") == "PASS_P3_MMD_VISUAL_ACCEPTED",
            f"sourceAuthorities[{source_id}].p3Acceptance.normalizedStatus is not accepted P3",
        )
        authority_status = _text(
            acceptance.get("authorityStatus"),
            f"sourceAuthorities[{source_id}].p3Acceptance.authorityStatus",
        )
        source_pointer = _text(
            acceptance.get("sourceSha256JsonPointer"),
            f"sourceAuthorities[{source_id}].p3Acceptance.sourceSha256JsonPointer",
        )
        _require(source_pointer.startswith("/"), f"sourceAuthorities[{source_id}].p3Acceptance source SHA pointer must start with '/'")
        acceptance_path = _validate_exact_file(
            acceptance.get("path"),
            acceptance.get("sha256"),
            f"sourceAuthorities[{source_id}].p3Acceptance",
            verify_files,
        )
        if verify_files:
            accepted = json.loads(acceptance_path.read_text(encoding="utf-8-sig"))
            _require(accepted.get("status") == authority_status, f"sourceAuthorities[{source_id}] P3 acceptance status mismatch")
            accepted_source_sha = _hash(
                json_pointer_get(accepted, source_pointer),
                f"sourceAuthorities[{source_id}].p3Acceptance source SHA authority",
            )
            _require(
                accepted_source_sha == str(row["sourceSha256"]).upper(),
                f"sourceAuthorities[{source_id}] P3 acceptance points to another source",
            )
    return sources


def _validate_export_settings(job: Mapping[str, Any]) -> None:
    export = _object(job.get("export"), "export")
    expected = {
        "globalScale": 0.01,
        "applyUnitScale": True,
        "applyScaleOptions": "FBX_SCALE_NONE",
        "axisForward": "-Z",
        "axisUp": "Y",
        "bakeSpaceTransform": False,
        "addLeafBones": False,
        "bakeAnimation": False,
    }
    _closed(export, set(expected) | {"useArmatureDeformOnly"}, "export")
    for field, value in expected.items():
        _require(export.get(field) == value, f"export.{field} must equal {value!r}")
    _require(isinstance(export.get("useArmatureDeformOnly"), bool), "export.useArmatureDeformOnly must be boolean")


def _validate_texture_role(role: Mapping[str, Any], label: str, verify_files: bool) -> None:
    _text(role.get("property"), f"{label}.property")
    state = role.get("state")
    _require(state in TEXTURE_STATES, f"{label}.state is invalid")
    if state == "BOUND_SOURCE":
        _closed(role, {"property", "state", "sourceImage", "path", "sha256"}, label)
        _text(role.get("sourceImage"), f"{label}.sourceImage")
        _validate_exact_file(role.get("path"), role.get("sha256"), label, verify_files)
    elif state == "FLAT_COLOR_SOURCE":
        _closed(role, {"property", "state", "rgba"}, label)
        rgba = _array(role.get("rgba"), f"{label}.rgba")
        _require(len(rgba) == 4 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) for value in rgba), f"{label}.rgba must contain four finite numbers")
    else:
        _closed(role, {"property", "state", "reason"}, label)
        _text(role.get("reason"), f"{label}.reason")


def _appearance_signature(binding: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "targetMaterialName": binding["targetMaterialName"],
        "surfaceIntent": binding["surfaceIntent"],
        "cullAuthority": binding["cullAuthority"],
        "appearanceSource": binding["appearanceSource"],
        "textureRoles": binding["textureRoles"],
        "appearanceEquivalenceGroup": binding.get("appearanceEquivalenceGroup"),
    }


def _validate_fingerprint_authority(
    appearance: Mapping[str, Any],
    label: str,
    verify_files: bool,
) -> None:
    authority_id = _atom(appearance.get("fingerprintAuthorityId"), f"{label}.fingerprintAuthorityId")
    authority_path = _validate_exact_file(
        appearance.get("fingerprintAuthorityFile"),
        appearance.get("fingerprintAuthorityFileSha256"),
        f"{label}.fingerprintAuthorityFile",
        verify_files,
    )
    if not verify_files:
        return
    document = json.loads(authority_path.read_text(encoding="utf-8-sig"))
    _require(document.get("schema") == "kkchara.material-source-authority.v1", f"{label} fingerprint authority schema is invalid")
    _require(document.get("status") == "PASS_KKCHARA_MATERIAL_SOURCE_AUTHORITY_V003", f"{label} fingerprint authority did not pass")
    _require(document.get("releaseMode") == "PRODUCTION_READY_MANIFEST", f"{label} fingerprint authority is not production-manifest bound")
    release = _object(document.get("releaseAuthority"), f"{label}.fingerprintAuthority.releaseAuthority")
    _require(release.get("status") == "READY" and release.get("productionAuthority") is True, f"{label} fingerprint producer release is not READY production authority")
    _require(document.get("fingerprintAlgorithm") == "KKLIVE_MATERIAL_CANONICAL_V003_SHA256", f"{label} fingerprint algorithm is invalid")
    _require(document.get("freshOpenCount") == 2 and document.get("independentSb3ProcessCount") == 2, f"{label} fingerprint authority lacks two independent fresh opens")
    _require(document.get("freshOpenFingerprintsIdentical") is True, f"{label} fresh-open material fingerprints differ")
    _require(document.get("sourceBundleMutationPerformed") is False, f"{label} fingerprint producer mutated the source bundle")
    _require(Path(document.get("sourceBundle", "")).resolve() == Path(appearance["sourceBundle"]).resolve(), f"{label} fingerprint authority points to another source bundle")
    _require(str(document.get("sourceBundleSha256", "")).upper() == str(appearance["sourceBundleSha256"]).upper(), f"{label} fingerprint authority source bundle hash mismatch")
    materials = document.get("materials")
    _require(isinstance(materials, list), f"{label} fingerprint authority materials are invalid")
    matches = [row for row in materials if isinstance(row, dict) and row.get("authorityId") == authority_id]
    _require(len(matches) == 1, f"{label} fingerprintAuthorityId must resolve exactly once")
    authority = matches[0]
    exact = {
        "sourceMaterialName": appearance["sourceMaterialName"],
        "sourceMaterialPathId": appearance["sourceMaterialPathId"],
        "fingerprintAlgorithm": "KKLIVE_MATERIAL_CANONICAL_V003_SHA256",
        "nonTextureAppearanceFingerprint": appearance["nonTextureAppearanceFingerprint"],
        "fullAppearanceFingerprint": appearance["fullAppearanceFingerprint"],
    }
    for field, expected in exact.items():
        actual = authority.get(field)
        if field.endswith("Fingerprint"):
            actual = str(actual or "").upper()
            expected = str(expected).upper()
        _require(actual == expected, f"{label} fingerprint authority {field} mismatch")


def _validate_material_bindings(
    renderer: Mapping[str, Any],
    label: str,
    verify_files: bool,
) -> list[Mapping[str, Any]]:
    rows = [_object(row, f"{label}.materialBindings[{index}]") for index, row in enumerate(_array(renderer.get("materialBindings"), f"{label}.materialBindings", nonempty=True))]
    indices = [row.get("submesh") for row in rows]
    _require(all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in indices), f"{label}.materialBindings submesh indices are invalid")
    _require(indices == list(range(len(rows))), f"{label}.materialBindings must be ordered and contiguous from submesh 0")
    for index, row in enumerate(rows):
        item = f"{label}.materialBindings[{index}]"
        _closed(
            row,
            {
                "submesh",
                "p3MaterialName",
                "targetMaterialName",
                "semanticMaterialId",
                "surfaceIntent",
                "cullAuthority",
                "textureRoles",
                "appearanceSource",
                "appearanceEquivalenceGroup",
            },
            item,
        )
        _text(row.get("p3MaterialName"), f"{item}.p3MaterialName")
        _text(row.get("targetMaterialName"), f"{item}.targetMaterialName")
        _atom(row.get("semanticMaterialId"), f"{item}.semanticMaterialId")
        _require(row.get("surfaceIntent") in SURFACE_INTENTS, f"{item}.surfaceIntent is invalid")
        _require(row.get("cullAuthority") in CULL_AUTHORITIES, f"{item}.cullAuthority is invalid")
        if row["surfaceIntent"] != "OPAQUE_SINGLE_SIDED":
            _require(row["cullAuthority"] == "OFF_OR_EXPLICIT_DOUBLE_SIDED", f"{item} two-sided surface lacks Cull-off authority")
        roles = [_object(role, f"{item}.textureRoles[{role_index}]") for role_index, role in enumerate(_array(row.get("textureRoles"), f"{item}.textureRoles", nonempty=True))]
        properties = [_text(role.get("property"), f"{item}.textureRoles.property") for role in roles]
        _require(len(properties) == len(set(properties)), f"{item}.textureRoles repeats a property")
        _require("_MainTex" in properties, f"{item}.textureRoles must explicitly declare _MainTex")
        for role_index, role in enumerate(roles):
            _validate_texture_role(role, f"{item}.textureRoles[{role_index}]", verify_files)
        appearance = _object(row.get("appearanceSource"), f"{item}.appearanceSource")
        _closed(
            appearance,
            {
                "sourceBundle",
                "sourceBundleSha256",
                "sourceMaterialName",
                "sourceMaterialPathId",
                "nonTextureAppearanceFingerprint",
                "fullAppearanceFingerprint",
                "fingerprintAuthorityId",
                "fingerprintAuthorityFile",
                "fingerprintAuthorityFileSha256",
                "textureMode",
                "textureOverrides",
            },
            f"{item}.appearanceSource",
        )
        _validate_exact_file(appearance.get("sourceBundle"), appearance.get("sourceBundleSha256"), f"{item}.appearanceSource.sourceBundle", verify_files)
        _text(appearance.get("sourceMaterialName"), f"{item}.appearanceSource.sourceMaterialName")
        _require(isinstance(appearance.get("sourceMaterialPathId"), int) and not isinstance(appearance.get("sourceMaterialPathId"), bool) and appearance["sourceMaterialPathId"] != 0, f"{item}.appearanceSource.sourceMaterialPathId must be non-zero")
        _hash(appearance.get("nonTextureAppearanceFingerprint"), f"{item}.appearanceSource.nonTextureAppearanceFingerprint")
        _hash(appearance.get("fullAppearanceFingerprint"), f"{item}.appearanceSource.fullAppearanceFingerprint")
        _validate_fingerprint_authority(appearance, f"{item}.appearanceSource", verify_files)
        texture_mode = appearance.get("textureMode")
        _require(texture_mode in {"SOURCE_EXACT", "DECLARED_OVERRIDES"}, f"{item}.appearanceSource.textureMode is invalid")
        overrides = appearance.get("textureOverrides", [])
        _array(overrides, f"{item}.appearanceSource.textureOverrides")
        if texture_mode == "SOURCE_EXACT":
            _require(not overrides, f"{item}.appearanceSource SOURCE_EXACT cannot declare overrides")
        else:
            _require(bool(overrides), f"{item}.appearanceSource DECLARED_OVERRIDES requires overrides")
            seen_properties: set[str] = set()
            for override_index, override_value in enumerate(overrides):
                override = _object(override_value, f"{item}.appearanceSource.textureOverrides[{override_index}]")
                _closed(override, {"property", "targetTextureName"}, f"{item}.appearanceSource.textureOverrides[{override_index}]")
                prop = _text(override.get("property"), f"{item}.appearanceSource.textureOverrides[{override_index}].property")
                _require(prop not in seen_properties, f"{item}.appearanceSource.textureOverrides repeats {prop}")
                seen_properties.add(prop)
                _text(override.get("targetTextureName"), f"{item}.appearanceSource.textureOverrides[{override_index}].targetTextureName")
    return rows


def _validate_runtime_parent(slot: Mapping[str, Any], label: str) -> None:
    runtime_parent = slot.get("runtimeParent")
    if slot["route"] in LOCAL_ACCESSORY_ROUTES:
        runtime_parent = _object(runtime_parent, f"{label}.runtimeParent")
        _closed(
            runtime_parent,
            {
                "mode",
                "coordinateAuthority",
                "parentAnchor",
                "makerParentAnchor",
                "sourceAnchorName",
                "sourceAnchorFullPath",
                "sourceAnchorKind",
                "payloadRootName",
                "matrixConvention",
            },
            f"{label}.runtimeParent",
        )
        _require(runtime_parent.get("mode") == "SOURCE_ANCHOR_INVERSE_BELOW_N_MOVE", f"{label}.runtimeParent.mode is invalid")
        _require(runtime_parent.get("coordinateAuthority") == "P3_ACCEPTED_SOURCE_ANCHOR_WORLD_INVERSE", f"{label}.runtimeParent.coordinateAuthority is invalid")
        parent = _text(runtime_parent.get("parentAnchor"), f"{label}.runtimeParent.parentAnchor")
        maker = _text(runtime_parent.get("makerParentAnchor"), f"{label}.runtimeParent.makerParentAnchor")
        source = _text(runtime_parent.get("sourceAnchorName"), f"{label}.runtimeParent.sourceAnchorName")
        _require(parent == maker == source, f"{label}.runtimeParent Parent/source anchor identity mismatch")
        full_path = _text(runtime_parent.get("sourceAnchorFullPath"), f"{label}.runtimeParent.sourceAnchorFullPath")
        _require(full_path.replace("\\", "/").rstrip("/").split("/")[-1] == source, f"{label}.runtimeParent sourceAnchorFullPath does not end at sourceAnchorName")
        _require(runtime_parent.get("sourceAnchorKind") in {"OBJECT", "BONE", "EMPTY"}, f"{label}.runtimeParent.sourceAnchorKind is invalid")
        _require(runtime_parent.get("payloadRootName") == "__kk_runtime_parent_rebase", f"{label}.runtimeParent.payloadRootName is invalid")
        _require(runtime_parent.get("matrixConvention") == "SB3_UNITY_ROW_MAJOR_M41_M42_M43", f"{label}.runtimeParent.matrixConvention is invalid")
    else:
        _require(runtime_parent is None, f"{label}.runtimeParent is forbidden for {slot['route']}")


def _validate_slots(
    job: Mapping[str, Any],
    sources: Mapping[str, Mapping[str, Any]],
    verify_files: bool,
) -> dict[str, Mapping[str, Any]]:
    rows = [_object(row, f"slots[{index}]") for index, row in enumerate(_array(job.get("slots"), "slots", nonempty=True))]
    slots = _unique(rows, "id", "slots")
    semantic_signatures: dict[str, dict[str, Any]] = {}
    target_semantics: dict[str, str] = {}
    authority_semantics: dict[str, tuple[str, str | None]] = {}
    for slot_id, row in slots.items():
        label = f"slots[{slot_id}]"
        _closed(
            row,
            {
                "id",
                "sourceAuthorityId",
                "route",
                "gameCategory",
                "slotSemantic",
                "stateKind",
                "stateGroupId",
                "rootMode",
                "rootBone",
                "renameRootTo",
                "frameHierarchyRoot",
                "rendererHostMatrixMode",
                "outputMode",
                "includeLocalRootSubtree",
                "includePositiveAuxiliarySubtrees",
                "runtimeParent",
                "renderers",
                "collection",
                "outputStem",
                "expectedMeshCount",
                "expectedPositiveBoneCount",
                "expectedClosureBoneCount",
            },
            label,
        )
        source_id = _atom(row.get("sourceAuthorityId"), f"{label}.sourceAuthorityId")
        _require(source_id in sources, f"{label} references unknown sourceAuthorityId={source_id}")
        route = row.get("route")
        _require(route in ROUTES, f"{label}.route is invalid")
        category = _text(row.get("gameCategory"), f"{label}.gameCategory")
        semantic = _text(row.get("slotSemantic"), f"{label}.slotSemantic")
        if route == "CLOTHES":
            _require(semantic in CLOTHING_CATEGORY_BY_SEMANTIC, f"{label}.slotSemantic is invalid for clothing")
            _require(category == CLOTHING_CATEGORY_BY_SEMANTIC[semantic], f"{label} {semantic} must use {CLOTHING_CATEGORY_BY_SEMANTIC[semantic]}, not {category}")
        elif route == "ACCESSORY_CLOTHES":
            _require(category in ACCESSORY_CATEGORIES, f"{label}.gameCategory is invalid for ACCESSORY_CLOTHES")
            _require(semantic == "ACCESSORY", f"{label}.slotSemantic must be ACCESSORY")
        else:
            _require(category in ACCESSORY_CATEGORIES, f"{label}.gameCategory is invalid for an ordinary accessory")
            _require(semantic == "ACCESSORY", f"{label}.slotSemantic must be ACCESSORY")
        state_kind = row.get("stateKind")
        _require(state_kind in {"SINGLE", "NORMAL", "HALF_OFF"}, f"{label}.stateKind is invalid")
        root_mode = row.get("rootMode")
        output_mode = row.get("outputMode")
        host_mode = row.get("rendererHostMatrixMode")
        renderers = [_object(renderer, f"{label}.renderers[{index}]") for index, renderer in enumerate(_array(row.get("renderers"), f"{label}.renderers", nonempty=True))]
        renderer_map = _unique(renderers, "rendererId", f"{label}.renderers")
        declared_sources: set[str] = set()
        for renderer_id, renderer in renderer_map.items():
            renderer_label = f"{label}.renderers[{renderer_id}]"
            _closed(
                renderer,
                {
                    "rendererId",
                    "sourceObjects",
                    "importedMeshName",
                    "expectedPositiveBoneCount",
                    "expectedClosureBoneCount",
                    "materialBindings",
                },
                renderer_label,
            )
            source_objects = [_text(name, f"{renderer_label}.sourceObjects") for name in _array(renderer.get("sourceObjects"), f"{renderer_label}.sourceObjects", nonempty=True)]
            _require(len(source_objects) == len(set(source_objects)), f"{renderer_label}.sourceObjects repeats a name")
            _require(not declared_sources.intersection(source_objects), f"{label} repeats source object ownership")
            declared_sources.update(source_objects)
            imported_name = _text(renderer.get("importedMeshName"), f"{renderer_label}.importedMeshName")
            for count_field in ("expectedPositiveBoneCount", "expectedClosureBoneCount"):
                value = renderer.get(count_field)
                _require(isinstance(value, int) and not isinstance(value, bool) and value > 0, f"{renderer_label}.{count_field} must be positive")
            bindings = _validate_material_bindings(renderer, renderer_label, verify_files)
            for binding in bindings:
                semantic_id = binding["semanticMaterialId"]
                signature = _appearance_signature(binding)
                if semantic_id in semantic_signatures:
                    _require(semantic_signatures[semantic_id] == signature, f"semanticMaterialId {semantic_id} maps to conflicting material authority")
                else:
                    semantic_signatures[semantic_id] = signature
                target_name = binding["targetMaterialName"]
                if target_name in target_semantics:
                    _require(target_semantics[target_name] == semantic_id, f"target material {target_name} maps to multiple semantics")
                target_semantics[target_name] = semantic_id
                appearance = binding["appearanceSource"]
                authority_key = canonical_sha256(appearance)
                group = binding.get("appearanceEquivalenceGroup")
                if authority_key in authority_semantics and authority_semantics[authority_key][0] != semantic_id:
                    previous_group = authority_semantics[authority_key][1]
                    _require(bool(group) and group == previous_group, f"different semantic materials share one appearance authority without an equivalence group")
                else:
                    authority_semantics[authority_key] = (semantic_id, group)
        if route in CLOTHES_ROUTES:
            _require(root_mode == "CF_J_ROOT" and row.get("rootBone") == "cf_j_root", f"{label} clothes route requires CF_J_ROOT/cf_j_root")
            _require(output_mode == "JOINED_CLOTHES", f"{label} clothes route requires JOINED_CLOTHES")
            _require(host_mode == "MATCH_ARMATURE_WORLD", f"{label} clothes route requires MATCH_ARMATURE_WORLD")
            _require(len(renderers) == 1 and renderers[0]["importedMeshName"] == "M_Body", f"{label} clothes route requires one M_Body renderer")
        else:
            _require(root_mode == "LOCAL_ROOT", f"{label} ordinary accessory requires LOCAL_ROOT")
            _require(output_mode == "PER_SOURCE_RENDERER", f"{label} ordinary accessory requires PER_SOURCE_RENDERER")
            _require(host_mode == "IDENTITY", f"{label} ordinary accessory requires IDENTITY renderer host")
            _require(all(renderer["importedMeshName"] != "M_Body" and len(renderer["sourceObjects"]) == 1 for renderer in renderers), f"{label} ordinary accessory cannot masquerade as M_Body or merge source objects")
        for count_field in ("expectedMeshCount", "expectedPositiveBoneCount", "expectedClosureBoneCount"):
            value = row.get(count_field)
            _require(isinstance(value, int) and not isinstance(value, bool) and value > 0, f"{label}.{count_field} must be positive")
        _require(
            row["expectedMeshCount"] == len(declared_sources),
            f"{label}.expectedMeshCount must equal the unique declared source object count",
        )
        _validate_runtime_parent(row, label)
    return slots


def _validate_independent_acceptance_descriptor(
    group: Mapping[str, Any],
    group_id: str,
    verify_files: bool,
) -> None:
    descriptor = _object(group.get("independentP3Acceptance"), f"stateGroups[{group_id}].independentP3Acceptance")
    _closed(descriptor, {"path", "sha256", "status"}, f"stateGroups[{group_id}].independentP3Acceptance")
    _require(descriptor.get("status") == INDEPENDENT_ACCEPTANCE_STATUS, f"stateGroups[{group_id}] independent acceptance status is invalid")
    path = _validate_exact_file(descriptor.get("path"), descriptor.get("sha256"), f"stateGroups[{group_id}].independentP3Acceptance", verify_files)
    if verify_files:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        _require(document.get("schema") == INDEPENDENT_ACCEPTANCE_SCHEMA, f"stateGroups[{group_id}] independent acceptance schema is invalid")
        _require(document.get("status") == INDEPENDENT_ACCEPTANCE_STATUS, f"stateGroups[{group_id}] independent acceptance file did not pass")
        _require(document.get("stateGroupId") == group_id, f"stateGroups[{group_id}] independent acceptance file targets another group")
        _require(document.get("userAccepted") is True, f"stateGroups[{group_id}] independent acceptance lacks user acceptance")


def _validate_state_group_job_shape(
    job: Mapping[str, Any],
    slots: Mapping[str, Mapping[str, Any]],
    verify_files: bool,
) -> dict[str, Mapping[str, Any]]:
    rows = [_object(row, f"stateGroups[{index}]") for index, row in enumerate(_array(job.get("stateGroups"), "stateGroups"))]
    groups = _unique(rows, "id", "stateGroups") if rows else {}
    referenced_state_slots: set[str] = set()
    for group_id, group in groups.items():
        label = f"stateGroups[{group_id}]"
        _closed(
            group,
            {
                "id",
                "gameCategory",
                "slotSemantic",
                "mode",
                "normalSlotId",
                "halfOffSlotId",
                "halfOffRigImportAllowed",
                "halfOffWeightPolicy",
                "rendererPairs",
                "independentP3Acceptance",
            },
            label,
        )
        _require(group.get("mode") == "ONE_RIG_FROM_REND_NORMAL01", f"{label}.mode is invalid")
        _require(group.get("halfOffRigImportAllowed") is False, f"{label} must forbid a second half-off rig")
        policy = group.get("halfOffWeightPolicy")
        _require(policy in {DEFAULT_REUSE, EXPLICIT_INDEPENDENT}, f"{label}.halfOffWeightPolicy is invalid")
        normal_id = _atom(group.get("normalSlotId"), f"{label}.normalSlotId")
        half_id = _atom(group.get("halfOffSlotId"), f"{label}.halfOffSlotId")
        _require(normal_id != half_id and normal_id in slots and half_id in slots, f"{label} references invalid state slots")
        normal_slot = slots[normal_id]
        half_slot = slots[half_id]
        _require(normal_slot.get("stateKind") == "NORMAL" and half_slot.get("stateKind") == "HALF_OFF", f"{label} normal/half slot kinds are invalid")
        _require(normal_slot.get("stateGroupId") == group_id and half_slot.get("stateGroupId") == group_id, f"{label} slot stateGroupId mismatch")
        _require(normal_slot["gameCategory"] == half_slot["gameCategory"] == group.get("gameCategory"), f"{label} gameCategory mismatch")
        _require(normal_slot["slotSemantic"] == half_slot["slotSemantic"] == group.get("slotSemantic"), f"{label} slotSemantic mismatch")
        pairs = [_object(pair, f"{label}.rendererPairs[{index}]") for index, pair in enumerate(_array(group.get("rendererPairs"), f"{label}.rendererPairs", nonempty=True))]
        for pair_index, pair in enumerate(pairs):
            _closed(pair, {"normalRendererId", "halfOffRendererId"}, f"{label}.rendererPairs[{pair_index}]")
        normal_renderers = {renderer["rendererId"] for renderer in normal_slot["renderers"]}
        half_renderers = {renderer["rendererId"] for renderer in half_slot["renderers"]}
        pair_normal = [_atom(pair.get("normalRendererId"), f"{label}.rendererPairs.normalRendererId") for pair in pairs]
        pair_half = [_atom(pair.get("halfOffRendererId"), f"{label}.rendererPairs.halfOffRendererId") for pair in pairs]
        _require(len(pair_normal) == len(set(pair_normal)) and set(pair_normal) == normal_renderers, f"{label}.rendererPairs must cover every normal renderer exactly once")
        _require(len(pair_half) == len(set(pair_half)) and set(pair_half) == half_renderers, f"{label}.rendererPairs must cover every half-off renderer exactly once")
        if policy == DEFAULT_REUSE:
            _require(group.get("independentP3Acceptance") is None, f"{label} default reuse cannot carry an independent acceptance")
        else:
            _validate_independent_acceptance_descriptor(group, group_id, verify_files)
        _require(normal_id not in referenced_state_slots and half_id not in referenced_state_slots, f"{label} reuses a slot already owned by another state group")
        referenced_state_slots.update({normal_id, half_id})
    for slot_id, slot in slots.items():
        if slot["stateKind"] in {"NORMAL", "HALF_OFF"}:
            _require(slot_id in referenced_state_slots, f"slots[{slot_id}] is a state renderer but is not owned by stateGroups")
        else:
            _require(slot.get("stateGroupId") is None, f"slots[{slot_id}] SINGLE state cannot declare stateGroupId")
    return groups


def validate_job(
    document: Mapping[str, Any],
    *,
    verify_files: bool = True,
    require_output_absent: bool = True,
) -> dict[str, Any]:
    job = _object(document, "job")
    _closed(
        job,
        {
            "schema",
            "executionMode",
            "sourceAuthorities",
            "outputRoot",
            "export",
            "slots",
            "stateGroups",
            "forbiddenNameTokens",
            "excludedCollections",
            "p5Allowed",
            "packageAllowed",
            "deployAllowed",
        },
        "job",
    )
    _require(job.get("schema") == JOB_SCHEMA, f"unsupported job schema: {job.get('schema')!r}")
    _require(job.get("executionMode") in {STRICT_MODE, RAPID_MODE}, "executionMode is invalid")
    _require(job.get("p5Allowed") is False, "P5 must remain closed")
    _require(job.get("packageAllowed") is False, "packaging must remain closed")
    _require(job.get("deployAllowed") is False, "deployment must remain closed")
    output_root = Path(_text(job.get("outputRoot"), "outputRoot")).resolve()
    if require_output_absent:
        _require(not output_root.exists(), f"fail-if-exists: {output_root}")
    _validate_export_settings(job)
    sources = _validate_source_authorities(job, verify_files)
    slots = _validate_slots(job, sources, verify_files)
    groups = _validate_state_group_job_shape(job, slots, verify_files)
    forbidden = [_text(value, "forbiddenNameTokens") for value in _array(job.get("forbiddenNameTokens"), "forbiddenNameTokens")]
    _require(len(forbidden) == len(set(token.casefold() for token in forbidden)), "forbiddenNameTokens contains duplicates")
    excluded = _array(job.get("excludedCollections"), "excludedCollections")
    for index, value in enumerate(excluded):
        row = _object(value, f"excludedCollections[{index}]")
        _closed(row, {"sourceAuthorityId", "collection", "reason"}, f"excludedCollections[{index}]")
        source_id = _atom(row.get("sourceAuthorityId"), f"excludedCollections[{index}].sourceAuthorityId")
        _require(source_id in sources, f"excludedCollections[{index}] references an unknown source authority")
        _text(row.get("collection"), f"excludedCollections[{index}].collection")
        _text(row.get("reason"), f"excludedCollections[{index}].reason")
    return {
        "schema": JOB_SCHEMA,
        "jobContractSha256": canonical_sha256(job),
        "sourceAuthorityCount": len(sources),
        "slotCount": len(slots),
        "stateGroupCount": len(groups),
        "outputRoot": str(output_root),
        "p4Allowed": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def load_and_validate_job(
    path: Path,
    verify_files: bool = True,
    require_output_absent: bool = True,
) -> dict[str, Any]:
    job_path = Path(path)
    _require(job_path.is_file(), f"job is missing: {job_path}")
    document = json.loads(job_path.read_text(encoding="utf-8-sig"))
    validate_job(document, verify_files=verify_files, require_output_absent=require_output_absent)
    return document


def _slot_verdict_map(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    rows = list(slot_verdicts.values()) if isinstance(slot_verdicts, Mapping) else list(slot_verdicts)
    result: dict[str, Mapping[str, Any]] = {}
    expected_job_hash = canonical_sha256(job)
    slots = {slot["id"]: slot for slot in job["slots"]}
    for index, value in enumerate(rows):
        verdict = _object(value, f"slotVerdicts[{index}]")
        _closed(
            verdict,
            {
                "schema",
                "status",
                "slot",
                "jobContractSha256",
                "sourceAuthorityId",
                "gameCategory",
                "slotSemantic",
                "stateKind",
                "skinAuthorities",
                "materialSemanticHandoff",
                "runtimeParentAuthority",
                "contractSha256",
            },
            f"slotVerdicts[{index}]",
        )
        _require(verdict.get("schema") == SLOT_VERDICT_SCHEMA, f"slotVerdicts[{index}] schema is not V004")
        _require(verdict.get("status") == SLOT_PASS, f"slotVerdicts[{index}] did not pass V004")
        slot_id = _atom(verdict.get("slot"), f"slotVerdicts[{index}].slot")
        _require(slot_id in slots and slot_id not in result, f"slotVerdicts contains an unknown or duplicate slot={slot_id}")
        slot = slots[slot_id]
        _require(_hash(verdict.get("jobContractSha256"), f"slotVerdicts[{slot_id}].jobContractSha256") == expected_job_hash, f"slotVerdicts[{slot_id}] belongs to another job")
        for field in ("sourceAuthorityId", "gameCategory", "slotSemantic", "stateKind"):
            _require(verdict.get(field) == slot.get(field), f"slotVerdicts[{slot_id}].{field} mismatch")
        _validate_recorded_contract_hash(verdict, f"slotVerdicts[{slot_id}]")
        skin_rows = [_object(row, f"slotVerdicts[{slot_id}].skinAuthorities[{skin_index}]") for skin_index, row in enumerate(_array(verdict.get("skinAuthorities"), f"slotVerdicts[{slot_id}].skinAuthorities", nonempty=True))]
        skin_map = _unique(skin_rows, "rendererId", f"slotVerdicts[{slot_id}].skinAuthorities")
        expected_renderers = {renderer["rendererId"] for renderer in slot["renderers"]}
        _require(set(skin_map) == expected_renderers, f"slotVerdicts[{slot_id}] skinAuthorities do not cover every renderer")
        for renderer_id, skin in skin_map.items():
            _closed(
                skin,
                {
                    "rendererId",
                    "rigRestFingerprint",
                    "bonePaletteFingerprint",
                    "positiveWeightFingerprint",
                    "topologyFingerprint",
                    "weightAuthority",
                },
                f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}]",
            )
            for fingerprint in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint", "topologyFingerprint"):
                _hash(skin.get(fingerprint), f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}].{fingerprint}")
            _require(skin.get("weightAuthority") in WEIGHT_AUTHORITIES, f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}].weightAuthority is invalid")
        material = _object(verdict.get("materialSemanticHandoff"), f"slotVerdicts[{slot_id}].materialSemanticHandoff")
        _closed(material, {"status", "path", "sha256"}, f"slotVerdicts[{slot_id}].materialSemanticHandoff")
        _require(material.get("status") == MATERIAL_HANDOFF_PASS, f"slotVerdicts[{slot_id}] material handoff did not pass")
        _text(material.get("path"), f"slotVerdicts[{slot_id}].materialSemanticHandoff.path")
        _hash(material.get("sha256"), f"slotVerdicts[{slot_id}].materialSemanticHandoff.sha256")
        runtime = verdict.get("runtimeParentAuthority")
        if slot["route"] in LOCAL_ACCESSORY_ROUTES:
            runtime = _object(runtime, f"slotVerdicts[{slot_id}].runtimeParentAuthority")
            _closed(
                runtime,
                {
                    "status",
                    "path",
                    "sha256",
                    "parentAnchor",
                    "makerParentAnchor",
                    "sourceAnchorName",
                    "sourceAnchorFullPath",
                    "payloadRootName",
                    "matrixConvention",
                    "payloadRootLocalMatrix",
                },
                f"slotVerdicts[{slot_id}].runtimeParentAuthority",
            )
            _require(runtime.get("status") == RUNTIME_PARENT_PASS, f"slotVerdicts[{slot_id}] runtime Parent authority did not pass")
            _text(runtime.get("path"), f"slotVerdicts[{slot_id}].runtimeParentAuthority.path")
            _hash(runtime.get("sha256"), f"slotVerdicts[{slot_id}].runtimeParentAuthority.sha256")
            job_runtime = slot["runtimeParent"]
            for field in ("parentAnchor", "makerParentAnchor", "sourceAnchorName", "sourceAnchorFullPath", "payloadRootName", "matrixConvention"):
                _require(runtime.get(field) == job_runtime.get(field), f"slotVerdicts[{slot_id}].runtimeParentAuthority.{field} mismatch")
            matrix = _array(runtime.get("payloadRootLocalMatrix"), f"slotVerdicts[{slot_id}].runtimeParentAuthority.payloadRootLocalMatrix")
            _require(len(matrix) == 16 and all(isinstance(number, (int, float)) and not isinstance(number, bool) and math.isfinite(float(number)) for number in matrix), f"slotVerdicts[{slot_id}] runtime Parent matrix is invalid")
        else:
            _require(runtime is None, f"slotVerdicts[{slot_id}] unexpectedly carries a runtime Parent authority")
        result[slot_id] = verdict
    _require(set(result) == set(slots), f"slotVerdicts must contain exactly one V004 verdict for every job slot")
    return result


def _skin_by_renderer(verdict: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {row["rendererId"]: row for row in verdict["skinAuthorities"]}


def _load_independent_acceptance(group: Mapping[str, Any], group_id: str) -> dict[str, Any]:
    descriptor = group["independentP3Acceptance"]
    path = Path(descriptor["path"]).resolve()
    _require(path.is_file(), f"stateGroups[{group_id}] independent acceptance file is missing")
    _require(sha256_file(path) == str(descriptor["sha256"]).upper(), f"stateGroups[{group_id}] independent acceptance hash changed")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(document.get("schema") == INDEPENDENT_ACCEPTANCE_SCHEMA, f"stateGroups[{group_id}] independent acceptance schema is invalid")
    _require(document.get("status") == INDEPENDENT_ACCEPTANCE_STATUS and document.get("userAccepted") is True, f"stateGroups[{group_id}] independent acceptance did not pass user acceptance")
    _require(document.get("stateGroupId") == group_id, f"stateGroups[{group_id}] independent acceptance targets another state group")
    return document


def validate_state_groups(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    validate_job(job, verify_files=False, require_output_absent=False)
    verdicts = _slot_verdict_map(job, slot_verdicts)
    sources = {row["id"]: row for row in job["sourceAuthorities"]}
    authorities: list[dict[str, Any]] = []
    for group in job["stateGroups"]:
        group_id = group["id"]
        normal_slot = next(row for row in job["slots"] if row["id"] == group["normalSlotId"])
        half_slot = next(row for row in job["slots"] if row["id"] == group["halfOffSlotId"])
        normal_skin = _skin_by_renderer(verdicts[normal_slot["id"]])
        half_skin = _skin_by_renderer(verdicts[half_slot["id"]])
        policy = group["halfOffWeightPolicy"]
        pair_authorities: list[dict[str, Any]] = []
        for pair in group["rendererPairs"]:
            normal = normal_skin[pair["normalRendererId"]]
            half = half_skin[pair["halfOffRendererId"]]
            _require(normal["weightAuthority"] == "ACCEPTED_P3_STATE_UNMODIFIED", f"stateGroups[{group_id}] normal renderer lacks accepted-P3 weight authority")
            _require(normal["rigRestFingerprint"].upper() == half["rigRestFingerprint"].upper(), f"stateGroups[{group_id}] rigRestFingerprint drift")
            _require(normal["bonePaletteFingerprint"].upper() == half["bonePaletteFingerprint"].upper(), f"stateGroups[{group_id}] bonePaletteFingerprint drift")
            if policy == DEFAULT_REUSE:
                _require(half["weightAuthority"] == "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED", f"stateGroups[{group_id}] default half-off weight authority is invalid")
                _require(normal["topologyFingerprint"].upper() == half["topologyFingerprint"].upper(), "BLOCKED_HALF_OFF_WEIGHT_REUSE_INCOMPATIBLE: topology differs")
                _require(normal["positiveWeightFingerprint"].upper() == half["positiveWeightFingerprint"].upper(), "BLOCKED_HALF_OFF_WEIGHT_REUSE_INCOMPATIBLE: positive weights differ")
            else:
                _require(half["weightAuthority"] == EXPLICIT_INDEPENDENT, f"stateGroups[{group_id}] independent half-off weight authority is invalid")
            pair_authorities.append(
                {
                    "normalRendererId": pair["normalRendererId"],
                    "halfOffRendererId": pair["halfOffRendererId"],
                    "rigRestFingerprint": normal["rigRestFingerprint"].upper(),
                    "bonePaletteFingerprint": normal["bonePaletteFingerprint"].upper(),
                    "normalTopologyFingerprint": normal["topologyFingerprint"].upper(),
                    "halfOffTopologyFingerprint": half["topologyFingerprint"].upper(),
                    "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"].upper(),
                    "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"].upper(),
                    "normalWeightAuthority": normal["weightAuthority"],
                    "halfOffWeightAuthority": half["weightAuthority"],
                }
            )
        independent_receipt: dict[str, Any] | None = None
        if policy == EXPLICIT_INDEPENDENT:
            acceptance = _load_independent_acceptance(group, group_id)
            normal_source = sources[normal_slot["sourceAuthorityId"]]
            half_source = sources[half_slot["sourceAuthorityId"]]
            _require(acceptance.get("normalSourceSha256", "").upper() == normal_source["sourceSha256"].upper(), f"stateGroups[{group_id}] independent acceptance normal source mismatch")
            _require(acceptance.get("halfOffSourceSha256", "").upper() == half_source["sourceSha256"].upper(), f"stateGroups[{group_id}] independent acceptance half-off source mismatch")
            accepted_pairs = acceptance.get("rendererPairs")
            _require(isinstance(accepted_pairs, list) and len(accepted_pairs) == len(pair_authorities), f"stateGroups[{group_id}] independent acceptance renderer pair count mismatch")
            accepted_by_ids = {
                (row.get("normalRendererId"), row.get("halfOffRendererId")): row
                for row in accepted_pairs
                if isinstance(row, dict)
            }
            for observed in pair_authorities:
                key = (observed["normalRendererId"], observed["halfOffRendererId"])
                accepted = accepted_by_ids.get(key)
                _require(accepted is not None, f"stateGroups[{group_id}] independent acceptance misses renderer pair {key}")
                for field in (
                    "rigRestFingerprint",
                    "bonePaletteFingerprint",
                    "normalTopologyFingerprint",
                    "halfOffTopologyFingerprint",
                    "normalPositiveWeightFingerprint",
                    "halfOffPositiveWeightFingerprint",
                ):
                    _require(str(accepted.get(field, "")).upper() == observed[field], f"stateGroups[{group_id}] independent acceptance {field} does not cover the observed payload")
            independent_receipt = {
                "path": str(Path(group["independentP3Acceptance"]["path"]).resolve()),
                "sha256": group["independentP3Acceptance"]["sha256"].upper(),
                "status": INDEPENDENT_ACCEPTANCE_STATUS,
                "userAccepted": True,
            }
        authority: dict[str, Any] = {
            "schema": STATE_AUTHORITY_SCHEMA,
            "status": STATE_AUTHORITY_PASS,
            "stateGroupId": group_id,
            "gameCategory": group["gameCategory"],
            "slotSemantic": group["slotSemantic"],
            "mode": "ONE_RIG_FROM_REND_NORMAL01",
            "normalSlotId": normal_slot["id"],
            "halfOffSlotId": half_slot["id"],
            "halfOffRigImportAllowed": False,
            "halfOffWeightPolicy": policy,
            "rendererPairs": pair_authorities,
            "independentP3Acceptance": independent_receipt,
            "secondSkeletonImported": False,
            "weightsGenerated": False,
            "weightsNormalized": False,
            "bindposesRecomputed": False,
            "p4Allowed": True,
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        }
        authorities.append(_attach_contract_hash(authority))
    return authorities


def build_batch_authority(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    verdicts = _slot_verdict_map(job, slot_verdicts)
    state_authorities = validate_state_groups(job, verdicts)
    batch = {
        "schema": BATCH_SCHEMA,
        "status": BATCH_PASS,
        "jobContractSha256": canonical_sha256(job),
        "slotCount": len(verdicts),
        "slots": [
            {
                "slot": slot_id,
                "status": verdicts[slot_id]["status"],
                "verdictContractSha256": verdicts[slot_id]["contractSha256"],
            }
            for slot_id in sorted(verdicts)
        ],
        "stateAuthorities": state_authorities,
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    return _attach_contract_hash(batch)


def validate_batch_authority(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
    batch: Mapping[str, Any],
) -> dict[str, Any]:
    expected = build_batch_authority(job, slot_verdicts)
    _validate_recorded_contract_hash(batch, "batch")
    _require(dict(batch) == expected, "batch authority does not exactly match the V004 slot/state facts")
    return expected


__all__ = [
    "BATCH_PASS",
    "BATCH_SCHEMA",
    "ContractError",
    "DEFAULT_REUSE",
    "EXPLICIT_INDEPENDENT",
    "JOB_SCHEMA",
    "SLOT_PASS",
    "SLOT_VERDICT_SCHEMA",
    "build_batch_authority",
    "canonical_sha256",
    "json_pointer_get",
    "load_and_validate_job",
    "sha256_file",
    "validate_batch_authority",
    "validate_job",
    "validate_state_groups",
]
