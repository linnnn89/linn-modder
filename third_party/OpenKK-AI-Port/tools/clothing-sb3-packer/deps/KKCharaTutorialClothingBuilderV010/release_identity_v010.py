from __future__ import annotations

"""Closed, byte-pinned release identity for P4 clothing V010."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping


TOOL_ROOT = Path(__file__).resolve().parent
CANONICAL_ROOT = Path(r"<OPENKK_ROOT>").resolve()
MANIFEST_PATH = TOOL_ROOT / "release-manifest-v001.json"
MANIFEST_SCHEMA = "kkchara.tutorial-clothing-builder-tool-release-manifest.v5"
TOOL = "KKCharaTutorialClothingBuilderV010"
RELEASE = "R001"
RELEASE_STATUS = "READY_P4_CLOTHING_CLOSED_AUTHORITY_V010_R001"
PRODUCTION_AUTHORITY = False

EXPECTED_FILES = {
    "isolatedP4Builder": TOOL_ROOT / "tutorial_clothing_v010.py",
    "stateAuthorityConsumer": TOOL_ROOT / "state_authority_v010.py",
    "releaseIdentityValidator": TOOL_ROOT / "release_identity_v010.py",
    "commandEntry": TOOL_ROOT / "run_p4_tutorial_v010.py",
    "p4JobSchemaV3": TOOL_ROOT / "p4-tutorial-job.schema.v3.json",
    "p4JobSchemaV4": TOOL_ROOT / "p4-tutorial-job.schema.v4.json",
    "p4StructureAuthorityResultSchema": TOOL_ROOT / "p4-structure-authority-result.schema.v010.json",
    "mappedRuntimeRigAuditSource": TOOL_ROOT / "KKCharaP4MappedStateAuditV001.cs",
    "mappedRuntimeRigAuditPlugin": TOOL_ROOT / "KKCharaP4MappedStateAuditV001.dll",
    "mappedRuntimeRigAuditBuild": TOOL_ROOT / "build_mapped_state_audit_v001.ps1",
    "readme": TOOL_ROOT / "README.md",
    "closedAuthorityTests": CANONICAL_ROOT / "tests" / "test_kklive_tutorial_clothing_v010_closed_authority.py",
}

P3_R005_MANIFEST = CANONICAL_ROOT / "toolchain" / "KKCharaP3FbxExporterV004" / "release-manifest-v005.json"
P3_R005_ATTESTATION = CANONICAL_ROOT / "toolchain" / "KKCharaP3FbxExporterV004" / "release-attestation-v005.json"
EXPECTED_UPSTREAM = {
    "p3R005ReleaseManifest": (
        P3_R005_MANIFEST,
        "392ECE4960918DB71055AD12DA19347FABC0FFB65D48FE5F3EFFE7AF13D2170A",
    ),
    "p3R005ReleaseAttestation": (
        P3_R005_ATTESTATION,
        "D3BCD078B9D5689501C9CB0F3BACDD44162AFC0D5ECF2C8603C84DE32B4DB42C",
    ),
}

MANIFEST_FIELDS = {
    "schema",
    "tool",
    "release",
    "status",
    "productionAuthority",
    "authorityRoot",
    "entry",
    "entrySha256",
    "entryBytes",
    "files",
    "upstreamAuthorities",
    "verification",
    "capabilities",
    "remainingBoundaries",
    "p4Allowed",
    "p5Allowed",
    "packageAllowed",
    "deployAllowed",
}
SHA256_RE = re.compile(r"^[0-9A-F]{64}$")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def file_descriptor(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    _require(resolved.is_file(), f"release file is missing: {resolved}")
    return {
        "path": str(resolved),
        "sha256": sha256_file(resolved),
        "bytes": resolved.stat().st_size,
    }


def _read_object(path: Path) -> dict[str, Any]:
    _require(path.is_file(), f"release manifest is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(document, dict), "release manifest root must be an object")
    return document


def _closed_row(value: Any, *, label: str) -> Mapping[str, Any]:
    _require(isinstance(value, Mapping), f"{label} must be an object")
    _require(set(value) == {"role", "path", "sha256", "bytes"}, f"{label} fields are not closed")
    _require(type(value.get("bytes")) is int and int(value["bytes"]) >= 0, f"{label}.bytes is invalid")
    digest = str(value.get("sha256", ""))
    _require(SHA256_RE.fullmatch(digest) is not None, f"{label}.sha256 must be uppercase SHA256")
    return value


def _verify_row(value: Any, *, role: str, expected_path: Path, expected_hash: str | None = None) -> dict[str, Any]:
    row = _closed_row(value, label=role)
    _require(row.get("role") == role, f"release role mismatch: {role}")
    resolved = expected_path.resolve()
    _require(str(row.get("path", "")) == str(resolved), f"{role} path is not canonical")
    _require(resolved.is_file(), f"{role} file is missing: {resolved}")
    actual_hash = sha256_file(resolved)
    actual_bytes = resolved.stat().st_size
    _require(row.get("sha256") == actual_hash, f"{role} bytes changed")
    _require(row.get("bytes") == actual_bytes, f"{role} byte count changed")
    if expected_hash is not None:
        _require(actual_hash == expected_hash, f"{role} is not the fixed upstream authority")
    return dict(row)


def verify_release_manifest(manifest_path: Path = MANIFEST_PATH) -> dict[str, Any]:
    """Verify the exact V010 release; aliases and reduced manifests fail closed."""

    document = _read_object(manifest_path.resolve())
    _require(set(document) == MANIFEST_FIELDS, "V010 release manifest fields are not closed")
    _require(document.get("schema") == MANIFEST_SCHEMA, "V010 release manifest schema mismatch")
    _require(document.get("tool") == TOOL, "V010 release manifest identifies another tool")
    _require(document.get("release") == RELEASE, "V010 release number mismatch")
    _require(document.get("status") == RELEASE_STATUS, "V010 release is not READY")
    _require(document.get("productionAuthority") is PRODUCTION_AUTHORITY, "V010 production authority changed")
    _require(document.get("authorityRoot") == str(TOOL_ROOT), "V010 authorityRoot is not canonical")
    entry_path = EXPECTED_FILES["commandEntry"].resolve()
    _require(document.get("entry") == str(entry_path), "V010 top-level entry is not canonical")

    rows = document.get("files")
    _require(isinstance(rows, list) and len(rows) == len(EXPECTED_FILES), "V010 files role closure changed")
    indexed: dict[str, Any] = {}
    for index, raw in enumerate(rows):
        row = _closed_row(raw, label=f"files[{index}]")
        role = str(row.get("role", ""))
        _require(role and role not in indexed, "V010 files contain a missing or duplicate role")
        indexed[role] = row
    _require(set(indexed) == set(EXPECTED_FILES), "V010 files roles are missing, extra, or reduced")
    verified_files = {
        role: _verify_row(indexed[role], role=role, expected_path=path)
        for role, path in EXPECTED_FILES.items()
    }
    entry_row = verified_files["commandEntry"]
    _require(document.get("entrySha256") == entry_row["sha256"], "V010 top-level entrySha256 mismatch")
    _require(document.get("entryBytes") == entry_row["bytes"], "V010 top-level entryBytes mismatch")

    upstream = document.get("upstreamAuthorities")
    _require(isinstance(upstream, list) and len(upstream) == len(EXPECTED_UPSTREAM), "V010 upstream role closure changed")
    upstream_index: dict[str, Any] = {}
    for index, raw in enumerate(upstream):
        row = _closed_row(raw, label=f"upstreamAuthorities[{index}]")
        role = str(row.get("role", ""))
        _require(role and role not in upstream_index, "V010 upstream contains a missing or duplicate role")
        upstream_index[role] = row
    _require(set(upstream_index) == set(EXPECTED_UPSTREAM), "V010 upstream pins are missing or extra")
    verified_upstream = {
        role: _verify_row(upstream_index[role], role=role, expected_path=path, expected_hash=digest)
        for role, (path, digest) in EXPECTED_UPSTREAM.items()
    }
    _require(document.get("p4Allowed") is True, "V010 P4 boundary changed")
    _require(
        document.get("p5Allowed") is False
        and document.get("packageAllowed") is False
        and document.get("deployAllowed") is False,
        "V010 crossed its stage boundary",
    )
    return {
        "schema": MANIFEST_SCHEMA,
        "tool": TOOL,
        "release": RELEASE,
        "status": RELEASE_STATUS,
        "productionAuthority": PRODUCTION_AUTHORITY,
        "manifest": file_descriptor(manifest_path.resolve()),
        "entry": file_descriptor(entry_path),
        "files": verified_files,
        "upstreamAuthorities": verified_upstream,
        "verified": True,
    }


__all__ = [
    "MANIFEST_PATH",
    "MANIFEST_SCHEMA",
    "RELEASE",
    "RELEASE_STATUS",
    "TOOL",
    "EXPECTED_FILES",
    "EXPECTED_UPSTREAM",
    "file_descriptor",
    "sha256_file",
    "verify_release_manifest",
]
