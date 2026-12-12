#!/usr/bin/env python3
"""Strict automated open-source hygiene & compilation gate for OpenKK-AI-Port."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import py_compile
import re
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_EXTENSIONS = {
    ".dll",
    ".exe",
    ".unity3d",
    ".zipmod",
    ".fbx",
    ".pmx",
    ".blend",
    ".blend1",
    ".cube",
    ".docx",
    ".7z",
    ".zip",
    ".mp4",
    ".png",
    ".jpg",
    ".jpeg",
    ".dds",
}

FORBIDDEN_DECOMPILED_PATTERNS = (
    re.compile(r"AssignedAnotherWeights", re.IGNORECASE),
    re.compile(r"ModBoneImplantor-current", re.IGNORECASE),
    re.compile(r"SB3UtilityPortable\d*Decompiled", re.IGNORECASE),
)

LOCAL_PATH_PATTERNS = (
    re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+(?!<)", re.IGNORECASE),
    re.compile(r"[A-Za-z]:[\\/]+project[\\/]+", re.IGNORECASE),
    re.compile(r"[A-Za-z]:[\\/]+Galgames[\\/]*", re.IGNORECASE),
    re.compile(r"[A-Za-z]:[\\/]+BaiduNetdiskDownload", re.IGNORECASE),
    re.compile(r"(?<![A-Za-z])F:[\\/]+h[\\/]+", re.IGNORECASE),
    re.compile(r"KKChara[\\/]+(?:artifacts|projects|Standard|toolchain|backups)[\\/]+", re.IGNORECASE),
)

TEXT_EXTENSIONS = {
    ".py",
    ".cs",
    ".csproj",
    ".ps1",
    ".cmd",
    ".bat",
    ".sh",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".tsv",
    ".csv",
    ".xml",
    ".html",
    ".template",
    ".gitignore",
    "",
}

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache"}


def load_extra_terms(extra_file: Path | None) -> list[str]:
    terms: list[str] = []
    source = extra_file
    if source is None and os.environ.get("OPENKK_HYGIENE_BLOCKLIST"):
        source = Path(os.environ["OPENKK_HYGIENE_BLOCKLIST"])
    if source and source.is_file():
        for raw in source.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                terms.append(line)
    return terms


def is_text_candidate(path: Path) -> bool:
    if path.name in {"LICENSE", ".gitignore"}:
        return True
    return path.suffix.lower() in TEXT_EXTENSIONS


def audit_repo(root: Path, extra_terms: list[str]) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    stats = {
        "files_scanned": 0,
        "py_compiled": 0,
        "json_parsed": 0,
        "binary_violations": 0,
        "path_violations": 0,
        "decompiled_violations": 0,
        "extra_term_violations": 0,
    }
    self_path = Path(__file__).resolve()

    with tempfile.TemporaryDirectory(prefix="openkk-pycompile-") as tmpdir:
        tmp_pyc = Path(tmpdir) / "check.pyc"
        for path in sorted(root.rglob("*")):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if path.is_dir():
                continue
            stats["files_scanned"] += 1
            rel = path.relative_to(root).as_posix()
            ext = path.suffix.lower()

            if ext in FORBIDDEN_EXTENSIONS:
                stats["binary_violations"] += 1
                errors.append(f"[BINARY] Forbidden extension '{ext}': {rel}")
                continue

            for rx in FORBIDDEN_DECOMPILED_PATTERNS:
                if rx.search(rel):
                    stats["decompiled_violations"] += 1
                    errors.append(f"[DECOMPILED_PATH] Forbidden path '{rel}' matches {rx.pattern}")

            for term in extra_terms:
                if term.casefold() in rel.casefold():
                    stats["extra_term_violations"] += 1
                    errors.append(f"[BLOCKLIST_PATH] Path '{rel}' contains forbidden term '{term}'")

            if ext == ".py":
                try:
                    py_compile.compile(str(path), cfile=str(tmp_pyc), doraise=True)
                    stats["py_compiled"] += 1
                except py_compile.PyCompileError as exc:
                    errors.append(f"[PY_COMPILE] {rel}: {exc.msg}")

            if ext == ".json":
                try:
                    json.loads(path.read_text(encoding="utf-8-sig"))
                    stats["json_parsed"] += 1
                except Exception as exc:
                    errors.append(f"[JSON_PARSE] {rel}: {exc}")

            if not is_text_candidate(path):
                continue

            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                text = path.read_text(encoding="utf-8", errors="replace")

            skip_self_patterns = path.resolve() == self_path
            lines = text.splitlines()
            for line_no, line in enumerate(lines, 1):
                if not skip_self_patterns:
                    for rx in FORBIDDEN_DECOMPILED_PATTERNS:
                        if rx.search(line):
                            stats["decompiled_violations"] += 1
                            errors.append(f"[DECOMPILED] {rel}:{line_no} matches {rx.pattern}")
                    for rx in LOCAL_PATH_PATTERNS:
                        if rx.search(line):
                            stats["path_violations"] += 1
                            errors.append(f"[LOCAL_PATH] {rel}:{line_no} matches {rx.pattern}: {line.strip()[:120]}")
                    for term in extra_terms:
                        if term.casefold() in line.casefold():
                            stats["extra_term_violations"] += 1
                            errors.append(f"[BLOCKLIST] {rel}:{line_no} contains '{term}': {line.strip()[:120]}")

    return errors, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit OpenKK-AI-Port for binary assets, local path leaks, decompiled files, and syntax errors."
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root to audit.")
    parser.add_argument(
        "--extra-terms-file",
        type=Path,
        default=None,
        help="Optional external newline-delimited blocklist file (one case-insensitive substring per line).",
    )
    parser.add_argument("--max-report", type=int, default=80, help="Maximum error lines to print.")
    args = parser.parse_args(argv)

    extra_terms = load_extra_terms(args.extra_terms_file)
    errors, stats = audit_repo(args.root.resolve(), extra_terms)

    print(
        f"Scanned {stats['files_scanned']} files | py_compile={stats['py_compiled']} | json_ok={stats['json_parsed']} "
        f"| extra_terms={len(extra_terms)}"
    )
    if not errors:
        print("HYGIENE_AUDIT_PASS: 0 errors, 0 warnings.")
        return 0

    print(f"HYGIENE_AUDIT_FAIL: {len(errors)} violation(s) found:")
    for item in errors[: args.max_report]:
        print("  " + item)
    if len(errors) > args.max_report:
        print(f"  ... and {len(errors) - args.max_report} more violation(s).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
