from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
RELEASE_MANIFEST = TOOL_ROOT / "release-manifest-v002-openkk-r001.json"
RELEASE_SCHEMA = "kkchara.headmod-zipmod-controller-release.v2"
RELEASE_STATUS = "READY_FAIL_CLOSED_RUNTIME_HANDOFF_ADAPTER_REUSING_VALIDATED_CLOTHING_ZIPMOD_ENGINE_V002"
LEGACY_ROOT = Path(r"tools/headmod-sb3-packer/KKCharaHeadmodZipmodControllerV001")
LEGACY_ENTRY = LEGACY_ROOT / "build_headmod_zipmod.py"
LEGACY_ENTRY_SHA256 = "BB4A9587CADB57F04DEF86C246177925325EBE79E8E0EE2425436BB7E4FA91BD"

JOB_SCHEMA = "kkchara.headmod-zipmod-controller-job.v2"
HANDOFF_SCHEMA = "kkchara.headmod-runtime-packaging-handoff.v1"
HANDOFF_STATUS = "PASS_HEADMOD_RUNTIME_PACKAGING_HANDOFF_NOT_PACKAGED_NOT_DEPLOYED"
PACKAGE_STATUS = "PASS_HEADMOD_ZIPMOD_PACKAGE_V002_FRESH_AUDIT_NOT_DEPLOYED"
DELEGATE_PACKAGE_STATUS = "PASS_READY_FOR_PROCESS_GATED_DEPLOYMENT"
HEAD_CATEGORY = 100


def _load_legacy() -> Any:
    if not LEGACY_ENTRY.is_file():
        raise RuntimeError(f"Pinned V001 adapter is missing: {LEGACY_ENTRY}")
    spec = importlib.util.spec_from_file_location("kkchara_headmod_zipmod_v001_pinned", LEGACY_ENTRY)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load pinned V001 adapter")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.sha256(LEGACY_ENTRY) != LEGACY_ENTRY_SHA256:
        raise RuntimeError("Pinned V001 adapter entry SHA-256 changed")
    return module


V001 = _load_legacy()
HEAD_COLUMNS = tuple(V001.HEAD_COLUMNS)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def deployment_directory(job: dict[str, Any]) -> Path:
    deployment = job["deployment"]
    root = (Path(deployment["gameRoot"]).resolve() / "mods" / "openkk").resolve()
    target = Path(deployment.get("targetDirectory", root)).resolve()
    require(target == root or root in target.parents,
            "Headmod deployment target must remain inside gameRoot/mods/openkk; update the deployment job")
    return target


def verify_release_manifest() -> dict[str, Any]:
    require(RELEASE_MANIFEST.is_file(), f"V002 release manifest is missing: {RELEASE_MANIFEST}")
    document = V001.load_json(RELEASE_MANIFEST)
    require(document.get("schema") == RELEASE_SCHEMA, "V002 release manifest schema mismatch")
    require(document.get("status") == RELEASE_STATUS, "V002 release status mismatch")
    for entry in document.get("files", []):
        path = TOOL_ROOT / str(entry["path"])
        V001.validate_pin(
            {"path": str(path), "bytes": entry["bytes"], "sha256": entry["sha256"]},
            "V002 release file " + str(entry["path"]),
        )
    dependencies = document.get("dependencies", {})
    V001.validate_pin(dependencies["headmodAdapterV001"], "Pinned Headmod adapter V001 release")
    V001.validate_pin(dependencies["zipmodAuthoringV001"], "Pinned clothing ZipmodAuthoring V001 release")
    return {"manifest": V001.pin(RELEASE_MANIFEST), "status": RELEASE_STATUS}


def _validate_report_pin(spec: dict[str, Any], label: str) -> dict[str, Any]:
    expected_status = str(spec.get("status", ""))
    require(expected_status.startswith("PASS_"), f"{label} status is not PASS_* authority")
    actual = V001.validate_pin(
        {"path": spec.get("path"), "bytes": spec.get("bytes"), "sha256": spec.get("sha256")},
        label,
    )
    path = Path(actual["path"])
    payload = path.read_bytes()
    observed = False
    try:
        document = json.loads(payload.decode("utf-8-sig"))
        observed = document.get("status") == expected_status
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        marker = ("#status\t" + expected_status).encode("utf-8")
        observed = marker in payload
    require(observed, f"{label} does not contain its declared terminal status {expected_status}")
    return {**actual, "status": expected_status}


