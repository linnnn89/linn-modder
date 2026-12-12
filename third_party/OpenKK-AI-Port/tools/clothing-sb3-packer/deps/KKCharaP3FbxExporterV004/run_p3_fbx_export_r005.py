from __future__ import annotations

"""Explicit R005 runner for the closed V004 P3 evidence contract.

R005 deliberately owns its orchestration instead of mutating ``__file__`` or
module globals in an older runner.  The released R003 Blender exporter and the
R002 read-only source/fresh-import helpers remain immutable, hash-pinned
dependencies.
"""

import argparse
import json
import os
from pathlib import Path
from typing import Any, Mapping

import run_p3_fbx_export_r002 as r002
import run_p3_fbx_export_r003 as r003
from p3_fbx_v004_contract_r005 import (
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_existing_slot_evidence,
    validate_state_groups,
)


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r003.py"
R002_EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r002.py"
BASE_EXPORTER = TOOL_ROOT / "export_p3_fbx_v004.py"
LEGACY_EXPORTER = TOOL_ROOT.parent / "KKCharaP3FbxExporterV001" / "export_p3_fbx.py"
CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r005.py"
R004_CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r004.py"
R003_CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r003.py"
BASE_CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract.py"
R003_RUNNER = TOOL_ROOT / "run_p3_fbx_export_r003.py"
R002_RUNNER = TOOL_ROOT / "run_p3_fbx_export_r002.py"
FINALIZER = TOOL_ROOT / "finalize_existing_p3_state_group_r005.py"
SCHEMA = TOOL_ROOT / "p3-fbx-export-job.schema.v4.r003.json"
TESTS = TOOL_ROOT.parents[1] / "tests" / "test_kklive_p3_fbx_exporter_v004_r005.py"
MANIFEST = TOOL_ROOT / "release-manifest-v005.json"

RELEASE = "R005"
RELEASE_STATUS = "READY_P3_FBX_EXPORTER_V004_R005"
SUPPORTED_ROUTES = [
    "CLOTHES",
    "ACCESSORY_CLOTHES",
    "ACCESSORY_STATIC",
    "ACCESSORY_RIGID_DYNAMIC",
    "ACCESSORY_SKINNED_DYNAMIC",
    "ACCESSORY_HAIR",
]

FILE_ROLES = {
    "runner": Path(__file__).resolve(),
    "existingEvidenceFinalizer": FINALIZER,
    "contractModule": CONTRACT,
    "targetedTests": TESTS,
}

DEPENDENCY_ROLES = {
    "immutableR003JobSchema": SCHEMA,
    "immutableR003BlenderExporter": EXPORTER,
    "immutableR002BlenderExporter": R002_EXPORTER,
    "immutableV004BaseExporter": BASE_EXPORTER,
    "immutableV001Exporter": LEGACY_EXPORTER,
    "immutableR003Runner": R003_RUNNER,
    "immutableR002Runner": R002_RUNNER,
    "immutableR004Contract": R004_CONTRACT,
    "immutableR003Contract": R003_CONTRACT,
    "immutableV004BaseContract": BASE_CONTRACT,
}


def _closed_manifest_rows(
    rows: Any,
    expected: Mapping[str, Path],
    section: str,
) -> dict[str, dict[str, str]]:
    r002.require(isinstance(rows, list), f"R005 manifest {section} must be an array")
    r002.require(
        {str(row.get("role", "")) for row in rows if isinstance(row, dict)} == set(expected),
        f"R005 manifest {section} role closure mismatch",
    )
    result: dict[str, dict[str, str]] = {}
    for role, expected_path in expected.items():
        row = r002._manifest_role(rows, role, section)
        r002.require(Path(row["path"]).resolve() == expected_path.resolve(), f"R005 {role} path mismatch")
        result[role] = row
    return result


