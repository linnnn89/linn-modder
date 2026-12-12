from __future__ import annotations

"""Versioned V004 R006 runner for FBX-axis-neutral LOCAL_ROOT accessories."""

import argparse
import json
import os
from pathlib import Path
from typing import Any, Mapping

import run_p3_fbx_export_r002 as r002
import run_p3_fbx_export_r003 as r003
import run_p3_fbx_export_r005 as r005
from p3_fbx_v004_contract_r006 import (
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_existing_slot_evidence,
    validate_state_groups,
)


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r006.py"
CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r006.py"
SCHEMA = TOOL_ROOT / "p3-fbx-export-job.schema.v4.r003.json"
TESTS = TOOL_ROOT.parents[1] / "tests" / "test_kklive_p3_fbx_exporter_v004_r006.py"
MANIFEST = TOOL_ROOT / "release-manifest-v006.json"
REGRESSION_ROOT = TOOL_ROOT / "regression" / "r006-halo-v004"
REGRESSION_JOB = REGRESSION_ROOT / "p3-halo-r006-regression-job-v004.json"
REGRESSION_RECEIPT = REGRESSION_ROOT / "output" / "batch-evidence" / "batch-delivery-receipt-v004-r006.json"
SB3_AUDIT_SCRIPT = REGRESSION_ROOT / "inspect-r006-fbx-node.sb3.txt"
SB3_AUDIT_LOG = REGRESSION_ROOT / "inspect-r006-fbx-node.sb3.log"
RELEASE = "R006"
RELEASE_STATUS = "READY_P3_FBX_EXPORTER_V004_R006"
SUPPORTED_ROUTES = list(r005.SUPPORTED_ROUTES)

FILE_ROLES = {
    "runner": Path(__file__).resolve(),
    "blenderExporter": EXPORTER,
    "contractModule": CONTRACT,
    "targetedTests": TESTS,
    "realHaloRegressionJob": REGRESSION_JOB,
    "realHaloRegressionReceipt": REGRESSION_RECEIPT,
    "realSb3FbxNodeAuditScript": SB3_AUDIT_SCRIPT,
    "realSb3FbxNodeAuditLog": SB3_AUDIT_LOG,
}
DEPENDENCY_ROLES = {
    "immutableR003JobSchema": SCHEMA,
    "immutableR005Runner": Path(r005.__file__).resolve(),
    "immutableR005Contract": Path(r005.CONTRACT).resolve(),
    "immutableR003BlenderExporter": Path(r005.EXPORTER).resolve(),
}


def _closed_rows(rows: Any, expected: Mapping[str, Path], section: str) -> None:
    r002.require(isinstance(rows, list), f"R006 manifest {section} must be an array")
    r002.require(
        {str(row.get("role", "")) for row in rows if isinstance(row, dict)} == set(expected),
        f"R006 manifest {section} role closure mismatch",
    )
    for role, expected_path in expected.items():
        row = r002._manifest_role(rows, role, section)
        path = Path(row["path"]).resolve()
        r002.require(path == expected_path.resolve(), f"R006 {role} path mismatch")
        r002.require(path.is_file(), f"R006 {role} missing: {path}")
        r002.require(sha256_file(path) == str(row["sha256"]).upper(), f"R006 {role} hash mismatch")


