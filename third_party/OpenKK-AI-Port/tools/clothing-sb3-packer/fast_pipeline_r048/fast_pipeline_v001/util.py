from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Iterable


HEX64 = re.compile(r"[0-9A-F]{64}")


def deployment_directory(game_root: Path, requested: str | Path | None = None) -> Path:
    """All current builders publish under the user's openkk mods namespace."""
    root = (Path(game_root).resolve() / "mods" / "openkk").resolve()
    target = Path(requested).resolve() if requested is not None else root
    if target != root and root not in target.parents:
        raise ValueError("Deployment target must remain inside gameRoot/mods/openkk; update the deployment job")
    return target


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest().upper()


def require_file(path: Path, *, sha256: str | None = None, label: str = "file") -> Path:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Missing {label}: {path}")
    if sha256 is not None:
        expected = str(sha256).upper()
        if not HEX64.fullmatch(expected) or sha256_file(path) != expected:
            raise ValueError(f"Pinned {label} is missing or changed: {path}")
    return path


def atomic_write_new(path: Path, payload: bytes) -> None:
    """Write and fsync a new file without ever replacing an existing path."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp-" + os.urandom(8).hex())
    try:
        with temp.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite: {path}")
        os.rename(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def atomic_json_new(path: Path, value: Any) -> None:
    atomic_write_new(path, json_bytes(value))


def path_on_same_volume(path: Path, authority: Path) -> bool:
    return path.resolve().drive.casefold() == authority.resolve().drive.casefold()


def same_volume_temp(parent: Path, prefix: str) -> Path:
    parent = parent.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    result = Path(tempfile.mkdtemp(prefix=prefix, dir=str(parent))).resolve()
    if not path_on_same_volume(result, parent):
        raise RuntimeError("Temporary workspace is not on the requested volume")
    return result


def is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def normalized_zip_path(value: str) -> str:
    result = value.replace("\\", "/").strip("/")
    if not result or result.startswith(".") or "//" in result or any(part in {"", ".", ".."} for part in result.split("/")):
        raise ValueError(f"Unsafe zip path: {value!r}")
    return result


def unique(values: Iterable[str], label: str) -> list[str]:
    result = list(values)
    folded = [value.casefold() for value in result]
    if len(folded) != len(set(folded)):
        raise ValueError(f"Duplicate {label} values are forbidden")
    return result


def run_process_bounded(
    command: list[str], *, cwd: Path | None, timeout_seconds: float,
) -> tuple[int, bytes]:
    """Run one external stage with a hard deadline and terminate its process tree."""
    if timeout_seconds <= 0:
        raise TimeoutError("External stage has no remaining pipeline time budget")
    process = subprocess.Popen(
        command,
        cwd=str(cwd) if cwd is not None else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        output, _ = process.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        tree_termination_attempted = False
        try:
            import psutil

            parent = psutil.Process(process.pid)
            children = parent.children(recursive=True)
            for child in reversed(children):
                try:
                    child.terminate()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            try:
                parent.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
            _gone, alive = psutil.wait_procs([*children, parent], timeout=2.0)
            for item in alive:
                try:
                    item.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            tree_termination_attempted = True
        except Exception:
            # The production host is Windows and may use a bare system Python
            # without psutil.  taskkill /T is the native fail-safe that closes
            # the full descendant tree instead of only the direct child.
            if os.name == "nt":
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=5.0,
                        check=False,
                    )
                    tree_termination_attempted = True
                except (OSError, subprocess.TimeoutExpired):
                    pass
        if not tree_termination_attempted:
            try:
                process.kill()
            except OSError:
                pass
        try:
            output, _ = process.communicate(timeout=5.0)
        except subprocess.TimeoutExpired:
            try:
                process.kill()
            except OSError:
                pass
            output, _ = process.communicate()
        raise TimeoutError(
            f"External stage exceeded its {timeout_seconds:.3f}s remaining pipeline budget"
        ) from exc
    return int(process.returncode), output
