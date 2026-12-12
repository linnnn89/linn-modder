from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
BUILD_ENTRY = TOOL_ROOT / "build_headmod_zipmod_v002.py"
JOB_SCHEMA = "kkchara.headmod-zipmod-controller-job.v2"
PACKAGE_STATUS = "PASS_HEADMOD_ZIPMOD_PACKAGE_V002_FRESH_AUDIT_NOT_DEPLOYED"
AUTHORIZATION_SCHEMA = "kkchara.headmod-zipmod-deployment-authorization.v2"
AUTHORIZATION_STATUS = "AUTHORIZED_EXACT_HASH_HEADMOD_ZIPMOD_DEPLOYMENT_V002"
DEPLOYED_STATUS = "ZIP_INSTALLED_AWAITING_CLEAN_SESSION_SIDELOADER_AND_RUNTIME_PROOF"


def _load_build() -> Any:
    spec = importlib.util.spec_from_file_location("kkchara_headmod_zipmod_build_v002", BUILD_ENTRY)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load Headmod V002 build contract")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILD = _load_build()
V001 = BUILD.V001


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def validate_authorization(
    job_path: Path,
    job: dict[str, Any],
    package_evidence_path: Path,
    package_evidence: dict[str, Any],
    authorization_path: Path,
) -> dict[str, Any]:
    authorization = V001.load_json(authorization_path)
    require(authorization.get("schema") == AUTHORIZATION_SCHEMA, "Unsupported Headmod V002 deployment authorization schema")
    require(authorization.get("status") == AUTHORIZATION_STATUS, "Headmod V002 deployment authorization gate is closed")
    require(Path(authorization["job"]["path"]).resolve() == job_path.resolve(), "Authorization job path mismatch")
    require(str(authorization["job"]["sha256"]).upper() == V001.sha256(job_path), "Authorization job SHA-256 mismatch")

    handoff_path = Path(job["runtimePackagingHandoff"]["path"])
    require(Path(authorization["runtimePackagingHandoff"]["path"]).resolve() == handoff_path.resolve(), "Authorization runtime handoff path mismatch")
    require(str(authorization["runtimePackagingHandoff"]["sha256"]).upper() == V001.sha256(handoff_path), "Authorization runtime handoff SHA-256 mismatch")
    require(Path(authorization["packageEvidence"]["path"]).resolve() == package_evidence_path.resolve(), "Authorization package evidence path mismatch")
    require(str(authorization["packageEvidence"]["sha256"]).upper() == V001.sha256(package_evidence_path), "Authorization package evidence SHA-256 mismatch")

    package_path = Path(job["package"]["output"])
    require(Path(authorization["package"]["path"]).resolve() == package_path.resolve(), "Authorization package path mismatch")
    require(str(authorization["package"]["sha256"]).upper() == V001.sha256(package_path), "Authorization package SHA-256 mismatch")
    require(Path(authorization["targetDirectory"]).resolve() == BUILD.deployment_directory(job), "Authorization target directory mismatch")
    require(str(authorization["guid"]) == str(job["manifest"]["guid"]), "Authorization GUID mismatch")
    require(int(authorization["headTypeListId"]) == int(job["headmod"]["listId"]), "Authorization Head Type list ID mismatch")
    require(package_evidence.get("runtimePackagingHandoff", {}).get("sha256") == V001.sha256(handoff_path), "Package evidence/runtime handoff SHA-256 mismatch")
    require(package_evidence.get("package", {}).get("sha256") == V001.sha256(package_path), "Package evidence/package SHA-256 mismatch")
    return authorization