def _verify_manifest(*, blender: Path, release_regression: bool) -> dict[str, Any] | None:
    if release_regression:
        return None
    r002.require(MANIFEST.is_file(), f"READY release manifest missing: {MANIFEST}")
    document = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    r002.require(
        set(document)
        == {
            "schema",
            "tool",
            "release",
            "status",
            "productionAuthority",
            "authorityRoot",
            "entry",
            "jobSchema",
            "files",
            "dependencies",
            "supportedRoutes",
            "p5Allowed",
            "packageAllowed",
            "deployAllowed",
        },
        "R005 manifest is not closed",
    )
    r002.require(
        document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1",
        "V004 exporter manifest schema is invalid",
    )
    r002.require(document.get("tool") == "KKCharaP3FbxExporterV004", "R005 manifest identifies another tool")
    r002.require(document.get("release") == RELEASE, "V004 exporter release is not R005")
    r002.require(document.get("status") == RELEASE_STATUS, "V004 R005 exporter release is not READY")
    r002.require(document.get("productionAuthority") is True, "R005 manifest is not production authority")
    r002.require(Path(document.get("authorityRoot", "")).resolve() == TOOL_ROOT, "R005 authorityRoot mismatch")
    r002.require(Path(document.get("entry", "")).resolve() == Path(__file__).resolve(), "R005 entry mismatch")
    r002.require(Path(document.get("jobSchema", "")).resolve() == SCHEMA, "R005 schema mismatch")
    _closed_manifest_rows(document.get("files"), FILE_ROLES, "files")
    dependencies = dict(DEPENDENCY_ROLES)
    dependencies["blender"] = blender.resolve()
    _closed_manifest_rows(document.get("dependencies"), dependencies, "dependencies")
    r002.require(document.get("supportedRoutes") == SUPPORTED_ROUTES, "R005 supportedRoutes mismatch")
    for boundary in ("p5Allowed", "packageAllowed", "deployAllowed"):
        r002.require(document.get(boundary) is False, f"R005 manifest permits {boundary}")
    return document


def _blender_command(blender: Path, source: Path | None, job: Path, *args: str) -> list[str]:
    command = [str(blender), "--background"]
    command.append(str(source) if source is not None else "--factory-startup")
    command.extend(["--python", str(EXPORTER), "--", "--job", str(job), *args])
    return command


def _toolchain_pins(*, include_manifest: bool, blender: Path) -> dict[str, str]:
    paths = list(FILE_ROLES.values()) + list(DEPENDENCY_ROLES.values()) + [blender.resolve()]
    if include_manifest:
        paths.append(MANIFEST)
    unique = {path.resolve() for path in paths}
    return {str(path): sha256_file(path) for path in sorted(unique, key=lambda value: str(value).casefold())}


def _pin_unchanged(
    job_path: Path,
    expected_job_hash: str,
    job: Mapping[str, Any],
    toolchain_pins: Mapping[str, str],
) -> None:
    r002.require(sha256_file(job_path) == expected_job_hash, "job changed while R005 runner was active")
    for source in job["sourceAuthorities"]:
        source_path = Path(str(source["sourceBlend"])).resolve()
        r002.require(
            source_path.is_file() and sha256_file(source_path) == str(source["sourceSha256"]).upper(),
            f"frozen source changed while R005 runner was active: {source['id']}",
        )
    for raw_path, expected_hash in toolchain_pins.items():
        path = Path(raw_path)
        r002.require(path.is_file(), f"R005 toolchain file disappeared while active: {path}")
        r002.require(sha256_file(path) == expected_hash, f"R005 toolchain file changed while active: {path}")


