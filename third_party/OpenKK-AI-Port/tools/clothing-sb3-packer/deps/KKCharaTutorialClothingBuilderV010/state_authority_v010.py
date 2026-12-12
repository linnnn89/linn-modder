from __future__ import annotations

"""Fail-closed P3 R005 state-authority consumer for P4 V010.

This module does not alter meshes, weights, bindposes, or skeletons.  It proves
that a half-off FBX's compact bone palette is an exact, full-path-mapped subset
of the one normal-state runtime rig before the SB3 import script is emitted.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping


STATE_SCHEMA = "kkchara.p3-state-rig-authority.v4"
STATE_STATUS = "PASS_P3_STATE_RIG_CONTRACT_V004"
BATCH_SCHEMA = "kkchara.p3-p4-fbx-export-batch.v4"
BATCH_STATUS = "PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004"
SKIN_SCHEMA = "kkchara.p3-skin-authority.v1"
SKIN_STATUS = "PASS_P3_SKIN_AUTHORITY_V004"
ACCEPTANCE_SCHEMA = "kkchara.p3-independent-state-acceptance.v1"
INDEPENDENT_POLICY = "EXPLICIT_INDEPENDENT_ACCEPTED_P3"
DEFAULT_POLICY = "DEFAULT_REUSE_FULL_STATE_UNMODIFIED"
SINGLE_STATE_MODE = "R005_NORMAL_SKIN_AUTHORITY_EXACT"
RUNTIME_MODE = "ONE_RIG_FROM_REND_NORMAL01"
PALETTE_RELATION = "SUBSET_MAPPED_BY_FULL_BONE_PATH_PRESERVE_HALF_ORDER"
R005_MANIFEST_SCHEMA = "kkchara.p3-fbx-exporter-release-manifest.v1"
R005_ATTESTATION_SCHEMA = "kkchara.p3-fbx-exporter-release-attestation.v1"
R005_RELEASE_STATUS = "READY_P3_FBX_EXPORTER_V004_R005"
R005_RELEASE = "R005"
R005_STATE_REVISION = "R005_EXISTING_EVIDENCE_CLOSED_PALETTE_PATH_MAPPING"
R005_EVIDENCE_STATUS = "PASS_P3_EXISTING_SLOT_EVIDENCE_CLOSED_R005"
R005_REAL_EVIDENCE_STATUS = "PASS_P3_R005_EXISTING_EVIDENCE_VALIDATION"
R005_MANIFEST_PATH = Path(r"tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004\release-manifest-v005.json")
R005_MANIFEST_SHA256 = "392ECE4960918DB71055AD12DA19347FABC0FFB65D48FE5F3EFFE7AF13D2170A"
R005_ATTESTATION_PATH = Path(r"tools/clothing-sb3-packer/deps/KKCharaP3FbxExporterV004\release-attestation-v005.json")
R005_ATTESTATION_SHA256 = "D3BCD078B9D5689501C9CB0F3BACDD44162AFC0D5ECF2C8603C84DE32B4DB42C"
SHA256_RE = re.compile(r"^[0-9A-F]{64}$")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _read_object(path: Path, label: str) -> dict[str, Any]:
    _require(path.is_file(), f"{label} is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(document, dict), f"{label} JSON root must be an object")
    return document


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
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


def _validate_contract_hash(document: Mapping[str, Any], label: str) -> None:
    expected = _sha(document.get("contractSha256"), f"{label}.contractSha256")
    payload = {key: value for key, value in document.items() if key != "contractSha256"}
    _require(_canonical_sha256(payload) == expected, f"{label} contractSha256 changed")


def _sha(value: Any, label: str) -> str:
    result = str(value or "").upper()
    _require(SHA256_RE.fullmatch(result) is not None, f"{label} must be SHA256")
    return result


def _authority_descriptor(value: Any, label: str) -> tuple[Path, str]:
    _require(isinstance(value, dict), f"{label} must be an object")
    path = Path(str(value.get("path", ""))).expanduser().resolve()
    expected = _sha(value.get("sha256"), f"{label}.sha256")
    return path, expected


def _load_pinned(value: Any, label: str, *, verify_files: bool) -> tuple[Path, dict[str, Any]]:
    path, expected = _authority_descriptor(value, label)
    document = _read_object(path, label)
    if verify_files:
        _require(_sha256(path) == expected, f"{label} hash changed")
    return path, document


def _same_descriptor(left: Any, right: Any, label: str) -> None:
    left_path, left_hash = _authority_descriptor(left, f"{label}.job")
    right_path, right_hash = _authority_descriptor(right, f"{label}.authority")
    _require(left_path == right_path and left_hash == right_hash, f"{label} descriptor mismatch")


def _validate_r005_release(
    state_contract: Mapping[str, Any], *, verify_files: bool
) -> dict[str, Any]:
    manifest_path, manifest = _load_pinned(
        state_contract.get("p3R005ReleaseManifest"),
        "P3 R005 release manifest",
        verify_files=verify_files,
    )
    attestation_path, attestation = _load_pinned(
        state_contract.get("p3R005ReleaseAttestation"),
        "P3 R005 release attestation",
        verify_files=verify_files,
    )
    _require(manifest_path == R005_MANIFEST_PATH.resolve() and _sha256(manifest_path) == R005_MANIFEST_SHA256, "P3 R005 manifest is not the canonical release")
    _require(attestation_path == R005_ATTESTATION_PATH.resolve() and _sha256(attestation_path) == R005_ATTESTATION_SHA256, "P3 R005 attestation is not the canonical release")
    _require(manifest.get("schema") == R005_MANIFEST_SCHEMA, "P3 R005 manifest schema mismatch")
    _require(manifest.get("tool") == "KKCharaP3FbxExporterV004", "P3 R005 manifest tool mismatch")
    _require(manifest.get("release") == R005_RELEASE, "P3 release is not R005")
    _require(manifest.get("status") == R005_RELEASE_STATUS, "P3 R005 manifest is not READY")
    _require(manifest.get("productionAuthority") is True, "P3 R005 manifest is not production authority")
    _require(manifest.get("p5Allowed") is False and manifest.get("packageAllowed") is False and manifest.get("deployAllowed") is False, "P3 R005 manifest crosses its stage boundary")
    _require(attestation.get("schema") == R005_ATTESTATION_SCHEMA, "P3 R005 attestation schema mismatch")
    _require(attestation.get("release") == R005_RELEASE and attestation.get("status") == R005_RELEASE_STATUS, "P3 R005 attestation identity mismatch")
    _same_descriptor(
        attestation.get("releaseManifest"),
        {"path": str(manifest_path), "sha256": _sha256(manifest_path)},
        "P3 R005 attested manifest",
    )
    real = attestation.get("realV043ExistingEvidenceValidation")
    _require(isinstance(real, dict) and real.get("status") == R005_REAL_EVIDENCE_STATUS, "P3 R005 real-evidence attestation is missing")
    _require(attestation.get("p4Allowed") is True and attestation.get("p5Allowed") is False, "P3 R005 attestation stage boundary mismatch")
    return {
        "release": R005_RELEASE,
        "releaseStatus": R005_RELEASE_STATUS,
        "releaseManifest": {"path": str(manifest_path), "sha256": _sha256(manifest_path)},
        "releaseAttestation": {"path": str(attestation_path), "sha256": _sha256(attestation_path)},
        "realEvidenceStatus": R005_REAL_EVIDENCE_STATUS,
        "verified": True,
    }


def _rows_by(rows: Any, key: str, label: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    _require(isinstance(rows, list) and rows, f"{label} must be a non-empty array")
    ordered: list[dict[str, Any]] = []
    indexed: dict[str, dict[str, Any]] = {}
    for index, value in enumerate(rows):
        _require(isinstance(value, dict), f"{label}[{index}] must be an object")
        identity = str(value.get(key, ""))
        _require(identity and identity not in indexed, f"{label} has a missing or duplicate {key}")
        ordered.append(value)
        indexed[identity] = value
    return ordered, indexed


def _renderer(document: Mapping[str, Any], renderer_id: str, label: str) -> dict[str, Any]:
    rows = document.get("renderers")
    _require(isinstance(rows, list) and rows, f"{label}.renderers must be non-empty")
    matches = [row for row in rows if isinstance(row, dict) and row.get("rendererId") == renderer_id]
    _require(len(matches) == 1, f"{label} must contain rendererId={renderer_id} exactly once")
    return matches[0]


def _verify_skin_descriptor(
    descriptor: Any,
    *,
    renderer_id: str,
    state_kind: str,
    game_category: str,
    verify_files: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    _, document = _load_pinned(descriptor, f"{state_kind} skin authority", verify_files=verify_files)
    _require(document.get("schema") == SKIN_SCHEMA, f"{state_kind} skin authority schema mismatch")
    _require(document.get("status") == SKIN_STATUS, f"{state_kind} skin authority did not pass")
    _require(document.get("stateKind") == state_kind, f"{state_kind} skin authority stateKind mismatch")
    _require(document.get("gameCategory") == game_category, f"{state_kind} skin authority category mismatch")
    return document, _renderer(document, renderer_id, f"{state_kind} skin authority")


def _fingerprints_match_skin(
    job_skin: Mapping[str, Any],
    source_skin: Mapping[str, Any],
    pair: Mapping[str, Any],
    prefix: str,
) -> None:
    field_map = {
        "rigRestFingerprint": f"{prefix}RigRestFingerprint",
        "bonePaletteFingerprint": f"{prefix}BonePaletteFingerprint",
        "positiveWeightFingerprint": f"{prefix}PositiveWeightFingerprint",
    }
    for job_field, pair_field in field_map.items():
        expected = _sha(pair.get(pair_field), f"rendererPair.{pair_field}")
        _require(_sha(source_skin.get(job_field), f"source.{job_field}") == expected, f"source {job_field} mismatch")
        _require(_sha(job_skin.get(job_field), f"P4 skinAuthority.{job_field}") == expected, f"P4 {job_field} is not pinned to P3")


def _validate_mapping(
    pair: Mapping[str, Any],
    normal_skin: Mapping[str, Any],
    half_skin: Mapping[str, Any],
) -> list[int]:
    normal_palette = normal_skin.get("orderedPaletteFullPaths")
    half_palette = half_skin.get("orderedPaletteFullPaths")
    _require(isinstance(normal_palette, list) and normal_palette, "normal orderedPaletteFullPaths is missing")
    _require(isinstance(half_palette, list) and half_palette, "half orderedPaletteFullPaths is missing")
    _require(all(isinstance(path, str) and path for path in normal_palette), "normal palette contains an invalid path")
    _require(all(isinstance(path, str) and path for path in half_palette), "half palette contains an invalid path")
    _require(len(normal_palette) == len(set(normal_palette)), "normal palette contains duplicate full paths")
    _require(len(half_palette) == len(set(half_palette)), "half palette contains duplicate full paths")
    normal_index = {path: index for index, path in enumerate(normal_palette)}
    _require(all(path in normal_index for path in half_palette), "half palette contains a path absent from the normal runtime rig")
    computed = [normal_index[path] for path in half_palette]

    _require(pair.get("paletteRelation") == PALETTE_RELATION, "paletteRelation is not the full-path subset contract")
    declared = pair.get("halfToNormalPaletteIndexMap")
    _require(isinstance(declared, list), "halfToNormalPaletteIndexMap must be an array")
    _require(all(type(value) is int for value in declared), "halfToNormalPaletteIndexMap must contain integers")
    _require(declared == computed, "halfToNormalPaletteIndexMap is incomplete, reordered, or tampered")
    _require(len(declared) == len(set(declared)), "halfToNormalPaletteIndexMap is not injective")
    _require(pair.get("normalPaletteCount") == len(normal_palette), "normalPaletteCount mismatch")
    _require(pair.get("halfOffPaletteCount") == len(half_palette), "halfOffPaletteCount mismatch")
    _require(
        _sha(pair.get("halfToNormalPaletteIndexMapFingerprint"), "mapping fingerprint")
        == _canonical_sha256(declared),
        "halfToNormalPaletteIndexMapFingerprint mismatch",
    )

    _, normal_rest = _rows_by(normal_skin.get("rigRestRows"), "path", "normal rigRestRows")
    _, half_rest = _rows_by(half_skin.get("rigRestRows"), "path", "half rigRestRows")
    for path, row in half_rest.items():
        _require(path in normal_rest and row == normal_rest[path], f"shared rig-rest row differs: {path}")
        parent = str(row.get("parentPath", ""))
        _require(not parent or parent in half_rest, f"half rig-rest parent chain is incomplete: {path}")
    _require(pair.get("normalRigRestRowCount") == len(normal_rest), "normalRigRestRowCount mismatch")
    _require(pair.get("halfOffRigRestRowCount") == len(half_rest), "halfOffRigRestRowCount mismatch")
    _require(pair.get("sharedRigRestRowsExact") is True, "sharedRigRestRowsExact must be true")

    normal_bind_order, normal_bind = _rows_by(normal_skin.get("bindposes"), "bonePath", "normal bindposes")
    half_bind_order, half_bind = _rows_by(half_skin.get("bindposes"), "bonePath", "half bindposes")
    _require([row["bonePath"] for row in normal_bind_order] == normal_palette, "normal bindpose order does not match palette")
    _require([row["bonePath"] for row in half_bind_order] == half_palette, "half bindpose order does not match palette")
    for path, row in half_bind.items():
        _require(path in normal_bind and row == normal_bind[path], f"shared bindpose differs: {path}")
    _require(pair.get("sharedBindposesExact") is True, "sharedBindposesExact must be true")
    return declared


def _same_skin_fingerprint(
    job_skin: Mapping[str, Any],
    source_skin: Mapping[str, Any],
    field: str,
    label: str,
) -> str:
    expected = _sha(source_skin.get(field), f"{label} source {field}")
    _require(_sha(job_skin.get(field), f"{label} P4 {field}") == expected, f"{label} P4 {field} is not pinned to P3")
    return expected


def _validate_default_state_documents(
    *,
    state_contract: Mapping[str, Any],
    state_group_id: str,
    normal_id: str,
    half_id: str,
    game_category: str,
    verify_files: bool,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    _, batch = _load_pinned(state_contract.get("p3BatchAuthority"), "P3 default-reuse batch authority", verify_files=verify_files)
    _, state = _load_pinned(state_contract.get("p3StateRigAuthority"), "P3 default-reuse state authority", verify_files=verify_files)
    _require(batch.get("schema") == BATCH_SCHEMA and batch.get("status") == BATCH_STATUS, "P3 default-reuse batch did not pass")
    _require(state.get("schema") == STATE_SCHEMA and state.get("status") == STATE_STATUS, "P3 default-reuse state did not pass")
    _validate_contract_hash(batch, "P3 default-reuse batch")
    _validate_contract_hash(state, "P3 default-reuse state")
    _require(state.get("stateContractRevision") == R005_STATE_REVISION, "P3 default-reuse state is not R005")
    _require(state.get("stateGroupId") == state_group_id, "P3 default-reuse stateGroupId mismatch")
    _require(state.get("gameCategory") == game_category, "P3 default-reuse category mismatch")
    _require(state.get("mode") == RUNTIME_MODE, "P3 default-reuse mode mismatch")
    _require(state.get("halfOffWeightPolicy") == DEFAULT_POLICY, "P3 state is not DEFAULT_REUSE")
    _require(state.get("runtimeRigAuthoritySlotId") == state.get("normalSlotId"), "P3 normal slot is not runtime authority")
    _require(state.get("halfOffRigImportAllowed") is False, "P3 default-reuse state allows a second rig")
    _require(state.get("independentP3Acceptance") is None, "P3 default-reuse state contains independent acceptance")
    for field in ("secondSkeletonImported", "weightsGenerated", "weightsNormalized", "bindposesRecomputed"):
        _require(state.get(field) is False, f"P3 default-reuse state violates {field}")
    _require(
        state.get("p4Allowed") is True
        and state.get("p5Allowed") is False
        and state.get("packageAllowed") is False
        and state.get("deployAllowed") is False,
        "P3 default-reuse state crossed its stage boundary",
    )
    for evidence_field in ("normalSlotEvidence", "halfOffSlotEvidence"):
        evidence = state.get(evidence_field)
        _require(isinstance(evidence, dict) and evidence.get("status") == R005_EVIDENCE_STATUS, f"{evidence_field} is not R005 evidence")
    embedded = [row for row in batch.get("stateAuthorities", []) if isinstance(row, dict) and row.get("stateGroupId") == state_group_id]
    _require(len(embedded) == 1 and embedded[0] == state, "P3 batch does not embed the exact default-reuse state")
    pairs = [
        row
        for row in state.get("rendererPairs", [])
        if isinstance(row, dict)
        and row.get("normalRendererId") == normal_id
        and row.get("halfOffRendererId") == half_id
    ]
    _require(len(pairs) == 1 and len(state.get("rendererPairs", [])) == 1, "P3 default-reuse renderer pair mismatch")
    pair = pairs[0]
    _require(pair.get("runtimeRigAuthorityRendererId") == normal_id, "P3 default-reuse normal Renderer is not runtime authority")
    _require(pair.get("normalWeightAuthority") == "ACCEPTED_P3_STATE_UNMODIFIED", "P3 default normal weight authority mismatch")
    _require(pair.get("halfOffWeightAuthority") == "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED", "P3 default half weight authority mismatch")
    for flag in ("orderedPaletteExact", "orderedBindposesExact", "rigRestRowsExact"):
        _require(pair.get(flag) is True, f"P3 default-reuse pair lacks {flag}")
    return batch, state, pair


def validate_default_reuse_state_authority(
    document: Mapping[str, Any],
    *,
    verify_files: bool,
) -> dict[str, Any] | None:
    """Reopen P3 R005 evidence and prove DEFAULT_REUSE from files, not booleans."""

    slot = document.get("slot")
    _require(isinstance(slot, dict), "slot must be an object")
    state_contract = slot.get("stateRigContract")
    _require(isinstance(state_contract, dict), "slot.stateRigContract must be an object")
    if state_contract.get("halfOffWeightPolicy") != DEFAULT_POLICY:
        return None
    _require(state_contract.get("mode") == RUNTIME_MODE, "default-reuse state mode mismatch")
    _require(state_contract.get("halfOffRigImportAllowed") is False, "default-reuse state must forbid a second rig")
    _require(state_contract.get("runtimeRigAuthorityStateField") == "rendNormal01", "default runtime rig must be rendNormal01")
    _require(state_contract.get("normalRigFbxInput") == slot.get("rigFbxInput"), "default normal rig FBX is not slot authority")
    closure = _validate_r005_release(state_contract, verify_files=verify_files)

    renderers = slot.get("rendererMappings")
    _require(isinstance(renderers, list), "rendererMappings must be an array")
    normal_rows = [row for row in renderers if isinstance(row, dict) and row.get("stateField") == "rendNormal01"]
    half_rows = [row for row in renderers if isinstance(row, dict) and row.get("stateField") == "rendNormal02"]
    _require(len(normal_rows) == 1 and len(half_rows) <= 1, "V010 DEFAULT_REUSE requires one normal and at most one half Renderer")
    normal_job_skin = normal_rows[0].get("skinAuthority")
    _require(isinstance(normal_job_skin, dict), "default normal Renderer lacks skinAuthority")
    normal_id = str(normal_job_skin.get("sourceRendererId", ""))
    _require(normal_id, "default normal skinAuthority.sourceRendererId is required")
    normal_desc = state_contract.get("normalSkinAuthority")
    _, normal_source = _verify_skin_descriptor(
        normal_desc,
        renderer_id=normal_id,
        state_kind="NORMAL",
        game_category=str(slot.get("gameCategory")),
        verify_files=verify_files,
    )
    normal_fingerprints = {
        field: _same_skin_fingerprint(normal_job_skin, normal_source, field, "normal")
        for field in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint")
    }
    _require(normal_job_skin.get("weightAuthority") == "ACCEPTED_P3_STATE_UNMODIFIED", "default normal P4 weight authority mismatch")

    if not half_rows:
        _require(state_contract.get("singleStateAuthorityMode") == SINGLE_STATE_MODE, "single-state DEFAULT_REUSE lacks explicit R005 skin closure")
        for forbidden in ("p3BatchAuthority", "p3StateRigAuthority", "halfOffSkinAuthority", "p3IndependentAcceptance"):
            _require(state_contract.get(forbidden) is None, f"single-state DEFAULT_REUSE cannot contain {forbidden}")
        return {
            "stateGroupId": None,
            "gameCategory": str(slot.get("gameCategory")),
            "normalRendererId": normal_id,
            "halfOffRendererId": None,
            "singleState": True,
            "singleStateAuthorityMode": SINGLE_STATE_MODE,
            "p3R005AuthorityClosure": closure,
            "normalSkinAuthority": normal_desc,
            "halfOffSkinAuthority": None,
            **normal_fingerprints,
            "rigRestFingerprintEqualityVerified": True,
            "bonePaletteFingerprintEqualityVerified": True,
            "positiveWeightFingerprintEqualityVerified": True,
            "exactAuthorityComparisonPassed": True,
            "passed": True,
        }

    half_job_skin = half_rows[0].get("skinAuthority")
    _require(isinstance(half_job_skin, dict), "default half Renderer lacks skinAuthority")
    half_id = str(half_job_skin.get("sourceRendererId", ""))
    _require(half_id, "default half skinAuthority.sourceRendererId is required")
    state_group_id = str(state_contract.get("stateGroupId", ""))
    _require(state_group_id, "multi-state DEFAULT_REUSE requires stateGroupId")
    _, state, pair = _validate_default_state_documents(
        state_contract=state_contract,
        state_group_id=state_group_id,
        normal_id=normal_id,
        half_id=half_id,
        game_category=str(slot.get("gameCategory")),
        verify_files=verify_files,
    )
    _same_descriptor(normal_desc, state["normalSlotEvidence"].get("skinAuthority"), "default normal skin authority")
    half_desc = state_contract.get("halfOffSkinAuthority")
    _same_descriptor(half_desc, state["halfOffSlotEvidence"].get("skinAuthority"), "default half skin authority")
    _, half_source = _verify_skin_descriptor(
        half_desc,
        renderer_id=half_id,
        state_kind="HALF_OFF",
        game_category=str(slot.get("gameCategory")),
        verify_files=verify_files,
    )
    half_fingerprints = {
        field: _same_skin_fingerprint(half_job_skin, half_source, field, "half-off")
        for field in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint")
    }
    _require(half_job_skin.get("weightAuthority") == "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED", "default half P4 weight authority mismatch")
    for field in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint", "topologyFingerprint", "bindposeFingerprint"):
        _require(_sha(normal_source.get(field), f"normal source {field}") == _sha(half_source.get(field), f"half source {field}"), f"DEFAULT_REUSE source {field} differs")
    _require(normal_source.get("orderedPaletteFullPaths") == half_source.get("orderedPaletteFullPaths"), "DEFAULT_REUSE ordered palette differs")
    _require(normal_source.get("rigRestRows") == half_source.get("rigRestRows"), "DEFAULT_REUSE rig-rest rows differ")
    _require(normal_source.get("bindposes") == half_source.get("bindposes"), "DEFAULT_REUSE bindposes differ")
    _require(_sha(pair.get("rigRestFingerprint"), "default pair rigRestFingerprint") == normal_fingerprints["rigRestFingerprint"], "default pair rig rest mismatch")
    _require(_sha(pair.get("bonePaletteFingerprint"), "default pair bonePaletteFingerprint") == normal_fingerprints["bonePaletteFingerprint"], "default pair palette mismatch")
    _require(_sha(pair.get("normalPositiveWeightFingerprint"), "default pair normalPositiveWeightFingerprint") == normal_fingerprints["positiveWeightFingerprint"], "default pair normal weights mismatch")
    _require(_sha(pair.get("halfOffPositiveWeightFingerprint"), "default pair halfOffPositiveWeightFingerprint") == half_fingerprints["positiveWeightFingerprint"], "default pair half weights mismatch")
    return {
        "stateGroupId": state_group_id,
        "gameCategory": str(slot.get("gameCategory")),
        "normalRendererId": normal_id,
        "halfOffRendererId": half_id,
        "singleState": False,
        "singleStateAuthorityMode": None,
        "p3R005AuthorityClosure": closure,
        "p3BatchAuthority": state_contract["p3BatchAuthority"],
        "p3StateRigAuthority": state_contract["p3StateRigAuthority"],
        "normalSkinAuthority": normal_desc,
        "halfOffSkinAuthority": half_desc,
        **normal_fingerprints,
        "rigRestFingerprintEqualityVerified": normal_fingerprints["rigRestFingerprint"] == half_fingerprints["rigRestFingerprint"],
        "bonePaletteFingerprintEqualityVerified": normal_fingerprints["bonePaletteFingerprint"] == half_fingerprints["bonePaletteFingerprint"],
        "positiveWeightFingerprintEqualityVerified": normal_fingerprints["positiveWeightFingerprint"] == half_fingerprints["positiveWeightFingerprint"],
        "orderedPaletteExact": True,
        "orderedBindposesExact": True,
        "rigRestRowsExact": True,
        "exactAuthorityComparisonPassed": True,
        "passed": True,
    }


def validate_recorded_default_reuse_state_audit(
    audit: Mapping[str, Any], *, verify_files: bool = True
) -> dict[str, Any]:
    """Reopen the file authorities recorded by a V3 DEFAULT_REUSE receipt."""

    _require(isinstance(audit, Mapping), "defaultReuseStateAuthorityAudit must be an object")
    closure = audit.get("p3R005AuthorityClosure")
    _require(isinstance(closure, Mapping), "recorded default P3 R005 closure is missing")
    reopened = _validate_r005_release(
        {
            "p3R005ReleaseManifest": closure.get("releaseManifest"),
            "p3R005ReleaseAttestation": closure.get("releaseAttestation"),
        },
        verify_files=verify_files,
    )
    _require(dict(closure) == reopened, "recorded default P3 R005 closure changed")
    normal_id = str(audit.get("normalRendererId", ""))
    _require(normal_id, "recorded default normal Renderer is missing")
    _, normal = _verify_skin_descriptor(
        audit.get("normalSkinAuthority"),
        renderer_id=normal_id,
        state_kind="NORMAL",
        game_category=str(audit.get("gameCategory", "")),
        verify_files=verify_files,
    )
    for field in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint"):
        _require(_sha(normal.get(field), f"recorded normal {field}") == _sha(audit.get(field), f"recorded audit {field}"), f"recorded default {field} changed")
    if audit.get("singleState") is True:
        _require(audit.get("singleStateAuthorityMode") == SINGLE_STATE_MODE, "recorded single-state mode changed")
        _require(audit.get("halfOffRendererId") is None and audit.get("halfOffSkinAuthority") is None, "recorded single-state audit contains half state")
    else:
        half_id = str(audit.get("halfOffRendererId", ""))
        state_group_id = str(audit.get("stateGroupId", ""))
        _require(half_id and state_group_id, "recorded default multi-state identity is incomplete")
        state_contract = {
            "p3BatchAuthority": audit.get("p3BatchAuthority"),
            "p3StateRigAuthority": audit.get("p3StateRigAuthority"),
        }
        _, state, _ = _validate_default_state_documents(
            state_contract=state_contract,
            state_group_id=state_group_id,
            normal_id=normal_id,
            half_id=half_id,
            game_category=str(audit.get("gameCategory", "")),
            verify_files=verify_files,
        )
        _same_descriptor(audit.get("normalSkinAuthority"), state["normalSlotEvidence"].get("skinAuthority"), "recorded default normal skin")
        _same_descriptor(audit.get("halfOffSkinAuthority"), state["halfOffSlotEvidence"].get("skinAuthority"), "recorded default half skin")
        _, half = _verify_skin_descriptor(
            audit.get("halfOffSkinAuthority"),
            renderer_id=half_id,
            state_kind="HALF_OFF",
            game_category=str(audit.get("gameCategory", "")),
            verify_files=verify_files,
        )
        for field in ("rigRestFingerprint", "bonePaletteFingerprint", "positiveWeightFingerprint", "topologyFingerprint", "bindposeFingerprint"):
            _require(_sha(normal.get(field), f"recorded normal {field}") == _sha(half.get(field), f"recorded half {field}"), f"recorded DEFAULT_REUSE {field} differs")
        _require(normal.get("orderedPaletteFullPaths") == half.get("orderedPaletteFullPaths"), "recorded DEFAULT_REUSE palette differs")
        _require(normal.get("rigRestRows") == half.get("rigRestRows"), "recorded DEFAULT_REUSE rest rows differ")
        _require(normal.get("bindposes") == half.get("bindposes"), "recorded DEFAULT_REUSE bindposes differ")
    for field in (
        "rigRestFingerprintEqualityVerified",
        "bonePaletteFingerprintEqualityVerified",
        "positiveWeightFingerprintEqualityVerified",
        "exactAuthorityComparisonPassed",
        "passed",
    ):
        _require(audit.get(field) is True, f"recorded default audit lacks {field}")
    return {
        "status": "PASS_P4_V3_RECORDED_DEFAULT_AUTHORITY_REOPEN_V010",
        "singleState": audit.get("singleState") is True,
        "verified": True,
    }


def validate_independent_state_authority(
    document: Mapping[str, Any],
    *,
    verify_files: bool,
) -> dict[str, Any] | None:
    """Validate and return the immutable half-to-normal mapping for P4.

    DEFAULT_REUSE is deliberately left to the existing strict V007 validator.
    This function only accepts the explicit independent route.
    """

    slot = document.get("slot")
    _require(isinstance(slot, dict), "slot must be an object")
    state_contract = slot.get("stateRigContract")
    _require(isinstance(state_contract, dict), "slot.stateRigContract must be an object")
    if state_contract.get("halfOffWeightPolicy") != INDEPENDENT_POLICY:
        return None

    _require(state_contract.get("mode") == RUNTIME_MODE, "independent state mode mismatch")
    _require(state_contract.get("halfOffRigImportAllowed") is False, "independent state must forbid a second rig")
    _require(state_contract.get("runtimeRigAuthorityStateField") == "rendNormal01", "runtime rig must be rendNormal01")
    _require(state_contract.get("normalRigFbxInput") == slot.get("rigFbxInput"), "normal rig FBX is not the slot rig authority")

    r005_closure = _validate_r005_release(state_contract, verify_files=verify_files)

    _, batch = _load_pinned(state_contract.get("p3BatchAuthority"), "P3 batch authority", verify_files=verify_files)
    _, state = _load_pinned(state_contract.get("p3StateRigAuthority"), "P3 state-rig authority", verify_files=verify_files)
    _require(batch.get("schema") == BATCH_SCHEMA and batch.get("status") == BATCH_STATUS, "P3 batch authority did not pass V004")
    _validate_contract_hash(batch, "P3 batch authority")
    _require(batch.get("p4Allowed") is True, "P3 batch authority does not allow P4")
    _require(batch.get("p5Allowed") is False and batch.get("packageAllowed") is False and batch.get("deployAllowed") is False, "P3 batch authority crossed its stage boundary")
    _require(state.get("schema") == STATE_SCHEMA and state.get("status") == STATE_STATUS, "P3 state-rig authority did not pass V004")
    _validate_contract_hash(state, "P3 state-rig authority")
    _require(state.get("stateGroupId") == state_contract.get("stateGroupId"), "stateGroupId mismatch")
    _require(state.get("stateContractRevision") == R005_STATE_REVISION, "state authority is not the closed R005 revision")
    _require(state.get("gameCategory") == slot.get("gameCategory"), "state authority category mismatch")
    _require(state.get("mode") == RUNTIME_MODE, "state authority runtime mode mismatch")
    _require(state.get("halfOffWeightPolicy") == INDEPENDENT_POLICY, "state authority policy mismatch")
    _require(state.get("runtimeRigAuthoritySlotId") == state.get("normalSlotId"), "normal slot is not the sole runtime rig authority")
    _require(state.get("runtimeRigAuthoritySlotId") != state.get("halfOffSlotId"), "half slot cannot own the runtime rig")
    for field in ("secondSkeletonImported", "weightsGenerated", "weightsNormalized", "bindposesRecomputed"):
        _require(state.get(field) is False, f"P3 state authority must keep {field}=false")
    _require(state.get("p4Allowed") is True and state.get("p5Allowed") is False, "state authority stage boundary mismatch")
    for evidence_field in ("normalSlotEvidence", "halfOffSlotEvidence"):
        evidence = state.get(evidence_field)
        _require(isinstance(evidence, dict) and evidence.get("status") == R005_EVIDENCE_STATUS, f"{evidence_field} is not closed R005 evidence")

    embedded = [row for row in batch.get("stateAuthorities", []) if isinstance(row, dict) and row.get("stateGroupId") == state.get("stateGroupId")]
    _require(len(embedded) == 1 and embedded[0] == state, "batch does not embed the exact pinned state authority")

    acceptance = state.get("independentP3Acceptance")
    direct_acceptance = state_contract.get("p3IndependentAcceptance")
    _same_descriptor(direct_acceptance, acceptance, "independent P3 acceptance")
    acceptance_path, receipt = _load_pinned(direct_acceptance, "independent P3 acceptance", verify_files=verify_files)
    _require(receipt.get("schema") == ACCEPTANCE_SCHEMA, "independent P3 receipt schema mismatch")
    _require(receipt.get("status") == INDEPENDENT_POLICY and receipt.get("userAccepted") is True, "independent P3 receipt was not user accepted")
    _require(receipt.get("stateGroupId") == state.get("stateGroupId"), "independent P3 receipt stateGroupId mismatch")

    renderers = slot.get("rendererMappings")
    _require(isinstance(renderers, list), "rendererMappings must be an array")
    normal_rows = [row for row in renderers if isinstance(row, dict) and row.get("stateField") == "rendNormal01"]
    half_rows = [row for row in renderers if isinstance(row, dict) and row.get("stateField") == "rendNormal02"]
    _require(len(normal_rows) == 1 and len(half_rows) == 1, "independent state requires one normal and one half Renderer")
    normal_job_skin = normal_rows[0].get("skinAuthority")
    half_job_skin = half_rows[0].get("skinAuthority")
    _require(isinstance(normal_job_skin, dict) and isinstance(half_job_skin, dict), "both state Renderers require skinAuthority")
    normal_id = str(normal_job_skin.get("sourceRendererId", ""))
    half_id = str(half_job_skin.get("sourceRendererId", ""))
    _require(normal_id and half_id, "independent skinAuthority.sourceRendererId is required")

    pairs = state.get("rendererPairs")
    _require(isinstance(pairs, list), "state authority rendererPairs must be an array")
    matched = [row for row in pairs if isinstance(row, dict) and row.get("normalRendererId") == normal_id and row.get("halfOffRendererId") == half_id]
    _require(len(matched) == 1, "P4 renderer pair does not match the P3 state authority")
    pair = matched[0]
    _require(len(pairs) == 1, "current P4 independent contract allows exactly one renderer pair per slot")
    _require(pair.get("runtimeRigAuthorityRendererId") == normal_id, "normal Renderer is not the sole runtime rig authority")

    normal_desc = state_contract.get("normalSkinAuthority")
    half_desc = state_contract.get("halfOffSkinAuthority")
    _same_descriptor(normal_desc, state["normalSlotEvidence"].get("skinAuthority"), "normal skin authority")
    _same_descriptor(half_desc, state["halfOffSlotEvidence"].get("skinAuthority"), "half-off skin authority")
    _, normal_source_skin = _verify_skin_descriptor(normal_desc, renderer_id=normal_id, state_kind="NORMAL", game_category=str(slot.get("gameCategory")), verify_files=verify_files)
    _, half_source_skin = _verify_skin_descriptor(half_desc, renderer_id=half_id, state_kind="HALF_OFF", game_category=str(slot.get("gameCategory")), verify_files=verify_files)
    _fingerprints_match_skin(normal_job_skin, normal_source_skin, pair, "normal")
    _fingerprints_match_skin(half_job_skin, half_source_skin, pair, "halfOff")
    _require(normal_job_skin.get("weightAuthority") == "ACCEPTED_P3_STATE_UNMODIFIED", "normal weight authority mismatch")
    _require(half_job_skin.get("weightAuthority") == INDEPENDENT_POLICY, "half weight authority mismatch")

    receipt_pairs = receipt.get("rendererPairs")
    _require(isinstance(receipt_pairs, list), "independent P3 receipt rendererPairs must be an array")
    receipt_matches = [row for row in receipt_pairs if isinstance(row, dict) and row.get("normalRendererId") == normal_id and row.get("halfOffRendererId") == half_id]
    _require(len(receipt_matches) == 1, "independent P3 receipt does not accept the Renderer pair")
    receipt_pair = receipt_matches[0]
    for field in (
        "normalTopologyFingerprint",
        "halfOffTopologyFingerprint",
        "normalPositiveWeightFingerprint",
        "halfOffPositiveWeightFingerprint",
    ):
        _require(_sha(receipt_pair.get(field), f"receipt.{field}") == _sha(pair.get(field), f"state.{field}"), f"independent P3 receipt {field} mismatch")
    _require(_sha(receipt_pair.get("rigRestFingerprint"), "receipt.rigRestFingerprint") == _sha(pair.get("normalRigRestFingerprint"), "state.normalRigRestFingerprint"), "receipt normal rig authority mismatch")
    _require(_sha(receipt_pair.get("bonePaletteFingerprint"), "receipt.bonePaletteFingerprint") == _sha(pair.get("normalBonePaletteFingerprint"), "state.normalBonePaletteFingerprint"), "receipt normal palette authority mismatch")

    mapping = _validate_mapping(pair, normal_source_skin, half_source_skin)
    return {
        "stateGroupId": state["stateGroupId"],
        "normalRendererId": normal_id,
        "halfOffRendererId": half_id,
        "paletteRelation": PALETTE_RELATION,
        "halfToNormalPaletteIndexMap": mapping,
        "mappingFingerprint": pair["halfToNormalPaletteIndexMapFingerprint"],
        "normalRuntimeRigOnly": True,
        "secondSkeletonImported": False,
        "weightsGenerated": False,
        "weightsNormalized": False,
        "bindposesRecomputed": False,
        "p3R005AuthorityClosure": r005_closure,
        "p3BatchAuthority": state_contract["p3BatchAuthority"],
        "p3StateRigAuthority": state_contract["p3StateRigAuthority"],
        "p3IndependentAcceptance": {"path": str(acceptance_path), "sha256": _sha256(acceptance_path)},
        "normalSkinAuthority": state_contract["normalSkinAuthority"],
        "halfOffSkinAuthority": state_contract["halfOffSkinAuthority"],
        "mappingAuditPassed": True,
    }


def validate_recorded_independent_state_audit(
    audit: Mapping[str, Any], *, verify_files: bool = True
) -> dict[str, Any]:
    """Reopen every authority recorded in a V4 P4 receipt and re-prove the map."""

    _require(isinstance(audit, Mapping), "independentStateAuthorityAudit must be an object")
    closure = audit.get("p3R005AuthorityClosure")
    _require(isinstance(closure, Mapping), "recorded P3 R005 authority closure is missing")
    release_contract = {
        "p3R005ReleaseManifest": closure.get("releaseManifest"),
        "p3R005ReleaseAttestation": closure.get("releaseAttestation"),
    }
    reopened_closure = _validate_r005_release(release_contract, verify_files=verify_files)
    _require(dict(closure) == reopened_closure, "recorded P3 R005 authority closure changed")

    _, batch = _load_pinned(audit.get("p3BatchAuthority"), "recorded P3 batch authority", verify_files=verify_files)
    _, state = _load_pinned(audit.get("p3StateRigAuthority"), "recorded P3 state authority", verify_files=verify_files)
    _require(batch.get("schema") == BATCH_SCHEMA and batch.get("status") == BATCH_STATUS, "recorded P3 batch authority did not pass")
    _require(state.get("schema") == STATE_SCHEMA and state.get("status") == STATE_STATUS, "recorded P3 state authority did not pass")
    _validate_contract_hash(batch, "recorded P3 batch authority")
    _validate_contract_hash(state, "recorded P3 state authority")
    _require(state.get("stateContractRevision") == R005_STATE_REVISION, "recorded state is not R005")
    _require(state.get("stateGroupId") == audit.get("stateGroupId"), "recorded stateGroupId changed")
    embedded = [row for row in batch.get("stateAuthorities", []) if isinstance(row, dict) and row.get("stateGroupId") == state.get("stateGroupId")]
    _require(len(embedded) == 1 and embedded[0] == state, "recorded batch does not embed the exact state")
    for evidence_field in ("normalSlotEvidence", "halfOffSlotEvidence"):
        evidence = state.get(evidence_field)
        _require(isinstance(evidence, dict) and evidence.get("status") == R005_EVIDENCE_STATUS, f"recorded {evidence_field} is not R005")

    _same_descriptor(audit.get("p3IndependentAcceptance"), state.get("independentP3Acceptance"), "recorded independent acceptance")
    _, receipt = _load_pinned(audit.get("p3IndependentAcceptance"), "recorded independent acceptance", verify_files=verify_files)
    _require(receipt.get("schema") == ACCEPTANCE_SCHEMA and receipt.get("status") == INDEPENDENT_POLICY and receipt.get("userAccepted") is True, "recorded independent acceptance did not pass")
    normal_id = str(audit.get("normalRendererId", ""))
    half_id = str(audit.get("halfOffRendererId", ""))
    _same_descriptor(audit.get("normalSkinAuthority"), state["normalSlotEvidence"].get("skinAuthority"), "recorded normal skin authority")
    _same_descriptor(audit.get("halfOffSkinAuthority"), state["halfOffSlotEvidence"].get("skinAuthority"), "recorded half skin authority")
    _, normal_skin = _verify_skin_descriptor(audit.get("normalSkinAuthority"), renderer_id=normal_id, state_kind="NORMAL", game_category=str(state.get("gameCategory")), verify_files=verify_files)
    _, half_skin = _verify_skin_descriptor(audit.get("halfOffSkinAuthority"), renderer_id=half_id, state_kind="HALF_OFF", game_category=str(state.get("gameCategory")), verify_files=verify_files)
    pairs = [row for row in state.get("rendererPairs", []) if isinstance(row, dict) and row.get("normalRendererId") == normal_id and row.get("halfOffRendererId") == half_id]
    _require(len(pairs) == 1, "recorded renderer pair is absent from P3 state authority")
    pair = pairs[0]
    mapping = _validate_mapping(pair, normal_skin, half_skin)
    _require(mapping == audit.get("halfToNormalPaletteIndexMap"), "recorded half-to-normal map changed")
    _require(pair.get("halfToNormalPaletteIndexMapFingerprint") == audit.get("mappingFingerprint"), "recorded mapping fingerprint changed")
    _require(audit.get("paletteRelation") == PALETTE_RELATION and audit.get("mappingAuditPassed") is True, "recorded mapping audit did not pass")
    _require(pair.get("runtimeRigAuthorityRendererId") == normal_id, "recorded normal Renderer is not runtime authority")
    for field in ("secondSkeletonImported", "weightsGenerated", "weightsNormalized", "bindposesRecomputed"):
        _require(state.get(field) is False and audit.get(field) is False, f"recorded independent authority violates {field}")
    _require(audit.get("normalRuntimeRigOnly") is True, "recorded runtime rig is not uniquely normal")
    return {"status": "PASS_P4_V4_RECORDED_INDEPENDENT_AUTHORITY_REOPEN_V010", "mappingCount": len(mapping), "verified": True}
