from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path
from typing import Any

from .util import normalized_zip_path, sha256_file


def _extract_pinned_member(
    archive: zipfile.ZipFile, *, member: str, target: Path, expected_sha256: str,
    expected_bytes: int,
) -> dict[str, Any]:
    safe_member = normalized_zip_path(member)
    matches = [info for info in archive.infolist() if info.filename == safe_member]
    if len(matches) != 1:
        raise RuntimeError(f"Reusable zip member is missing or duplicated: {safe_member}")
    info = matches[0]
    if info.is_dir() or info.file_size != expected_bytes:
        raise RuntimeError(f"Reusable zip member byte authority changed: {safe_member}")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    written = 0
    with archive.open(info, "r") as source, target.open("xb") as destination:
        while True:
            block = source.read(1024 * 1024)
            if not block:
                break
            destination.write(block)
            digest.update(block)
            written += len(block)
    actual = digest.hexdigest().upper()
    if written != expected_bytes or actual != expected_sha256.upper():
        raise RuntimeError(f"Reusable zip member hash/size authority changed: {safe_member}")
    return {"path": str(target), "sha256": actual, "bytes": written}


def prepare_slot_construction_slice(
    *, document: dict[str, Any], temp_root: Path,
) -> dict[str, Any]:
    selection = document["_slotSelection"]
    changed = list(selection["changedSlots"])
    reused = list(selection["reusedSlots"])
    if not reused:
        return {
            "mode": "ALL_SLOTS_FRESH",
            "changedSlots": changed,
            "reusedSlots": [],
            "bundles": {},
            "sidecars": {},
            "authority": None,
        }

    base = selection["baseReceiptDocument"]
    package = Path(selection["basePackage"]["path"]).resolve()
    if sha256_file(package) != selection["basePackage"]["sha256"]:
        raise RuntimeError("Reusable base zipmod changed after job validation")
    final_rows = base["sb3"]["finalBundles"]
    bundles: dict[str, Path] = {}
    sidecars: dict[str, dict[str, Path]] = {}
    extracted: dict[str, Any] = {}
    with zipfile.ZipFile(package, "r") as archive:
        for slot_id in reused:
            row = final_rows[slot_id]
            target = temp_root / "reused-slots" / row["zipEntry"]
            extracted[slot_id] = _extract_pinned_member(
                archive,
                member=row["zipEntry"],
                target=target,
                expected_sha256=str(row["sha256"]),
                expected_bytes=int(row["bytes"]),
            )
            bundles[slot_id] = target
            slot_sidecars: dict[str, Path] = {}
            extracted_sidecars: list[dict[str, Any]] = []
            for sidecar in row.get("sidecars", []):
                kind = str(sidecar.get("kind", ""))
                if kind not in {"resS", "resource"} or kind in slot_sidecars:
                    raise RuntimeError(f"Reusable sidecar contract is invalid: {slot_id}/{kind}")
                sidecar_target = temp_root / "reused-slots" / str(sidecar["zipEntry"])
                sidecar_pin = _extract_pinned_member(
                    archive,
                    member=str(sidecar["zipEntry"]),
                    target=sidecar_target,
                    expected_sha256=str(sidecar["sha256"]),
                    expected_bytes=int(sidecar["bytes"]),
                )
                slot_sidecars[kind] = sidecar_target
                extracted_sidecars.append({"kind": kind, **sidecar_pin})
            sidecars[slot_id] = slot_sidecars
            extracted[slot_id]["sidecars"] = extracted_sidecars
    return {
        "mode": selection["mode"],
        "changedSlots": changed,
        "reusedSlots": reused,
        "bundles": bundles,
        "sidecars": sidecars,
        "authority": {
            "baseReceipt": selection["baseReceipt"],
            "baseJob": selection["baseJob"],
            "basePackage": selection["basePackage"],
            "extracted": extracted,
        },
    }
