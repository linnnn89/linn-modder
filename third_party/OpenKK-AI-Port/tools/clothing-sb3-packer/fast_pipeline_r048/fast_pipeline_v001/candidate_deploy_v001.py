"""Deploy a pinned completed candidate, with native Windows session inspection.

The read-only preflight can run before Blender/Unity.  Deployment consumes the
successful build receipt; it never needs those tools or psutil to be installed.
"""
from __future__ import annotations

import configparser
import json
import os
import sqlite3
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from zipmod_index import ZipmodIndex
from .hot_deploy_v001 import replace_archives, replacement_paths, sync_index, wait_reload
from .util import atomic_json_new, is_within, path_on_same_volume, read_json, require_file, deployment_directory
from .windows_hot_reload_v001 import preflight as hot_preflight, send_reload, validate_session


GAME_NAMES = {"koikatu.exe", "koikatsu.exe", "koikatuvr.exe", "koikatsuvr.exe",
              "charastudio.exe", "kkmanager.exe"}
BUILD_TERMINAL = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"
PACKAGE_TERMINAL = "PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001"


def native_process_rows() -> list[dict]:
    """Return CIM identities without importing an optional Python dependency."""
    if os.name != "nt":
        raise RuntimeError("Candidate deployment requires Windows native process inspection")
    command = """$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new()
@(Get-CimInstance Win32_Process | Select-Object Name,ExecutablePath,ProcessId,@{Name='CreationDate';Expression={if ($_.CreationDate) {$_.CreationDate.ToUniversalTime().ToString('o')}}}) | ConvertTo-Json -Compress
"""
    completed = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, encoding="utf-8-sig", check=True, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW)
    rows = json.loads(completed.stdout) if completed.stdout.strip() else None
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise RuntimeError("Native process inspection returned no usable process snapshot")
    return rows


def native_session(game: Path) -> dict | None:
    rows = []
    for row in native_process_rows():
        name = str(row.get("Name", "")).casefold()
        executable = row.get("ExecutablePath")
        if name in GAME_NAMES or (executable and is_within(Path(executable), game)):
            rows.append(row)
    return validate_session(rows, game) if rows else None


def _writable_ancestor(path: Path) -> Path:
    ancestor = path
    while not ancestor.exists():
        if ancestor == ancestor.parent:
            raise ValueError(f"No existing ancestor for deployment path: {path}")
        ancestor = ancestor.parent
    if not ancestor.is_dir() or not os.access(ancestor, os.W_OK):
        raise ValueError(f"Deployment parent is not an accessible directory: {ancestor}")
    return ancestor


def _configuration(profile: dict) -> dict:
    required = ("gameRoot", "backupRoot", "indexPath", "expectedGuid",
                "allowSameGuidReplacement")
    if any(key not in profile for key in required):
        raise ValueError("Deployment profile requires " + ", ".join(required))
    if not isinstance(profile["expectedGuid"], str) or not profile["expectedGuid"].strip():
        raise ValueError("Deployment expectedGuid must be a nonempty string")
    if type(profile["allowSameGuidReplacement"]) is not bool:
        raise ValueError("allowSameGuidReplacement must be true or false")
    result = {key: str(Path(profile[key]).resolve()) for key in ("gameRoot", "backupRoot", "indexPath")}
    result["deployDirectory"] = str(deployment_directory(Path(result["gameRoot"]), profile.get("deployDirectory")))
    result.update(expectedGuid=profile["expectedGuid"],
                  allowSameGuidReplacement=profile["allowSameGuidReplacement"])
    for key in ("sideloader", "hotReloadTimeoutSeconds", "targetName"):
        if key in profile:
            result[key] = profile[key]
    # Detach the snapshot from mutable caller-owned dictionaries.
    return json.loads(json.dumps(result))


