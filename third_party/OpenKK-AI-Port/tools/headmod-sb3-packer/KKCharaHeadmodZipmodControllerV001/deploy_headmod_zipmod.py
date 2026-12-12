from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from build_headmod_zipmod import (
    PACKAGE_STATUS,
    SCHEMA,
    load_json,
    pin,
    require,
    sha256,
    validate_headmod_contract,
    validate_upstream,
    validate_zipmod_authority,
    write_new_json,
)


AUTHORIZATION_SCHEMA = "kkchara.headmod-zipmod-deployment-authorization.v1"
AUTHORIZATION_STATUS = "AUTHORIZED_EXACT_HASH_HEADMOD_ZIPMOD_DEPLOYMENT"
DEPLOYED_STATUS = "ZIP_INSTALLED_AWAITING_CLEAN_SESSION_SIDELOADER_AND_RUNTIME_PROOF"


def validate_deployment_authorization(
    job_path: Path,
    job: dict[str, Any],
    package_evidence_path: Path,
    package_evidence: dict[str, Any],
    authorization_path: Path,
) -> dict[str, Any]:
    authorization = load_json(authorization_path)
    require(authorization.get("schema") == AUTHORIZATION_SCHEMA, "Unsupported Headmod deployment authorization schema")
    require(authorization.get("status") == AUTHORIZATION_STATUS, "Headmod deployment authorization gate is closed")
    require(Path(authorization["job"]["path"]).resolve() == job_path.resolve(), "Authorization job path mismatch")
    require(str(authorization["job"]["sha256"]).upper() == sha256(job_path), "Authorization job SHA-256 mismatch")
    require(Path(authorization["packageEvidence"]["path"]).resolve() == package_evidence_path.resolve(), "Authorization package evidence path mismatch")
    require(str(authorization["packageEvidence"]["sha256"]).upper() == sha256(package_evidence_path), "Authorization package evidence SHA-256 mismatch")
    package_path = Path(job["package"]["output"])
    require(Path(authorization["package"]["path"]).resolve() == package_path.resolve(), "Authorization package path mismatch")
    require(str(authorization["package"]["sha256"]).upper() == sha256(package_path), "Authorization package SHA-256 mismatch")
    require(Path(authorization["targetDirectory"]).resolve() == Path(job["deployment"]["targetDirectory"]).resolve(), "Authorization target directory mismatch")
    require(str(authorization["guid"]) == str(job["manifest"]["guid"]), "Authorization GUID mismatch")
    require(int(authorization["headTypeListId"]) == int(job["headmod"]["listId"]), "Authorization Head Type list ID mismatch")
    require(package_evidence.get("package", {}).get("sha256") == sha256(package_path), "Controller evidence/package SHA-256 mismatch")
    return authorization


def deploy(job_path: Path, authorization_path: Path) -> dict[str, Any]:
    job = load_json(job_path)
    require(job.get("schema") == SCHEMA, f"Unsupported Headmod package job schema: {job.get('schema')}")
    authority = validate_zipmod_authority(job)
    upstream = validate_upstream(job)
    contract = validate_headmod_contract(job)
    package_evidence_path = Path(job["package"]["controllerEvidence"])
    package_evidence = load_json(package_evidence_path)
    require(package_evidence.get("status") == PACKAGE_STATUS, "Headmod package evidence is not deployment-eligible")
    require(package_evidence.get("deployed") is False, "Headmod package evidence already reports deployment")
    authorization = validate_deployment_authorization(
        job_path, job, package_evidence_path, package_evidence, authorization_path
    )
    outer_evidence_path = Path(job["deployment"]["controllerEvidence"])
    require(not outer_evidence_path.exists(), f"Refusing to overwrite Headmod deployment evidence: {outer_evidence_path}")
    delegate_config = Path(job["package"]["delegateConfig"])
    delegate_log = Path(job["deployment"]["delegateLog"])
    require(not delegate_log.exists(), f"Refusing to overwrite Headmod deployment log: {delegate_log}")
    python = Path(job["tools"]["pythonExecutable"])
    completed = subprocess.run(
        [str(python), authority["deployEntry"], str(delegate_config)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
    )
    delegate_log.parent.mkdir(parents=True, exist_ok=True)
    delegate_log.write_text(completed.stdout + ("\n" + completed.stderr if completed.stderr else ""), encoding="utf-8")
    require(completed.returncode == 0, f"ZipmodAuthoring delegate deployment failed; see {delegate_log}")
    delegate_evidence_path = Path(job["deployment"]["delegateEvidence"])
    delegate_evidence = load_json(delegate_evidence_path)
    require(delegate_evidence.get("status") == DEPLOYED_STATUS, "Delegate deployment did not reach ZIP_INSTALLED")
    destination = Path(delegate_evidence["destination"]["path"])
    package_path = Path(job["package"]["output"])
    require(sha256(destination) == sha256(package_path), "Installed Headmod zipmod SHA-256 mismatch")
    result = {
        "schema": "kkchara.headmod-zipmod-deployment-receipt.v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "status": DEPLOYED_STATUS,
        "job": pin(job_path),
        "authorization": pin(authorization_path),
        "packageEvidence": pin(package_evidence_path),
        "package": pin(package_path),
        "destination": pin(destination),
        "delegateDeploymentEvidence": pin(delegate_evidence_path),
        "delegateDeploymentLog": pin(delegate_log),
        "zipmodAuthorityReleaseManifest": authority["releaseManifest"],
        "upstreamAcceptance": upstream["acceptance"],
        "headTypeCategory": contract["category"],
        "headTypeListId": contract["row"]["ID"],
        "headmodFilesModified": 0,
        "characterCardFilesModified": 0,
        "gameWasLaunchedByController": False,
        "sideloaderResolved": False,
        "runtimeProven": False,
        "visualAccepted": False,
        "rollback": "Close the game and remove only the exact newly installed zipmod filename; no existing package was overwritten.",
        "authorizationSnapshot": authorization,
    }
    write_new_json(outer_evidence_path, result)
    return {"status": result["status"], "destination": result["destination"], "evidence": pin(outer_evidence_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy one exact-hash Headmod zipmod after a separate user authorization gate.")
    parser.add_argument("job", type=Path)
    parser.add_argument("authorization", type=Path)
    args = parser.parse_args()
    try:
        result = deploy(args.job.resolve(), args.authorization.resolve())
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
