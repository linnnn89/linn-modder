from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

CAPTURE_SCHEMA = "kkchara.runtime-structure-capture.v2"
CAPTURE_DOCUMENT_SCHEMA = "kkchara.runtime-capture.v2"
REPLAY_SCHEMA = "kkchara.runtime-structure-replay-plan.v1"
PATH_FORMAT = "kkchara.transform-path.v1"
PATH_ID_STATUS = "unavailable-in-player"
PATH_ID_POLICY = "resolve-by-exact-canonical-path-never-copy-source"

_DOCUMENT_FIELDS = {
    "schema",
    "pluginGuid",
    "pluginVersion",
    "capturedAtUtc",
    "character",
    "captureMode",
    "canonicalPathFormat",
    "coordinateSpace",
    "sourceSerializedPathIdStatus",
    "localPathIdPolicy",
    "strictReplayable",
    "blockers",
    "transforms",
    "renderers",
    "chaClothes",
    "boneImplants",
    "dynamicBones",
    "dynamicBoneColliders",
}
_OBJECT_REFERENCE_FIELDS = {
    "name",
    "path",
    "legacyPath",
    "canonicalPath",
    "referenceKind",
    "componentType",
    "sameTypeComponentIndex",
    "runtimeInstanceId",
    "serializedPathId",
    "sourceSerializedPathIdStatus",
}
_COMPONENT_IDENTITY_FIELDS = {
    "componentType",
    "ownerPath",
    "ownerLegacyPath",
    "ownerCanonicalPath",
    "ownerRuntimeInstanceId",
    "componentIndex",
    "sameTypeComponentIndex",
    "runtimeInstanceId",
    "serializedPathId",
    "sourceSerializedPathIdStatus",
    "enabled",
    "ownerActiveSelf",
    "ownerActiveInHierarchy",
    "unsupportedSerializedFields",
}
_COMPONENT_REFERENCE_FIELDS = {
    "componentType",
    "ownerPath",
    "ownerLegacyPath",
    "ownerCanonicalPath",
    "sameTypeComponentIndex",
    "runtimeInstanceId",
    "serializedPathId",
    "sourceSerializedPathIdStatus",
}
_TRANSFORM_FIELDS = {
    "identity",
    "parentCanonicalPath",
    "sameNameSiblingOrdinal",
    "activeSelf",
    "activeInHierarchy",
    "localPosition",
    "localRotation",
    "localScale",
    "localMatrix",
    "worldMatrix",
}
_RENDERER_FIELDS = {
    "identity",
    "name",
    "rootBone",
    "orderedBones",
    "bindposes",
    "vertexCount",
    "subMeshCount",
    "materialCount",
    "materials",
    "bindposeSha256",
    "boneWeightSha256",
    "orderedBonePathSha256",
}
_CHA_CLOTHES_FIELDS = {
    "identity",
    "rendNormal01",
    "rendNormal02",
    "rendNormal03",
    "useColorN01",
    "useColorN02",
    "useColorN03",
    "rendAlpha01",
    "rendAlpha02",
    "useColorA01",
    "useColorA02",
    "useColorA03",
    "rendAccessory",
    "rendEmblem01",
    "exRendEmblem01",
    "rendEmblem02",
    "exRendEmblem02",
    "defMainColor01",
    "defMainColor02",
    "defMainColor03",
    "defAccessoryColor",
    "objOpt01",
    "objOpt02",
    "objSleeves01",
    "objSleeves02",
    "objSleeves03",
    "initialize",
    "setcolor",
}
_BONE_IMPLANT_FIELDS = {
    "identity",
    "trfSrc",
    "trfDst",
    "slotOwnerCanonicalPath",
    "sourceChildChainCanonicalPaths",
    "rendererUsersCanonicalPaths",
}
_CURVE_FIELDS = {"preWrapMode", "preWrapModeName", "postWrapMode", "postWrapModeName", "keys"}
_CURVE_KEY_FIELDS = {"time", "value", "inTangent", "outTangent"}
_DYNAMIC_BONE_FIELDS = {
    "identity",
    "root",
    "updateRate",
    "damping",
    "dampingDistrib",
    "elasticity",
    "elasticityDistrib",
    "stiffness",
    "stiffnessDistrib",
    "inert",
    "inertDistrib",
    "radius",
    "radiusDistrib",
    "endLength",
    "endOffset",
    "gravity",
    "force",
    "colliders",
    "exclusions",
    "freezeAxis",
    "freezeAxisName",
    "distantDisable",
    "referenceObject",
    "distanceToObject",
    "notRolls",
    "weight",
}
_COLLIDER_FIELDS = {"identity", "center", "radius", "height", "direction", "directionName", "bound", "boundName"}

