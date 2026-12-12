from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = "kkchara.model-port-project.v1"
AUDIT_SCHEMA = "kkchara.model-port-project-audit.v1"
LANE_NAMES = ("source", "head", "clothing", "rendering", "integration")
LANE_STATUSES = {
    "pending",
    "in_progress",
    "ready_for_review",
    "accepted",
    "rejected",
    "superseded",
    "blocked",
}
EVIDENCE_STATES = {
    "NOT_STARTED",
    "OFFLINE_CANDIDATE",
    "UNITY_BUILT",
    "ZIP_INSTALLED",
    "CARD_BOUND",
    "SIDELOADER_RESOLVED",
    "RUNTIME_PROVEN",
    "VISUAL_ACCEPTED",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _json_hash(document: dict[str, Any]) -> str:
    encoded = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest().upper()


def _resolve(project_root: Path, value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def load_model_port_project(path: str | Path) -> tuple[dict[str, Any], Path]:
    manifest_path = Path(path).resolve()
    if not manifest_path.is_file():
        raise FileNotFoundError(manifest_path)
    document = json.loads(manifest_path.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"unsupported model-port schema: {document.get('schema')!r}")
    return document, manifest_path


def _issue(issues: list[dict[str, str]], code: str, message: str, path: str = "") -> None:
    issues.append({"code": code, "message": message, "path": path})


def audit_model_port_project(path: str | Path, *, verify_hashes: bool = True) -> dict[str, Any]:
    document, manifest_path = load_model_port_project(path)
    issues: list[dict[str, str]] = []
    project_root = _resolve(manifest_path.parent, str(document.get("projectRoot", ".")))
    if not project_root.is_dir():
        _issue(issues, "PROJECT_ROOT_MISSING", f"project root does not exist: {project_root}", "projectRoot")

    project_id = str(document.get("projectId", ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{2,63}", project_id):
        _issue(issues, "PROJECT_ID_INVALID", f"invalid projectId: {project_id!r}", "projectId")

    thread_ids = document.get("sourceThreads")
    if not isinstance(thread_ids, list) or not thread_ids:
        _issue(issues, "SOURCE_THREADS_MISSING", "sourceThreads must list the task/thread evidence")
    else:
        for index, thread_id in enumerate(thread_ids):
            if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27}", str(thread_id), flags=re.IGNORECASE):
                _issue(issues, "THREAD_ID_INVALID", f"invalid thread id: {thread_id!r}", f"sourceThreads[{index}]")

    lanes = document.get("lanes")
    if not isinstance(lanes, dict):
        _issue(issues, "LANES_INVALID", "lanes must be an object", "lanes")
        lanes = {}

    artifact_results: list[dict[str, Any]] = []
    for lane_name in LANE_NAMES:
        lane = lanes.get(lane_name)
        if not isinstance(lane, dict):
            _issue(issues, "LANE_MISSING", f"required lane is missing: {lane_name}", f"lanes.{lane_name}")
            continue
        status = lane.get("status")
        if status not in LANE_STATUSES:
            _issue(issues, "LANE_STATUS_INVALID", f"invalid status {status!r}", f"lanes.{lane_name}.status")
        evidence_state = lane.get("evidenceState")
        if evidence_state not in EVIDENCE_STATES:
            _issue(
                issues,
                "EVIDENCE_STATE_INVALID",
                f"invalid evidenceState {evidence_state!r}",
                f"lanes.{lane_name}.evidenceState",
            )
        dependencies = lane.get("dependsOn", [])
        if not isinstance(dependencies, list):
            _issue(issues, "DEPENDENCIES_INVALID", "dependsOn must be a list", f"lanes.{lane_name}.dependsOn")
            dependencies = []
        if status == "accepted":
            for dependency in dependencies:
                dependency_lane = lanes.get(dependency)
                if not isinstance(dependency_lane, dict) or dependency_lane.get("status") != "accepted":
                    _issue(
                        issues,
                        "ACCEPTED_DEPENDENCY_NOT_ACCEPTED",
                        f"accepted lane {lane_name} depends on non-accepted lane {dependency}",
                        f"lanes.{lane_name}.dependsOn",
                    )
        artifacts = lane.get("artifacts", [])
        if not isinstance(artifacts, list):
            _issue(issues, "ARTIFACTS_INVALID", "artifacts must be a list", f"lanes.{lane_name}.artifacts")
            continue
        for index, artifact in enumerate(artifacts):
            label = f"lanes.{lane_name}.artifacts[{index}]"
            if not isinstance(artifact, dict) or not str(artifact.get("path", "")).strip():
                _issue(issues, "ARTIFACT_INVALID", "artifact requires a path", label)
                continue
            artifact_path = _resolve(project_root, str(artifact["path"]))
            required = artifact.get("required", True) is not False
            kind = artifact.get("kind", "any")
            exists = artifact_path.exists()
            result: dict[str, Any] = {
                "lane": lane_name,
                "role": artifact.get("role", "unspecified"),
                "path": str(artifact_path),
                "kind": kind,
                "required": required,
                "exists": exists,
            }
            if required and not exists:
                _issue(issues, "ARTIFACT_MISSING", f"required artifact is missing: {artifact_path}", label)
            if exists and kind == "file" and not artifact_path.is_file():
                _issue(issues, "ARTIFACT_KIND_MISMATCH", f"expected file: {artifact_path}", label)
            if exists and kind == "directory" and not artifact_path.is_dir():
                _issue(issues, "ARTIFACT_KIND_MISMATCH", f"expected directory: {artifact_path}", label)
            expected_hash = str(artifact.get("sha256", "")).upper()
            if exists and artifact_path.is_file():
                result["bytes"] = artifact_path.stat().st_size
                if verify_hashes or expected_hash:
                    result["sha256"] = sha256_file(artifact_path)
                if expected_hash and result.get("sha256") != expected_hash:
                    _issue(issues, "ARTIFACT_HASH_MISMATCH", f"SHA-256 mismatch: {artifact_path}", label)
            artifact_results.append(result)

    if isinstance(lanes.get("head"), dict) and isinstance(lanes.get("clothing"), dict):
        head_group = lanes["head"].get("parallelGroup")
        clothes_group = lanes["clothing"].get("parallelGroup")
        if not head_group or head_group != clothes_group:
            _issue(
                issues,
                "PARALLEL_CONTRACT_MISSING",
                "head and clothing must declare the same non-empty parallelGroup",
                "lanes",
            )

    rendering = lanes.get("rendering")
    if isinstance(rendering, dict) and rendering.get("status") == "accepted":
        acceptance = rendering.get("acceptance")
        if not isinstance(acceptance, dict) or not str(acceptance.get("authority", "")).strip():
            _issue(
                issues,
                "RENDER_ACCEPTANCE_AUTHORITY_MISSING",
                "an accepted rendering lane must record acceptance.authority",
                "lanes.rendering.acceptance",
            )
        if not isinstance(acceptance, dict) or acceptance.get("visual") != "accepted":
            _issue(
                issues,
                "RENDER_VISUAL_ACCEPTANCE_MISSING",
                "an accepted rendering lane must explicitly record visual=accepted",
                "lanes.rendering.acceptance.visual",
            )
        persistence = rendering.get("persistence")
        if not isinstance(persistence, dict) or not persistence.get("mode"):
            _issue(
                issues,
                "RENDER_PERSISTENCE_MODE_MISSING",
                "record card serialization, replay, or another explicit persistence mode",
                "lanes.rendering.persistence",
            )

    toolchain_lock_value = str(document.get("toolchainLock", "")).strip()
    toolchain_result: dict[str, Any] | None = None
    if not toolchain_lock_value:
        _issue(issues, "TOOLCHAIN_LOCK_MISSING", "toolchainLock is required", "toolchainLock")
    else:
        toolchain_path = _resolve(project_root, toolchain_lock_value)
        toolchain_result = {"path": str(toolchain_path), "exists": toolchain_path.is_file()}
        if not toolchain_path.is_file():
            _issue(issues, "TOOLCHAIN_LOCK_NOT_FOUND", f"toolchain lock not found: {toolchain_path}", "toolchainLock")
        else:
            toolchain_result["sha256"] = sha256_file(toolchain_path)

    legacy_results: list[dict[str, Any]] = []
    for index, link in enumerate(document.get("legacyCompatibilityLinks", [])):
        label = f"legacyCompatibilityLinks[{index}]"
        if not isinstance(link, dict) or not link.get("legacyPath") or not link.get("canonicalPath"):
            _issue(issues, "LEGACY_LINK_INVALID", "legacy link requires both paths", label)
            continue
        legacy = Path(str(link["legacyPath"]))
        canonical = _resolve(project_root, str(link["canonicalPath"]))
        exists = legacy.exists() and canonical.exists()
        resolves = exists and legacy.resolve() == canonical.resolve()
        legacy_results.append(
            {"legacyPath": str(legacy), "canonicalPath": str(canonical), "exists": exists, "resolves": resolves}
        )
        if link.get("required", True) is not False and not resolves:
            _issue(issues, "LEGACY_LINK_MISMATCH", f"legacy path does not resolve to canonical target: {legacy}", label)

    result: dict[str, Any] = {
        "schema": AUDIT_SCHEMA,
        "generatedAt": datetime.now(UTC).isoformat(),
        "status": "PASS" if not issues else "FAIL",
        "projectId": project_id,
        "manifest": str(manifest_path),
        "manifestSha256": sha256_file(manifest_path),
        "projectRoot": str(project_root),
        "verifyHashes": verify_hashes,
        "artifacts": artifact_results,
        "toolchain": toolchain_result,
        "legacyCompatibilityLinks": legacy_results,
        "issues": issues,
    }
    return result


def _new_manifest(character_name: str, project_id: str) -> dict[str, Any]:
    lane = {
        "status": "pending",
        "evidenceState": "NOT_STARTED",
        "artifacts": [],
    }
    document: dict[str, Any] = {
        "schema": SCHEMA,
        "projectId": project_id,
        "character": character_name,
        "projectRoot": ".",
        "sourceThreads": [],
        "toolchainLock": "../../toolchain/toolchain-lock.json",
        "lanes": {
            "source": {**deepcopy(lane), "dependsOn": []},
            "head": {**deepcopy(lane), "dependsOn": ["source"], "parallelGroup": "geometry-port"},
            "clothing": {**deepcopy(lane), "dependsOn": ["source"], "parallelGroup": "geometry-port"},
            "rendering": {**deepcopy(lane), "dependsOn": ["head", "clothing"]},
            "integration": {**deepcopy(lane), "dependsOn": ["head", "clothing", "rendering"]},
        },
        "legacyCompatibilityLinks": [],
    }
    document["templateSha256"] = _json_hash(document)
    return document


def initialize_model_port_project(
    destination: str | Path,
    *,
    character_name: str,
    project_id: str,
    overwrite: bool = False,
) -> dict[str, Any]:
    root = Path(destination).resolve()
    if root.exists() and any(root.iterdir()) and not overwrite:
        raise FileExistsError(f"destination is not empty: {root}")
    root.mkdir(parents=True, exist_ok=True)
    directories = (
        "00-governance",
        "10-source",
        "20-clothing",
        "30-headmod",
        "40-rendering",
        "50-integration",
        "90-evidence",
        "templates",
    )
    for relative in directories:
        (root / relative).mkdir(parents=True, exist_ok=True)
    manifest_path = root / "project.json"
    if manifest_path.exists() and not overwrite:
        raise FileExistsError(manifest_path)
    manifest = _new_manifest(character_name, project_id)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "schema": "kkchara.model-port-project-created.v1",
        "projectRoot": str(root),
        "manifest": str(manifest_path),
        "directories": [str(root / relative) for relative in directories],
    }