def _completed_slot(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    candidate: Mapping[str, Any],
    verdict_path: Path,
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "slot": slot["id"],
        "fbx": candidate["fbx"],
        "fbxSha256": candidate["fbxSha256"],
        "verdict": str(verdict_path),
        "verdictSha256": sha256_file(verdict_path),
        "skinAuthority": candidate["skinAuthority"],
        "skinAuthoritySha256": candidate["skinAuthoritySha256"],
        "materialHandoff": candidate["materialHandoff"],
        "materialHandoffSha256": candidate["materialHandoffSha256"],
        "runtimeParentAuthority": candidate.get("runtimeParentAuthority"),
        "runtimeParentAuthoritySha256": candidate.get("runtimeParentAuthoritySha256"),
        "existingEvidenceClosure": dict(evidence),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the explicit V004 R005 P3-to-P4 FBX producer")
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--blender", type=Path, default=r002.DEFAULT_BLENDER)
    parser.add_argument(
        "--release-regression",
        action="store_true",
        help="Allow the R005 release regression before its manifest is signed.",
    )
    args = parser.parse_args()

    blender = args.blender.resolve()
    for path, label in ((EXPORTER, "exporter"), (SCHEMA, "schema"), (blender, "Blender"), (args.job, "job")):
        r002.require(path.is_file(), f"{label} missing: {path}")
    r002.require(
        os.path.samefile(TOOL_ROOT.parents[1], r002.CANONICAL_TOOLKIT_ROOT),
        "tool is not running from the canonical E-drive toolkit root",
    )
    manifest = _verify_manifest(blender=blender, release_regression=args.release_regression)
    toolchain_pins = _toolchain_pins(include_manifest=manifest is not None, blender=blender)

    job_path = args.job.resolve()
    job = load_and_validate_job(job_path, verify_files=True, require_output_absent=True)
    if manifest is not None:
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
    blender_hash = sha256_file(blender)

    candidates: dict[str, dict[str, Any]] = {}
    evidence_by_slot: dict[str, dict[str, Any]] = {}
    for slot in job["slots"]:
        slot_id = slot["id"]
        source = r002._source_for(job, slot)
        source_path = Path(source["sourceBlend"]).resolve()
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
        preflight = r002._run_checked(
            _blender_command(blender, source_path, job_path, "preflight", slot_id),
            "PASS_P3_EXPORT_READONLY_PREFLIGHT",
            None,
        )
        preflight_evaluation = r002._source_evaluation_from_output(preflight)
        r002._validate_source_evaluation(preflight_evaluation, job, slot)
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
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
            _pin_unchanged(job_path, job_hash, job, toolchain_pins)
            r002._run_checked(
                _blender_command(blender, None, job_path, "audit", slot_id, str(ordinal)),
                "PASS_P3_EXPORT_FRESH_IMPORT",
                transcript,
            )
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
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

    _pin_unchanged(job_path, job_hash, job, toolchain_pins)
    provisional = {
        slot["id"]: r003._provisional_verdict(job, slot, candidates[slot["id"]])
        for slot in job["slots"]
    }
    state_authorities = validate_state_groups(job, provisional)
    batch_evidence = output_root / "batch-evidence"
    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths: list[dict[str, Any]] = []
    for authority in state_authorities:
        path = batch_evidence / f"state-rig-authority-{authority['stateGroupId']}.json"
        r002._write_json(path, authority)
        state_paths.append({"path": str(path), "sha256": sha256_file(path), "status": authority["status"]})

    completed: list[dict[str, Any]] = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        verdict_path = r002._verdict_path(output_root, slot_id)
        r002._write_json(verdict_path, provisional[slot_id])
        completed.append(
            _completed_slot(job, slot, candidates[slot_id], verdict_path, evidence_by_slot[slot_id])
        )

    batch = build_batch_authority(job, provisional)
    validate_batch_authority(job, provisional, batch)
    batch_path = batch_evidence / "batch-stage-verdict.json"
    r002._write_json(batch_path, batch)
    _pin_unchanged(job_path, job_hash, job, toolchain_pins)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "runnerMode": "EXPLICIT_R005_ORCHESTRATION",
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
            "release": RELEASE if manifest is not None else "R005_RELEASE_REGRESSION",
            "releaseRegression": bool(args.release_regression),
        },
        "job": str(job_path),
        "jobSha256": job_hash,
        "jobContractSha256": canonical_sha256(job),
        "blender": str(blender),
        "blenderSha256": blender_hash,
        "sourceAuthorities": job["sourceAuthorities"],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": state_paths,
        "checks": {
            "closedBatchAuthorityValidated": True,
            "everySlotHasOneClosedPassVerdict": True,
            "completeExistingEvidenceClosureValidated": True,
            "sourceAuthoritiesPinned": True,
            "visibleEvaluatedSourceBaselineEstablished": True,
            "preflightExportSourceEvaluationEquivalent": True,
            "toolchainHashesPinnedAcrossBlenderProcesses": True,
            "runnerModuleIdentityMutated": False,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    r002._write_json(batch_evidence / "batch-delivery-receipt-v004.json", receipt)
    print(r002.BATCH_PASS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