def validate_runtime_handoff(job: dict[str, Any]) -> dict[str, Any]:
    handoff_pin = V001.validate_pin(job["runtimePackagingHandoff"], "Headmod runtime packaging handoff")
    handoff = V001.load_json(Path(handoff_pin["path"]))
    require(handoff.get("schema") == HANDOFF_SCHEMA, "Unsupported Headmod runtime packaging handoff schema")
    require(handoff.get("status") == HANDOFF_STATUS, "Headmod runtime packaging handoff gate is closed")
    require(handoff.get("packageAllowed") is True, "Headmod runtime handoff does not allow packaging")
    require(handoff.get("deployAllowed") is False, "Headmod runtime handoff may not authorize deployment")
    require(handoff.get("runtimeProven") is False, "Offline packaging handoff may not claim runtime proof")
    require(handoff.get("visualAccepted") is False, "Offline packaging handoff may not claim visual acceptance")

    candidate = V001.validate_pin(handoff["candidate"], "Headmod handoff candidate")
    requested_candidate = V001.validate_pin(job["headmod"]["candidate"], "Headmod package candidate")
    require(Path(candidate["path"]).resolve() == Path(requested_candidate["path"]).resolve(), "Handoff candidate path mismatch")
    require(candidate["bytes"] == requested_candidate["bytes"], "Handoff candidate byte count mismatch")
    require(candidate["sha256"] == requested_candidate["sha256"], "Handoff candidate SHA-256 mismatch")

    audits = {
        "rendererPlan": _validate_report_pin(handoff["rendererPlanAudit"], "Renderer-plan audit"),
        "expressionAbi": _validate_report_pin(handoff["expressionAbiAudit"], "Expression/FBS audit"),
        "eyeLayer": _validate_report_pin(handoff["eyeLayerAudit"], "Eye-layer audit"),
    }
    head_list = handoff["headTypeList"]
    require(head_list.get("MainData") == "p_cf_head_00", "Head Type MainData must be p_cf_head_00")
    for field in ("ShapeAnime", "MatData", "MainTex", "ColorMaskTex"):
        require(isinstance(head_list.get(field), str) and head_list[field].strip(), f"Head Type {field} is empty")

    probes = list(head_list.get("assetProbes", []))
    require(len(probes) >= 6, "Runtime handoff must declare at least six candidate asset probes")
    labels: set[str] = set()
    roles = {(str(row.get("expectedName")), str(row.get("className"))) for row in probes}
    for probe in probes:
        label = str(probe.get("label", ""))
        require(label and label not in labels, f"Duplicate or empty runtime asset probe label: {label}")
        labels.add(label)
        require(probe.get("className") in {"GameObject", "TextAsset", "Material", "Texture2D"}, f"Unsupported SB3 probe class: {probe.get('className')}")
    required_roles = {
        ("p_cf_head_00", "GameObject"),
        ("p_cf_head_00_hit", "GameObject"),
        (str(head_list["ShapeAnime"]), "TextAsset"),
        (str(head_list["MatData"]), "Material"),
        (str(head_list["MainTex"]), "Texture2D"),
        (str(head_list["ColorMaskTex"]), "Texture2D"),
    }
    require(required_roles.issubset(roles), f"Runtime handoff asset probe closure is incomplete: {sorted(required_roles - roles)}")
    return {
        "pin": handoff_pin,
        "candidate": candidate,
        "audits": audits,
        "headTypeList": head_list,
        "assetProbes": probes,
    }


