from __future__ import annotations

"""State-local P3 material handoff validation for clothing V010 R003.

The immutable V010 R001 core accepts one normal-state material handoff.  That
is insufficient when a half-off renderer has a compact, state-local material
slot order.  This extension resolves both handoffs from the already-pinned P3
R005 state authority and validates each renderer against its own authority.

It does not rewrite the P4 job, material semantics, meshes, weights, or bundle
payload.  The normal handoff in ``materialContract`` remains the required
anchor and must be byte-identical to the normal descriptor in the state
authority.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable, Mapping


SHA256_RE = re.compile(r"^[0-9A-F]{64}$")
STATE_SCHEMA = "kkchara.p3-state-rig-authority.v4"
STATE_STATUS = "PASS_P3_STATE_RIG_CONTRACT_V004"
HANDOFF_SCHEMA = "kkchara.material-handoff.v1"
HANDOFF_STATUS = "PASS_P3_MATERIAL_HANDOFF"
AUDIT_SCHEMA = "kkchara.p4-state-local-material-handoff-audit.v1"
AUDIT_STATUS = "PASS_P4_STATE_LOCAL_P3_MATERIAL_HANDOFF_V010_R003"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def _read_object(path: Path, label: str) -> dict[str, Any]:
    _require(path.is_file(), f"{label} is missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(value, dict), f"{label} JSON root must be an object")
    return value


def _descriptor(value: Any, label: str) -> dict[str, str]:
    _require(isinstance(value, dict), f"{label} must be an object")
    path = Path(str(value.get("path", ""))).expanduser().resolve()
    digest = str(value.get("sha256", "")).upper()
    _require(bool(str(path)) and SHA256_RE.fullmatch(digest) is not None, f"{label} descriptor is invalid")
    _require(path.is_file(), f"{label} is missing: {path}")
    _require(_sha256_file(path) == digest, f"{label} SHA-256 changed")
    return {"path": str(path), "sha256": digest}


def _validate_contract_hash(document: Mapping[str, Any], label: str) -> None:
    expected = str(document.get("contractSha256", "")).upper()
    _require(SHA256_RE.fullmatch(expected) is not None, f"{label}.contractSha256 must be SHA256")
    payload = {key: value for key, value in document.items() if key != "contractSha256"}
    _require(_canonical_sha256(payload) == expected, f"{label}.contractSha256 changed")


def resolve_state_handoffs(document: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Return the exact state-field -> material-handoff descriptor mapping."""

    slot = document.get("slot")
    _require(isinstance(slot, dict), "slot is required for state-local material validation")
    renderers = slot.get("rendererMappings")
    _require(isinstance(renderers, list) and renderers, "rendererMappings are required")
    material = document.get("materialContract")
    _require(isinstance(material, dict), "materialContract is required")
    normal_anchor = _descriptor(
        {
            "path": material.get("p3MaterialHandoff"),
            "sha256": material.get("p3MaterialHandoffSha256"),
        },
        "materialContract.p3MaterialHandoff",
    )

    state_fields = {str(row.get("stateField", "")) for row in renderers if isinstance(row, dict)}
    has_half = "rendNormal02" in state_fields
    has_alpha = bool(state_fields & {"rendAlpha01", "rendAlpha02"})
    _require(not has_alpha, "V010 R003 requires an explicit P3 material handoff authority for alpha renderers")
    if not has_half:
        return {"rendNormal01": normal_anchor}

    state_contract = slot.get("stateRigContract")
    _require(isinstance(state_contract, dict), "multi-state material validation requires stateRigContract")
    state_descriptor = _descriptor(
        state_contract.get("p3StateRigAuthority"),
        "stateRigContract.p3StateRigAuthority",
    )
    state = _read_object(Path(state_descriptor["path"]), "P3 state-rig authority")
    _require(state.get("schema") == STATE_SCHEMA, "P3 state-rig authority schema mismatch")
    _require(state.get("status") == STATE_STATUS, "P3 state-rig authority is not passed")
    _validate_contract_hash(state, "P3 state-rig authority")
    _require(state.get("gameCategory") == slot.get("gameCategory"), "P3 state-rig authority category mismatch")
    _require(
        state.get("stateGroupId") == state_contract.get("stateGroupId"),
        "P3 state-rig authority group mismatch",
    )

    normal_evidence = state.get("normalSlotEvidence")
    half_evidence = state.get("halfOffSlotEvidence")
    _require(isinstance(normal_evidence, dict), "P3 state authority lacks normalSlotEvidence")
    _require(isinstance(half_evidence, dict), "P3 state authority lacks halfOffSlotEvidence")
    normal = _descriptor(normal_evidence.get("materialHandoff"), "normalSlotEvidence.materialHandoff")
    half = _descriptor(half_evidence.get("materialHandoff"), "halfOffSlotEvidence.materialHandoff")
    _require(normal == normal_anchor, "materialContract normal handoff does not match P3 state authority")
    _require(normal != half, "normal and half-off material handoffs must be independently pinned")
    return {"rendNormal01": normal, "rendNormal02": half}