_CHA_REFERENCE_ARRAY_FIELDS = {
    "rendNormal01",
    "rendNormal02",
    "rendNormal03",
    "rendAlpha01",
    "rendAlpha02",
    "exRendEmblem01",
    "exRendEmblem02",
    "objOpt01",
    "objOpt02",
    "objSleeves01",
    "objSleeves02",
    "objSleeves03",
}
_CHA_REFERENCE_FIELDS = {"rendAccessory", "rendEmblem01", "rendEmblem02"}


def _record(value: object, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be an object")
    return value


def _records(value: object, context: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(f"{context} must be an array")
    return [_record(item, f"{context}[{index}]") for index, item in enumerate(value)]


def _exact_fields(record: Mapping[str, Any], allowed: set[str], context: str) -> None:
    unknown = sorted(set(record) - allowed)
    missing = sorted(allowed - set(record))
    if unknown:
        raise ValueError(f"{context} contains unknown fields: {', '.join(unknown)}")
    if missing:
        raise ValueError(f"{context} is missing fields: {', '.join(missing)}")


def _canonical_path(value: object, context: str) -> str:
    path = str(value or "")
    if not path or path.startswith("@external/"):
        raise ValueError(f"{context} must be a local canonical path")
    segments = path.split("/")
    if segments[0] != "$root":
        raise ValueError(f"{context} must be relative to $root: {path}")
    for segment in segments[1:]:
        if "#" not in segment:
            raise ValueError(f"{context} is not an ordinal exact canonical path: {path}")
        ordinal_text = segment.rsplit("#", 1)[1]
        if not ordinal_text.isdigit():
            raise ValueError(f"{context} has an invalid sibling ordinal: {path}")
    return path


def _path_id(record: Mapping[str, Any], context: str) -> None:
    if record.get("serializedPathId") is not None:
        raise ValueError(f"{context}.serializedPathId must be null for a Unity Player capture")
    if record.get("sourceSerializedPathIdStatus") != PATH_ID_STATUS:
        raise ValueError(f"{context} has an unsupported serialized PathID status")
    runtime_id = record.get("runtimeInstanceId")
    if isinstance(runtime_id, bool) or not isinstance(runtime_id, int):
        raise ValueError(f"{context}.runtimeInstanceId must be an integer")


def _object_reference(
    value: object,
    context: str,
    transform_paths: set[str],
    *,
    optional: bool = False,
) -> str | None:
    if value is None and optional:
        return None
    record = _record(value, context)
    _exact_fields(record, _OBJECT_REFERENCE_FIELDS, context)
    _path_id(record, context)
    path = _canonical_path(record.get("canonicalPath"), f"{context}.canonicalPath")
    if record.get("path") != path:
        raise ValueError(f"{context}.path must equal canonicalPath; short-name fallback is forbidden")
    reference_kind = record.get("referenceKind")
    component_type = str(record.get("componentType", ""))
    same_type_index = record.get("sameTypeComponentIndex")
    if reference_kind == "Component":
        if not component_type:
            raise ValueError(f"{context}.componentType is required for a Component reference")
        if isinstance(same_type_index, bool) or not isinstance(same_type_index, int) or same_type_index < 0:
            raise ValueError(f"{context}.sameTypeComponentIndex must identify the exact component")
    elif reference_kind == "GameObject":
        if component_type or same_type_index != -1:
            raise ValueError(f"{context} GameObject reference contains component identity")
    else:
        raise ValueError(f"{context}.referenceKind is unsupported: {reference_kind}")
    if path not in transform_paths:
        raise ValueError(f"{context} does not resolve locally: {path}")
    return path


def _object_component_key(value: object, context: str) -> tuple[str, str, int]:
    record = _record(value, context)
    if record.get("referenceKind") != "Component":
        raise ValueError(f"{context} must reference an exact component")
    return (
        str(record.get("componentType", "")),
        str(record.get("canonicalPath", "")),
        int(record.get("sameTypeComponentIndex", -1)),
    )


def _component_identity(value: object, context: str, transform_paths: set[str]) -> tuple[str, int, int]:
    record = _record(value, context)
    _exact_fields(record, _COMPONENT_IDENTITY_FIELDS, context)
    _path_id(record, context)
    owner = _canonical_path(record.get("ownerPath"), f"{context}.ownerPath")
    if record.get("ownerCanonicalPath") != owner:
        raise ValueError(f"{context}.ownerPath must equal ownerCanonicalPath")
    if owner not in transform_paths:
        raise ValueError(f"{context} owner does not resolve locally: {owner}")
    component_index = record.get("componentIndex")
    same_type_index = record.get("sameTypeComponentIndex")
    if isinstance(component_index, bool) or not isinstance(component_index, int) or component_index < 0:
        raise ValueError(f"{context}.componentIndex must be a non-negative integer")
    if isinstance(same_type_index, bool) or not isinstance(same_type_index, int) or same_type_index < 0:
        raise ValueError(f"{context}.sameTypeComponentIndex must be a non-negative integer")
    unsupported = record.get("unsupportedSerializedFields")
    if not isinstance(unsupported, list) or any(not isinstance(item, str) for item in unsupported):
        raise ValueError(f"{context}.unsupportedSerializedFields must be a string array")
    if unsupported:
        raise ValueError(f"{context} has unsupported serialized fields: {', '.join(unsupported)}")
    return owner, component_index, same_type_index


def _component_reference(
    value: object,
    context: str,
    transform_paths: set[str],
) -> tuple[str, str, int]:
    record = _record(value, context)
    _exact_fields(record, _COMPONENT_REFERENCE_FIELDS, context)
    _path_id(record, context)
    owner = _canonical_path(record.get("ownerPath"), f"{context}.ownerPath")
    if record.get("ownerCanonicalPath") != owner or owner not in transform_paths:
        raise ValueError(f"{context} owner does not resolve by exact canonical path: {owner}")
    same_type_index = record.get("sameTypeComponentIndex")
    if isinstance(same_type_index, bool) or not isinstance(same_type_index, int) or same_type_index < 0:
        raise ValueError(f"{context}.sameTypeComponentIndex must be a non-negative integer")
    return str(record.get("componentType", "")), owner, same_type_index


def _matrix(value: object, context: str) -> None:
    if not isinstance(value, list) or len(value) != 16:
        raise ValueError(f"{context} must contain 16 matrix values")
    if any(isinstance(item, bool) or not isinstance(item, (int, float)) for item in value):
        raise ValueError(f"{context} contains a non-numeric matrix value")


def _curve(value: object, context: str) -> None:
    if value is None:
        return
    record = _record(value, context)
    _exact_fields(record, _CURVE_FIELDS, context)
    for index, key in enumerate(_records(record["keys"], f"{context}.keys")):
        _exact_fields(key, _CURVE_KEY_FIELDS, f"{context}.keys[{index}]")


def validate_runtime_structure_manifest(document: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a read-only Player capture without mutating or guessing references."""

    result = deepcopy(_record(document, "runtime structure manifest"))
    _exact_fields(result, _DOCUMENT_FIELDS, "runtime structure manifest")
    if result.get("schema") != CAPTURE_SCHEMA:
        raise ValueError(f"runtime structure schema must be {CAPTURE_SCHEMA}")
    if result.get("captureMode") != "READ_ONLY":
        raise ValueError("runtime structure captureMode must be READ_ONLY")
    if result.get("canonicalPathFormat") != PATH_FORMAT:
        raise ValueError(f"runtime structure canonicalPathFormat must be {PATH_FORMAT}")
    if result.get("sourceSerializedPathIdStatus") != PATH_ID_STATUS:
        raise ValueError("runtime structure source serialized PathID status is unsupported")
    if result.get("localPathIdPolicy") != PATH_ID_POLICY:
        raise ValueError("runtime structure must resolve new local PathIDs by exact canonical path")
    blockers = result.get("blockers")
    if not isinstance(blockers, list) or any(not isinstance(item, str) for item in blockers):
        raise ValueError("runtime structure blockers must be a string array")
    if result.get("strictReplayable") is not True or blockers:
        details = "; ".join(blockers) if blockers else "strictReplayable is false"
        raise ValueError(f"runtime structure is not strict-replayable: {details}")

    transforms = _records(result["transforms"], "transforms")
    transform_paths: set[str] = set()
    for index, transform in enumerate(transforms):
        context = f"transforms[{index}]"
        _exact_fields(transform, _TRANSFORM_FIELDS, context)
        identity = _record(transform["identity"], f"{context}.identity")
        _exact_fields(identity, _OBJECT_REFERENCE_FIELDS, f"{context}.identity")
        _path_id(identity, f"{context}.identity")
        path = _canonical_path(identity.get("canonicalPath"), f"{context}.identity.canonicalPath")
        if identity.get("path") != path:
            raise ValueError(f"{context}.identity.path must equal canonicalPath")
        if path in transform_paths:
            raise ValueError(f"duplicate canonical transform path: {path}")
        transform_paths.add(path)
        _matrix(transform.get("localMatrix"), f"{context}.localMatrix")
        _matrix(transform.get("worldMatrix"), f"{context}.worldMatrix")
    for index, transform in enumerate(transforms):
        parent = str(transform.get("parentCanonicalPath") or "")
        if parent and parent not in transform_paths:
            raise ValueError(f"transforms[{index}] parent does not resolve locally: {parent}")

    component_keys: set[tuple[str, str, int]] = set()
    renderer_paths: set[str] = set()
    renderer_keys: set[tuple[str, str, int]] = set()
    renderers = _records(result["renderers"], "renderers")
    for index, renderer in enumerate(renderers):
        context = f"renderers[{index}]"
        _exact_fields(renderer, _RENDERER_FIELDS, context)
        owner, _, same_type_index = _component_identity(renderer["identity"], f"{context}.identity", transform_paths)
        key = (str(renderer["identity"].get("componentType", "")), owner, same_type_index)
        if key in component_keys:
            raise ValueError(f"duplicate runtime component identity: {key}")
        component_keys.add(key)
        renderer_keys.add(key)
        renderer_paths.add(owner)
        _object_reference(renderer.get("rootBone"), f"{context}.rootBone", transform_paths)
        bones = renderer.get("orderedBones")
        poses = renderer.get("bindposes")
        if not isinstance(bones, list) or not isinstance(poses, list) or len(bones) != len(poses):
            raise ValueError(f"{context} orderedBones/bindposes counts differ")
        for bone_index, bone in enumerate(bones):
            _object_reference(bone, f"{context}.orderedBones[{bone_index}]", transform_paths)
        for pose_index, pose in enumerate(poses):
            pose_record = _record(pose, f"{context}.bindposes[{pose_index}]")
            _exact_fields(pose_record, {"values"}, f"{context}.bindposes[{pose_index}]")
            _matrix(pose_record["values"], f"{context}.bindposes[{pose_index}].values")

    cha_clothes = _records(result["chaClothes"], "chaClothes")
    for index, clothes in enumerate(cha_clothes):
        context = f"chaClothes[{index}]"
        _exact_fields(clothes, _CHA_CLOTHES_FIELDS, context)
        _component_identity(clothes["identity"], f"{context}.identity", transform_paths)
        for field in _CHA_REFERENCE_ARRAY_FIELDS:
            references = clothes.get(field)
            if references is None:
                continue
            if not isinstance(references, list):
                raise ValueError(f"{context}.{field} must be an array")
            for reference_index, reference in enumerate(references):
                path = _object_reference(reference, f"{context}.{field}[{reference_index}]", transform_paths)
                if field.startswith("rend") or field.startswith("exRend"):
                    key = _object_component_key(reference, f"{context}.{field}[{reference_index}]")
                    if key not in renderer_keys:
                        raise ValueError(f"{context}.{field}[{reference_index}] is not a captured renderer: {key}")
        for field in _CHA_REFERENCE_FIELDS:
            path = _object_reference(clothes.get(field), f"{context}.{field}", transform_paths, optional=True)
            if path is not None:
                key = _object_component_key(clothes.get(field), f"{context}.{field}")
                if key not in renderer_keys:
                    raise ValueError(f"{context}.{field} is not a captured renderer: {key}")

    implant_sources: set[str] = set()
    implants = _records(result["boneImplants"], "boneImplants")
    for index, implant in enumerate(implants):
        context = f"boneImplants[{index}]"
        _exact_fields(implant, _BONE_IMPLANT_FIELDS, context)
        _component_identity(implant["identity"], f"{context}.identity", transform_paths)
        source = _object_reference(implant.get("trfSrc"), f"{context}.trfSrc", transform_paths)
        _object_reference(implant.get("trfDst"), f"{context}.trfDst", transform_paths)
        if source in implant_sources:
            raise ValueError(f"duplicate BoneImplant owner for private root: {source}")
        implant_sources.add(str(source))
        for field in ("sourceChildChainCanonicalPaths", "rendererUsersCanonicalPaths"):
            values = implant.get(field)
            if not isinstance(values, list) or any(not isinstance(item, str) for item in values):
                raise ValueError(f"{context}.{field} must be a path array")
            allowed_paths = transform_paths if field.startswith("source") else renderer_paths
            unresolved = [item for item in values if item not in allowed_paths]
            if unresolved:
                raise ValueError(f"{context}.{field} contains unresolved exact paths: {unresolved}")

    collider_keys: set[tuple[str, str, int]] = set()
    colliders = _records(result["dynamicBoneColliders"], "dynamicBoneColliders")
    for index, collider in enumerate(colliders):
        context = f"dynamicBoneColliders[{index}]"
        _exact_fields(collider, _COLLIDER_FIELDS, context)
        owner, _, same_type_index = _component_identity(collider["identity"], f"{context}.identity", transform_paths)
        key = (str(collider["identity"].get("componentType", "")), owner, same_type_index)
        if key in collider_keys:
            raise ValueError(f"duplicate DynamicBoneCollider identity: {key}")
        collider_keys.add(key)

    dynamic_roots: set[str] = set()
    dynamics = _records(result["dynamicBones"], "dynamicBones")
    for index, dynamic in enumerate(dynamics):
        context = f"dynamicBones[{index}]"
        _exact_fields(dynamic, _DYNAMIC_BONE_FIELDS, context)
        _component_identity(dynamic["identity"], f"{context}.identity", transform_paths)
        root = _object_reference(dynamic.get("root"), f"{context}.root", transform_paths)
        if root in dynamic_roots:
            raise ValueError(f"duplicate DynamicBone owner for root: {root}")
        dynamic_roots.add(str(root))
        for field in ("exclusions", "notRolls"):
            values = dynamic.get(field)
            if values is None:
                continue
            if not isinstance(values, list):
                raise ValueError(f"{context}.{field} must be an array")
            for reference_index, reference in enumerate(values):
                _object_reference(reference, f"{context}.{field}[{reference_index}]", transform_paths)
        _object_reference(dynamic.get("referenceObject"), f"{context}.referenceObject", transform_paths, optional=True)
        references = dynamic.get("colliders")
        if references is None:
            references = []
        if not isinstance(references, list):
            raise ValueError(f"{context}.colliders must be an array")
        for reference_index, reference in enumerate(references):
            key = _component_reference(reference, f"{context}.colliders[{reference_index}]", transform_paths)
            if key not in collider_keys:
                raise ValueError(
                    f"{context}.colliders[{reference_index}] does not resolve to a captured collider: {key}"
                )
        for field in ("dampingDistrib", "elasticityDistrib", "stiffnessDistrib", "inertDistrib", "radiusDistrib"):
            _curve(dynamic.get(field), f"{context}.{field}")

    return result


def load_runtime_structure_manifest(path: str | Path) -> dict[str, Any]:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"runtime structure manifest was not found: {source}")
    return validate_runtime_structure_manifest(json.loads(source.read_text(encoding="utf-8")))


def load_capture_runtime_structure(capture_directory: str | Path) -> dict[str, Any]:
    """Load the v2 capture sidecar through a traversal-safe relative reference."""

    directory = Path(capture_directory).expanduser().resolve()
    capture_path = directory / "capture.json"
    if not capture_path.is_file():
        raise FileNotFoundError(f"capture document was not found: {capture_path}")
    capture = _record(json.loads(capture_path.read_text(encoding="utf-8")), "capture document")
    if capture.get("schema") != CAPTURE_DOCUMENT_SCHEMA:
        raise ValueError(f"capture document schema must be {CAPTURE_DOCUMENT_SCHEMA}")
    relative = Path(str(capture.get("runtimeStructureManifest", "")))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("runtimeStructureManifest must be a safe relative path")
    manifest = (directory / relative).resolve()
    try:
        manifest.relative_to(directory)
    except ValueError as exception:
        raise ValueError("runtimeStructureManifest escapes its capture directory") from exception
    document = load_runtime_structure_manifest(manifest)
    if capture.get("runtimeStructureSchema") != document["schema"]:
        raise ValueError("capture document/runtime structure schema mismatch")
    if capture.get("runtimeStructureStrictReplayable") is not True:
        raise ValueError("capture document does not authorize strict runtime structure replay")
    return document


def build_runtime_structure_replay_plan(
    document: Mapping[str, Any],
    target_transform_paths: Iterable[str],
) -> dict[str, Any]:
    """Resolve every component reference against a target exact-path inventory.

    The returned plan deliberately contains no source PathID. A Unity/SB3 importer
    must allocate or resolve file-local references after matching each canonical
    path exactly once.
    """

    source = validate_runtime_structure_manifest(document)
    target_counts = Counter(str(path) for path in target_transform_paths)
    duplicates = sorted(path for path, count in target_counts.items() if count != 1)
    if duplicates:
        raise ValueError(f"target transform inventory contains ambiguous paths: {duplicates}")
    source_paths = [item["identity"]["canonicalPath"] for item in source["transforms"]]
    missing = sorted(path for path in source_paths if target_counts.get(path, 0) != 1)
    if missing:
        raise ValueError(f"target transform inventory is missing exact source paths: {missing}")
    return {
        "schema": REPLAY_SCHEMA,
        "sourceSchema": source["schema"],
        "pathResolution": "ORDINAL_EXACT_FULL_PATH",
        "shortNameFallback": "FORBIDDEN",
        "sourceInstanceIdAsPathId": "FORBIDDEN",
        "localPathIdPolicy": PATH_ID_POLICY,
        "transformPaths": source_paths,
        "renderers": deepcopy(source["renderers"]),
        "chaClothes": deepcopy(source["chaClothes"]),
        "boneImplants": deepcopy(source["boneImplants"]),
        "dynamicBones": deepcopy(source["dynamicBones"]),
        "dynamicBoneColliders": deepcopy(source["dynamicBoneColliders"]),
    }