def preflight_deployment(profile: dict) -> dict:
    """Validate environment without creating directories, scanning mods, or sending keys.

    This is a snapshot, not a file-handle audit or a guarantee of future writes.
    The real publication repeats the session gate and checks actual filesystem IO.
    """
    started = time.perf_counter()
    config = _configuration(profile)
    game, target_dir, backup, index = (Path(config[key]) for key in
                                      ("gameRoot", "deployDirectory", "backupRoot", "indexPath"))
    require_file(game / "Koikatu.exe", label="configured game executable")
    mods = game / "mods"
    if not mods.is_dir():
        raise FileNotFoundError(f"Missing configured game mods directory: {mods}")
    if not is_within(target_dir, mods):
        raise ValueError("deployDirectory must remain inside gameRoot/mods")
    if is_within(backup, mods) or is_within(mods, backup) or not path_on_same_volume(backup, mods):
        raise ValueError("backupRoot must be disjoint from mods and on the same volume")
    if is_within(index, mods) or is_within(index, backup):
        raise ValueError("indexPath must be outside mods and the backup directory")
    for directory in (target_dir, backup, index.parent):
        _writable_ancestor(directory)
    index_state = "NEW_INDEX_PREPARED_AT_DEPLOYMENT"
    if index.exists():
        if not index.is_file() or not os.access(index, os.W_OK):
            raise ValueError("indexPath is not an accessible file")
        with sqlite3.connect(index.as_uri() + "?mode=ro", uri=True) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row != ("2",):
                raise ValueError("Unsupported zipmod index schema")
        index_state = "EXISTING_INDEX_SCHEMA_VALIDATED_READ_ONLY"
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(game / "BepInEx/config/com.bepis.bepinex.sideloader.cfg", encoding="utf-8-sig")
    if cfg.get("General", "Additional mods directory", fallback="").strip():
        raise ValueError("Additional mods directory is not included in this deployment index")
    session = native_session(game)
    if session is not None and hot_preflight(config) != session:
        raise RuntimeError("Game session changed during deployment preflight")
    return {"schema": "kkchara.candidate-deploy-preflight.v1",
            "status": "PASS_CANDIDATE_DEPLOYMENT_ENVIRONMENT_V001",
            "mode": "HOT_RELOAD" if session else "CLOSED_GAME",
            "configuration": config, "session": session, "indexState": index_state,
            "processInspection": "WINDOWS_CIM", "fileHandleInspectionPerformed": False,
            "writeAccessCheck": "EXISTING_PARENT_ACCESS_ONLY",
            "seconds": time.perf_counter() - started}


def _built_package(package: dict, expected_guid: str) -> tuple[Path, dict]:
    source = require_file(Path(package["path"]), sha256=package["sha256"], label="completed zipmod")
    pin = package["buildReceipt"]
    receipt = read_json(require_file(Path(pin["path"]), sha256=pin["sha256"], label="successful build receipt"))
    built = receipt.get("package", {})
    if (receipt.get("schema") != "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1"
            or receipt.get("status") != BUILD_TERMINAL
            or built.get("status") != PACKAGE_TERMINAL
            or str(built.get("sha256", "")).upper() != str(package["sha256"]).upper()
            or not built.get("path") or Path(built["path"]).resolve() != source
            or str(receipt.get("identity", {}).get("guid", "")).casefold() != expected_guid.casefold()):
        raise ValueError("Package path/hash/GUID does not match a successful complete builder receipt")
    if source.suffix.casefold() not in {".zip", ".zipmod"}:
        raise ValueError("Candidate must be a zipmod archive")
    return source, receipt