def _verify_manifest(*, blender: Path, release_regression: bool) -> dict[str, Any] | None:
    if release_regression:
        return None
    r002.require(MANIFEST.is_file(), f"READY release manifest missing: {MANIFEST}")
    document = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    r002.require(document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1", "R006 manifest schema mismatch")
    r002.require(document.get("tool") == "KKCharaP3FbxExporterV004", "R006 manifest tool mismatch")
    r002.require(document.get("release") == RELEASE, "R006 manifest release mismatch")
    r002.require(document.get("status") == RELEASE_STATUS, "R006 release is not READY")
    r002.require(document.get("productionAuthority") is True, "R006 is not production authority")
    r002.require(Path(document.get("authorityRoot", "")).resolve() == TOOL_ROOT, "R006 authority root mismatch")
    r002.require(Path(document.get("entry", "")).resolve() == Path(__file__).resolve(), "R006 entry mismatch")
    r002.require(Path(document.get("jobSchema", "")).resolve() == SCHEMA, "R006 schema path mismatch")
    _closed_rows(document.get("files"), FILE_ROLES, "files")
    dependencies = dict(DEPENDENCY_ROLES)
    dependencies["blender"] = blender.resolve()
    _closed_rows(document.get("dependencies"), dependencies, "dependencies")
    r002.require(document.get("supportedRoutes") == SUPPORTED_ROUTES, "R006 supported routes mismatch")
    for boundary in ("p5Allowed", "packageAllowed", "deployAllowed"):
        r002.require(document.get(boundary) is False, f"R006 manifest permits {boundary}")
    return document


def _blender_command(blender: Path, source: Path | None, job: Path, *args: str) -> list[str]:
    command = [str(blender), "--background", str(source) if source is not None else "--factory-startup"]
    command.extend(["--python", str(EXPORTER), "--", "--job", str(job), *args])
    return command


def _toolchain_pins(*, include_manifest: bool, blender: Path) -> dict[str, str]:
    file_rows = (
        list(FILE_ROLES.values())
        if include_manifest
        else [path for role, path in FILE_ROLES.items() if not role.startswith("real")]
    )
    paths = file_rows + list(DEPENDENCY_ROLES.values()) + [blender.resolve()]
    if include_manifest:
        paths.append(MANIFEST)
    unique = {path.resolve() for path in paths}
    return {str(path): sha256_file(path) for path in sorted(unique, key=lambda value: str(value).casefold())}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the V004 R006 P3-to-P4 FBX producer")
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--blender", type=Path, default=r002.DEFAULT_BLENDER)
    parser.add_argument("--release-regression", action="store_true")
    args = parser.parse_args()

    blender = args.blender.resolve()
    for path, label in ((EXPORTER, "exporter"), (CONTRACT, "contract"), (SCHEMA, "schema"), (blender, "Blender"), (args.job, "job")):
        r002.require(path.is_file(), f"{label} missing: {path}")
    r002.require(
        os.path.samefile(TOOL_ROOT.parents[1], r002.CANONICAL_TOOLKIT_ROOT),
        "tool is not running from the canonical E-drive toolkit root",
    )
    manifest = _verify_manifest(blender=blender, release_regression=args.release_regression)
    pins = _toolchain_pins(include_manifest=manifest is not None, blender=blender)
    job_path = args.job.resolve()
    job = load_and_validate_job(job_path, verify_files=True, require_output_absent=True)
    unsupported = sorted({slot["route"] for slot in job["slots"]} - set(SUPPORTED_ROUTES))
    r002.require(not unsupported, f"BLOCKED_UNSUPPORTED_CONTRACT: {unsupported}")
    output_root = Path(job["outputRoot"]).resolve()
    if args.release_regression:
        regression_root = (TOOL_ROOT / "regression").resolve()
        r002.require(
            regression_root == output_root or regression_root in output_root.parents,
            "--release-regression outputRoot must stay under the V004 tool regression directory",
        )
    job_hash = sha256_file(job_path)

    candidates: dict[str, dict[str, Any]] = {}
    evidence_by_slot: dict[str, dict[str, Any]] = {}
    for slot in job["slots"]:
        slot_id = slot["id"]
        source = r002._source_for(job, slot)
        source_path = Path(source["sourceBlend"]).resolve()
        r005._pin_unchanged(job_path, job_hash, job, pins)
        preflight = r002._run_checked(
            _blender_command(blender, source_path, job_path, "preflight", slot_id),
            "PASS_P3_EXPORT_READONLY_PREFLIGHT",
            None,
        )
        preflight_evaluation = r002._source_evaluation_from_output(preflight)
        r002._validate_source_evaluation(preflight_evaluation, job, slot)
        r005._pin_unchanged(job_path, job_hash, job, pins)
        transcript = output_root / slot_id / "evidence" / "command-transcript.txt"
        exported = r002._run_checked(
            _blender_command(blender, source_path, job_path, "export", slot_id),
            "PASS_P3_EXPORT_CREATED",
            transcript,
        )
        exported_evaluation = r002._source_evaluation_from_output(exported)
        cross_run = r002._cross_run_source_evaluation(job, slot, preflight_evaluation, exported_evaluation)
        cross_run_path = output_root / slot_id / "evidence" / "source-evaluation-cross-run-v004-r002.json"
        r002._write_json(cross_run_path, cross_run)
        with transcript.open("a", encoding="utf-8") as handle:
            handle.write("readonlyPreflightRawOutputBegin\n" + preflight)
            if preflight and not preflight.endswith("\n"):
                handle.write("\n")
            handle.write("readonlyPreflightRawOutputEnd\n\n")
        for ordinal in (1, 2):
            r005._pin_unchanged(job_path, job_hash, job, pins)
            r002._run_checked(
                _blender_command(blender, None, job_path, "audit", slot_id, str(ordinal)),
                "PASS_P3_EXPORT_FRESH_IMPORT",
                transcript,
            )
        r005._pin_unchanged(job_path, job_hash, job, pins)
        r002._run_checked(
            _blender_command(blender, None, job_path, "candidate", slot_id),
            r002.CANDIDATE_MARKER,
            transcript,
        )
        candidate_path = r002._candidate_path(output_root, slot_id)
        candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
        r002.require(candidate.get("status") == r002.CANDIDATE_MARKER, f"slot candidate failed: {slot_id}")
        candidates[slot_id] = candidate
        evidence_by_slot[slot_id] = validate_existing_slot_evidence(job, slot)

    provisional = {slot["id"]: r003._provisional_verdict(job, slot, candidates[slot["id"]]) for slot in job["slots"]}
    state_authorities = validate_state_groups(job, provisional)
    batch_evidence = output_root / "batch-evidence"
    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths = []
    for authority in state_authorities:
        path = batch_evidence / f"state-rig-authority-{authority['stateGroupId']}.json"
        r002._write_json(path, authority)
        state_paths.append({"path": str(path), "sha256": sha256_file(path), "status": authority["status"]})

    completed = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        verdict_path = r002._verdict_path(output_root, slot_id)
        r002._write_json(verdict_path, provisional[slot_id])
        completed.append(r005._completed_slot(job, slot, candidates[slot_id], verdict_path, evidence_by_slot[slot_id]))

    batch = build_batch_authority(job, provisional)
    validate_batch_authority(job, provisional, batch)
    batch_path = batch_evidence / "batch-stage-verdict.json"
    r002._write_json(batch_path, batch)
    r005._pin_unchanged(job_path, job_hash, job, pins)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "runnerMode": "EXPLICIT_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY",
        "batchAuthority": str(batch_path),
        "batchAuthoritySha256": sha256_file(batch_path),
        "tool": {
            "root": str(TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": sha256_file(Path(__file__).resolve()),
            "stateContract": str(CONTRACT),
            "stateContractSha256": sha256_file(CONTRACT),
            "exporter": str(EXPORTER),
            "exporterSha256": sha256_file(EXPORTER),
            "schema": str(SCHEMA),
            "schemaSha256": sha256_file(SCHEMA),
            "releaseManifest": str(MANIFEST) if manifest is not None else None,
            "releaseManifestSha256": sha256_file(MANIFEST) if manifest is not None else None,
            "release": RELEASE if manifest is not None else "R006_RELEASE_REGRESSION",
            "releaseRegression": bool(args.release_regression),
        },
        "job": str(job_path),
        "jobSha256": job_hash,
        "jobContractSha256": canonical_sha256(job),
        "blender": str(blender),
        "blenderSha256": sha256_file(blender),
        "sourceAuthorities": job["sourceAuthorities"],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": state_paths,
        "checks": {
            "closedBatchAuthorityValidated": True,
            "everySlotHasOneClosedPassVerdict": True,
            "completeExistingEvidenceClosureValidated": True,
            "sourceAuthoritiesPinned": True,
            "localAccessoryFbxAxisNeutralOrientationValidated": True,
            "clothingRoutesUnchanged": True,
            "sourceObjectScaleMutated": False,
            "runnerModuleIdentityMutated": False,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    r002._write_json(batch_evidence / "batch-delivery-receipt-v004-r006.json", receipt)
    print(r002.BATCH_PASS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
