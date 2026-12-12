from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any


def find_blender(explicit: str | Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    command = shutil.which("blender")
    if command:
        candidates.append(Path(command))
    candidates.extend(
        sorted(
            Path(r"C:\Program Files\Blender Foundation").glob("Blender */blender.exe"),
            reverse=True,
        )
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError("Blender executable was not found")


def inspect_blend(
    blend_file: str | Path,
    output: str | Path,
    *,
    blender: str | Path | None = None,
    export_dir: str | Path | None = None,
    include_hidden: bool = False,
) -> dict[str, Any]:
    source = Path(blend_file).resolve()
    destination = Path(output).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)

    script = Path(__file__).resolve().parents[2] / "blender" / "inspect_scene.py"
    command = [
        str(find_blender(blender)),
        "--background",
        "--disable-autoexec",
        str(source),
        "--python-exit-code",
        "2",
        "--python",
        str(script),
        "--",
        "--output",
        str(destination),
    ]
    if export_dir is not None:
        command.extend(["--export-dir", str(Path(export_dir).resolve())])
    if include_hidden:
        command.append("--include-hidden")

    destination.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8", env=env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"Blender inspection failed with exit code {completed.returncode}\n"
            f"stdout:\n{completed.stdout[-4000:]}\n"
            f"stderr:\n{completed.stderr[-4000:]}"
        )
    with destination.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def render_blend_reference(
    blend_file: str | Path,
    output_dir: str | Path,
    *,
    objects: list[str],
    prefix: str,
    resolution: int = 768,
    blender: str | Path | None = None,
) -> dict[str, Any]:
    source = Path(blend_file).resolve()
    destination = Path(output_dir).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not objects or any(not name for name in objects):
        raise ValueError("at least one mesh object name is required")
    if not prefix:
        raise ValueError("render prefix must not be empty")
    if resolution < 128 or resolution > 4096:
        raise ValueError("resolution must be in [128, 4096]")

    script = Path(__file__).resolve().parents[2] / "blender" / "render_reference.py"
    command = [
        str(find_blender(blender)),
        "--background",
        "--disable-autoexec",
        str(source),
        "--python-exit-code",
        "2",
        "--python",
        str(script),
        "--",
        "--output-dir",
        str(destination),
        "--objects",
        *objects,
        "--prefix",
        prefix,
        "--resolution",
        str(resolution),
        "--up-axis",
        "z",
        "--front-axis",
        "y",
        "--front-sign",
        "-1",
    ]
    destination.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8", env=env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"Blender reference render failed with exit code {completed.returncode}\n"
            f"stdout:\n{completed.stdout[-4000:]}\n"
            f"stderr:\n{completed.stderr[-4000:]}"
        )
    outputs = [destination / f"{prefix}-{view}.png" for view in ("front", "profile", "three-quarter")]
    missing = [str(path) for path in outputs if not path.is_file()]
    if missing:
        raise RuntimeError(f"Blender did not produce expected reference renders: {missing}")
    return {
        "source": str(source),
        "objects": objects,
        "outputs": [str(path) for path in outputs],
        "resolution": resolution,
    }


def render_mesh_reference(
    mesh_file: str | Path,
    output_dir: str | Path,
    *,
    prefix: str,
    up_axis: str,
    front_axis: str,
    front_sign: int,
    resolution: int = 768,
    blender: str | Path | None = None,
) -> dict[str, Any]:
    source = Path(mesh_file).resolve()
    destination = Path(output_dir).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if source.suffix.lower() != ".obj":
        raise ValueError("mesh reference rendering currently supports OBJ files")
    if not prefix:
        raise ValueError("render prefix must not be empty")
    if resolution < 128 or resolution > 4096:
        raise ValueError("resolution must be in [128, 4096]")

    script = Path(__file__).resolve().parents[2] / "blender" / "render_reference.py"
    command = [
        str(find_blender(blender)),
        "--background",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "2",
        "--python",
        str(script),
        "--",
        "--output-dir",
        str(destination),
        "--mesh",
        str(source),
        "--prefix",
        prefix,
        "--resolution",
        str(resolution),
        "--up-axis",
        up_axis,
        "--front-axis",
        front_axis,
        "--front-sign",
        str(front_sign),
    ]
    destination.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    completed = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8", env=env)
    if completed.returncode != 0:
        raise RuntimeError(
            f"Blender mesh reference render failed with exit code {completed.returncode}\n"
            f"stdout:\n{completed.stdout[-4000:]}\n"
            f"stderr:\n{completed.stderr[-4000:]}"
        )
    outputs = [destination / f"{prefix}-{view}.png" for view in ("front", "profile", "three-quarter")]
    missing = [str(path) for path in outputs if not path.is_file()]
    if missing:
        raise RuntimeError(f"Blender did not produce expected mesh renders: {missing}")
    return {
        "source": str(source),
        "outputs": [str(path) for path in outputs],
        "resolution": resolution,
        "up_axis": up_axis,
        "front_axis": front_axis,
        "front_sign": front_sign,
    }
