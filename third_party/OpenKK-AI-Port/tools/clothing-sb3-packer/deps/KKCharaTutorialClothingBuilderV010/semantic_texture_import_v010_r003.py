from __future__ import annotations

"""Semantic, file-backed texture imports for clothing V010 R003.

The immutable V010 core writes texture imports against an FBX workspace's
``Imported.TextureList`` ordinal.  An FBX importer is not required to expose
that list in the same order (or at all), so the ordinal is not an identity
authority.  This module resolves each target texture from the renderer's
semantic material rows and the corresponding state-local P3 material handoff.

``importedTextureIndex`` remains present in the legacy job ABI, but neither
public function uses it to choose a source texture.  Script patching recognizes
the old generated pair by its unique target ``fileName``, captures the legacy
workspace expression only so that it can be removed, and fails closed unless
the pair is exact and unique.
"""

import hashlib
import json
import re
import stat
from pathlib import Path
from typing import Any, Mapping

import state_material_handoff_v010_r003 as state_material


SHA256_RE = re.compile(r"^[0-9A-Fa-f]{64}$")
_LEGACY_SET_RE_TEMPLATE = (
    r"SetProperty\(obj=(workspace[0-9]+\.Imported\.TextureList\[[0-9]+\]), "
    r'name="Name", value={file_name}\)'
)

__all__ = ["source_texture_closure", "patch_scripts"]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _quote(value: str | Path) -> str:
    return json.dumps(str(value), ensure_ascii=False)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _read_object(path: Path, label: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(value, dict), f"{label} JSON root must be an object")
    return value


def _source_descriptor(
    source: Any,
    *,
    label: str,
    hash_cache: dict[Path, tuple[str, int]],
) -> dict[str, Any]:
    _require(isinstance(source, Mapping), f"{label} must be an object")
    _require(source.get("resolved") is True, f"{label}.resolved must be true")
    raw_path = source.get("path")
    _require(isinstance(raw_path, str) and raw_path.strip(), f"{label}.path is missing")
    unresolved = Path(raw_path).expanduser()
    _require(unresolved.is_absolute(), f"{label}.path must be absolute")
    path = unresolved.resolve()
    _require(path.is_file(), f"{label}.path is not an existing file: {path}")
    _require(stat.S_ISREG(path.stat().st_mode), f"{label}.path is not a regular file: {path}")

    declared_hash = source.get("sha256")
    _require(
        isinstance(declared_hash, str) and SHA256_RE.fullmatch(declared_hash) is not None,
        f"{label}.sha256 must be SHA-256",
    )
    expected_hash = declared_hash.upper()
    if path not in hash_cache:
        hash_cache[path] = (_sha256_file(path), path.stat().st_size)
    actual_hash, byte_count = hash_cache[path]
    _require(actual_hash == expected_hash, f"{label}.sha256 changed: {path}")
    return {
        "path": str(path),
        "bytes": byte_count,
        "sha256": actual_hash,
    }


def _texture_rows(document: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]], dict[str, Mapping[str, Any]]]:
    textures = document.get("textures")
    _require(isinstance(textures, list) and textures, "document.textures must be a non-empty array")
    rows: list[Mapping[str, Any]] = []
    by_asset: dict[str, Mapping[str, Any]] = {}
    for index, value in enumerate(textures):
        _require(isinstance(value, Mapping), f"document.textures[{index}] must be an object")
        asset_name = value.get("assetName")
        file_name = value.get("fileName")
        _require(
            isinstance(asset_name, str) and asset_name.strip(),
            f"document.textures[{index}].assetName is missing",
        )
        _require(
            isinstance(file_name, str) and file_name.strip(),
            f"document.textures[{index}].fileName is missing",
        )
        _require(asset_name not in by_asset, f"Duplicate target texture assetName: {asset_name}")
        rows.append(value)
        by_asset[asset_name] = value
    return rows, by_asset


