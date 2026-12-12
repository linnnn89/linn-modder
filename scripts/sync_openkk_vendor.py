#!/usr/bin/env python3
"""Vendor the pinned OpenKK-AI-Port snapshot into third_party/OpenKK-AI-Port.

    python scripts/sync_openkk_vendor.py          # download, verify, replace
    python scripts/sync_openkk_vendor.py --check  # verify the local snapshot only

The upstream archive is addressed by commit and its SHA-256 is pinned, so a
changed archive fails loudly instead of silently vendoring different code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = "zhenyan-ops/OpenKK-AI-Port"
COMMIT = "a26bb8292ccccc32b5646f68a8a6c6317b9d1ec1"
COMMIT_DATE = "2026-12-09"
TARBALL_SHA256 = "31b8980f6274d15ea5b58f6f8674831a84a01211e21847af0737224b9e5a915d"
FILE_COUNT = 726
DEST = Path(__file__).resolve().parents[1] / "third_party" / "OpenKK-AI-Port"
URL = f"https://codeload.github.com/{REPO}/tar.gz/{COMMIT}"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_state() -> tuple[int, str]:
    manifest = DEST / "UPSTREAM.json"
    data = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
    files = 0 if not DEST.is_dir() else sum(1 for p in DEST.rglob("*") if p.is_file())
    return files - (1 if manifest.is_file() else 0), str(data.get("commit", ""))


def download(target: Path) -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "linn-modder-vendor-sync"})
    with urllib.request.urlopen(request, timeout=120) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out)


def extract(archive: Path, staging: Path) -> int:
    root = staging.resolve()
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            parts = Path(member.name).parts
            if len(parts) < 2:
                continue
            member.name = str(Path(*parts[1:]))
            if member.issym() or member.islnk() or not (root / member.name).resolve().is_relative_to(root):
                raise SystemExit(f"unsafe archive member: {member.name}")
            # The data filter exists since 3.11.4; older runtimes keep the checks above.
            tar.extract(member, staging, **({"filter": "data"} if sys.version_info >= (3, 11, 4) else {}))
    return sum(1 for p in staging.rglob("*") if p.is_file())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only verify the local snapshot")
    args = parser.parse_args(argv)

    if args.check:
        files, commit = local_state()
        ok = files == FILE_COUNT and commit == COMMIT
        print(f"{'OK' if ok else 'FAIL'}: files={files} commit={commit or 'missing'}")
        return 0 if ok else 1

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "openkk.tar.gz"
        print(f"downloading {URL}")
        download(archive)
        actual = digest(archive)
        if actual != TARBALL_SHA256:
            raise SystemExit(f"tarball checksum mismatch: {actual} != {TARBALL_SHA256}")
        staging = Path(tmp) / "stage"
        staging.mkdir()
        count = extract(archive, staging)
        if count != FILE_COUNT:
            raise SystemExit(f"unexpected file count: {count} != {FILE_COUNT}")
        if DEST.exists():
            shutil.rmtree(DEST)
        DEST.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging), str(DEST))

    manifest = {
        "source": f"https://github.com/{REPO}",
        "commit": COMMIT,
        "commit_date": COMMIT_DATE,
        "license": "GPL-3.0",
        "tarball_sha256": TARBALL_SHA256,
        "file_count": FILE_COUNT,
        "synced_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "managed_by": "scripts/sync_openkk_vendor.py",
    }
    (DEST / "UPSTREAM.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"vendored {REPO}@{COMMIT[:7]} -> {DEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
