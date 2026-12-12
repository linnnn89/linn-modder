from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Iterable

from .util import is_within, path_on_same_volume, sha256_file, deployment_directory


DEFAULT_BLOCKED = {
    "koikatu.exe", "koikatuvr.exe", "charastudio.exe", "unity.exe", "unityhub.exe",
    "sb3utility.exe", "sb3utilitygui.exe", "sb3utilityscript.exe", "kkmanager.exe", "blender.exe",
}


def process_gate(game_root: Path, blocked: Iterable[str] = DEFAULT_BLOCKED) -> list[dict[str, str | int]]:
    try:
        import psutil
    except ImportError as exc:  # pragma: no cover - production environment includes psutil
        raise RuntimeError("psutil is required for the process gate") from exc
    blocked_names = {str(value).casefold() for value in blocked}
    game_root = game_root.resolve()
    hits: list[dict[str, str | int]] = []
    try:
        iterator = iter(psutil.process_iter(("pid", "name", "exe")))
    except psutil.NoSuchProcess:
        return hits
    except (psutil.AccessDenied, OSError) as exc:
        raise RuntimeError("Deployment process inspection is inaccessible; gate is closed") from exc
    while True:
        try:
            process = next(iterator)
        except StopIteration:
            break
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, OSError) as exc:
            raise RuntimeError("Deployment process inspection is inaccessible; gate is closed") from exc
        try:
            info = process.info
            if not isinstance(info, dict):
                raise RuntimeError("Deployment process identity is unknown; gate is closed")
            name_value = info.get("name")
            exe_value = info.get("exe")
            if not isinstance(name_value, str) or not name_value.strip():
                raise RuntimeError("Deployment process name is unknown; gate is closed")
            if not isinstance(exe_value, str) or not exe_value.strip():
                raise RuntimeError("Deployment process executable is unknown; gate is closed")
            name_text = name_value.strip()
            name = name_text.casefold()
            exe = Path(exe_value).resolve()
            in_game = is_within(exe, game_root)
            if name in blocked_names or in_game:
                hits.append({"pid": int(info["pid"]), "name": name_text, "exe": str(exe)})
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, OSError) as exc:
            raise RuntimeError("Deployment process inspection is inaccessible; gate is closed") from exc
    return hits


def atomic_deploy_new(
    *, source: Path, target_directory: Path, game_root: Path, blocked: Iterable[str] = DEFAULT_BLOCKED,
    remove_source: bool = True, target_name: str | None = None,
) -> dict[str, object]:
    source = source.resolve()
    target_directory = deployment_directory(game_root, target_directory)
    game_root = game_root.resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    mods_root = (game_root / "mods").resolve()
    if not is_within(target_directory, mods_root):
        raise ValueError("Deployment target must remain inside gameRoot/mods")
    if not path_on_same_volume(source, target_directory):
        raise ValueError("Deployment staging and source must be on the same volume")
    hits = process_gate(game_root, blocked)
    if hits:
        raise RuntimeError(f"Deployment process gate is closed: {hits}")
    target_directory.mkdir(parents=True, exist_ok=True)
    final_name = source.name if target_name is None else str(target_name)
    if not final_name or Path(final_name).name != final_name:
        raise ValueError("Deployment target_name must be one safe filename")
    target = target_directory / final_name
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite deployed zipmod: {target}")
    staging = target_directory / (source.name + ".deploying-" + os.urandom(6).hex())
    source_hash = sha256_file(source)
    source_bytes = source.stat().st_size
    target_published = False
    staging_identity: tuple[int, int] | None = None
    try:
        with source.open("rb") as reader, staging.open("xb") as writer:
            shutil.copyfileobj(reader, writer, 1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
        staging_stat = staging.stat()
        staging_identity = (int(staging_stat.st_dev), int(staging_stat.st_ino))
        if sha256_file(staging) != source_hash:
            raise RuntimeError("Deployment staging hash differs from the final zipmod")
        hits = process_gate(game_root, blocked)
        if hits:
            raise RuntimeError(f"Deployment process gate closed before atomic rename: {hits}")
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite deployed zipmod: {target}")
        os.rename(staging, target)
        target_published = True
        if sha256_file(target) != source_hash:
            raise RuntimeError("Deployed zipmod hash differs after atomic rename")
        if remove_source:
            source.unlink()
    except Exception:
        # A rename can complete and still report an acknowledgement failure.
        # In that ambiguous case the staging name is gone.  Remove the target
        # only when its bytes prove it is ours; preserve any pre-existing or
        # concurrently substituted foreign file.
        if not staging.exists() and target.is_file() and staging_identity is not None:
            try:
                target_stat = target.stat()
                target_identity = (int(target_stat.st_dev), int(target_stat.st_ino))
                if target_identity == staging_identity and sha256_file(target) == source_hash:
                    target.unlink()
            except Exception:
                # Preserve the original operation failure while leaving the
                # candidate/claims fail-closed for outer recovery.
                pass
        raise
    finally:
        if staging.exists():
            staging.unlink()
    return {
        "status": "PASS_FAST_PIPELINE_ATOMIC_DEPLOY_V001",
        "target": str(target),
        "sha256": source_hash,
        "bytes": source_bytes,
        "sourceRemoved": remove_source,
        "processGateHits": [],
    }