def _exact_renderer_closure(
    handoff: Mapping[str, Any],
    renderer: Mapping[str, Any],
    *,
    state_field: str,
) -> dict[str, Any]:
    rows = renderer.get("submeshMaterials")
    _require(isinstance(rows, list) and rows, f"{state_field} submeshMaterials are missing")
    skin = renderer.get("skinAuthority")
    _require(isinstance(skin, dict), f"{state_field} skinAuthority is missing")
    source_renderer = str(skin.get("sourceRendererId", ""))
    _require(source_renderer, f"{state_field} sourceRendererId is missing")

    bindings = handoff.get("bindings")
    material_bindings = handoff.get("materialBindings")
    appearances = handoff.get("appearanceAuthorities")
    _require(isinstance(bindings, list), f"{state_field} handoff bindings are invalid")
    _require(isinstance(material_bindings, list), f"{state_field} handoff materialBindings are invalid")
    _require(isinstance(appearances, list), f"{state_field} handoff appearanceAuthorities are invalid")

    expected = [
        (
            int(row.get("submesh", -1)),
            str(row.get("semanticMaterialId", "")),
            str(row.get("materialName", "")),
        )
        for row in rows
    ]
    actual = [
        (
            int(row.get("slotIndex", -1)),
            str(row.get("semanticMaterialId", "")),
            str(row.get("material", "")),
        )
        for row in bindings
        if isinstance(row, dict) and str(row.get("renderer", "")) == source_renderer
    ]
    _require(actual == expected, f"{state_field} P3 handoff renderer-local semantic/material/slot sequence changed")
    _require(len(bindings) == len(expected), f"{state_field} P3 handoff contains another renderer or extra binding")

    expected_material = {
        (semantic, source_renderer, slot_index, material)
        for slot_index, semantic, material in expected
    }
    actual_material = {
        (
            str(row.get("semanticMaterialId", "")),
            str(row.get("object", "")),
            int(row.get("materialSlot", -1)),
            str(row.get("material", "")),
        )
        for row in material_bindings
        if isinstance(row, dict)
    }
    _require(len(actual_material) == len(material_bindings), f"{state_field} materialBindings contain duplicates")
    _require(actual_material == expected_material, f"{state_field} materialBindings are not an exact renderer closure")

    expected_semantics = {semantic for _slot, semantic, _material in expected}
    appearance_semantics = [
        str(row.get("semanticMaterialId", "")) for row in appearances if isinstance(row, dict)
    ]
    _require(len(appearance_semantics) == len(set(appearance_semantics)), f"{state_field} appearance authorities contain duplicates")
    _require(set(appearance_semantics) == expected_semantics, f"{state_field} appearance authority set is not exact")
    return {
        "stateField": state_field,
        "stateKind": renderer.get("stateKind"),
        "sourceRendererId": source_renderer,
        "rendererBindingCount": len(expected),
        "semanticMaterialIds": [semantic for _slot, semantic, _material in expected],
    }


def validate_state_local_material_handoffs(
    document: Mapping[str, Any],
    original_validator: Callable[..., dict[str, Any]],
    path: Path,
    expected_hash: str,
    *,
    game_category: str,
    renderers: list[dict[str, Any]],
    source_map_by_target: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Drop-in replacement for the immutable core's singular validator."""

    descriptors = resolve_state_handoffs(document)
    normal = descriptors["rendNormal01"]
    _require(Path(path).resolve() == Path(normal["path"]), "core normal material handoff path changed")
    _require(str(expected_hash).upper() == normal["sha256"], "core normal material handoff hash changed")

    state_audits: list[dict[str, Any]] = []
    unique_semantics: set[str] = set()
    renderer_binding_count = 0
    seen_fields: set[str] = set()
    for renderer in renderers:
        state_field = str(renderer.get("stateField", ""))
        _require(state_field in descriptors, f"No explicit P3 material handoff for {state_field}")
        _require(state_field not in seen_fields, f"Duplicate renderer material authority for {state_field}")
        seen_fields.add(state_field)
        descriptor = descriptors[state_field]
        handoff_path = Path(descriptor["path"])
        handoff = _read_object(handoff_path, f"{state_field} P3 material handoff")
        _require(handoff.get("schema") == HANDOFF_SCHEMA, f"{state_field} handoff schema mismatch")
        _require(handoff.get("status") == HANDOFF_STATUS and handoff.get("passed") is True, f"{state_field} handoff is not passed")
        _validate_contract_hash(handoff, f"{state_field} P3 material handoff")
        _require(handoff.get("gameCategory") == game_category, f"{state_field} handoff category mismatch")
        exact = _exact_renderer_closure(handoff, renderer, state_field=state_field)
        base_audit = original_validator(
            handoff_path,
            descriptor["sha256"],
            game_category=game_category,
            renderers=[renderer],
            source_map_by_target=source_map_by_target,
        )
        expected_renderer = exact["sourceRendererId"]
        _require(
            base_audit.get("rendererAuthorities") == [expected_renderer],
            f"{state_field} handoff renderer authority does not match skinAuthority",
        )
        state_audits.append({**exact, "handoff": descriptor, "coreAppearanceAudit": base_audit})
        unique_semantics.update(exact["semanticMaterialIds"])
        renderer_binding_count += int(exact["rendererBindingCount"])

    _require(set(descriptors) == seen_fields, "P3 state material authority contains an unbound state")
    return {
        "schema": AUDIT_SCHEMA,
        "status": AUDIT_STATUS,
        "gameCategory": game_category,
        "stateLocalSlotAuthority": True,
        "semanticClosureLoosened": False,
        "uniqueSemanticCount": len(unique_semantics),
        "rendererBindingCount": renderer_binding_count,
        "stateAuthorities": state_audits,
        "targetFramePathAuthority": "P4_TEMPLATE_STRUCTURE_NOT_P3_MATERIAL_HANDOFF",
    }


def source_handoff_closure(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return explicit byte pins for every state material handoff consumed."""

    descriptors = resolve_state_handoffs(document)
    rows: list[dict[str, Any]] = []
    for state_field, descriptor in sorted(descriptors.items()):
        path = Path(descriptor["path"])
        rows.append(
            {
                "stateField": state_field,
                "path": str(path),
                "bytes": path.stat().st_size,
                "sha256": descriptor["sha256"],
            }
        )
    return rows
