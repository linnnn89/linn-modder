from __future__ import annotations

"""Closed adapter from historical P3 job v2 to the released V001 dependency.

The R005 release manifest pins the V001 exporter as an immutable dependency.
This adapter is deliberately restricted to CF_J_ROOT clothes routes.  A
LOCAL_ROOT job must use the R006 axis-neutral contract and is never normalized
through this compatibility path.
"""

from pathlib import Path
from typing import Any, Mapping


LEGACY_V2_SCHEMA = "kkchara.blender.p3-fbx-export-job.v2"
NORMALIZED_V1_SCHEMA = "kkchara.p3-fbx-export-job.v1"
LEGACY_SCHEMAS = {LEGACY_V2_SCHEMA, NORMALIZED_V1_SCHEMA}
COMPAT_MODE = "ACCEPTED_V001_CF_J_ROOT_COMPAT_V001"

_JOB_FIELDS = {
    "schema",
    "sourceBlend",
    "sourceSha256",
    "outputRoot",
    "referenceCollection",
    "export",
    "slots",
    "forbiddenNameTokens",
    "excludedCollections",
    "excludedObjects",
    "exporterCompatibilityFix",
    "p5Allowed",
    "packageAllowed",
    "deployAllowed",
}
_SLOT_FIELDS = {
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
    "renderers",
    "outputStem",
    "collection",
    "expectedMeshCount",
    "expectedPositiveBoneCount",
    "expectedClosureBoneCount",
    "sb3PostImportRendererRotation",
}
_RENDERER_FIELDS = {
    "sourceObjects",
    "importedMeshName",
    "expectedPositiveBoneCount",
    "expectedClosureBoneCount",
}
_EXPORT_FIELDS = {
    "globalScale",
    "applyUnitScale",
    "applyScaleOptions",
    "axisForward",
    "axisUp",
    "bakeSpaceTransform",
    "addLeafBones",
    "bakeAnimation",
    "useArmatureDeformOnly",
}


def _object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return dict(value)