@contextmanager
def _deployment_lock(index: Path):
    # Share the existing hot-iteration lock so two candidate publishers cannot
    # both resolve the same old archives and race the replacement transaction.
    lock = index.with_suffix(".hot-iteration.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("x") as stream:
        identity = os.fstat(stream.fileno())
        try:
            yield
        finally:
            current = lock.stat() if lock.exists() else None
            stream.close()
            if current and (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino):
                lock.unlink()


def deploy_candidate(profile: dict, package: dict, evidence: Path, *,
                     session: dict | None = None, preflight: dict | None = None) -> dict:
    """Install a package pin plus ``buildReceipt`` pin to a fresh filename.

    ``preflight`` may be the snapshot made before building.  ``session`` is an
    optional expected hot session.  A state change invalidates either snapshot.
    Reload feedback failures preserve the installed archive and return its
    explicit disk-deployed state; failures before publication raise after saving
    the failure receipt.  Neither outcome proves game visuals.
    """
    started = time.perf_counter()
    evidence = evidence.resolve()
    config = _configuration(profile)
    mods = Path(config["gameRoot"]) / "mods"
    if evidence.exists():
        raise FileExistsError(f"New deployment evidence already exists: {evidence}")
    if is_within(evidence, mods):
        raise ValueError("Deployment evidence must remain outside mods")
    result = {"schema": "kkchara.candidate-deploy-result.v1", "status": "RUNNING",
              "startedUtc": datetime.now(timezone.utc).isoformat(), "deployed": False,
              "diskDeployed": False, "reloadReported": False, "gameVisibleProven": False,
              "visualProven": False, "productionAuthority": False, "sourceRemoved": False,
              "stageSeconds": {}}
    try:
        phase = time.perf_counter()
        source, receipt = _built_package(package, config["expectedGuid"])
        result["source"] = {"path": str(source), "sha256": str(package["sha256"]).upper()}
        result["buildReceipt"] = package["buildReceipt"]
        result["makerRows"] = receipt["package"].get("makerRows", [])
        target_name = config.get("targetName", source.name)
        if (not isinstance(target_name, str) or Path(target_name).name != target_name
                or Path(target_name).suffix.casefold() not in {".zip", ".zipmod"}):
            raise ValueError("targetName must be one safe zipmod filename")
        target = (Path(config["deployDirectory"]) / target_name).resolve()
        if target.exists():
            raise FileExistsError(f"Deployment requires a new filename: {target}")
        if is_within(source, mods):
            raise ValueError("Source package must remain outside mods")
        result["stageSeconds"]["sourceAndReceipt"] = time.perf_counter() - phase
        with _deployment_lock(Path(config["indexPath"])):
            phase = time.perf_counter()
            current = preflight_deployment(config)
            if preflight is not None and any(preflight.get(key) != current[key]
                                             for key in ("configuration", "mode", "session")):
                raise RuntimeError("Deployment profile or game session changed since preflight")
            if session is not None and current["session"] != session:
                raise RuntimeError("Game session differs from the requested session")
            result["preflight"] = current
            result["stageSeconds"]["environment"] = time.perf_counter() - phase
            phase = time.perf_counter()
            index = ZipmodIndex(Path(config["indexPath"]))
            result["index"] = sync_index(index, mods)
            candidate = index.inspect_archive(source)
            closed_game = current["mode"] == "CLOSED_GAME"
            result["identityPolicy"] = ("CLOSED_GAME_SAME_GUID_REPLACEMENT" if closed_game
                                        else "HOT_RELOAD_UNCHANGED_RUNTIME_IDENTITIES")
            old = replacement_paths(index, candidate, mods, config["expectedGuid"], closed_game=closed_game)
            if old and config["allowSameGuidReplacement"] is not True:
                raise ValueError("Existing same-GUID archives require allowSameGuidReplacement=true")
            result["stageSeconds"]["indexAndIdentity"] = time.perf_counter() - phase

            def regate():
                if native_session(Path(config["gameRoot"])) != current["session"]:
                    raise RuntimeError("Game session changed before disk publication")
                result["publicationIndex"] = sync_index(index, mods)
                if replacement_paths(index, candidate, mods, config["expectedGuid"], closed_game=closed_game) != old:
                    raise RuntimeError("Installed archive identities changed before publication")

            phase = time.perf_counter()
            backup = Path(config["backupRoot"]) / (evidence.stem + "-" + os.urandom(6).hex())
            result["diskDeployment"] = replace_archives(
                source, target, old, backup, mods, package["sha256"], regate)
            result.update(deployed=True, diskDeployed=True, status="DISK_DEPLOYED_VISUAL_UNPROVEN")
            result["stageSeconds"]["diskDeployment"] = time.perf_counter() - phase
            if current["mode"] == "HOT_RELOAD":
                phase = time.perf_counter()
                try:
                    log = Path(config["gameRoot"]) / "BepInEx/LogOutput.log"
                    offset = log.stat().st_size
                    result["trigger"] = send_reload(Path(config["gameRoot"]), current["session"])
                    result["reload"] = wait_reload(log, offset, config.get("hotReloadTimeoutSeconds", 45))
                    result.update(reloadReported=True, status=result["reload"]["status"])
                except Exception as exc:
                    result.update(status="DISK_DEPLOYED_RELOAD_PENDING_VISUAL_UNPROVEN", reloadError=str(exc))
                result["stageSeconds"]["reload"] = time.perf_counter() - phase
            phase = time.perf_counter()
            result["postDeployIndex"] = sync_index(index, mods)
            result["stageSeconds"]["postDeployIndex"] = time.perf_counter() - phase
    except Exception as exc:
        result.update(error=str(exc), status=("DISK_DEPLOYED_POSTCHECK_FAILED_VISUAL_UNPROVEN"
                      if result["diskDeployed"] else "FAILED_CANDIDATE_DEPLOYMENT_NOT_INSTALLED"))
        raise
    finally:
        result["totalSeconds"] = time.perf_counter() - started
        result["finishedUtc"] = datetime.now(timezone.utc).isoformat()
        atomic_json_new(evidence, result)
    return result
