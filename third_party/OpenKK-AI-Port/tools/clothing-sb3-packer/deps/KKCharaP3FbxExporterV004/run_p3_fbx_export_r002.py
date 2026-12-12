from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from p3_fbx_v004_contract import (
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_state_groups,
)


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r002.py"
BASE_EVIDENCE_CORE = TOOL_ROOT / "export_p3_fbx_v004.py"
CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract.py"
SCHEMA = TOOL_ROOT / "p3-fbx-export-job.schema.v4.json"
MANIFEST = TOOL_ROOT / "release-manifest-v002.json"
LEGACY_EXPORTER = TOOL_ROOT.parent / "KKCharaP3FbxExporterV001" / "export_p3_fbx.py"
CANONICAL_TOOLKIT_ROOT = Path(r"<OPENKK_ROOT>")
DEFAULT_BLENDER = Path(os.environ.get("BLENDER_EXE", "blender"))
SLOT_PASS = "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004"
BATCH_PASS = "PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004"
CANDIDATE_MARKER = "READY_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004_PENDING_BATCH_STATE_GATE"
EVALUATION_PREFIX = "P3_SOURCE_EVALUATION_STATE_INFO="
EVALUATION_STATUS = "READY_P3_SOURCE_EVALUATION_STATE_V004_R002"
EVALUATION_CROSS_RUN_STATUS = "PASS_P3_SOURCE_EVALUATION_CROSS_RUN_V004_R002"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _append_transcript(path: Path, command: list[str], return_code: int, output: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("command=" + subprocess.list2cmdline(command) + "\n")
        handle.write(f"returnCode={return_code}\nrawOutputBegin\n{output}")
        if output and not output.endswith("\n"):
            handle.write("\n")
        handle.write("rawOutputEnd\n\n")


def _status_markers(output: str) -> list[str]:
    prefixes = ("PASS_", "READY_", "FAILED_", "BLOCKED_")
    return [line.strip() for line in output.splitlines() if line.strip().startswith(prefixes)]


def _attach_contract_hash(payload: dict) -> dict:
    result = dict(payload)
    result.pop("contractSha256", None)
    result["contractSha256"] = canonical_sha256(result)
    return result


def _require_contract_hash(payload: dict, label: str) -> None:
    expected = payload.get("contractSha256")
    require(isinstance(expected, str) and len(expected) == 64, f"{label} lacks contractSha256")
    unsigned = dict(payload)
    unsigned.pop("contractSha256", None)
    require(canonical_sha256(unsigned) == expected.upper(), f"{label} contractSha256 mismatch")


def _source_evaluation_from_output(output: str) -> dict:
    rows = [line[len(EVALUATION_PREFIX):] for line in output.splitlines() if line.startswith(EVALUATION_PREFIX)]
    require(len(rows) == 1, f"expected one {EVALUATION_PREFIX} row, found {len(rows)}")
    document = json.loads(rows[0])
    _require_contract_hash(document, "R002 source evaluation output")
    return document


def _validate_source_evaluation(document: dict, job: dict, slot: dict) -> None:
    source = _source_for(job, slot)
    declared = [name for renderer in slot["renderers"] for name in renderer["sourceObjects"]]
    require(document.get("schema") == "kkchara.p3-source-evaluation-authority.v1", "R002 source evaluation schema mismatch")
    require(document.get("status") == EVALUATION_STATUS, "R002 source evaluation status mismatch")
    require(document.get("release") == "KKCharaP3FbxExporterV004-R002", "R002 source evaluation release mismatch")
    require(document.get("policy") == "VISIBLE_DECLARED_SOURCE_SINGLE_DEPSGRAPH_BASELINE", "R002 source evaluation policy mismatch")
    require(document.get("jobContractSha256") == canonical_sha256(job), "R002 source evaluation job mismatch")
    require(document.get("slot") == slot["id"], "R002 source evaluation slot mismatch")
    require(Path(document.get("sourceBlend", "")).resolve() == Path(source["sourceBlend"]).resolve(), "R002 source evaluation source path mismatch")
    require(document.get("sourceSha256") == str(source["sourceSha256"]).upper(), "R002 source evaluation source hash mismatch")
    require(document.get("declaredMeshes") == declared, "R002 source evaluation declared mesh mismatch")
    require(document.get("stability", {}).get("stable") is True, "R002 source evaluation is unstable")
    for field in (
        "sourceObjectTransformMutated",
        "sourceObjectScaleMutated",
        "sourceMeshDataMutated",
        "sourceFileMutationPerformed",
        "preVisibilityMatricesUsedAsAuthority",
    ):
        require(document.get(field) is False, f"R002 source evaluation gate failed: {field}")


def _cross_run_source_evaluation(job: dict, slot: dict, preflight: dict, exported: dict) -> dict:
    _validate_source_evaluation(preflight, job, slot)
    _validate_source_evaluation(exported, job, slot)
    require(preflight["contractSha256"] == exported["contractSha256"], "preflight/export source evaluation reports differ")
    require(preflight["authoritativeSnapshot"] == exported["authoritativeSnapshot"], "preflight/export authoritative source snapshots differ")
    return _attach_contract_hash(
        {
            "schema": "kkchara.p3-source-evaluation-cross-run.v1",
            "status": EVALUATION_CROSS_RUN_STATUS,
            "release": "KKCharaP3FbxExporterV004-R002",
            "jobContractSha256": canonical_sha256(job),
            "slot": slot["id"],
            "sourceEvaluationContractSha256": exported["contractSha256"],
            "preflightEvaluationContractSha256": preflight["contractSha256"],
            "exportEvaluationContractSha256": exported["contractSha256"],
            "authoritativeSnapshotSha256": canonical_sha256(exported["authoritativeSnapshot"]),
            "authoritativeSnapshotEquivalent": True,
        }
    )


def _run_checked(command: list[str], marker: str, transcript: Path | None) -> str:
    result = subprocess.run(
        command,
        cwd=str(CANONICAL_TOOLKIT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    if transcript is not None:
        _append_transcript(transcript, command, result.returncode, output)
    require(result.returncode == 0, f"Blender command failed ({result.returncode}): {subprocess.list2cmdline(command)}\n{output}")
    require("Traceback (most recent call last)" not in output, f"Blender traceback: {output}")
    warnings = [line for line in output.splitlines() if re.search(r"\bwarning\b", line, re.IGNORECASE)]
    require(not warnings, "unclassified warning(s): " + " | ".join(warnings))
    markers = _status_markers(output)
    require(markers == [marker], f"exact marker mismatch: expected={[marker]} actual={markers}")
    return output


def _blender_command(blender: Path, source: Path | None, job: Path, *args: str) -> list[str]:
    command = [str(blender), "--background"]
    command.append(str(source) if source is not None else "--factory-startup")
    command.extend(["--python", str(EXPORTER), "--", "--job", str(job), *args])
    return command


def _source_for(job: dict, slot: dict) -> dict:
    matches = [row for row in job["sourceAuthorities"] if row["id"] == slot["sourceAuthorityId"]]
    require(len(matches) == 1, f"source authority does not resolve once: {slot['sourceAuthorityId']}")
    return matches[0]


def _manifest_role(rows: list[dict], role: str, section: str) -> dict:
    matches = [row for row in rows if isinstance(row, dict) and row.get("role") == role]
    require(len(matches) == 1, f"release manifest requires one {section} role={role}")
    row = matches[0]
    require(set(row) == {"role", "path", "sha256"}, f"release manifest {section} role={role} is not closed")
    path = Path(row["path"]).resolve()
    require(path.is_file(), f"manifest file missing: {path}")
    require(sha256_file(path) == str(row["sha256"]).upper(), f"manifest file hash mismatch: {path}")
    return {"role": role, "path": str(path), "sha256": str(row["sha256"]).upper()}


def _verify_manifest(*, blender: Path, release_regression: bool) -> dict | None:
    if release_regression:
        return None
    require(MANIFEST.is_file(), f"READY release manifest missing: {MANIFEST}")
    document = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    require(document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1", "V004 exporter manifest schema is invalid")
    require(document.get("tool") == "KKCharaP3FbxExporterV004", "V004 exporter manifest identifies another tool")
    require(document.get("release") == "R002", "V004 exporter release is not R002")
    require(document.get("status") == "READY_P3_FBX_EXPORTER_V004_R002", "V004 R002 exporter release is not READY")
    require(document.get("productionAuthority") is True, "V004 exporter manifest is not production authority")
    require(Path(document.get("authorityRoot", "")).resolve() == TOOL_ROOT, "V004 exporter authorityRoot mismatch")
    require(Path(document.get("entry", "")).resolve() == Path(__file__).resolve(), "V004 exporter entry mismatch")
    require(Path(document.get("jobSchema", "")).resolve() == SCHEMA, "V004 exporter job schema mismatch")
    files = document.get("files")
    dependencies = document.get("dependencies")
    require(isinstance(files, list) and isinstance(dependencies, list), "V004 exporter manifest files/dependencies must be arrays")
    runner = _manifest_role(files, "runner", "files")
    exporter = _manifest_role(files, "blenderExporter", "files")
    contract = _manifest_role(files, "contractModule", "files")
    schema = _manifest_role(files, "jobSchema", "files")
    blender_authority = _manifest_role(dependencies, "blender", "dependencies")
    legacy = _manifest_role(dependencies, "immutableV001Exporter", "dependencies")
    base_core = _manifest_role(dependencies, "immutableV004R001EvidenceCore", "dependencies")
    require(Path(runner["path"]) == Path(__file__).resolve(), "manifest runner does not match the running entry")
    require(Path(exporter["path"]) == EXPORTER, "manifest Blender exporter path mismatch")
    require(Path(contract["path"]) == CONTRACT, "manifest contract module path mismatch")
    require(Path(schema["path"]) == SCHEMA, "manifest schema path mismatch")
    require(Path(blender_authority["path"]) == blender.resolve(), "requested Blender is not the released dependency")
    require(Path(legacy["path"]) == LEGACY_EXPORTER.resolve(), "immutable V001 dependency path mismatch")
    require(Path(base_core["path"]) == BASE_EVIDENCE_CORE.resolve(), "immutable V004 R001 evidence core path mismatch")
    return document


def _write_json(path: Path, payload: dict) -> None:
    if path.exists():
        raise FileExistsError(f"fail-if-exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _attach_contract_hash(payload: dict) -> dict:
    result = dict(payload)
    result.pop("contractSha256", None)
    result["contractSha256"] = canonical_sha256(result)
    return result


def _candidate_path(output_root: Path, slot_id: str) -> Path:
    return output_root / slot_id / "evidence" / "slot-candidate-v004.json"


def _verdict_path(output_root: Path, slot_id: str) -> Path:
    return output_root / slot_id / "evidence" / "stage-verdict.json"


def _toolchain_pins(*, include_manifest: bool) -> dict[str, str]:
    paths = [Path(__file__).resolve(), EXPORTER, BASE_EVIDENCE_CORE, CONTRACT, SCHEMA, LEGACY_EXPORTER]
    if include_manifest:
        paths.append(MANIFEST)
    return {str(path.resolve()): sha256_file(path.resolve()) for path in paths}


def _pin_unchanged(job_path: Path, expected_job_hash: str, job: dict, toolchain_pins: dict[str, str]) -> None:
    require(sha256_file(job_path) == expected_job_hash, "job changed while runner was active")
    for source in job["sourceAuthorities"]:
        require(sha256_file(Path(source["sourceBlend"])) == str(source["sourceSha256"]).upper(),
                f"frozen source changed while runner was active: {source['id']}")
    for raw_path, expected_hash in toolchain_pins.items():
        path = Path(raw_path)
        require(path.is_file(), f"toolchain file disappeared while runner was active: {path}")
        require(sha256_file(path) == expected_hash, f"toolchain file changed while runner was active: {path}")


def _weight_authority(job: dict, slot: dict) -> str:
    if slot["stateKind"] != "HALF_OFF":
        return "ACCEPTED_P3_STATE_UNMODIFIED"
    group = next(row for row in job["stateGroups"] if row["id"] == slot["stateGroupId"])
    if group["halfOffWeightPolicy"] == "DEFAULT_REUSE_FULL_STATE_UNMODIFIED":
        return "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED"
    return "EXPLICIT_INDEPENDENT_ACCEPTED_P3"


def _provisional_verdict(job: dict, slot: dict, candidate: dict) -> dict:
    material_path = Path(candidate["materialHandoff"])
    material = json.loads(material_path.read_text(encoding="utf-8-sig"))
    runtime = None
    if candidate["runtimeParentAuthority"]:
        runtime_path = Path(candidate["runtimeParentAuthority"])
        runtime_doc = json.loads(runtime_path.read_text(encoding="utf-8-sig"))
        runtime = {
            "status": runtime_doc["status"],
            "path": str(runtime_path),
            "sha256": sha256_file(runtime_path),
            "parentAnchor": runtime_doc["parentAnchor"],
            "makerParentAnchor": runtime_doc["makerParentAnchor"],
            "sourceAnchorName": runtime_doc["sourceAnchorName"],
            "sourceAnchorFullPath": runtime_doc["sourceAnchorFullPath"],
            "payloadRootName": runtime_doc["payloadRootName"],
            "matrixConvention": runtime_doc["matrixConvention"],
            "payloadRootLocalMatrix": runtime_doc["payloadRootLocalMatrix"],
        }
    weight_authority = _weight_authority(job, slot)
    skin_rows = []
    for row in candidate["renderers"]:
        skin_rows.append(
            {
                "rendererId": row["rendererId"],
                "rigRestFingerprint": row["rigRestFingerprint"],
                "bonePaletteFingerprint": row["bonePaletteFingerprint"],
                "positiveWeightFingerprint": row["positiveWeightFingerprint"],
                "topologyFingerprint": row["topologyFingerprint"],
                "weightAuthority": weight_authority,
            }
        )
    verdict = {
        "schema": "kkchara.p3-p4-stage-verdict.v4",
        "status": SLOT_PASS,
        "jobContractSha256": canonical_sha256(job),
        "slot": slot["id"],
        "sourceAuthorityId": slot["sourceAuthorityId"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "stateKind": slot["stateKind"],
        "skinAuthorities": skin_rows,
        "materialSemanticHandoff": {
            "status": material["status"],
            "path": str(material_path),
            "sha256": sha256_file(material_path),
        },
        "runtimeParentAuthority": runtime,
    }
    return _attach_contract_hash(verdict)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the canonical V004 R002 P3-to-P4 FBX producer")
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--blender", type=Path, default=DEFAULT_BLENDER)
    parser.add_argument(
        "--release-regression",
        action="store_true",
        help="Allow the tool's own new regression to run before the release manifest is signed.",
    )
    args = parser.parse_args()

    require(EXPORTER.is_file(), f"exporter missing: {EXPORTER}")
    require(SCHEMA.is_file(), f"schema missing: {SCHEMA}")
    require(args.blender.is_file(), f"Blender missing: {args.blender}")
    require(args.job.is_file(), f"job missing: {args.job}")
    require(os.path.samefile(TOOL_ROOT.parents[1], CANONICAL_TOOLKIT_ROOT),
            "tool is not running from the canonical E-drive toolkit root")
    manifest = _verify_manifest(blender=args.blender, release_regression=args.release_regression)
    toolchain_pins = _toolchain_pins(include_manifest=manifest is not None)

    job_path = args.job.resolve()
    job = load_and_validate_job(job_path, verify_files=True, require_output_absent=True)
    if manifest is not None:
        supported_routes = manifest.get("supportedRoutes")
        require(isinstance(supported_routes, list) and supported_routes, "V004 exporter manifest lacks supportedRoutes")
        unsupported = sorted({slot["route"] for slot in job["slots"]} - set(supported_routes))
        require(not unsupported, f"BLOCKED_UNSUPPORTED_CONTRACT: route(s) lack a released real regression: {unsupported}")
    output_root = Path(job["outputRoot"]).resolve()
    if args.release_regression:
        regression_root = (TOOL_ROOT / "regression").resolve()
        require(regression_root == output_root or regression_root in output_root.parents,
                "--release-regression outputRoot must stay under the V004 tool regression directory")
    job_hash = sha256_file(job_path)
    blender_hash = sha256_file(args.blender)

    candidates: dict[str, dict] = {}
    for slot in job["slots"]:
        slot_id = slot["id"]
        source = _source_for(job, slot)
        source_path = Path(source["sourceBlend"]).resolve()
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
        preflight = _run_checked(
            _blender_command(args.blender, source_path, job_path, "preflight", slot_id),
            "PASS_P3_EXPORT_READONLY_PREFLIGHT",
            None,
        )
        preflight_evaluation = _source_evaluation_from_output(preflight)
        _validate_source_evaluation(preflight_evaluation, job, slot)
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
        transcript = output_root / slot_id / "evidence" / "command-transcript.txt"
        export_output = _run_checked(
            _blender_command(args.blender, source_path, job_path, "export", slot_id),
            "PASS_P3_EXPORT_CREATED",
            transcript,
        )
        export_evaluation = _source_evaluation_from_output(export_output)
        cross_run_evaluation = _cross_run_source_evaluation(job, slot, preflight_evaluation, export_evaluation)
        cross_run_path = output_root / slot_id / "evidence" / "source-evaluation-cross-run-v004-r002.json"
        _write_json(cross_run_path, cross_run_evaluation)
        with transcript.open("a", encoding="utf-8") as handle:
            handle.write("readonlyPreflightRawOutputBegin\n" + preflight)
            if preflight and not preflight.endswith("\n"):
                handle.write("\n")
            handle.write("readonlyPreflightRawOutputEnd\n\n")
        for ordinal in (1, 2):
            _pin_unchanged(job_path, job_hash, job, toolchain_pins)
            _run_checked(
                _blender_command(args.blender, None, job_path, "audit", slot_id, str(ordinal)),
                "PASS_P3_EXPORT_FRESH_IMPORT",
                transcript,
            )
        _pin_unchanged(job_path, job_hash, job, toolchain_pins)
        _run_checked(
            _blender_command(args.blender, None, job_path, "candidate", slot_id),
            CANDIDATE_MARKER,
            transcript,
        )
        candidate_path = _candidate_path(output_root, slot_id)
        candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
        require(candidate.get("status") == CANDIDATE_MARKER, f"slot candidate failed: {slot_id}")
        candidates[slot_id] = candidate

    _pin_unchanged(job_path, job_hash, job, toolchain_pins)
    provisional = {
        slot["id"]: _provisional_verdict(job, slot, candidates[slot["id"]])
        for slot in job["slots"]
    }
    state_authorities = validate_state_groups(job, provisional)
    batch_evidence = output_root / "batch-evidence"
    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths: dict[str, dict] = {}
    for row in state_authorities:
        group_id = row["stateGroupId"]
        path = batch_evidence / f"state-rig-authority-{group_id}.json"
        _write_json(path, row)
        state_paths[group_id] = {"path": str(path), "sha256": sha256_file(path), "status": row["status"]}

    completed = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        candidate = candidates[slot_id]
        source_evaluation_path = output_root / slot_id / "evidence" / "source-evaluation-authority-v004-r002.json"
        require(source_evaluation_path.is_file(), f"R002 source evaluation authority missing: {slot_id}")
        source_evaluation = json.loads(source_evaluation_path.read_text(encoding="utf-8-sig"))
        _require_contract_hash(source_evaluation, f"R002 source evaluation authority: {slot_id}")
        _validate_source_evaluation(source_evaluation, job, slot)
        cross_run_path = output_root / slot_id / "evidence" / "source-evaluation-cross-run-v004-r002.json"
        require(cross_run_path.is_file(), f"R002 source evaluation cross-run authority missing: {slot_id}")
        cross_run = json.loads(cross_run_path.read_text(encoding="utf-8-sig"))
        _require_contract_hash(cross_run, f"R002 source evaluation cross-run authority: {slot_id}")
        require(cross_run.get("status") == EVALUATION_CROSS_RUN_STATUS, f"R002 source evaluation cross-run status mismatch: {slot_id}")
        require(cross_run.get("sourceEvaluationContractSha256") == source_evaluation["contractSha256"],
                f"R002 source evaluation cross-run report mismatch: {slot_id}")
        require(cross_run.get("authoritativeSnapshotEquivalent") is True,
                f"R002 source evaluation cross-run equivalence failed: {slot_id}")
        # The unique slot PASS is the closed contract shape validated above.
        # Rich file paths/counts stay in the batch receipt and the non-PASS
        # candidate; adding them here would make the verdict fail its own V004
        # validator on downstream reuse.
        verdict = provisional[slot_id]
        verdict_path = _verdict_path(output_root, slot_id)
        _write_json(verdict_path, verdict)
        completed.append(
            {
                "slot": slot_id,
                "fbx": candidate["fbx"],
                "fbxSha256": candidate["fbxSha256"],
                "verdict": str(verdict_path),
                "verdictSha256": sha256_file(verdict_path),
                "skinAuthority": candidate["skinAuthority"],
                "skinAuthoritySha256": candidate["skinAuthoritySha256"],
                "materialHandoff": candidate["materialHandoff"],
                "materialHandoffSha256": candidate["materialHandoffSha256"],
                "runtimeParentAuthority": candidate["runtimeParentAuthority"],
                "runtimeParentAuthoritySha256": candidate["runtimeParentAuthoritySha256"],
                "sourceEvaluationAuthority": str(source_evaluation_path),
                "sourceEvaluationAuthoritySha256": sha256_file(source_evaluation_path),
                "sourceEvaluationCrossRunAuthority": str(cross_run_path),
                "sourceEvaluationCrossRunAuthoritySha256": sha256_file(cross_run_path),
            }
        )

    batch_authority = build_batch_authority(job, provisional)
    validate_batch_authority(job, provisional, batch_authority)
    report_path = batch_evidence / "batch-stage-verdict.json"
    _write_json(report_path, batch_authority)

    _pin_unchanged(job_path, job_hash, job, toolchain_pins)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "batchAuthority": str(report_path),
        "batchAuthoritySha256": sha256_file(report_path),
        "tool": {
            "root": str(TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": sha256_file(Path(__file__).resolve()),
            "exporter": str(EXPORTER),
            "exporterSha256": sha256_file(EXPORTER),
            "schema": str(SCHEMA),
            "schemaSha256": sha256_file(SCHEMA),
            "releaseManifest": str(MANIFEST) if manifest is not None else None,
            "releaseManifestSha256": sha256_file(MANIFEST) if manifest is not None else None,
            "release": manifest.get("release") if manifest is not None else "R002_RELEASE_REGRESSION",
            "releaseRegression": bool(args.release_regression),
        },
        "job": str(job_path),
        "jobSha256": job_hash,
        "jobContractSha256": canonical_sha256(job),
        "blender": str(args.blender),
        "blenderSha256": blender_hash,
        "sourceAuthorities": [
            {
                "id": row["id"],
                "sourceBlend": row["sourceBlend"],
                "sourceSha256": row["sourceSha256"],
                "p3Acceptance": row["p3Acceptance"],
            }
            for row in job["sourceAuthorities"]
        ],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": list(state_paths.values()),
        "checks": {
            "closedBatchAuthorityValidated": True,
            "everySlotHasOneClosedPassVerdict": True,
            "sourceAuthoritiesPinned": True,
            "visibleEvaluatedSourceBaselineEstablished": True,
            "preflightExportSourceEvaluationEquivalent": True,
            "toolchainHashesPinnedAcrossBlenderProcesses": True,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    _write_json(batch_evidence / "batch-delivery-receipt-v004.json", receipt)
    print(BATCH_PASS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
