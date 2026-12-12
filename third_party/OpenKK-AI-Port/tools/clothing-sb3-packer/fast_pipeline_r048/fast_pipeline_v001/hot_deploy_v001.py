"""Same-GUID replacement with recoverable backups outside Sideloader's scan root."""
from __future__ import annotations

import os
import re
import shutil
import time
from dataclasses import asdict
from pathlib import Path

from zipmod_index import FullReindexRequired, ZipmodIndex
from .util import atomic_json_new, is_within, path_on_same_volume, require_file, sha256_file
from .windows_hot_reload_v001 import game_session, preflight, send_reload


def sync_index(index: ZipmodIndex, root: Path) -> dict:
    started = time.perf_counter()
    try:
        result = index.sync(root)
        mode = "USN_INCREMENTAL"
    except FullReindexRequired:
        result = index.full_reindex(root)
        mode = "FULL_REINDEX_STALE_OR_MISSING_CHECKPOINT"
    return {"mode": mode, "seconds": time.perf_counter() - started, "result": asdict(result)}


def replacement_paths(index: ZipmodIndex, candidate, mods: Path, expected_guid: str, *,
                      closed_game: bool = False) -> list[Path]:
    if (candidate.guid or "").casefold() != expected_guid.casefold():
        raise ValueError("Candidate does not have the profile's authorized GUID")
    rows = index.query(guid=expected_guid)
    paths = [Path(row["path"]).resolve() for row in rows]
    if any(not is_within(path, mods) or path.suffix.lower() not in {".zip", ".zipmod"} for path in paths):
        raise ValueError("Replacement target escaped the indexed mods directory")
    authorized = {str(path).casefold() for path in paths}
    conflicts = index.conflicts(candidate)
    if any(row["source"] != "archive" or str(Path(row["path"]).resolve()).casefold() not in authorized
           for row in conflicts):
        raise ValueError("Foreign GUID/list/bundle/name conflict: hot replacement refused")
    maker = {(str(row.category), row.list_id) for row in candidate.maker_entries}
    bundles = {(row.bundle_name.casefold(), row.asset_name.casefold()) for row in candidate.bundle_assets}
    for path in paths:
        old = index.inspect_archive(path)
        if (old.guid or "").casefold() != expected_guid.casefold():
            raise ValueError("Replacement archive no longer has the authorized GUID")
        if not closed_game and (
                {(str(row.category), row.list_id) for row in old.maker_entries} != maker
                or {(row.bundle_name.casefold(), row.asset_name.casefold()) for row in old.bundle_assets} != bundles):
            raise ValueError("Hot iteration requires unchanged GUID, Maker IDs and bundle identities")
    return paths