def _state_semantic_occurrences(
    document: Mapping[str, Any],
    texture_by_asset: Mapping[str, Mapping[str, Any]],
    handoff_descriptors: Mapping[str, Mapping[str, str]],
) -> dict[str, list[dict[str, Any]]]:
    slot = document.get("slot")
    _require(isinstance(slot, Mapping), "document.slot must be an object")
    renderers = slot.get("rendererMappings")
    _require(isinstance(renderers, list) and renderers, "slot.rendererMappings must be a non-empty array")

    occurrences: dict[str, list[dict[str, Any]]] = {asset: [] for asset in texture_by_asset}
    seen_state_fields: set[str] = set()
    for renderer_index, renderer in enumerate(renderers):
        _require(isinstance(renderer, Mapping), f"rendererMappings[{renderer_index}] must be an object")
        state_field = renderer.get("stateField")
        _require(
            isinstance(state_field, str) and state_field in handoff_descriptors,
            f"rendererMappings[{renderer_index}] has no resolved state handoff",
        )
        _require(state_field not in seen_state_fields, f"Duplicate renderer stateField: {state_field}")
        seen_state_fields.add(state_field)
        submeshes = renderer.get("submeshMaterials")
        _require(
            isinstance(submeshes, list) and submeshes,
            f"rendererMappings[{renderer_index}].submeshMaterials must be a non-empty array",
        )
        for row_index, row in enumerate(submeshes):
            _require(
                isinstance(row, Mapping),
                f"rendererMappings[{renderer_index}].submeshMaterials[{row_index}] must be an object",
            )
            asset_name = row.get("textureAssetName")
            semantic = row.get("semanticMaterialId")
            _require(
                isinstance(asset_name, str) and asset_name in texture_by_asset,
                f"rendererMappings[{renderer_index}].submeshMaterials[{row_index}] references an undeclared texture asset",
            )
            _require(
                isinstance(semantic, str) and semantic.strip(),
                f"rendererMappings[{renderer_index}].submeshMaterials[{row_index}] lacks semanticMaterialId",
            )
            submesh = row.get("submesh")
            _require(
                isinstance(submesh, int) and not isinstance(submesh, bool) and submesh >= 0,
                f"rendererMappings[{renderer_index}].submeshMaterials[{row_index}].submesh is invalid",
            )
            occurrences[asset_name].append(
                {
                    "rendererMappingIndex": renderer_index,
                    "submesh": submesh,
                    "materialName": str(row.get("materialName", "")),
                    "stateField": state_field,
                    "semanticMaterialId": semantic,
                }
            )

    _require(
        seen_state_fields == set(handoff_descriptors),
        "Resolved state material handoffs are not an exact renderer state closure",
    )
    for asset_name, rows in occurrences.items():
        _require(rows, f"Target texture asset has no renderer semantic mapping: {asset_name}")
    return occurrences