def _closed(value: Mapping[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"{label} contains unsupported field(s): {', '.join(unknown)}")


def _nonempty_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def normalize_legacy_v2_cf_j_root_job(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return a strict V001 job without mutating the pinned historical seed."""

    job = _object(document, "legacy P3 job")
    _closed(job, _JOB_FIELDS, "legacy P3 job")
    if job.get("schema") not in LEGACY_SCHEMAS:
        raise ValueError(f"unsupported legacy P3 schema: {job.get('schema')!r}")
    if any(job.get(field) is not False for field in ("p5Allowed", "packageAllowed", "deployAllowed")):
        raise ValueError("legacy P3 job opened a downstream boundary")

    source = Path(_nonempty_text(job.get("sourceBlend"), "sourceBlend")).resolve()
    output = Path(_nonempty_text(job.get("outputRoot"), "outputRoot")).resolve()
    digest = _nonempty_text(job.get("sourceSha256"), "sourceSha256").upper()
    if len(digest) != 64 or any(ch not in "0123456789ABCDEF" for ch in digest):
        raise ValueError("sourceSha256 must be an exact uppercase-compatible SHA-256")

    export = _object(job.get("export"), "export")
    _closed(export, _EXPORT_FIELDS, "export")
    slots_value = job.get("slots")
    if not isinstance(slots_value, list) or not slots_value:
        raise ValueError("legacy P3 job must contain at least one slot")

    excluded_objects = job.get("excludedObjects", [])
    if not isinstance(excluded_objects, list) or any(not isinstance(value, str) or not value for value in excluded_objects):
        raise ValueError("excludedObjects must be an array of non-empty strings")
    excluded_object_set = set(excluded_objects)

    normalized_slots: list[dict[str, Any]] = []
    slot_ids: set[str] = set()
    for index, raw_slot in enumerate(slots_value):
        slot = _object(raw_slot, f"slots[{index}]")
        _closed(slot, _SLOT_FIELDS, f"slots[{index}]")
        slot_id = _nonempty_text(slot.get("id"), f"slots[{index}].id")
        if slot_id in slot_ids:
            raise ValueError(f"legacy P3 slot ID is repeated: {slot_id}")
        slot_ids.add(slot_id)
        if slot.get("route") not in {"CLOTHES", "ACCESSORY_CLOTHES"}:
            raise ValueError(f"legacy compatibility route is not clothes-scoped: {slot_id}")
        if slot.get("rootMode") != "CF_J_ROOT" or slot.get("rootBone") != "cf_j_root":
            raise ValueError(f"legacy compatibility cannot consume LOCAL_ROOT or a non-cf_j_root slot: {slot_id}")
        if slot.get("outputMode") != "JOINED_CLOTHES":
            raise ValueError(f"legacy clothes compatibility requires JOINED_CLOTHES: {slot_id}")
        host_mode = slot.get("rendererHostMatrixMode", "MATCH_ARMATURE_WORLD")
        if host_mode != "MATCH_ARMATURE_WORLD":
            raise ValueError(f"legacy CF_J_ROOT renderer host must match the armature: {slot_id}")

        renderers_value = slot.get("renderers")
        if not isinstance(renderers_value, list) or len(renderers_value) != 1:
            raise ValueError(f"legacy clothes compatibility requires one renderer: {slot_id}")
        renderers: list[dict[str, Any]] = []
        declared_sources: set[str] = set()
        for renderer_index, raw_renderer in enumerate(renderers_value):
            renderer = _object(raw_renderer, f"slots[{index}].renderers[{renderer_index}]")
            _closed(renderer, _RENDERER_FIELDS, f"slots[{index}].renderers[{renderer_index}]")
            if renderer.get("importedMeshName") != "M_Body":
                raise ValueError(f"legacy clothes compatibility requires M_Body: {slot_id}")
            objects = renderer.get("sourceObjects")
            if not isinstance(objects, list) or not objects or any(not isinstance(value, str) or not value for value in objects):
                raise ValueError(f"legacy renderer sourceObjects are invalid: {slot_id}")
            if len(objects) != len(set(objects)) or declared_sources.intersection(objects):
                raise ValueError(f"legacy renderer source object ownership is not unique: {slot_id}")
            if excluded_object_set.intersection(objects):
                raise ValueError(f"legacy selected renderer includes an explicitly excluded object: {slot_id}")
            declared_sources.update(objects)
            renderers.append(renderer)

        normalized = {
            field: slot[field]
            for field in _SLOT_FIELDS - {"sb3PostImportRendererRotation"}
            if field in slot
        }
        normalized["frameHierarchyRoot"] = slot.get("frameHierarchyRoot", "p_cf_body_00")
        normalized["rendererHostMatrixMode"] = host_mode
        normalized["renderers"] = renderers
        normalized_slots.append(normalized)

    excluded_collections = job.get("excludedCollections", [])
    if not isinstance(excluded_collections, list):
        raise ValueError("excludedCollections must be an array")
    normalized_excluded: list[dict[str, str]] = []
    for index, raw_row in enumerate(excluded_collections):
        row = _object(raw_row, f"excludedCollections[{index}]")
        _closed(row, {"collection", "reason"}, f"excludedCollections[{index}]")
        normalized_excluded.append(
            {
                "collection": _nonempty_text(row.get("collection"), f"excludedCollections[{index}].collection"),
                "reason": _nonempty_text(row.get("reason"), f"excludedCollections[{index}].reason"),
            }
        )

    return {
        "schema": NORMALIZED_V1_SCHEMA,
        "sourceBlend": str(source),
        "sourceSha256": digest,
        "outputRoot": str(output),
        "referenceCollection": _nonempty_text(job.get("referenceCollection"), "referenceCollection"),
        "export": export,
        "slots": normalized_slots,
        "forbiddenNameTokens": list(job.get("forbiddenNameTokens", [])),
        "excludedCollections": normalized_excluded,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