def expected_head_row(job: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    head = job["headmod"]
    main_ab = V001.normalized_zip_path(head["bundleZipPath"])
    thumb_zip = V001.normalized_zip_path(head["thumbnail"]["zipPath"])
    require(main_ab.casefold().startswith("abdata/"), "Headmod bundle zip path must begin with abdata/")
    require(thumb_zip.casefold().startswith("abdata/"), "Thumbnail zip path must begin with abdata/")
    virtual_main_ab = main_ab[len("abdata/"):]
    virtual_thumb_ab = thumb_zip[len("abdata/"):]
    contract = runtime["headTypeList"]
    return {
        "ID": int(head["listId"]),
        "Kind": 0,
        "Possess": 2,
        "Name": str(head["makerName"]),
        "MainManifest": "abdata",
        "MainAB": virtual_main_ab,
        "MainData": contract["MainData"],
        "ShapeAnime": contract["ShapeAnime"],
        "MatManifest": "abdata",
        "MatAB": virtual_main_ab,
        "MatData": contract["MatData"],
        "MainTexAB": virtual_main_ab,
        "MainTex": contract["MainTex"],
        "ColorMaskAB": virtual_main_ab,
        "ColorMaskTex": contract["ColorMaskTex"],
        "ThumbAB": virtual_thumb_ab,
        "ThumbTex": str(head["thumbnail"]["assetName"]),
    }


def validate_headmod_contract(job: dict[str, Any], runtime: dict[str, Any]) -> dict[str, Any]:
    head = job["headmod"]
    require(int(head.get("category", -1)) == HEAD_CATEGORY, "Head Type Maker category must be 100")
    require(0 <= int(head["listId"]) <= 2147483647, "Head Type list ID is outside Int32 range")
    bundle_path = V001.normalized_zip_path(head["bundleZipPath"])
    list_path = V001.normalized_zip_path(head["listZipPath"])
    thumb_path = V001.normalized_zip_path(head["thumbnail"]["zipPath"])
    require(bundle_path.casefold().endswith(".unity3d"), "Headmod payload must be a .unity3d bundle")
    require(list_path.casefold().startswith("abdata/list/characustom/") and list_path.casefold().endswith(".csv"), "Head Type list path is invalid")
    require(thumb_path.casefold().endswith(".unity3d"), "Head Type thumbnail must be a Unity bundle")
    require(len({bundle_path.casefold(), list_path.casefold(), thumb_path.casefold()}) == 3, "Headmod archive paths overlap")
    thumbnail_source = V001.validate_pin(
        {
            "path": head["thumbnail"]["sourceImage"],
            "bytes": head["thumbnail"]["sourceImageBytes"],
            "sha256": head["thumbnail"]["sourceImageSha256"],
        },
        "Headmod thumbnail source",
    )
    row = expected_head_row(job, runtime)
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
        "columns": list(HEAD_COLUMNS),
        "row": row,
        "bundleZipPath": bundle_path,
        "listZipPath": list_path,
        "thumbnailZipPath": thumb_path,
        "thumbnailSource": thumbnail_source,
        "forbiddenTextPreflight": "PASS_NO_TOKEN_MATCH",
    }


def make_delegate_config(
    job: dict[str, Any], runtime: dict[str, Any], contract: dict[str, Any]
) -> dict[str, Any]:
    package = job["package"]
    head = job["headmod"]
    tools = job["tools"]
    sb3 = str(tools["sb3UtilityScript"])
    candidate = runtime["candidate"]
    probes = [
        {
            "label": str(row["label"]),
            "executable": sb3,
            "source": candidate["path"],
            "expectedName": str(row["expectedName"]),
            "className": str(row["className"]),
        }
        for row in runtime["assetProbes"]
    ]
    probes.append({
        "label": "head-maker-thumbnail",
        "executable": sb3,
        "source": "$thumbnailBundle",
        "expectedName": head["thumbnail"]["assetName"],
        "className": "Texture2D",
    })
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
            {**candidate, "role": "qualified-headmod-runtime-candidate"},
            {**runtime["pin"], "role": "headmod-runtime-packaging-handoff"},
            *[{**pin, "role": role + "-audit"} for role, pin in runtime["audits"].items()],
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
            "columns": list(HEAD_COLUMNS),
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
            "targetDirectory": str(deployment_directory(job)),
            "evidence": job["deployment"]["delegateEvidence"],
            "blockedProcesses": job["deployment"]["blockedProcesses"],
        },
    }


