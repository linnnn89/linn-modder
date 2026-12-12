#!/usr/bin/env python3
"""Verify local prerequisites and configured paths for OpenKK-AI-Port."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_PYTHON_MODULES = ("numpy", "PIL", "jsonschema")
OPTIONAL_PYTHON_MODULES = ("scipy",)

ENV_OVERRIDES = {
    "openkkRoot": "OPENKK_ROOT",
    "authorTag": "OPENKK_AUTHOR_TAG",
    "kkGameRoot": "KK_GAME_ROOT",
    "blenderExe": "BLENDER_EXE",
    "sb3ugsDir": "SB3UGS_DIR",
    "unity56Exe": "UNITY56_EXE",
    "unity56ProjectDir": "UNITY56_PROJECT_DIR",
}


def load_config(config_path: Path | None) -> dict:
    data: dict = {}
    if config_path and config_path.is_file():
        data = json.loads(config_path.read_text(encoding="utf-8-sig"))
    elif (REPO_ROOT / "kkport.config.json").is_file():
        data = json.loads((REPO_ROOT / "kkport.config.json").read_text(encoding="utf-8-sig"))
    for key, env_name in ENV_OVERRIDES.items():
        env_val = os.environ.get(env_name)
        if env_val:
            data[key] = env_val
    return data


def check_path(label: str, raw: str | None, *, expect_dir: bool = False, required: bool = True) -> tuple[bool, str]:
    if not raw:
        tag = "MISSING" if required else "OPTIONAL (unset)"
        return (not required), f"[{tag}] {label}: not configured"
    path = Path(raw).expanduser()
    exists = path.is_dir() if expect_dir else path.is_file()
    if exists:
        return True, f"[OK] {label}: {path}"
    tag = "MISSING" if required else "OPTIONAL (not found)"
    return (not required), f"[{tag}] {label}: {path}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Python dependencies, Blender, SB3UGS, Unity 5.6.2f1, and Koikatsu (KK) prerequisites."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to kkport.config.json (defaults to ./kkport.config.json if present, with env var overrides).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any required external tool or game path is missing.",
    )
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    print(f"OpenKK-AI-Port root: {REPO_ROOT}")
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    print(f"Author tag: {cfg.get('authorTag', 'openkk')}")
    print()

    missing_required = 0

    print("=== Python Packages ===")
    for mod in REQUIRED_PYTHON_MODULES:
        ok = importlib.util.find_spec(mod) is not None
        print(f"  [{'OK' if ok else 'MISSING'}] {mod}")
        if not ok:
            missing_required += 1
    for mod in OPTIONAL_PYTHON_MODULES:
        ok = importlib.util.find_spec(mod) is not None
        print(f"  [{'OK' if ok else 'OPTIONAL'}] {mod}")

    print("\n=== Core Tools & Game Root ===")
    checks = [
        ("KK_GAME_ROOT (Koikatsu folder)", cfg.get("kkGameRoot"), True, True),
        ("BLENDER_EXE", cfg.get("blenderExe"), False, True),
        ("SB3UGS_DIR", cfg.get("sb3ugsDir"), True, True),
        ("UNITY56_EXE (Unity 5.6.2f1)", cfg.get("unity56Exe"), False, False),
        ("UNITY56_PROJECT_DIR (KMT workspace)", cfg.get("unity56ProjectDir"), True, False),
    ]
    for label, val, is_dir, req in checks:
        ok, line = check_path(label, val, expect_dir=is_dir, required=req)
        print("  " + line)
        if not ok:
            missing_required += 1

    dotnet = shutil.which("dotnet")
    print(f"  [{'OK' if dotnet else 'OPTIONAL'}] dotnet CLI: {dotnet or 'not found on PATH'}")

    kk_root = cfg.get("kkGameRoot")
    if kk_root and Path(kk_root).is_dir():
        root_p = Path(kk_root)
        print("\n=== Koikatsu (KK) Plugin Presence ===")
        for label, rel in (
            ("Koikatu.exe", "Koikatu.exe"),
            ("BepInEx.dll", "BepInEx/core/BepInEx.dll"),
            ("KKAPI.dll", "BepInEx/plugins/KKAPI.dll"),
            ("KKABMX.dll", "BepInEx/plugins/KKABMX.dll"),
            ("KK_MaterialEditor.dll", "BepInEx/plugins/KK_Plugins/KK_MaterialEditor.dll"),
        ):
            ok, line = check_path(label, str(root_p / rel), expect_dir=False, required=False)
            print("  " + line)

    assets = cfg.get("assets") if isinstance(cfg.get("assets"), dict) else {}
    if assets:
        print("\n=== Optional User-Supplied Reference Assets ===")
        for key, val in assets.items():
            _, line = check_path(key, val, expect_dir=False, required=False)
            print("  " + line)

    print()
    if missing_required == 0:
        print("Environment check complete: all required prerequisites are present.")
        return 0
    print(f"Environment check finished with {missing_required} missing required item(s).")
    if args.strict:
        return 1
    print("Tip: Copy kkport.config.example.json to kkport.config.json and configure local paths.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