def replace_archives(source: Path, target: Path, old_paths: list[Path], backup: Path,
                     mods: Path, expected_sha: str, regate) -> dict:
    source, target, backup, mods = (path.resolve() for path in (source, target, backup, mods))
    if (not is_within(target, mods) or target == mods or is_within(backup, mods)
            or not path_on_same_volume(backup, mods) or is_within(source, mods)):
        raise ValueError("Hot deployment requires a new mods target and same-volume backup OUTSIDE mods")
    if target.exists() or backup.exists():
        raise FileExistsError("New deployment target/transaction backup must not already exist")
    require_file(source, sha256=expected_sha)
    if len(set(old_paths)) != len(old_paths) or any(not is_within(p, mods) or p == mods for p in old_paths):
        raise ValueError("Invalid explicit replacement targets")
    backup.mkdir(parents=True, exist_ok=False)
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_name(target.name + ".staging-" + os.urandom(8).hex())
    records = [{"original": str(p), "backup": str(backup / p.resolve().relative_to(mods)),
                "sha256": sha256_file(p)} for p in old_paths]
    transaction = {"source": str(source), "target": str(target), "sha256": expected_sha, "backups": records}
    atomic_json_new(backup / "transaction.json", transaction)
    moved = []
    published = False
    try:
        with source.open("rb") as src, stage.open("xb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        require_file(stage, sha256=expected_sha)
        regate()
        for row in records:
            original, saved = Path(row["original"]), Path(row["backup"])
            require_file(original, sha256=row["sha256"])
            saved.parent.mkdir(parents=True, exist_ok=True)
            original.rename(saved)
            moved.append(row)
        if target.exists():
            raise FileExistsError(target)
        stage.rename(target)
        published = True
        require_file(target, sha256=expected_sha)
    except Exception:
        if published:
            target.rename(backup / ("failed-new-" + target.name))
        for row in reversed(moved):
            original, saved = Path(row["original"]), Path(row["backup"])
            if original.exists():
                raise RuntimeError(f"Rollback blocked by an externally recreated path: {original}")
            saved.rename(original)
        raise
    finally:
        if stage.exists():
            stage.unlink()
    atomic_json_new(backup / "disk-deployed.json", transaction)
    return transaction


SUMMARY = re.compile(r"Zipmod hot reload: added (\d+), updated (\d+), removed (\d+), failed (\d+) in (\d+)ms\.([^\r\n]*)")
LIVE = re.compile(r"Selective live asset refresh: (\d+) characters, (\d+) Studio items, (\d+) refresh failures")
RESTORE_FAILURES = (
    "Could not start MaterialEditor state reapply", "MaterialEditor state reapply failed",
    "ShaderSwapper could not restore", "DynamicBoneEditor could not restore",
    "Dynamic bones could not be reinitialized", "Could not leave MaterialEditor-safe asset refresh mode",
)


def parse_reload(text: str) -> dict | None:
    matches = list(SUMMARY.finditer(text))
    if not matches:
        return None
    match = matches[-1]
    value = dict(zip(("added", "updated", "removed", "failed", "registryMilliseconds"),
                     map(int, match.groups()[:5])))
    live = LIVE.search(match.group(6))
    value.update(refreshedCharacters=int(live[1]) if live else 0,
                 refreshedStudioItems=int(live[2]) if live else 0,
                 refreshFailures=int(live[3]) if live else 0,
                 logSummary=match.group(0), gameVisibleProven=False, asyncMaterialRestoreProven=False)
    value["restoreWarnings"] = [line for line in text[match.end():].splitlines()
                                if "Sideloader]" in line and any(message in line for message in RESTORE_FAILURES)]
    if value["restoreWarnings"]:
        value["status"] = "RELOADED_WITH_MATERIAL_OR_DYNAMICS_RESTORE_FAILURE"
    elif value["failed"] or value["refreshFailures"]:
        value["status"] = "RELOAD_REPORTED_FAILURE"
    elif value["added"] + value["updated"] == 0:
        value["status"] = "RELOAD_DID_NOT_LOAD_NEW_OR_UPDATED_ARCHIVE"
    elif value["refreshedCharacters"]:
        value["status"] = "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION"
    else:
        value["status"] = "REGISTRY_RELOADED_SELECT_TARGET_IN_MAKER"
    return value


def wait_reload(log: Path, offset: int, timeout: float) -> dict:
    started = time.perf_counter()
    summary_at = None
    while time.perf_counter() - started < timeout:
        with log.open("rb") as stream:
            if log.stat().st_size < offset:
                raise RuntimeError("Game log reset during hot reload")
            stream.seek(offset)
            fresh = stream.read().decode("utf-8", errors="replace")
        result = parse_reload(fresh)
        if result:
            if summary_at is None:
                summary_at = time.perf_counter()
            # The summary precedes the asynchronous MaterialEditor coroutine.
            # Observe immediate restore errors, without pretending this proves
            # completion of all asynchronous work or visual correctness.
            if time.perf_counter() - summary_at >= 2:
                result["feedbackWaitSeconds"] = time.perf_counter() - started
                result["postSummaryObservationSeconds"] = time.perf_counter() - summary_at
                return result
        if any(message in fresh for message in ("Zipmod hot reload aborted", "Zipmod hot reload failed while committing")):
            raise RuntimeError("Sideloader reported hot reload failure: " + fresh[-3000:])
        time.sleep(0.2)
    if summary_at is not None:
        result["feedbackWaitSeconds"] = time.perf_counter() - started
        result["postSummaryObservationSeconds"] = time.perf_counter() - summary_at
        return result
    raise TimeoutError("No new Sideloader reload summary; disk deployment is preserved, visual state UNPROVEN")


def deploy_and_reload(profile: dict, package: dict, evidence: Path, session: dict) -> dict:
    started = time.perf_counter()
    game = Path(profile["gameRoot"]).resolve()
    mods = game / "mods"
    result = {"schema": "kkchara.hot-deploy-result.v1", "status": "RUNNING", "gameVisibleProven": False}
    try:
        if profile.get("allowSameGuidReplacement") is not True:
            raise ValueError("Explicit same-GUID replacement authorization required")
        if preflight(profile) != session:
            raise RuntimeError("Game session changed since iteration preflight")
        index = ZipmodIndex(Path(profile["indexPath"]))
        result["index"] = sync_index(index, mods)
        source = require_file(Path(package["path"]), sha256=package["sha256"])
        old = replacement_paths(index, index.inspect_archive(source), mods, profile["expectedGuid"])
        from .util import deployment_directory
        target = deployment_directory(game, profile.get("deployDirectory")) / source.name
        if not is_within(target, mods):
            raise ValueError("Deployment target must remain inside the indexed mods root")
        def regate():
            if game_session(game) != session:
                raise RuntimeError("Game session changed before disk replacement")
        phase = time.perf_counter()
        if old == [target] and target.is_file() and sha256_file(target) == package["sha256"]:
            result["diskDeployment"] = {"status": "ALREADY_DEPLOYED_IDENTICAL_RETRY_RELOAD_ONLY",
                "target": str(target), "sha256": package["sha256"], "backups": []}
        else:
            result["diskDeployment"] = replace_archives(source, target, old,
                Path(profile["backupRoot"]) / evidence.parent.name, mods, package["sha256"], regate)
        result["diskDeploymentSeconds"] = time.perf_counter() - phase
        result["deployed"] = True
        phase = time.perf_counter()
        log = game / "BepInEx/LogOutput.log"
        offset = log.stat().st_size
        result["trigger"] = send_reload(game, session)
        result["reload"] = wait_reload(log, offset, profile.get("hotReloadTimeoutSeconds", 45))
        result["reloadSeconds"] = time.perf_counter() - phase
        result["status"] = result["reload"]["status"]
        result["postDeployIndex"] = sync_index(index, mods)
    except Exception as exc:
        result.update(status="HOT_DEPLOY_FAILED_OR_AWAITING_MANUAL_RELOAD", error=str(exc))
        raise
    finally:
        result["totalSeconds"] = time.perf_counter() - started
        atomic_json_new(evidence, result)
    return result
