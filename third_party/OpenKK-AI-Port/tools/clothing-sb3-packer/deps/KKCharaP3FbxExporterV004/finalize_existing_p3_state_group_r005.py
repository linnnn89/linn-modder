from __future__ import annotations

"""Finalize a complete R005 P3 evidence set without running Blender.

Every candidate, source-evaluation, scale, skin, material, legacy fresh-import,
V004 fresh-import, job, schema, source, and toolchain pin is read and checked
before any verdict is written.  ``--validate-only`` performs the same closed
validation while permitting an already-finalized output and writing nothing.
"""

import argparse
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

import run_p3_fbx_export_r002 as r002
import run_p3_fbx_export_r003 as r003
import run_p3_fbx_export_r005 as r005
from p3_fbx_v004_contract_r005 import (
    REAL_EVIDENCE_MARKER_R005,
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_existing_job_evidence,
    validate_state_groups,
)


VALIDATE_ONLY_MARKER = "PASS_P3_R005_EXISTING_EVIDENCE_VALIDATION"
FINALIZE_MODE = "EXISTING_COMPLETE_EVIDENCE_NO_BLENDER_NO_REEXPORT_R005"


def _candidate(output_root: Path, slot_id: str) -> tuple[Path, dict[str, Any]]:
    path = r002._candidate_path(output_root, slot_id)
    r002.require(path.is_file(), f"complete slot candidate is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    r002.require(
        document.get("schema") == "kkchara.p3-p4-slot-candidate.v4"
        and document.get("status") == r002.CANDIDATE_MARKER
        and document.get("slot") == slot_id,
        f"slot candidate header is invalid: {slot_id}",
    )
    return path, document


def _collect_evidence_pins(value: Any) -> dict[str, str]:
    result: dict[str, str] = {}

    def visit(node: Any) -> None:
        if isinstance(node, Mapping):
            path_value = node.get("path")
            hash_value = node.get("sha256")
            if isinstance(path_value, str) and isinstance(hash_value, str):
                path = Path(path_value).resolve()
                r002.require(path.is_file(), f"R005 evidence pin is missing: {path}")
                actual = sha256_file(path)
                r002.require(actual == hash_value.upper(), f"R005 evidence pin mismatch: {path}")
                previous = result.get(str(path))
                r002.require(previous in (None, actual), f"R005 evidence has conflicting pins: {path}")
                result[str(path)] = actual
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(value)
    r002.require(result, "R005 evidence validation produced no file pins")
    return result


def _assert_pins_unchanged(pins: Mapping[str, str], label: str) -> None:
    for raw_path, expected in pins.items():
        path = Path(raw_path)
        r002.require(path.is_file(), f"{label} disappeared: {path}")
        r002.require(sha256_file(path) == expected, f"{label} changed while finalizing: {path}")


def _preflight_output_targets(job: Mapping[str, Any], *, validate_only: bool) -> tuple[Path, list[Path]]:
    output_root = Path(job["outputRoot"]).resolve()
    r002.require(output_root.is_dir(), f"existing outputRoot is missing: {output_root}")
    batch_evidence = output_root / "batch-evidence"
    verdict_paths = [r002._verdict_path(output_root, slot["id"]) for slot in job["slots"]]
    if not validate_only:
        r002.require(not batch_evidence.exists(), f"fail-if-exists: {batch_evidence}")
        for path in verdict_paths:
            r002.require(not path.exists(), f"fail-if-exists: {path}")
    return batch_evidence, verdict_paths


def validate_existing(
    job_path: Path,
    *,
    blender: Path = r002.DEFAULT_BLENDER,
    validate_only: bool = True,
    verify_manifest: bool = True,
) -> dict[str, Any]:
    job_path = job_path.resolve()
    blender = blender.resolve()
    r002.require(job_path.is_file(), f"job missing: {job_path}")
    r002.require(blender.is_file(), f"Blender missing: {blender}")
    manifest = r005._verify_manifest(blender=blender, release_regression=not verify_manifest)
    toolchain_pins = r005._toolchain_pins(include_manifest=manifest is not None, blender=blender)

    job_hash = sha256_file(job_path)
    job = load_and_validate_job(job_path, verify_files=True, require_output_absent=False)
    batch_evidence, verdict_paths = _preflight_output_targets(job, validate_only=validate_only)
    r005._pin_unchanged(job_path, job_hash, job, toolchain_pins)

    evidence_validation = validate_existing_job_evidence(job)
    r002.require(
        evidence_validation.get("status") == REAL_EVIDENCE_MARKER_R005,
        "R005 complete existing-evidence validation did not pass",
    )
    evidence_pins = _collect_evidence_pins(evidence_validation)
    candidates = {
        slot["id"]: _candidate(Path(job["outputRoot"]).resolve(), slot["id"])[1]
        for slot in job["slots"]
    }
    provisional = {
        slot["id"]: r003._provisional_verdict(job, slot, candidates[slot["id"]])
        for slot in job["slots"]
    }
    state_authorities = validate_state_groups(job, provisional)
    batch = build_batch_authority(job, provisional)
    validate_batch_authority(job, provisional, batch)
    _assert_pins_unchanged(evidence_pins, "R005 input evidence")
    r005._pin_unchanged(job_path, job_hash, job, toolchain_pins)

    result = {
        "job": job,
        "jobPath": job_path,
        "jobSha256": job_hash,
        "batchEvidence": batch_evidence,
        "verdictPaths": verdict_paths,
        "candidates": candidates,
        "provisional": provisional,
        "stateAuthorities": state_authorities,
        "batch": batch,
        "evidenceValidation": evidence_validation,
        "evidencePins": evidence_pins,
        "toolchainPins": toolchain_pins,
        "blender": blender,
        "blenderSha256": sha256_file(blender),
        "manifest": manifest,
    }
    return result