def build(job_path: Path) -> dict[str, Any]:
    release = verify_release_manifest()
    job = V001.load_json(job_path)
    require(job.get("schema") == JOB_SCHEMA, f"Unsupported Headmod package job schema: {job.get('schema')}")
    authority = V001.validate_zipmod_authority(job)
    runtime = validate_runtime_handoff(job)
    contract = validate_headmod_contract(job, runtime)

    delegate_config_path = Path(job["package"]["delegateConfig"])
    delegate_log_path = Path(job["package"]["delegateLog"])
    controller_evidence_path = Path(job["package"]["controllerEvidence"])
    for output in (delegate_config_path, delegate_log_path, controller_evidence_path):
        require(not output.exists(), f"Refusing to overwrite Headmod V002 output: {output}")
    delegate_config = make_delegate_config(job, runtime, contract)
    V001.write_new_json(delegate_config_path, delegate_config)

    python = Path(job["tools"]["pythonExecutable"])
    require(python.is_file(), f"Python executable is missing: {python}")
    completed = subprocess.run(
        [str(python), authority["buildEntry"], str(delegate_config_path)],
        text=True,
        capture_output=True,
        shell=False,
    )
    delegate_log_path.parent.mkdir(parents=True, exist_ok=True)
    delegate_log_path.write_text(completed.stdout + ("\n" + completed.stderr if completed.stderr else ""), encoding="utf-8")
    require(completed.returncode == 0, f"ZipmodAuthoring delegate build failed; see {delegate_log_path}")

    delegate_evidence_path = Path(job["package"]["delegateEvidence"])
    delegate_evidence = V001.load_json(delegate_evidence_path)
    require(delegate_evidence.get("status") == DELEGATE_PACKAGE_STATUS, "Delegate package evidence gate is closed")
    archive_audit = V001.audit_archive(job, contract, delegate_evidence)
    expected_probe_labels = {str(row["label"]) for row in runtime["assetProbes"]} | {"head-maker-thumbnail"}
    actual_probe_labels = {entry.get("label") for entry in delegate_evidence.get("sb3FreshOpenProbes", [])}
    require(actual_probe_labels == expected_probe_labels, "Headmod V002 SB3 fresh-open probe closure changed")

    result = {
        "schema": "kkchara.headmod-zipmod-package-audit.v2",
        "status": PACKAGE_STATUS,
        "controllerRelease": release,
        "job": V001.pin(job_path),
        "runtimePackagingHandoff": runtime["pin"],
        "rendererPlanAudit": runtime["audits"]["rendererPlan"],
        "expressionAbiAudit": runtime["audits"]["expressionAbi"],
        "eyeLayerAudit": runtime["audits"]["eyeLayer"],
        "zipmodAuthority": authority,
        "delegateConfig": V001.pin(delegate_config_path),
        "delegateLog": V001.pin(delegate_log_path),
        "delegateEvidence": V001.pin(delegate_evidence_path),
        "package": V001.pin(Path(job["package"]["output"])),
        "headType": contract,
        "archiveAudit": archive_audit,
        "sb3FreshOpenProbes": delegate_evidence["sb3FreshOpenProbes"],
        "thumbnailBuild": delegate_evidence["thumbnailBuild"],
        "collisionScan": delegate_evidence["collisionScan"],
        "deployed": False,
        "runtimeProven": False,
        "visualAccepted": False,
        "nextGate": "SEPARATE_EXACT_HASH_USER_DEPLOYMENT_AUTHORIZATION_V002",
    }
    V001.write_new_json(controller_evidence_path, result)
    return {"status": result["status"], "package": result["package"], "evidence": V001.pin(controller_evidence_path), "listId": contract["row"]["ID"]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a Head Type zipmod from a qualified runtime handoff through the validated clothing ZipmodAuthoring engine.")
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.job.resolve()), ensure_ascii=False, indent=2))
    except Exception as exc:
        print(f"HEADMOD_ZIPMOD_V002_BUILD_FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
