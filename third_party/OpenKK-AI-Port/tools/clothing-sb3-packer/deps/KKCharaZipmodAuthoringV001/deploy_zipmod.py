from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from build_zipmod import load_json, pin, require, scan_installed, sha256


DEFAULT_BLOCKED = [
    "Koikatu.exe", "KoikatuVR.exe", "CharaStudio.exe", "Unity.exe", "UnityHub.exe",
    "SB3Utility.exe", "SB3UtilityGUI.exe", "SB3UtilityScript.exe", "KKManager.exe",
]


def process_gate(game_root: Path, blocked: list[str]) -> list[dict]:
    root = str(game_root.resolve()).replace("'", "''")
    names = ",".join("'" + value.replace("'", "''") + "'" for value in blocked)
    command = (
        f"$root='{root}'; $blocked=@({names}); "
        "$rows=@(Get-CimInstance Win32_Process | Where-Object { "
        "($blocked -contains $_.Name) -or "
        "($_.ExecutablePath -and $_.ExecutablePath.StartsWith($root,[System.StringComparison]::OrdinalIgnoreCase)) "
        "} | Select-Object ProcessId,Name,ExecutablePath); $rows | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if not result.stdout.strip():
        return []
    parsed = json.loads(result.stdout)
    return parsed if isinstance(parsed, list) else [parsed]


def deploy(config_path: Path) -> dict:
    config = load_json(config_path)
    package_spec = config["package"]
    deployment = config["deployment"]
    zipmod = Path(package_spec["output"])
    package_evidence = Path(package_spec["evidence"])
    mods_root = Path(package_spec["modsRoot"])
    game_root = Path(deployment["gameRoot"])
    target_directory = Path(deployment["targetDirectory"])
    deployment_evidence = Path(deployment["evidence"])
    require(zipmod.is_file(), f"Package is missing: {zipmod}")
    require(package_evidence.is_file(), f"Package evidence is missing: {package_evidence}")
    require(not deployment_evidence.exists(), f"Refusing to overwrite deployment evidence: {deployment_evidence}")
    evidence = load_json(package_evidence)
    require(evidence.get("status") == "PASS_READY_FOR_PROCESS_GATED_DEPLOYMENT", "Package evidence gate is closed")
    require(evidence.get("zipmod", {}).get("sha256") == sha256(zipmod), "Package/evidence hash mismatch")
    require(evidence.get("cardFiles") == 0 and evidence.get("headmodFiles") == 0, "Card/Headmod boundary changed")

    resolved_mods = mods_root.resolve()
    resolved_target = target_directory.resolve()
    require(resolved_mods == resolved_target or resolved_mods in resolved_target.parents, "Deployment target escaped mods root")
    require(resolved_target.is_dir(), f"Deployment target is missing: {resolved_target}")
    destination = resolved_target / zipmod.name
    temporary = resolved_target / (zipmod.name + ".deploying.tmp")
    require(not destination.exists(), f"Refusing to overwrite installed package: {destination}")
    require(not temporary.exists(), f"Stale deployment temporary exists: {temporary}")

    with zipfile.ZipFile(zipmod) as archive:
        require(archive.testzip() is None, "Package CRC failed immediately before deployment")
        archive_paths = {str(PurePosixPath(name)) for name in archive.namelist() if name.casefold() != "manifest.xml"}
    maker_rows = evidence.get("makerRows", [])
    list_pairs = {(int(row["category"]), int(row["id"])) for row in maker_rows}
    normal = config.get("normalStructureSample", {})
    collision = scan_installed(
        mods_root=mods_root,
        guid=str(config["manifest"]["guid"]),
        list_pairs=list_pairs,
        expected_entries=archive_paths,
        sample_category=int(normal.get("category", 105)),
        sample_count=int(normal.get("count", 3)),
        sample_seed=int(normal.get("seed", 5010)),
        sample_exclusions=tuple(normal.get("excludeTokens", [])),
    )
    require(not collision["guidHits"], f"GUID collision before deployment: {collision['guidHits']}")
    require(not collision["listIdHits"], f"Category/list ID collision before deployment: {collision['listIdHits']}")
    require(not collision["entryHits"], f"Archive path collision before deployment: {collision['entryHits']}")
    if not bool(package_spec.get("allowUnreadableInstalledZipmods", False)):
        require(not collision["unreadableZipmods"], "Unreadable installed zipmods make deployment scan incomplete")

    blocked = list(deployment.get("blockedProcesses", DEFAULT_BLOCKED))
    first_gate = process_gate(game_root, blocked)
    require(not first_gate, f"Deployment process gate is closed: {first_gate}")
    expected_hash = sha256(zipmod)
    second_gate: list[dict] = []
    try:
        with zipmod.open("rb") as source, temporary.open("xb") as target:
            shutil.copyfileobj(source, target, length=1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        require(sha256(temporary) == expected_hash, "Temporary deployment copy hash mismatch")
        second_gate = process_gate(game_root, blocked)
        require(not second_gate, f"A blocked process started during deployment: {second_gate}")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    require(sha256(destination) == expected_hash, "Installed package hash mismatch")
    with zipfile.ZipFile(destination) as archive:
        require(archive.testzip() is None, "Installed package CRC failed")
    final_gate = process_gate(game_root, blocked)
    require(not final_gate, f"A blocked process started immediately after deployment: {final_gate}")

    result = {
        "schema": "kkchara.zipmod-local-deployment.v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "status": "ZIP_INSTALLED_AWAITING_CLEAN_SESSION_SIDELOADER_AND_RUNTIME_PROOF",
        "config": pin(config_path),
        "package": pin(zipmod),
        "packageEvidence": pin(package_evidence),
        "destination": pin(destination),
        "deploymentTarget": str(resolved_target),
        "deploymentMethod": "new filename; exclusive temporary copy; fsync; second process gate; atomic os.replace; SHA-256 verify",
        "overwroteExistingFile": False,
        "collisionScanImmediatelyBeforeDeployment": collision,
        "processGateBeforeCopy": first_gate,
        "processGateBeforeAtomicRename": second_gate,
        "processGateAfterInstall": final_gate,
        "makerRows": maker_rows,
        "cardFilesModified": 0,
        "headmodFilesModified": 0,
        "gameWasLaunchedByDeployment": False,
        "sideloaderResolved": False,
        "runtimeProven": False,
        "visualAccepted": False,
        "rollback": "Close the game, then remove only this newly installed zipmod filename. No previous package was overwritten.",
    }
    deployment_evidence.parent.mkdir(parents=True, exist_ok=True)
    deployment_evidence.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": result["status"], "destination": pin(destination), "evidence": pin(deployment_evidence), "makerRows": maker_rows}


def main() -> None:
    parser = argparse.ArgumentParser(description="Atomically deploy one audited zipmod after process and collision gates.")
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        result = deploy(args.config.resolve())
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
