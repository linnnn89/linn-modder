from __future__ import annotations

"""Finish the R004 state gate from already-complete P3 slot candidates.

This is intentionally not a second exporter.  It exists so a state-contract
failure never forces Blender/fresh-import work to be repeated after every slot
candidate has already completed.  It writes only previously absent verdict and
batch files and remains fail-if-exists.
"""

import argparse
import json
from pathlib import Path

import run_p3_fbx_export_r002 as r002
import run_p3_fbx_export_r003 as r003
import run_p3_fbx_export_r004 as r004
from p3_fbx_v004_contract_r004 import (
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_state_groups,
)


def _candidate(output_root: Path, slot_id: str) -> tuple[Path, dict]:
    path = output_root / slot_id / "evidence" / "slot-candidate-v004.json"
    r002.require(path.is_file(), f"complete slot candidate is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    r002.require(
        document.get("status") == r002.CANDIDATE_MARKER,
        f"slot candidate did not complete before finalize: {slot_id}",
    )
    fbx = Path(str(document.get("fbx", ""))).resolve()
    r002.require(
        fbx.is_file() and sha256_file(fbx) == str(document.get("fbxSha256", "")).upper(),
        f"slot candidate FBX is absent or changed: {slot_id}",
    )
    return path, document


def main() -> int:
    parser = argparse.ArgumentParser(description="Finalize existing V004 R004 P3 state candidates")
    parser.add_argument("--job", required=True, type=Path)
    parser.add_argument("--blender", type=Path, default=r002.DEFAULT_BLENDER)
    args = parser.parse_args()

    r004._verify_manifest(blender=args.blender.resolve(), release_regression=False)
    job_path = args.job.resolve()
    job = load_and_validate_job(job_path, verify_files=True, require_output_absent=False)
    output_root = Path(job["outputRoot"]).resolve()
    r002.require(output_root.is_dir(), f"existing outputRoot is missing: {output_root}")
    batch_evidence = output_root / "batch-evidence"
    r002.require(not batch_evidence.exists(), f"fail-if-exists: {batch_evidence}")

    candidates: dict[str, dict] = {}
    for slot in job["slots"]:
        verdict_path = r002._verdict_path(output_root, slot["id"])
        r002.require(not verdict_path.exists(), f"fail-if-exists: {verdict_path}")
        _, candidate = _candidate(output_root, slot["id"])
        candidates[slot["id"]] = candidate

    provisional = {
        slot["id"]: r003._provisional_verdict(job, slot, candidates[slot["id"]])
        for slot in job["slots"]
    }
    state_authorities = validate_state_groups(job, provisional)
    batch = build_batch_authority(job, provisional)
    validate_batch_authority(job, provisional, batch)

    batch_evidence.mkdir(parents=False, exist_ok=False)
    state_paths: list[dict] = []
    for authority in state_authorities:
        path = batch_evidence / f"state-rig-authority-{authority['stateGroupId']}.json"
        r002._write_json(path, authority)
        state_paths.append({"path": str(path), "sha256": sha256_file(path), "status": authority["status"]})

    completed: list[dict] = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        candidate = candidates[slot_id]
        verdict_path = r002._verdict_path(output_root, slot_id)
        r002._write_json(verdict_path, provisional[slot_id])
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
                "runtimeParentAuthority": candidate.get("runtimeParentAuthority"),
                "runtimeParentAuthoritySha256": candidate.get("runtimeParentAuthoritySha256"),
            }
        )

    batch_path = batch_evidence / "batch-stage-verdict.json"
    r002._write_json(batch_path, batch)
    manifest_hash = sha256_file(r004.MANIFEST)
    receipt = {
        "schema": "kkchara.p3-p4-fbx-delivery-receipt.v4",
        "status": "READY_P3_TO_P4_DELIVERY_RECEIPT_V004",
        "finalizeMode": "EXISTING_COMPLETE_SLOT_CANDIDATES_NO_REEXPORT_R004",
        "batchAuthority": str(batch_path),
        "batchAuthoritySha256": sha256_file(batch_path),
        "tool": {
            "root": str(r004.TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": sha256_file(Path(__file__).resolve()),
            "stateContract": str(r004.CONTRACT),
            "stateContractSha256": sha256_file(r004.CONTRACT),
            "exporterReusedWithoutExecution": str(r004.EXPORTER),
            "exporterSha256": sha256_file(r004.EXPORTER),
            "schema": str(r004.SCHEMA),
            "schemaSha256": sha256_file(r004.SCHEMA),
            "releaseManifest": str(r004.MANIFEST),
            "releaseManifestSha256": manifest_hash,
            "release": "R004",
        },
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "jobContractSha256": canonical_sha256(job),
        "sourceAuthorities": job["sourceAuthorities"],
        "slotCount": len(completed),
        "slots": completed,
        "stateRigAuthorities": state_paths,
        "checks": {
            "allSlotCandidatesAlreadyComplete": True,
            "blenderReexportPerformed": False,
            "freshImportRepeated": False,
            "closedBatchAuthorityValidated": True,
            "normalOnlyRuntimeRigAuthority": True,
            "halfOffSecondSkeletonImported": False,
        },
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    r002._write_json(batch_evidence / "batch-delivery-receipt-v004.json", receipt)
    print(base_status := "PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V004")
    return 0 if base_status else 1


if __name__ == "__main__":
    raise SystemExit(main())
