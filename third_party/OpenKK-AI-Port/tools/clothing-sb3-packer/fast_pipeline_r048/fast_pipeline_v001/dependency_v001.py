from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any, Collection

from .util import read_json, sha256_file


TOOL_ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = TOOL_ROOT / "dependency-manifest-v001.json"
SCHEMA = "kkchara.p3-to-zipmod-fast-pipeline-dependency-manifest.v1"
STATUS = "PINNED_FAST_PIPELINE_RUNTIME_DEPENDENCIES_V001"
SHA256_PATTERN = re.compile(r"[0-9A-F]{64}")

REQUIRED_IDS = frozenset(
    {
        "tool.blender", "tool.sb3utilityscript", "tool.unity",
        "sb3.core", "sb3.slimdx", "sb3.unity-base", "sb3.unity-plugin",
        "sb3.utility-plugins", "sb3.fbx-plugin", "p4.material-copy-plugin",
        "exact.material-plugin", "p4.clothing.core", "p4.clothing.entry",
        "p4.clothing.identity", "p4.clothing.state-authority", "p4.clothing.r002",
        "p4.clothing.r002-test", "p4.clothing.r003", "p4.clothing.r003-test",
        "p4.clothing.state-material", "p4.clothing.semantic-texture", "p4.clothing.r004",
        "p4.clothing.r004-test", "p4.clothing.state-host-map",
        "p4.clothing.state-host-plugin", "p4.clothing.state-audit-plugin",
        "p4.accessory.core", "p4.accessory.r005", "p4.accessory.r005-test",
        "p4.accessory.r006", "p4.accessory.r006-test",
        "p4.accessory.runtime-parent-plugin", "p4.accessory.legacy-package",
        "p4.accessory.legacy-init", "p4.accessory.legacy-core",
        "p4.accessory.legacy-clothing", "p4.accessory.runtime-plugin",
        "p4.template-clone-plugin", "p4.lifecycle-plugin", "p4.tutorial-source-plugin",
        "p5.tutorial-source-plugin", "p3.release-manifest-r005",
        "p3.release-attestation-r005", "p3.release-manifest-r006",
        "p3.release-attestation-r006", "unity.shader-bundle", "unity.ramp-bundle",
        "unity.implant-schema",
    }
)

TOOL_IDS = {
    "blenderExe": "tool.blender",
    "sb3UtilityScriptExe": "tool.sb3utilityscript",
    "unityExe": "tool.unity",
}

_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def _same_path(left: str | Path, right: str | Path) -> bool:
    return str(Path(left).resolve()).casefold() == str(Path(right).resolve()).casefold()


def validate_dependency_manifest(
    tools: dict[str, Any],
    *,
    manifest_path: Path = MANIFEST_PATH,
    required_ids: Collection[str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    manifest_path = manifest_path.resolve()
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Fast-pipeline dependency manifest is missing: {manifest_path}")
    document = read_json(manifest_path)
    if document.get("schema") != SCHEMA or document.get("status") != STATUS:
        raise ValueError("Fast-pipeline dependency manifest schema/status is not authoritative")
    rows = document.get("dependencies")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Fast-pipeline dependency manifest has no dependencies")

    by_id: dict[str, dict[str, Any]] = {}
    seen_paths: set[str] = set()
    stat_key: list[tuple[str, str, int, int]] = []
    for ordinal, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Malformed dependency row {ordinal}")
        identifier = row.get("id")
        role = row.get("role")
        expected_sha = str(row.get("sha256", "")).upper()
        expected_bytes = row.get("bytes")
        if not isinstance(identifier, str) or not identifier or identifier in by_id:
            raise ValueError(f"Duplicate or empty dependency id at row {ordinal}")
        if not isinstance(role, str) or not role:
            raise ValueError(f"Dependency {identifier} has no role")
        if not SHA256_PATTERN.fullmatch(expected_sha):
            raise ValueError(f"Dependency {identifier} has no SHA-256 authority")
        if isinstance(expected_bytes, bool) or not isinstance(expected_bytes, int) or expected_bytes < 0:
            raise ValueError(f"Dependency {identifier} has no byte-size authority")
        raw_path = row.get("path")
        if not isinstance(raw_path, str) or not Path(raw_path).is_absolute():
            raise ValueError(f"Dependency {identifier} path must be absolute")
        path = Path(raw_path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Pinned dependency is missing: {identifier}: {path}")
        path_key = str(path).casefold()
        if path_key in seen_paths:
            raise ValueError(f"Dependency path is declared more than once: {path}")
        seen_paths.add(path_key)
        stat = path.stat()
        if stat.st_size != expected_bytes:
            raise ValueError(f"Pinned dependency byte size changed: {identifier}: {path}")
        normalized = {
            "id": identifier,
            "role": role,
            "path": str(path),
            "sha256": expected_sha,
            "bytes": expected_bytes,
        }
        by_id[identifier] = normalized
        stat_key.append((identifier, path_key, stat.st_size, stat.st_mtime_ns))

    required = set(REQUIRED_IDS if required_ids is None else required_ids)
    if set(by_id) != required:
        missing = sorted(required - set(by_id))
        extra = sorted(set(by_id) - required)
        raise ValueError(f"Dependency manifest identity closure changed: missing={missing}, extra={extra}")
    for tool_field, dependency_id in TOOL_IDS.items():
        if tool_field not in tools or not _same_path(str(tools[tool_field]), by_id[dependency_id]["path"]):
            raise ValueError(f"tools.{tool_field} differs from dependency {dependency_id}")

    manifest_sha = sha256_file(manifest_path)
    cache_key = (manifest_sha, tuple(sorted(stat_key)))
    if not force and cache_key in _CACHE:
        return copy.deepcopy(_CACHE[cache_key])
    for identifier, row in by_id.items():
        if sha256_file(Path(row["path"])) != row["sha256"]:
            raise ValueError(f"Pinned dependency SHA-256 changed: {identifier}: {row['path']}")
    result = {
        "status": "PASS_FAST_PIPELINE_DEPENDENCY_CLOSURE_V001",
        "manifest": {"path": str(manifest_path), "sha256": manifest_sha},
        "dependencyCount": len(by_id),
        "dependencies": [by_id[key] for key in sorted(by_id)],
    }
    _CACHE.clear()
    _CACHE[cache_key] = copy.deepcopy(result)
    return result
