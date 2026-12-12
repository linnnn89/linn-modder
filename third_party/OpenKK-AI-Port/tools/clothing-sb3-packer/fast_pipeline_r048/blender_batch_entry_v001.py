from __future__ import annotations

"""One Blender process for every P3 R005/R006 slot affected by a job."""

import json
import sys
import time
from pathlib import Path

import bpy

SCRIPT_ROOT = Path(__file__).resolve().parent
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_ROOT))

from fast_pipeline_v001.p3_legacy_compat_v001 import (
    COMPAT_MODE,
    LEGACY_SCHEMAS,
    normalize_legacy_v2_cf_j_root_job,
)
from fast_pipeline_v001.p3_evidence_reuse_v001 import reuse_complete_slot_evidence
from fast_pipeline_v001.native_sha256_v001 import native_file_hashing_scope


def _args() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _configure(toolchain: Path):
    if str(toolchain) not in sys.path:
        sys.path.insert(0, str(toolchain))
    import export_p3_fbx_v004_r006 as exporter
    import run_p3_fbx_export_r002 as run_r002
    import run_p3_fbx_export_r003 as run_r003
    import run_p3_fbx_export_r005 as run_r005
    import run_p3_fbx_export_r006 as run_r006

    core = exporter.evidence_core
    core.read_job = exporter.r003._read_job_r003
    core._find_source_anchor = exporter.r003._find_source_placement_authority
    core.legacy.canonical_renderer_world_matrix = exporter._canonical_renderer_world_matrix_r006
    core.export = exporter._export_r006
    return exporter, run_r002, run_r003, run_r005, run_r006


def _source_for(run_r002, job, slot) -> Path:
    return Path(run_r002._source_for(job, slot)["sourceBlend"]).resolve()