def source_texture_closure(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Resolve and byte-pin every target texture from state-local P3 semantics.

    Rows are returned in ``document['textures']`` order.  When several
    handoff paths carry the same verified bytes, the case-folded
    lexicographically smallest resolved path is selected while every source
    occurrence remains recorded in ``provenance``.
    """

    texture_rows, texture_by_asset = _texture_rows(document)
    handoff_descriptors = state_material.resolve_state_handoffs(document)
    _require(
        isinstance(handoff_descriptors, dict) and handoff_descriptors,
        "R003 state material handoffs did not resolve",
    )
    occurrences = _state_semantic_occurrences(document, texture_by_asset, handoff_descriptors)

    handoffs: dict[str, dict[str, Any]] = {}
    bindings_by_state: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    for state_field, descriptor in handoff_descriptors.items():
        _require(isinstance(descriptor, Mapping), f"{state_field} handoff descriptor is invalid")
        path = Path(str(descriptor.get("path", ""))).resolve()
        handoff = _read_object(path, f"{state_field} P3 material handoff")
        bindings = handoff.get("materialBindings")
        _require(isinstance(bindings, list), f"{state_field} handoff materialBindings must be an array")
        by_semantic: dict[str, list[Mapping[str, Any]]] = {}
        for binding_index, binding in enumerate(bindings):
            _require(
                isinstance(binding, Mapping),
                f"{state_field} materialBindings[{binding_index}] must be an object",
            )
            semantic = binding.get("semanticMaterialId")
            _require(
                isinstance(semantic, str) and semantic.strip(),
                f"{state_field} materialBindings[{binding_index}] lacks semanticMaterialId",
            )
            by_semantic.setdefault(semantic, []).append(binding)
        handoffs[state_field] = handoff
        bindings_by_state[state_field] = by_semantic

    del handoffs  # descriptors already byte-pin the handoff; only its bindings are consumed below.
    hash_cache: dict[Path, tuple[str, int]] = {}
    result: list[dict[str, Any]] = []
    for texture_index, texture in enumerate(texture_rows):
        asset_name = str(texture["assetName"])
        provenance: list[dict[str, Any]] = []
        for occurrence in occurrences[asset_name]:
            state_field = str(occurrence["stateField"])
            semantic = str(occurrence["semanticMaterialId"])
            matches = bindings_by_state[state_field].get(semantic, [])
            _require(
                len(matches) == 1,
                f"{state_field} semantic {semantic!r} must resolve to exactly one materialBinding; found {len(matches)}",
            )
            binding = matches[0]
            texture_roles = binding.get("textureRoles")
            _require(isinstance(texture_roles, Mapping), f"{state_field} semantic {semantic!r} lacks textureRoles")
            main_tex = texture_roles.get("_MainTex")
            _require(isinstance(main_tex, Mapping), f"{state_field} semantic {semantic!r} lacks _MainTex authority")
            _require(
                main_tex.get("state") == "bound-source",
                f"{state_field} semantic {semantic!r} _MainTex.state must be bound-source",
            )
            sources = main_tex.get("sources")
            _require(
                isinstance(sources, list) and len(sources) == 1,
                f"{state_field} semantic {semantic!r} _MainTex must have exactly one source",
            )
            source = _source_descriptor(
                sources[0],
                label=f"{state_field} semantic {semantic!r} _MainTex.sources[0]",
                hash_cache=hash_cache,
            )
            handoff = handoff_descriptors[state_field]
            provenance.append(
                {
                    **occurrence,
                    "handoffPath": str(Path(str(handoff["path"])).resolve()),
                    "handoffSha256": str(handoff["sha256"]).upper(),
                    "sourcePath": source["path"],
                    "sourceBytes": source["bytes"],
                    "sourceSha256": source["sha256"],
                }
            )

        source_hashes = {row["sourceSha256"] for row in provenance}
        _require(
            len(source_hashes) == 1,
            f"Target texture asset {asset_name!r} has conflicting semantic _MainTex source hashes",
        )
        source_paths = sorted(
            {str(row["sourcePath"]) for row in provenance},
            key=lambda value: (value.casefold(), value),
        )
        _require(source_paths, f"Target texture asset {asset_name!r} has no source path")
        chosen_path = source_paths[0]
        chosen = Path(chosen_path)
        provenance.sort(
            key=lambda row: (
                str(row["stateField"]),
                str(row["semanticMaterialId"]),
                int(row["rendererMappingIndex"]),
                int(row["submesh"]),
                str(row["sourcePath"]).casefold(),
                str(row["sourcePath"]),
            )
        )
        result.append(
            {
                "assetName": asset_name,
                "fileName": str(texture["fileName"]),
                "path": chosen_path,
                "bytes": chosen.stat().st_size,
                "sha256": next(iter(source_hashes)),
                "stateFields": sorted({str(row["stateField"]) for row in provenance}),
                "semanticMaterialIds": sorted({str(row["semanticMaterialId"]) for row in provenance}),
                "sourcePaths": source_paths,
                "provenance": provenance,
            }
        )
        _require(
            result[texture_index]["sha256"] == _sha256_file(chosen),
            f"Chosen texture authority changed during closure: {chosen}",
        )
    return result


def _line_text(raw_line: str) -> str:
    return raw_line.rstrip("\r\n")


def _line_ending(raw_line: str) -> str:
    return raw_line[len(_line_text(raw_line)) :]


def patch_scripts(document: Mapping[str, Any], scripts: Mapping[str, str]) -> dict[str, str]:
    """Replace every legacy FBX-ordinal texture pair with a file import.

    The input mapping is not mutated.  Each target ``fileName`` must identify
    exactly one adjacent SetProperty/AddTexture pair across the complete script
    set.  Any unmatched or additional ``Imported.TextureList`` reference is a
    hard failure.
    """

    texture_rows, _texture_by_asset = _texture_rows(document)
    closure = source_texture_closure(document)
    _require(len(closure) == len(texture_rows), "Semantic texture closure count changed")
    source_by_asset = {row["assetName"]: row for row in closure}
    _require(len(source_by_asset) == len(closure), "Semantic texture closure contains duplicate assets")

    raw_scripts: dict[str, list[str]] = {}
    for name, content in scripts.items():
        _require(isinstance(name, str) and name, "Script name must be a non-empty string")
        _require(isinstance(content, str), f"Script content must be text: {name}")
        raw_scripts[name] = content.splitlines(keepends=True)
    _require(raw_scripts, "make_p4_scripts output is empty")

    for ordinal, texture in enumerate(texture_rows):
        asset_name = str(texture["assetName"])
        file_name = str(texture["fileName"])
        authority = source_by_asset.get(asset_name)
        _require(authority is not None, f"No semantic texture authority for {asset_name}")
        pattern = re.compile(
            _LEGACY_SET_RE_TEMPLATE.format(file_name=re.escape(_quote(file_name)))
        )
        set_matches: list[tuple[str, int, re.Match[str]]] = []
        for script_name, lines in raw_scripts.items():
            for line_index, raw_line in enumerate(lines):
                match = pattern.fullmatch(_line_text(raw_line))
                if match is not None:
                    set_matches.append((script_name, line_index, match))
        _require(
            len(set_matches) == 1,
            f"Expected exactly one legacy texture SetProperty line for {asset_name}; found {len(set_matches)}",
        )
        script_name, set_index, match = set_matches[0]
        legacy_reference = match.group(1)
        old_add = f"animatorEditor.AddTexture(image={legacy_reference})"
        add_matches = [
            (candidate_name, line_index)
            for candidate_name, lines in raw_scripts.items()
            for line_index, raw_line in enumerate(lines)
            if _line_text(raw_line) == old_add
        ]
        _require(
            len(add_matches) == 1,
            f"Expected exactly one legacy texture AddTexture line for {asset_name}; found {len(add_matches)}",
        )
        _require(
            add_matches[0] == (script_name, set_index + 1),
            f"Legacy SetProperty/AddTexture lines for {asset_name} are not one exact adjacent pair",
        )

        lines = raw_scripts[script_name]
        separator = _line_ending(lines[set_index])
        _require(separator in {"\n", "\r\n", "\r"}, f"Legacy SetProperty line for {asset_name} has no line ending")
        final_ending = _line_ending(lines[set_index + 1])
        variable = f"textureAuthority{ordinal}"
        _require(
            all(variable not in _line_text(raw_line) for candidate in raw_scripts.values() for raw_line in candidate),
            f"Generated texture authority variable already exists: {variable}",
        )
        replacement = [
            f"{variable}=ImportTexture(path={_quote(str(authority['path']))}){separator}",
            f"SetProperty(obj={variable}, name=\"Name\", value={_quote(file_name)}){separator}",
            f"animatorEditor.AddTexture(image={variable}){final_ending}",
        ]
        lines[set_index : set_index + 2] = replacement

    patched = {name: "".join(lines) for name, lines in raw_scripts.items()}
    remaining = [name for name, content in patched.items() if "Imported.TextureList" in content]
    _require(not remaining, f"Patched scripts retain Imported.TextureList references: {remaining}")
    return patched
