"""Versioned, non-overwriting main-texture conversion using the supplied CMD LUT."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from PIL import Image


SCHEMA = "kkchara.main-texture-lut-conversion.v1"
DEFAULT_CONVERTER = Path(__file__).resolve().parents[1] / "KKCharaheadmod" / "PS_to_KK_Color.cmd"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def pin(path: Path) -> dict:
    return {"path": str(path.resolve()), "sha256": sha256(path)}


def primary_textures(material_parameters: Path) -> dict:
    """Select only main textures referenced by materials, preserving ID order."""
    document = json.loads(material_parameters.read_text(encoding="utf-8-sig"))
    if document.get("schema") == SCHEMA or "conversionApplied" in document:
        raise ValueError("A converted manifest must not be converted again")
    materials, textures = document.get("materials"), document.get("textures")
    if not isinstance(materials, list) or not materials or not isinstance(textures, dict):
        raise ValueError("Expected material parameters with materials[] and textures{}")
    selected = {}
    for material in materials:
        texture_id = material.get("textureId")
        if not isinstance(texture_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", texture_id):
            raise ValueError("Each material requires a safe textureId")
        if texture_id in selected:
            continue
        texture = textures.get(texture_id)
        if not isinstance(texture, dict):
            raise ValueError("Missing texture descriptor: " + texture_id)
        if "convertedPath" in texture or texture.get("conversionApplied"):
            raise ValueError("Already converted texture: " + texture_id)
        if str(texture.get("role", "")).startswith("INVENTORY_ONLY"):
            raise ValueError("Inventory-only texture cannot be a main texture: " + texture_id)
        source = Path(texture["path"]).resolve()
        expected = texture.get("sha256", "")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9A-Fa-f]{64}", expected):
            raise ValueError("Source SHA256 is required: " + texture_id)
        if sha256(source) != expected.upper():
            raise ValueError("Source SHA256 differs: " + texture_id)
        selected[texture_id] = {**texture, "path": str(source), "sha256": expected.upper()}
    return selected


def convert_material_parameters(material_parameters: str | Path, output_dir: str | Path,
                                *, ffmpeg: str | Path | None = None,
                                converter: str | Path | None = None) -> dict:
    """Run the authorized RGB LUT, prove dimensions/alpha, return saved manifest.

    Existing output directories are refused, including failed/partial runs.
    Source images and the original CMD, PowerShell and cube files are never edited.
    """
    started = time.perf_counter()
    parameters_path = Path(material_parameters).resolve()
    output = Path(output_dir).resolve()
    if output.exists():
        raise FileExistsError("Refusing to overwrite or reuse output directory: " + str(output))
    selected = primary_textures(parameters_path)
    converter_path = Path(converter or DEFAULT_CONVERTER).resolve()
    ps1 = converter_path.with_suffix(".ps1")
    cube = converter_path.with_suffix(".cube")
    ffmpeg_path = Path(ffmpeg or shutil.which("ffmpeg.exe") or shutil.which("ffmpeg") or "")
    if not ffmpeg_path.is_file():
        raise FileNotFoundError("A local FFmpeg executable is required; pass --ffmpeg")
    ffmpeg_path = ffmpeg_path.resolve()
    authorities = {"converter": pin(converter_path), "converterPowerShell": pin(ps1),
                   "cube": pin(cube), "ffmpeg": pin(ffmpeg_path),
                   "materialParameters": pin(parameters_path)}
    output.mkdir(parents=True, exist_ok=False)
    environment = dict(os.environ)
    environment["KK_HEADMOD_FFMPEG"] = str(ffmpeg_path)
    rows = {}
    for texture_id, texture in selected.items():
        texture_started = time.perf_counter()
        source = Path(texture["path"])
        destination = output / (texture_id + "_PS_to_KK.png")
        with Image.open(source) as original:
            dimensions = original.size
            original_alpha = original.convert("RGBA").getchannel("A").tobytes()
        command = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(converter_path),
                   str(source), str(destination)]
        result = subprocess.run(command, env=environment, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=60,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log = output / (texture_id + ".conversion.log")
        with log.open("x", encoding="utf-8") as stream:
            stream.write(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(f"Converter failed for {texture_id}; see {log}")
        if sha256(source) != texture["sha256"]:
            raise RuntimeError("Converter changed source image: " + texture_id)
        with Image.open(destination) as converted:
            if converted.size != dimensions:
                raise ValueError("Converted dimensions differ: " + texture_id)
            if converted.mode != "RGBA":
                raise ValueError("Converter must produce RGBA PNG: " + texture_id)
            converted_alpha = converted.getchannel("A").tobytes()
        if converted_alpha != original_alpha:
            raise ValueError("Converted alpha differs pixel-by-pixel: " + texture_id)
        rows[texture_id] = {
            "sourcePath": str(source), "sourceSha256": texture["sha256"],
            "convertedPath": str(destination), "sha256": sha256(destination),
            "width": dimensions[0], "height": dimensions[1],
            "alphaExactlyPreserved": True, "alphaChangedPixelCount": 0,
            "uvScale": texture.get("uvScale", [1, 1]), "uvOffset": texture.get("uvOffset", [0, 0]),
            "flipV": texture.get("flipV", False), "colorSpace": texture.get("colorSpace"),
            "sourceRole": texture.get("role"), "conversionApplied": "PS_TO_KK_LUT_ONCE",
            "command": command, "logPath": str(log),
            "seconds": round(time.perf_counter() - texture_started, 6),
        }
    manifest = {
        "schema": SCHEMA, "status": "PASS_MAIN_TEXTURE_LUT_CONVERSION_V001",
        "conversionApplied": "PS_TO_KK_LUT_ONCE",
        "createdAtUtc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        **authorities, "textures": rows, "textureCount": len(rows),
        "sourceImagesModified": False, "runtimeRequestsSent": False,
        "seconds": round(time.perf_counter() - started, 6),
        "manifestPath": str(output / "conversion-manifest-v001.json"),
    }
    with Path(manifest["manifestPath"]).open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--material-parameters", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path)
    args = parser.parse_args(argv)
    manifest = convert_material_parameters(args.material_parameters, args.output_dir, ffmpeg=args.ffmpeg)
    print(json.dumps({key: manifest[key] for key in ("status", "textureCount", "seconds", "manifestPath")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