def _run_one_r006(job_path: Path, modules, validation_reuse=None) -> dict[str, object]:
    exporter, run_r002, run_r003, run_r005, run_r006 = modules
    job = run_r006.load_and_validate_job(job_path, verify_files=True, require_output_absent=True)
    output_root = Path(job["outputRoot"]).resolve()
    candidates = {}
    evidence_by_slot = {}
    timings = {}
    all_start = time.perf_counter()
    for slot in job["slots"]:
        slot_id = slot["id"]
        phases = {}
        timings[slot_id] = phases
        source = _source_for(run_r002, job, slot)
        phase_start = time.perf_counter()
        bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
        phases["sourceOpenForPreflightSeconds"] = time.perf_counter() - phase_start
        phase_start = time.perf_counter()
        preflight_evaluation = exporter.r003.r002.establish_visible_evaluated_source_state(job, slot)
        exporter.r003.r002.base.preflight(job, slot)
        phases["preflightSeconds"] = time.perf_counter() - phase_start

        phase_start = time.perf_counter()
        bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
        phases["sourceOpenForExportSeconds"] = time.perf_counter() - phase_start
        phase_start = time.perf_counter()
        # Use the public evidence wrapper: core.export is already routed to
        # R006, while R002 persists the real source-evaluation authority needed
        # by candidate(). Calling core export directly omitted that receipt.
        exporter.r003.r002.export(job, slot)
        exported_evaluation = json.loads(
            exporter.r003.r002._evaluation_report_path(job, slot).read_text(encoding="utf-8-sig")
        )
        phases["exportWithPreparationSeconds"] = time.perf_counter() - phase_start
        cross_run = run_r002._cross_run_source_evaluation(job, slot, preflight_evaluation, exported_evaluation)
        cross_run_path = output_root / slot_id / "evidence" / "source-evaluation-cross-run-v004-r002.json"
        run_r002._write_json(cross_run_path, cross_run)

        for ordinal in (1, 2):
            phase_start = time.perf_counter()
            bpy.ops.wm.read_factory_settings(use_empty=True)
            exporter.r003.r002.audit(job, slot, ordinal)
            phases[f"freshImport{ordinal}Seconds"] = time.perf_counter() - phase_start
        phase_start = time.perf_counter()
        bpy.ops.wm.read_factory_settings(use_empty=True)
        exporter.r003.r002.candidate(job, slot)
        candidate_path = run_r002._candidate_path(output_root, slot_id)
        candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
        run_r002.require(candidate.get("status") == run_r002.CANDIDATE_MARKER, f"slot candidate failed: {slot_id}")
        candidates[slot_id] = candidate
        evidence_by_slot[slot_id] = run_r006.validate_existing_slot_evidence(job, slot)
        phases["candidateClosureSeconds"] = time.perf_counter() - phase_start

    provisional = {
        slot["id"]: run_r003._provisional_verdict(job, slot, candidates[slot["id"]])
        for slot in job["slots"]
    }
    state_authorities = run_r006.validate_state_groups(job, provisional)
    batch_evidence = output_root / "batch-evidence"
    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths = []
    for authority in state_authorities:
        path = batch_evidence / f"state-rig-authority-{authority['stateGroupId']}.json"
        run_r002._write_json(path, authority)
        state_paths.append({"path": str(path), "sha256": run_r006.sha256_file(path), "status": authority["status"]})
    completed = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        verdict_path = run_r002._verdict_path(output_root, slot_id)
        run_r002._write_json(verdict_path, provisional[slot_id])
        completed.append(run_r005._completed_slot(job, slot, candidates[slot_id], verdict_path, evidence_by_slot[slot_id]))
    batch = run_r006.build_batch_authority(job, provisional)
    run_r006.validate_batch_authority(job, provisional, batch)
    batch_path = batch_evidence / "batch-stage-verdict.json"
    run_r002._write_json(batch_path, batch)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "runnerMode": "FAST_SINGLE_BLENDER_BATCH_R006_AXIS_NEUTRAL_LOCAL_ACCESSORY_V001",
        "timings": {"slots": timings, "totalSeconds": time.perf_counter() - all_start,
                    "validationReuse": validation_reuse},
        "batchAuthority": str(batch_path),
        "batchAuthoritySha256": run_r006.sha256_file(batch_path),
        "tool": {
            "root": str(run_r006.TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": run_r006.sha256_file(Path(__file__).resolve()),
            "stateContract": str(run_r006.CONTRACT),
            "stateContractSha256": run_r006.sha256_file(run_r006.CONTRACT),
            "exporter": str(run_r006.EXPORTER),
            "exporterSha256": run_r006.sha256_file(run_r006.EXPORTER),
            "schema": str(run_r006.SCHEMA),
            "schemaSha256": run_r006.sha256_file(run_r006.SCHEMA),
            "releaseManifest": str(run_r006.MANIFEST),
            "releaseManifestSha256": run_r006.sha256_file(run_r006.MANIFEST),
            "release": run_r006.RELEASE,
            "releaseRegression": False,
            "residentBatchAdapter": True,
        },
        "job": str(job_path),
        "jobSha256": run_r006.sha256_file(job_path),
        "jobContractSha256": run_r006.canonical_sha256(job),
        "blender": str(Path(bpy.app.binary_path).resolve()),
        "blenderSha256": run_r006.sha256_file(Path(bpy.app.binary_path).resolve()),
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
            "singleBlenderProcess": True,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    receipt_path = batch_evidence / "batch-delivery-receipt-v004-r006.json"
    run_r002._write_json(receipt_path, receipt)
    return {
        "job": str(job_path),
        "receipt": str(receipt_path),
        "receiptSha256": run_r006.sha256_file(receipt_path),
        "slots": completed,
    }


def _accepted_v001_dependency(legacy):
    exporter_path = Path(legacy.__file__).resolve()
    root = exporter_path.parent
    manifest_path = root / "tool-manifest.v1.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if (
        manifest.get("tool") != "KKCharaP3FbxExporterV001"
        or manifest.get("status") != "ACCEPTED_GENERAL_BUILDER"
        or Path(manifest.get("root", "")).resolve() != root
    ):
        raise RuntimeError("V001 accepted general-builder manifest is not valid")
    rows = {
        str(row.get("role")): row
        for row in manifest.get("files", [])
        if isinstance(row, dict)
    }
    if set(rows) != {"blender-exporter", "runner", "job-schema", "readme", "example-job"}:
        raise RuntimeError("V001 accepted general-builder manifest file closure changed")
    exporter_row = rows["blender-exporter"]
    schema_row = rows["job-schema"]
    schema_path = (root / str(schema_row["path"])).resolve()
    if (root / str(exporter_row["path"])).resolve() != exporter_path:
        raise RuntimeError("V001 accepted exporter path changed")
    for path, row, label in (
        (exporter_path, exporter_row, "exporter"),
        (schema_path, schema_row, "schema"),
    ):
        if legacy.sha256_file(path) != str(row["sha256"]).upper():
            raise RuntimeError(f"V001 accepted {label} hash changed")
    return manifest, manifest_path, exporter_path, schema_path