def _write_finalized(result: Mapping[str, Any]) -> None:
    job = result["job"]
    batch_evidence: Path = result["batchEvidence"]
    provisional = result["provisional"]
    candidates = result["candidates"]
    evidence_validation = result["evidenceValidation"]

    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths: list[dict[str, Any]] = []
    for authority in result["stateAuthorities"]:
        path = batch_evidence / f"state-rig-authority-{authority['stateGroupId']}.json"
        r002._write_json(path, authority)
        state_paths.append({"path": str(path), "sha256": sha256_file(path), "status": authority["status"]})

    evidence_by_slot = {row["slot"]: row for row in evidence_validation["slots"]}
    completed: list[dict[str, Any]] = []
    for slot, verdict_path in zip(job["slots"], result["verdictPaths"]):
        slot_id = slot["id"]
        r002._write_json(verdict_path, provisional[slot_id])
        completed.append(
            r005._completed_slot(
                job,
                slot,
                candidates[slot_id],
                verdict_path,
                evidence_by_slot[slot_id],
            )
        )

    batch_path = batch_evidence / "batch-stage-verdict.json"
    r002._write_json(batch_path, result["batch"])
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "finalizeMode": FINALIZE_MODE,
        "batchAuthority": str(batch_path),
        "batchAuthoritySha256": sha256_file(batch_path),
        "tool": {
            "root": str(r005.TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": sha256_file(Path(__file__).resolve()),
            "stateContract": str(r005.CONTRACT),
            "stateContractSha256": sha256_file(r005.CONTRACT),
            "exporterReusedWithoutExecution": str(r005.EXPORTER),
            "exporterSha256": sha256_file(r005.EXPORTER),
            "schema": str(r005.SCHEMA),
            "schemaSha256": sha256_file(r005.SCHEMA),
            "releaseManifest": str(r005.MANIFEST),
            "releaseManifestSha256": sha256_file(r005.MANIFEST),
            "release": r005.RELEASE,
        },
        "job": str(result["jobPath"]),
        "jobSha256": result["jobSha256"],
        "jobContractSha256": canonical_sha256(job),
        "blender": str(result["blender"]),
        "blenderSha256": result["blenderSha256"],
        "sourceAuthorities": job["sourceAuthorities"],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": state_paths,
        "existingEvidenceValidation": {
            "status": evidence_validation["status"],
            "contractSha256": evidence_validation["contractSha256"],
            "slotCount": evidence_validation["slotCount"],
        },
        "checks": {
            "allCompleteExistingEvidenceReadAndValidated": True,
            "jobSchemaAndSourcePinsValidated": True,
            "blenderExecuted": False,
            "fbxReexportPerformed": False,
            "freshImportRepeated": False,
            "evidenceInputsUnchanged": True,
            "closedBatchAuthorityValidated": True,
            "normalOnlyRuntimeRigAuthority": True,
            "halfOffSecondSkeletonImported": False,
            "runnerModuleIdentityMutated": False,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    r002._write_json(batch_evidence / "batch-delivery-receipt-v004.json", receipt)
    _assert_pins_unchanged(result["evidencePins"], "R005 input evidence")
    r005._pin_unchanged(
        result["jobPath"],
        result["jobSha256"],
        job,
        result["toolchainPins"],
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Finalize or validate existing V004 R005 P3 evidence")
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--blender", type=Path, default=r002.DEFAULT_BLENDER)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Read and validate all existing evidence without creating or changing any file.",
    )
    args = parser.parse_args()
    result = validate_existing(
        args.job,
        blender=args.blender,
        validate_only=args.validate_only,
        verify_manifest=True,
    )
    if args.validate_only:
        print(VALIDATE_ONLY_MARKER)
        return 0
    _write_finalized(result)
    print(r002.BATCH_PASS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