def deploy(job_path: Path, authorization_path: Path) -> dict[str, Any]:
    release = BUILD.verify_release_manifest()
    job = V001.load_json(job_path)
    BUILD.deployment_directory(job)
    require(job.get("schema") == JOB_SCHEMA, f"Unsupported Headmod package job schema: {job.get('schema')}")
    authority = V001.validate_zipmod_authority(job)
    package_evidence_path = Path(job["package"]["controllerEvidence"])
    package_evidence = V001.load_json(package_evidence_path)
    require(package_evidence.get("status") == PACKAGE_STATUS, "Headmod V002 package evidence is not deployment-eligible")
    require(package_evidence.get("deployed") is False, "Headmod V002 package evidence already reports deployment")
    authorization = validate_authorization(job_path, job, package_evidence_path, package_evidence, authorization_path)

    outer_evidence_path = Path(job["deployment"]["controllerEvidence"])
    delegate_log = Path(job["deployment"]["delegateLog"])
    require(not outer_evidence_path.exists(), f"Refusing to overwrite Headmod V002 deployment evidence: {outer_evidence_path}")
    require(not delegate_log.exists(), f"Refusing to overwrite Headmod V002 deployment log: {delegate_log}")

    delegate_config = Path(job["package"]["delegateConfig"])
    configured = V001.load_json(delegate_config)["deployment"]
    require(Path(configured["targetDirectory"]).resolve() == BUILD.deployment_directory(job),
            "Delegate target differs from the openkk deployment job; regenerate the delegate config")
    python = Path(job["tools"]["pythonExecutable"])
    completed = subprocess.run(
        [str(python), authority["deployEntry"], str(delegate_config)],
        text=True,
        capture_output=True,
        shell=False,
    )
    delegate_log.parent.mkdir(parents=True, exist_ok=True)
    delegate_log.write_text(completed.stdout + ("\n" + completed.stderr if completed.stderr else ""), encoding="utf-8")
    require(completed.returncode == 0, f"ZipmodAuthoring delegate deployment failed; see {delegate_log}")

    delegate_evidence_path = Path(job["deployment"]["delegateEvidence"])
    delegate_evidence = V001.load_json(delegate_evidence_path)
    require(delegate_evidence.get("status") == DEPLOYED_STATUS, "Delegate deployment did not reach ZIP_INSTALLED")
    destination = Path(delegate_evidence["destination"]["path"])
    package_path = Path(job["package"]["output"])
    require(V001.sha256(destination) == V001.sha256(package_path), "Installed Headmod V002 zipmod SHA-256 mismatch")

    receipt = {
        "schema": "kkchara.headmod-zipmod-deployment-receipt.v2",
        "status": DEPLOYED_STATUS,
        "controllerRelease": release,
        "job": V001.pin(job_path),
        "runtimePackagingHandoff": V001.pin(Path(job["runtimePackagingHandoff"]["path"])),
        "authorization": V001.pin(authorization_path),
        "authorizationIdentity": {"authorizedBy": authorization.get("authorizedBy"), "authorizedUtc": authorization.get("authorizedUtc")},
        "packageEvidence": V001.pin(package_evidence_path),
        "package": V001.pin(package_path),
        "destination": V001.pin(destination),
        "delegateDeploymentEvidence": V001.pin(delegate_evidence_path),
        "delegateDeploymentLog": V001.pin(delegate_log),
        "guid": job["manifest"]["guid"],
        "headTypeListId": int(job["headmod"]["listId"]),
        "runtimeProven": False,
        "visualAccepted": False,
        "nextGate": "CLEAN_SESSION_SIDELOADER_RUNTIME_AND_VISUAL_PROOF",
        "rollback": "Close the game and remove only the exact newly installed zipmod filename; no existing package was overwritten.",
    }
    V001.write_new_json(outer_evidence_path, receipt)
    return {"status": receipt["status"], "destination": receipt["destination"], "evidence": V001.pin(outer_evidence_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy one qualified Headmod V002 package through the validated clothing atomic deployment entry.")
    parser.add_argument("job", type=Path)
    parser.add_argument("authorization", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(deploy(args.job.resolve(), args.authorization.resolve()), ensure_ascii=False, indent=2))
    except Exception as exc:
        print(f"HEADMOD_ZIPMOD_V002_DEPLOY_FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