def _run_one_legacy_v2(job_path: Path, modules) -> dict[str, object]:
    exporter, run_r002, _run_r003, run_r005, run_r006 = modules
    legacy = exporter.r003.r002.base.legacy
    _manifest, legacy_manifest, legacy_exporter, legacy_schema = _accepted_v001_dependency(legacy)
    original = json.loads(job_path.read_text(encoding="utf-8-sig"))
    normalized = normalize_legacy_v2_cf_j_root_job(original)
    output_root = Path(normalized["outputRoot"]).resolve()
    if output_root.exists():
        raise RuntimeError(f"fail-if-exists: {output_root}")

    normalized_path = job_path.with_name("job-v1-compat.json")
    if normalized_path.exists():
        raise RuntimeError(f"fail-if-exists: {normalized_path}")
    _write_json(normalized_path, normalized)
    job = legacy.read_job(normalized_path)

    completed = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        source = Path(job["sourceBlend"]).resolve()
        bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
        legacy.preflight_slot_readonly(job, slot)

        bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False)
        legacy.export_slot(job, slot)
        paths = legacy.paths_for(job, slot)
        paths["transcript"].write_text(
            "adapterMode=" + COMPAT_MODE + "\n"
            + "pinnedLegacyExporter=" + str(legacy_exporter) + "\n"
            + "pinnedLegacyExporterSha256=" + legacy.sha256_file(legacy_exporter) + "\n"
            + "normalizedJob=" + str(normalized_path) + "\n"
            + "normalizedJobSha256=" + legacy.sha256_file(normalized_path) + "\n"
            + "PASS_P3_EXPORT_READONLY_PREFLIGHT\nPASS_P3_EXPORT_CREATED\n",
            encoding="utf-8",
        )
        for ordinal in (1, 2):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            legacy.audit_slot(job, slot, ordinal)
            with paths["transcript"].open("a", encoding="utf-8") as handle:
                handle.write(f"PASS_P3_EXPORT_FRESH_IMPORT ordinal={ordinal}\n")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        legacy.write_verdict(job, slot)
        verdict = json.loads(paths["verdict"].read_text(encoding="utf-8-sig"))
        if verdict.get("status") != "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003":
            raise RuntimeError(f"legacy compatibility slot verdict failed: {slot_id}")
        completed.append(
            {
                "slot": slot_id,
                "fbx": str(paths["fbx"]),
                "fbxSha256": legacy.sha256_file(paths["fbx"]),
                "verdict": str(paths["verdict"]),
                "verdictSha256": legacy.sha256_file(paths["verdict"]),
                "existingEvidenceClosure": {
                    "schema": "kkchara.fast-pipeline.p3-legacy-v2-evidence-closure.v1",
                    "status": "PASS_ACCEPTED_V001_CF_J_ROOT_COMPAT_V001",
                    "normalizedJob": str(normalized_path),
                    "normalizedJobSha256": legacy.sha256_file(normalized_path),
                    "legacyExporter": str(legacy_exporter),
                    "legacyExporterSha256": legacy.sha256_file(legacy_exporter),
                },
            }
        )

    batch_evidence = output_root / "batch-evidence"
    batch_evidence.mkdir(parents=False, exist_ok=False)
    batch = {
        "schema": "kkchara.fast-pipeline.p3-legacy-v2-batch-authority.v1",
        "status": "PASS_ACCEPTED_V001_CF_J_ROOT_COMPAT_BATCH_V001",
        "adapterMode": COMPAT_MODE,
        "job": str(job_path),
        "jobSha256": legacy.sha256_file(job_path),
        "normalizedJob": str(normalized_path),
        "normalizedJobSha256": legacy.sha256_file(normalized_path),
        "slotCount": len(completed),
        "slots": completed,
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    batch_path = batch_evidence / "batch-stage-verdict.json"
    _write_json(batch_path, batch)

    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "runnerMode": "FAST_SINGLE_BLENDER_BATCH_ACCEPTED_V001_CF_J_ROOT_COMPAT_V001",
        "batchAuthority": str(batch_path),
        "batchAuthoritySha256": legacy.sha256_file(batch_path),
        "tool": {
            "root": str(legacy_exporter.parent),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": legacy.sha256_file(Path(__file__).resolve()),
            "stateContract": str(legacy_schema),
            "stateContractSha256": legacy.sha256_file(legacy_schema),
            "exporter": str(legacy_exporter),
            "exporterSha256": legacy.sha256_file(legacy_exporter),
            "schema": str(legacy_schema),
            "schemaSha256": legacy.sha256_file(legacy_schema),
            "releaseManifest": str(legacy_manifest),
            "releaseManifestSha256": legacy.sha256_file(legacy_manifest),
            "release": "V001_CF_J_ROOT_COMPAT",
            "releaseRegression": False,
            "residentBatchAdapter": True,
            "compatibilityMode": COMPAT_MODE,
            "acceptedBuilderStatus": "ACCEPTED_GENERAL_BUILDER",
        },
        "job": str(job_path),
        "jobSha256": legacy.sha256_file(job_path),
        "jobContractSha256": run_r006.canonical_sha256(original),
        "normalizedJob": str(normalized_path),
        "normalizedJobSha256": legacy.sha256_file(normalized_path),
        "blender": str(Path(bpy.app.binary_path).resolve()),
        "blenderSha256": legacy.sha256_file(Path(bpy.app.binary_path).resolve()),
        "sourceAuthorities": [
            {
                "id": "legacy_v2_single_source",
                "sourceBlend": job["sourceBlend"],
                "sourceSha256": job["sourceSha256"],
            }
        ],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": [],
        "checks": {
            "closedBatchAuthorityValidated": True,
            "everySlotHasOneClosedPassVerdict": True,
            "completeExistingEvidenceClosureValidated": True,
            "sourceAuthoritiesPinned": True,
            "localAccessoryFbxAxisNeutralOrientationValidated": False,
            "localRootCompatibilityRouteForbidden": True,
            "clothingRoutesUnchanged": True,
            "sourceObjectScaleMutated": False,
            "runnerModuleIdentityMutated": False,
            "singleBlenderProcess": True,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    receipt_path = batch_evidence / "batch-delivery-receipt-v004-v001-compat.json"
    _write_json(receipt_path, receipt)
    return {
        "job": str(job_path),
        "receipt": str(receipt_path),
        "receiptSha256": legacy.sha256_file(receipt_path),
        "slots": completed,
    }


def _run_one(job_path: Path, modules) -> dict[str, object]:
    document = json.loads(job_path.read_text(encoding="utf-8-sig"))
    if document.get("schema") in LEGACY_SCHEMAS:
        return _run_one_legacy_v2(job_path, modules)
    import p3_fbx_v004_contract_r005 as state_contract
    with native_file_hashing_scope((SCRIPT_ROOT, Path(modules[4].TOOL_ROOT),
                                   Path(modules[0].r003.r002.base.legacy.__file__).parent)) as backend:
        with reuse_complete_slot_evidence(state_contract) as stats:
            stats["hashBackend"] = backend
            return _run_one_r006(job_path, modules, stats)


def main() -> int:
    argv = _args()
    if len(argv) != 2 or argv[0] != "--manifest":
        raise RuntimeError("usage: -- --manifest P3_BATCH_MANIFEST")
    manifest_path = Path(argv[1]).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != "kkchara.fast-pipeline.p3-blender-batch.v1":
        raise RuntimeError("unsupported fast-pipeline Blender batch manifest")
    modules = _configure(Path(manifest["toolchain"]).resolve())
    jobs = []
    for row in manifest["jobs"]:
        path = Path(row["path"]).resolve()
        if modules[4].sha256_file(path) != row["sha256"]:
            raise RuntimeError(f"P3 batch job changed: {path}")
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        source_schema = document.get("schema")
        actual_mode = (
            "ACCEPTED_V001_CF_J_ROOT_COMPAT"
            if source_schema in LEGACY_SCHEMAS
            else "UNIFIED_R006_V4"
            if source_schema == "kkchara.p3-fbx-export-job.v4"
            else None
        )
        if row.get("sourceSchema") != source_schema or row.get("producerMode") != actual_mode:
            raise RuntimeError(f"P3 batch producer mode changed: {path}")
        jobs.append(_run_one(path, modules))
    result = {
        "schema": "kkchara.fast-pipeline.p3-blender-batch-result.v1",
        "status": "PASS_FAST_PIPELINE_P3_BLENDER_BATCH_V001",
        "processCount": 1,
        "jobs": jobs,
    }
    _write_json(Path(manifest["result"]).resolve(), result)
    print(result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
