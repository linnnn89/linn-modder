"""Read-only replay of retained candidate diagnostics; never build or publish."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Any

from .sb3_plan_v001 import (
    TERMINAL_MARKER,
    _expected_allowed_warnings,
    _expected_stage_terminal,
    _expected_unity_diagnostics,
    _validate_stage_report,
    validate_sb3_log,
)
from .util import read_json


def _issue(issues: list[dict[str, Any]], code: str, path: Path, message: str, **details: Any) -> None:
    issues.append({"code": code, "path": str(path), "message": message, **details})


def _report_location(raw: str, root: Path) -> tuple[Path, str] | None:
    # Retention moves reports out of the removed scratch tree. Resolve only the
    # owned relative suffix; never read an arbitrary original script path.
    parts = PureWindowsPath(raw).parts
    lowered = [part.casefold() for part in parts]
    for index in range(len(parts) - 2):
        if lowered[index:index + 2] == ["reports", "exact"]:
            return root.joinpath(*parts[index:]), "ExactMaterial"
        if lowered[index] == "p4" and lowered[index + 2] == "reports":
            return root.joinpath(*parts[index:]), "P4/P4.2"
    return None


def _read_text(path: Path, issues: list[dict[str, Any]]) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig", errors="strict")
    except (OSError, UnicodeError) as exc:
        _issue(issues, "ARTIFACT_UNREADABLE", path, str(exc))
        return None


def _sb3_diagnostics(
    path: Path, output: str, allowed: Counter[str], script: str,
    returncode: int | None, issues: list[dict[str, Any]],
) -> dict[str, Any]:
    lines = [line.strip().strip('"') for line in output.splitlines() if line.strip()]
    first_lines: dict[str, int] = {}
    for number, line in enumerate(output.splitlines(), 1):
        first_lines.setdefault(line.strip().strip('"'), number)
    counts = Counter(lines)
    if returncode not in (None, 0):
        _issue(issues, "SB3_EXIT", path, f"SB3 exited with code {returncode}")
    if counts[TERMINAL_MARKER] != 1:
        _issue(issues, "SB3_TERMINAL", path, "SB3 terminal count is not one", actual=counts[TERMINAL_MARKER])
    for line, limit in allowed.items():
        if counts[line] > limit:
            _issue(issues, "SB3_DIAGNOSTIC_COUNT", path, line, actual=counts[line], maximum=limit)
    # Load-failure rows require the strict stateful template/hydrate/Exact group
    # validator below. All other unclassified diagnostics are collected at once.
    controlled_load = re.compile(r"^Failed to load MonoBehaviour \d+ PathID=-?\d+ : .+$")
    diagnostic = re.compile(r"\b(?:warning|exception|failed|error|fatal)\b", re.IGNORECASE)
    for line, count in counts.items():
        if line in allowed or line.startswith("PASS_") or controlled_load.fullmatch(line):
            continue
        if diagnostic.search(line):
            _issue(issues, "SB3_UNCLASSIFIED_DIAGNOSTIC", path, line, count=count,
                   lineNumber=first_lines[line])
    groups = [
        {"slot": match.group(1), "uniquePathCount": int(match.group(2)), "occurrencesPerPath": int(match.group(3))}
        for match in re.finditer(
            r'Log\("FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=(\d{3}) expectedUnique=(\d+) expectedMultiplicity=(\d+)"\)',
            script,
        )
    ]
    hydrate_count = sum(line.strip().startswith("PrehydrateAccessoryMonoBehavioursV004(") for line in script.splitlines())
    try:
        result = validate_sb3_log(output, returncode or 0, allowed, hydrate_count, groups)
    except RuntimeError as exc:
        message = str(exc)
        # Avoid repeating the first lexical/count diagnostic as an extra error.
        if not any(row["path"] == str(path) and row["message"] in message for row in issues):
            _issue(issues, "SB3_CLOSURE", path, message)
        result = {"strictLogValidation": "FAILED"}
    return {**result, "returncode": returncode, "returncodeEvidenceAvailable": returncode is not None}


def _unity_diagnostics(path: Path, output: str, allowed: Counter[str], issues: list[dict[str, Any]]) -> dict[str, Any]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    first_lines: dict[str, int] = {}
    for number, line in enumerate(output.splitlines(), 1):
        first_lines.setdefault(line.strip(), number)
    counts = Counter(lines)
    terminal = "PASS_FAST_PIPELINE_UNITY_BATCH_V001"
    if counts[terminal] != 1:
        _issue(issues, "UNITY_TERMINAL", path, "Unity terminal count is not one", actual=counts[terminal])
    diagnostic = re.compile(
        r"\b(?:warning|warnings|error|errors|failed|failure|fatal)\b|"
        r"\b[A-Za-z_][A-Za-z0-9_.]*Exception\b", re.IGNORECASE,
    )
    for line, count in counts.items():
        if line in allowed:
            if count > allowed[line]:
                _issue(issues, "UNITY_DIAGNOSTIC_COUNT", path, line, actual=count, maximum=allowed[line])
        elif diagnostic.search(line):
            _issue(issues, "UNITY_UNCLASSIFIED_DIAGNOSTIC", path, line, count=count,
                   lineNumber=first_lines[line])
    return {"terminalCount": counts[terminal], "classifiedDiagnosticCounts": {line: counts[line] for line in allowed if counts[line]}}


def replay_candidate_evidence(
    evidence_root: Path, *, document: dict[str, Any] | None = None,
    sb3_returncode: int | None = None,
) -> dict[str, Any]:
    """Collect independent failures in all retained logs and P4/Exact reports.

    The job supplies only explicit diagnostic allowlists; observed lines never
    create new permissions. This diagnostic result cannot authorize package reuse.
    """
    root = Path(evidence_root).resolve()
    issues: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    document = document or {}
    p4_documents: dict[str, dict[str, Any]] = {}
    retained_jobs = sorted((root / "p4-jobs").glob("*.json"))
    if retained_jobs:
        for path in retained_jobs:
            try:
                p4_documents[path.stem] = read_json(path)
            except (OSError, ValueError) as exc:
                _issue(issues, "P4_DIAGNOSTIC_AUTHORITY", path, str(exc))
    else:
        for slot in document.get("slots", []):
            try:
                p4_documents[slot["id"]] = read_json(Path(slot["p4JobSeed"]["path"]))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                _issue(issues, "P4_DIAGNOSTIC_AUTHORITY", root, f"{slot.get('id')}: {exc}")
    script_path = root / "sb3" / "resident-fast-pipeline-v001.sb3.txt"
    script = _read_text(script_path, issues) or ""
    report_paths: dict[Path, str] = {}
    finalized_primitives: set[str] = set()
    for line in script.splitlines():
        if line.startswith("FinalizeExactMaterialCopyEvidenceV003("):
            match = re.search(r'primitiveReportPath=("(?:[^"\\]|\\.)*")', line)
            if match is not None:
                finalized_primitives.add(json.loads(match.group(1)))
    for match in re.finditer(r'(?:reportTsv|reportPath|reportJson)=("(?:[^"\\]|\\.)*")', script):
        raw_path = json.loads(match.group(1))
        # The primitive copy result is consumed by the registered -copy-finalize
        # report. It is not a standalone terminal report in the resident plan.
        if raw_path in finalized_primitives:
            continue
        location = _report_location(raw_path, root)
        if location is not None:
            report_paths[location[0]] = location[1]
    # Include unexpected retained reports too; a missing terminal registration is
    # useful even if an older generator omitted that report from its plan.
    for pattern, stage in (("p4/*/reports/*.tsv", "P4/P4.2"), ("reports/exact/**/*.tsv", "ExactMaterial")):
        for path in root.glob(pattern):
            report_paths[path] = stage
    legacy_p4_gap = (
        (root / "failure-diagnostics-manifest-v001.json").is_file()
        and not (root / "p4").is_dir()
    )
    if legacy_p4_gap and any(stage == "P4/P4.2" for stage in report_paths.values()):
        _issue(issues, "P4_REPORTS_NOT_RETAINED", root,
               "This legacy failure capture omitted p4/<slot>/reports; report contents cannot be replayed",
               reportCount=sum(stage == "P4/P4.2" for stage in report_paths.values()))
    for path, stage in sorted(report_paths.items()):
        before = len(issues)
        expected = None
        try:
            expected = _expected_stage_terminal(path, stage)
        except RuntimeError as exc:
            _issue(issues, "REPORT_UNREGISTERED", path, str(exc))
        if not path.is_file():
            if not (legacy_p4_gap and stage == "P4/P4.2"):
                _issue(issues, "REPORT_MISSING", path, f"Missing planned {stage} report")
        else:
            try:
                _validate_stage_report(path, stage, expected)
            except (RuntimeError, OSError, UnicodeError) as exc:
                _issue(issues, "REPORT_CLOSURE", path, str(exc))
        status = "UNAVAILABLE" if not path.is_file() and legacy_p4_gap and stage == "P4/P4.2" else (
            "OK" if len(issues) == before else "FAILED"
        )
        checks.append({"path": str(path), "stage": stage, "status": status})
    for filename, stage in (("resident-sb3-v001.log", "SB3"), ("unity-batch-v001.log", "Unity")):
        path = root / "logs" / filename
        before = len(issues)
        output = _read_text(path, issues)
        result: dict[str, Any] = {}
        if output is not None:
            if stage == "SB3":
                result = _sb3_diagnostics(path, output, _expected_allowed_warnings(p4_documents), script, sb3_returncode, issues)
            else:
                result = _unity_diagnostics(path, output, _expected_unity_diagnostics(document), issues)
        checks.append({"path": str(path), "stage": stage, "status": "OK" if len(issues) == before else "FAILED", "details": result})
    counts = Counter(row["code"] for row in issues)
    return {
        "schema": "kkchara.fast-pipeline.candidate-diagnostic-replay.v1",
        "status": "DIAGNOSTIC_ISSUES_FOUND" if issues else "NO_DIAGNOSTIC_ISSUES_FOUND",
        "evidenceRoot": str(root),
        "readOnly": True, "packageReusable": False, "published": False, "deployed": False,
        "compactSummary": {"checkedArtifactCount": len(checks), "reportCount": len(report_paths), "issueCount": len(issues), "issuesByCode": dict(counts)},
        "issues": issues, "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_root", type=Path)
    parser.add_argument("--job", type=Path, help="Original job for exact diagnostic allowlists")
    parser.add_argument("--sb3-returncode", type=int)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args(argv)
    result = replay_candidate_evidence(args.evidence_root, document=read_json(args.job) if args.job else None,
                                       sb3_returncode=args.sb3_returncode)
    print(json.dumps({key: value for key, value in result.items() if key != "checks"} if args.compact else result,
                     ensure_ascii=False, indent=2))
    return 1 if result["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
