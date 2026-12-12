from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any


SCHEMA = "kkchara.headmod-zipmod-controller-job.v1"
RELEASE_SCHEMA = "kkchara.zipmod-authoring-tool-release.v1"
UPSTREAM_ACCEPTANCE_STATUS = "PASS_H09_H10_OFFLINE_UNITY_BUILT_NOT_PACKAGED_NOT_DEPLOYED"
PACKAGE_STATUS = "PASS_HEADMOD_ZIPMOD_PACKAGE_FRESH_AUDIT_NOT_DEPLOYED"
DELEGATE_PACKAGE_STATUS = "PASS_READY_FOR_PROCESS_GATED_DEPLOYMENT"
HEAD_CATEGORY = 100
HEAD_COLUMNS = [
    "ID", "Kind", "Possess", "Name", "MainManifest", "MainAB", "MainData",
    "ShapeAnime", "MatManifest", "MatAB", "MatData", "MainTexAB", "MainTex",
    "ColorMaskAB", "ColorMaskTex", "ThumbAB", "ThumbTex",
]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def load_json(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"Missing JSON file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def bytes_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest().upper()


def pin(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"Missing file: {path}")
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def validate_pin(spec: dict[str, Any], label: str) -> dict[str, Any]:
    actual = pin(Path(spec["path"]))
    require(actual["sha256"] == str(spec["sha256"]).upper(), f"{label} SHA-256 changed: {actual['path']}")
    if "bytes" in spec:
        require(actual["bytes"] == int(spec["bytes"]), f"{label} byte count changed: {actual['path']}")
    return actual


def normalized_zip_path(value: str) -> str:
    require(bool(value), "Archive path is empty")
    require("\\" not in value, f"Archive path must use forward slashes: {value}")
    path = PurePosixPath(value)
    require(not path.is_absolute(), f"Archive path must be relative: {value}")
    require(".." not in path.parts and "." not in path.parts, f"Unsafe archive path: {value}")
    normalized = str(path)
    require(normalized == value.strip("/"), f"Archive path is not canonical: {value}")
    return normalized


def validate_zipmod_authority(job: dict[str, Any]) -> dict[str, Any]:
    authority = job["zipmodAuthority"]
    root = Path(authority["root"])
    manifest_path = Path(authority["releaseManifest"])
    require(root.is_dir(), f"Zipmod authority root is missing: {root}")
    require(manifest_path.parent.resolve() == root.resolve(), "Release manifest escaped the declared authority root")
    actual_manifest = validate_pin(
        {"path": str(manifest_path), "sha256": authority["releaseManifestSha256"]},
        "Zipmod authority release manifest",
    )
    manifest = load_json(manifest_path)
    require(manifest.get("schema") == RELEASE_SCHEMA, "Unexpected Zipmod authority release schema")
    require(manifest.get("status") == authority["requiredReleaseStatus"], "Zipmod authority release status changed")
    files: list[dict[str, Any]] = []
    for entry in manifest.get("files", []):
        relative = normalized_zip_path(str(entry["path"]))
        candidate = root.joinpath(*PurePosixPath(relative).parts)
        actual = validate_pin(
            {"path": str(candidate), "sha256": entry["sha256"], "bytes": entry["bytes"]},
            f"Zipmod authority file {relative}",
        )
        actual["role"] = entry.get("role", "release-file")
        actual["relativePath"] = relative
        files.append(actual)
    names = {entry["relativePath"] for entry in files}
    require("build_zipmod.py" in names and "deploy_zipmod.py" in names, "Zipmod authority public entries are incomplete")
    return {
        "root": str(root),
        "releaseManifest": actual_manifest,
        "releaseStatus": manifest["status"],
        "files": files,
        "buildEntry": str(root / "build_zipmod.py"),
        "deployEntry": str(root / "deploy_zipmod.py"),
    }


def validate_upstream(job: dict[str, Any]) -> dict[str, Any]:
    upstream = job["upstreamAcceptance"]
    acceptance_pin = validate_pin(upstream, "Upstream H09/H10 acceptance")
    acceptance = load_json(Path(upstream["path"]))
    require(acceptance.get("status") == UPSTREAM_ACCEPTANCE_STATUS, "Upstream H09/H10 acceptance status is not package-eligible")
    require(acceptance.get("candidate", {}).get("offlineOnly") is True, "Upstream candidate is not explicitly offline-only")
    governance = acceptance.get("governance", {})
    require(governance.get("packageProduced") is False, "Upstream acceptance unexpectedly reports a package")
    require(governance.get("deploymentPerformed") is False, "Upstream acceptance unexpectedly reports deployment")
    candidate = validate_pin(job["headmod"]["candidate"], "Accepted Headmod candidate")
    accepted_candidate = acceptance.get("candidate", {})
    require(Path(accepted_candidate.get("path", "")).resolve() == Path(candidate["path"]).resolve(), "Candidate path differs from upstream acceptance")
    require(str(accepted_candidate.get("sha256", "")).upper() == candidate["sha256"], "Candidate SHA-256 differs from upstream acceptance")
    require(int(accepted_candidate.get("bytes", -1)) == candidate["bytes"], "Candidate bytes differ from upstream acceptance")
    return {"acceptance": acceptance_pin, "candidate": candidate, "acceptedStatus": acceptance["status"]}


def expected_head_row(job: dict[str, Any]) -> dict[str, Any]:
    head = job["headmod"]
    main_ab = normalized_zip_path(head["bundleZipPath"])
    require(main_ab.casefold().startswith("abdata/"), "Headmod bundle zip path must begin with abdata/")
    virtual_main_ab = main_ab[len("abdata/"):]
    thumb_zip = normalized_zip_path(head["thumbnail"]["zipPath"])
    require(thumb_zip.casefold().startswith("abdata/"), "Thumbnail zip path must begin with abdata/")
    virtual_thumb_ab = thumb_zip[len("abdata/"):]
    return {
        "ID": int(head["listId"]),
        "Kind": 0,
        "Possess": 2,
        "Name": str(head["makerName"]),
        "MainManifest": "abdata",
        "MainAB": virtual_main_ab,
        "MainData": "p_cf_head_00",
        "ShapeAnime": "cf_anmShapeHead_00",
        "MatManifest": "abdata",
        "MatAB": virtual_main_ab,
        "MatData": "cf_m_face_00",
        "MainTexAB": virtual_main_ab,
        "MainTex": "cf_face_00_t",
        "ColorMaskAB": virtual_main_ab,
        "ColorMaskTex": "cf_face_00_mc",
        "ThumbAB": virtual_thumb_ab,
        "ThumbTex": str(head["thumbnail"]["assetName"]),
    }


def validate_headmod_contract(job: dict[str, Any]) -> dict[str, Any]:
    head = job["headmod"]
    require(int(head.get("category", -1)) == HEAD_CATEGORY, "Head Type Maker category must be 100")
    require(0 <= int(head["listId"]) <= 2147483647, "Head Type list ID is outside Int32 range")
    bundle_path = normalized_zip_path(head["bundleZipPath"])
    list_path = normalized_zip_path(head["listZipPath"])
    thumb_path = normalized_zip_path(head["thumbnail"]["zipPath"])
    require(bundle_path.casefold().endswith(".unity3d"), "Headmod payload must be a .unity3d bundle")
    require(list_path.casefold().startswith("abdata/list/characustom/") and list_path.casefold().endswith(".csv"), "Head Type list path is invalid")
    require(thumb_path.casefold().endswith(".unity3d"), "Head Type thumbnail must be a Unity bundle")
    require(len({bundle_path.casefold(), list_path.casefold(), thumb_path.casefold()}) == 3, "Headmod archive paths overlap")
    thumbnail_source = validate_pin(
        {
            "path": head["thumbnail"]["sourceImage"],
            "bytes": head["thumbnail"]["sourceImageBytes"],
            "sha256": head["thumbnail"]["sourceImageSha256"],
        },
        "Headmod thumbnail source",
    )
    row = expected_head_row(job)
    preflight_surface = "\n".join([
        "manifest schema-ver guid name version author description website game",
        *[str(value) for value in job["manifest"].values()],
        bundle_path,
        list_path,
        thumb_path,
        *[str(value) for value in row.values()],
    ]).casefold()
    unsafe_tokens = [
        str(token) for token in job.get("forbiddenTextTokens", [])
        if str(token).casefold() in preflight_surface
    ]
    require(not unsafe_tokens, f"Forbidden token preflight matches intended package text: {unsafe_tokens}")
    return {
        "category": HEAD_CATEGORY,
        "columns": HEAD_COLUMNS,
        "row": row,
        "bundleZipPath": bundle_path,
        "listZipPath": list_path,
        "thumbnailZipPath": thumb_path,
        "thumbnailSource": thumbnail_source,
        "forbiddenTextPreflight": "PASS_NO_TOKEN_MATCH",
    }


def make_delegate_config(job: dict[str, Any], upstream: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    package = job["package"]
    head = job["headmod"]
    tools = job["tools"]
    sb3 = str(tools["sb3UtilityScript"])
    candidate = upstream["candidate"]
    probes = [
        {"label": "head-root-gameobject", "executable": sb3, "source": candidate["path"], "expectedName": "p_cf_head_00", "className": "GameObject"},
        {"label": "head-hit-root-gameobject", "executable": sb3, "source": candidate["path"], "expectedName": "p_cf_head_00_hit", "className": "GameObject"},
        {"label": "head-face-material", "executable": sb3, "source": candidate["path"], "expectedName": "cf_m_face_00", "className": "Material"},
        {"label": "head-face-maintex", "executable": sb3, "source": candidate["path"], "expectedName": "cf_face_00_t", "className": "Texture2D"},
        {"label": "head-face-colormask", "executable": sb3, "source": candidate["path"], "expectedName": "cf_face_00_mc", "className": "Texture2D"},
        {"label": "head-maker-thumbnail", "executable": sb3, "source": "$thumbnailBundle", "expectedName": head["thumbnail"]["assetName"], "className": "Texture2D"},
    ]
    return {
        "schema": "kkchara.zipmod-build-config.v1",
        "package": {
            "modsRoot": package["modsRoot"],
            "workDirectory": package["workDirectory"],
            "output": package["output"],
            "evidence": package["delegateEvidence"],
            "zipTimestamp": package.get("zipTimestamp", [2026, 1, 1, 0, 0, 0]),
            "allowUnreadableInstalledZipmods": bool(package.get("allowUnreadableInstalledZipmods", False)),
        },
        "manifest": job["manifest"],
        "inputPins": [
            {**upstream["candidate"], "role": "accepted-h09-h10-headmod-candidate"},
            {**upstream["acceptance"], "role": "h09-h10-offline-acceptance"},
            {**contract["thumbnailSource"], "role": "headmod-maker-thumbnail-source"},
        ],
        "payloads": [{"source": candidate["path"], "zipPath": contract["bundleZipPath"], "sha256": candidate["sha256"]}],
        "thumbnail": {
            "sourceImage": head["thumbnail"]["sourceImage"],
            "assetName": head["thumbnail"]["assetName"],
            "zipPath": contract["thumbnailZipPath"],
            "unityExecutable": tools["unityExecutable"],
            "unityProject": tools["thumbnailUnityProject"],
            "builderMethod": tools.get("thumbnailBuilderMethod", "KKCharaZipmodThumbnailBuilderV001.Build"),
            "runId": head["thumbnail"]["runId"],
            "maxTextureSize": int(head["thumbnail"].get("maxTextureSize", 512)),
        },
        "makerLists": [{
            "zipPath": contract["listZipPath"],
            "category": HEAD_CATEGORY,
            "distributionNo": 0,
            "baseListPath": head.get("baseListPath", 0),
            "columns": HEAD_COLUMNS,
            "rows": [contract["row"]],
        }],
        "sb3Probes": probes,
        "allowedExternalAssetBundles": [],
        "normalStructureSample": {
            "category": HEAD_CATEGORY,
            "count": int(job.get("normalStructureSample", {}).get("count", 3)),
            "seed": int(job.get("normalStructureSample", {}).get("seed", 10001)),
            "required": True,
            "excludeTokens": job.get("normalStructureSample", {}).get("excludeTokens", []),
        },
        "forbiddenTextTokens": job.get("forbiddenTextTokens", []),
        "deployment": {
            "gameRoot": job["deployment"]["gameRoot"],
            "targetDirectory": job["deployment"]["targetDirectory"],
            "evidence": job["deployment"]["delegateEvidence"],
            "blockedProcesses": job["deployment"]["blockedProcesses"],
        },
    }


def parse_maker_csv(payload: bytes) -> tuple[int, list[str], list[dict[str, str]]]:
    lines = payload.decode("utf-8-sig").splitlines()
    require(len(lines) >= 5, "Head Type Maker CSV is truncated")
    category = int(lines[0])
    reader = csv.DictReader(io.StringIO("\n".join(lines[3:])))
    return category, list(reader.fieldnames or []), list(reader)


def audit_archive(job: dict[str, Any], contract: dict[str, Any], delegate_evidence: dict[str, Any]) -> dict[str, Any]:
    package_path = Path(job["package"]["output"])
    require(delegate_evidence.get("status") == DELEGATE_PACKAGE_STATUS, "Delegate package evidence gate is closed")
    require(delegate_evidence.get("zipmod", {}).get("sha256") == sha256(package_path), "Delegate package evidence SHA-256 mismatch")
    expected_paths = {
        "manifest.xml", contract["bundleZipPath"], contract["listZipPath"], contract["thumbnailZipPath"]
    }
    with zipfile.ZipFile(package_path) as archive:
        require(archive.testzip() is None, "Headmod package CRC failed")
        names = set(archive.namelist())
        require(names == expected_paths, f"Headmod package entry closure changed: {sorted(names ^ expected_paths)}")
        candidate_payload = archive.read(contract["bundleZipPath"])
        candidate_pin = job["headmod"]["candidate"]
        require(len(candidate_payload) == int(candidate_pin["bytes"]), "Archived Headmod candidate byte count changed")
        require(bytes_sha256(candidate_payload) == str(candidate_pin["sha256"]).upper(), "Archived Headmod candidate SHA-256 changed")
        category, columns, rows = parse_maker_csv(archive.read(contract["listZipPath"]))
        require(category == HEAD_CATEGORY, "Archived Maker category is not Head Type 100")
        require(columns == HEAD_COLUMNS, "Archived Head Type column order changed")
        require(len(rows) == 1, "Archived Head Type list must contain exactly one row")
        expected = {key: str(value) for key, value in contract["row"].items()}
        require(rows[0] == expected, "Archived Head Type row differs from the controller contract")
        unity_entries = sorted(name for name in names if name.casefold().endswith(".unity3d"))
        require(unity_entries == sorted([contract["bundleZipPath"], contract["thumbnailZipPath"]]), "Unexpected Unity bundle entered Headmod package")
        require(not any(name.casefold().endswith((".png", ".card", ".cha")) for name in names), "Loose preview/card entered Headmod package")
        entries = [{"entry": name, "bytes": len(archive.read(name)), "sha256": bytes_sha256(archive.read(name))} for name in sorted(names)]
    return {
        "freshOpen": True,
        "crcPass": True,
        "entryClosurePass": True,
        "entryCount": len(expected_paths),
        "entries": entries,
        "headmodPayloadCount": 1,
        "thumbnailBundleCount": 1,
        "makerListCount": 1,
        "headTypeCategory": HEAD_CATEGORY,
        "headTypeListId": int(job["headmod"]["listId"]),
        "headTypeRow": expected,
    }


def write_new_json(path: Path, payload: dict[str, Any]) -> None:
    require(not path.exists(), f"Refusing to overwrite JSON output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    require(not temporary.exists(), f"Stale JSON temporary exists: {temporary}")
    with temporary.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def build(job_path: Path) -> dict[str, Any]:
    job = load_json(job_path)
    require(job.get("schema") == SCHEMA, f"Unsupported Headmod package job schema: {job.get('schema')}")
    authority = validate_zipmod_authority(job)
    upstream = validate_upstream(job)
    contract = validate_headmod_contract(job)
    delegate_config_path = Path(job["package"]["delegateConfig"])
    delegate_log_path = Path(job["package"]["delegateLog"])
    controller_evidence_path = Path(job["package"]["controllerEvidence"])
    for output in (delegate_config_path, delegate_log_path, controller_evidence_path):
        require(not output.exists(), f"Refusing to overwrite Headmod controller output: {output}")
    delegate_config = make_delegate_config(job, upstream, contract)
    write_new_json(delegate_config_path, delegate_config)
    python = Path(job["tools"]["pythonExecutable"])
    require(python.is_file(), f"Python executable is missing: {python}")
    completed = subprocess.run(
        [str(python), authority["buildEntry"], str(delegate_config_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800,
    )
    delegate_log_path.parent.mkdir(parents=True, exist_ok=True)
    delegate_log_path.write_text(completed.stdout + ("\n" + completed.stderr if completed.stderr else ""), encoding="utf-8")
    require(completed.returncode == 0, f"ZipmodAuthoring delegate build failed; see {delegate_log_path}")
    delegate_evidence_path = Path(job["package"]["delegateEvidence"])
    delegate_evidence = load_json(delegate_evidence_path)
    archive_audit = audit_archive(job, contract, delegate_evidence)
    probe_labels = {entry.get("label") for entry in delegate_evidence.get("sb3FreshOpenProbes", [])}
    required_probes = {
        "head-root-gameobject", "head-hit-root-gameobject", "head-face-material",
        "head-face-maintex", "head-face-colormask", "head-maker-thumbnail",
    }
    require(probe_labels == required_probes, "Headmod SB3 fresh-open probe closure changed")
    result = {
        "schema": "kkchara.headmod-zipmod-package-audit.v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "status": PACKAGE_STATUS,
        "job": pin(job_path),
        "zipmodAuthority": authority,
        "upstream": upstream,
        "headmodContract": contract,
        "delegateConfig": pin(delegate_config_path),
        "delegateLog": pin(delegate_log_path),
        "delegateEvidence": pin(delegate_evidence_path),
        "package": pin(Path(job["package"]["output"])),
        "archiveAudit": archive_audit,
        "sb3FreshOpenProbes": delegate_evidence["sb3FreshOpenProbes"],
        "thumbnailBuild": delegate_evidence["thumbnailBuild"],
        "collisionScan": delegate_evidence["collisionScan"],
        "headmodPayloadCount": 1,
        "headmodFilesModified": 0,
        "characterCardFilesModified": 0,
        "deployed": False,
        "runtimeProven": False,
        "visualAccepted": False,
        "nextGate": "SEPARATE_EXACT_HASH_DEPLOYMENT_AUTHORIZATION_REQUIRED",
    }
    write_new_json(controller_evidence_path, result)
    return {"status": result["status"], "package": result["package"], "evidence": pin(controller_evidence_path), "listId": contract["row"]["ID"]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build and fresh-audit one Head Type zipmod through the validated general ZipmodAuthoring engine.")
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    try:
        result = build(args.job.resolve())
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
