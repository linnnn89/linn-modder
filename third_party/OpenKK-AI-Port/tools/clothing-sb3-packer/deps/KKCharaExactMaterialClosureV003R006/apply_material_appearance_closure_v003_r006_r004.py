from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

PREDECESSOR_RUNNER_NAME = "apply_material_appearance_closure_v003_r006_r003.py"
PREDECESSOR_RUNNER_SHA256 = "141B1C06117D48E041A653E488EF46C05FDAE6AECA8CC2C8ECBE6F619A5B475B"
CULL_AUDIT_PLUGIN_NAME = "KKLiveMaterialAppearanceClosureV003R006R007.dll"
CULL_AUDIT_PLUGIN_SHA256 = "B75F6961B409E08576130CF9AA463B2E992B59984A900F4849AB6FAE42862E79"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R004"
OLD_METHOD = "AuditAppearanceMaterialSemanticPlanV003"
NEW_METHOD = "AuditAppearanceMaterialSemanticPlanV003R006R007"
OLD_STATUS = "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003"
NEW_STATUS = "PASS_KKLIVE_APPEARANCE_SOURCE_AUDIT_V003_R006_R007"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _load_predecessor():
    path = Path(__file__).resolve().with_name(PREDECESSOR_RUNNER_NAME)
    if not path.is_file() or _sha256(path) != PREDECESSOR_RUNNER_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R003 predecessor is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_r004_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006R003 predecessor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_predecessor = _load_predecessor()
_base = _predecessor._base
_predecessor_validate_job = _predecessor.validate_job
_predecessor_build_scripts = _base._build_scripts


def _cull_audit_plugin() -> Path:
    path = Path(__file__).resolve().with_name(CULL_AUDIT_PLUGIN_NAME)
    if not path.is_file() or _sha256(path) != CULL_AUDIT_PLUGIN_SHA256:
        raise RuntimeError("ExactMaterial R006 R007 Cull-audit plugin is missing or changed")
    return path


def _replace_report_path(text: str, old: Path, new: Path) -> str:
    old_escaped = str(old).replace("\\", "\\\\").replace('"', '\\"')
    new_escaped = str(new).replace("\\", "\\\\").replace('"', '\\"')
    if text.count(old_escaped) != 1:
        raise RuntimeError("Cull-audit report path is not unique in the generated stage")
    return text.replace(old_escaped, new_escaped)


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    scripts = _predecessor_build_scripts(audit, plans)
    plugin = _cull_audit_plugin()
    plugin_load = f"LoadPlugin({_base._quote(plugin)})"
    patched_calls = 0
    patched_reports = 0
    for stage in scripts:
        text = stage["text"]
        call_count = text.count(OLD_METHOD + "(")
        if call_count == 0:
            continue
        if NEW_METHOD in text:
            raise RuntimeError("ExactMaterial Cull-audit stage already contains the R007 method")
        appearance_load = f"LoadPlugin({_base._quote(audit['appearancePlugin'])})"
        if text.count(appearance_load) != 1 or plugin_load in text:
            raise RuntimeError("ExactMaterial source-audit plugin load shape drifted")
        text = text.replace(appearance_load, appearance_load + "\n" + plugin_load)
        text = text.replace(OLD_METHOD + "(", NEW_METHOD + "(")

        reports: list[tuple[Path, str]] = []
        stage_report_count = 0
        for report, status in stage["reports"]:
            report = Path(report)
            if status == OLD_STATUS:
                if report.suffix.lower() != ".tsv":
                    raise RuntimeError("Cull-audit report filename shape drifted")
                new_report = report.with_name(report.stem + "-r006-r007.tsv")
                text = _replace_report_path(text, report, new_report)
                reports.append((new_report, NEW_STATUS))
                stage_report_count += 1
            else:
                reports.append((report, status))
        if stage_report_count != call_count:
            raise RuntimeError(
                "Cull-audit method/report count drifted in one generated stage: "
                f"calls={call_count} reports={stage_report_count}"
            )
        stage["reports"] = reports
        stage["text"] = text
        patched_calls += call_count
        patched_reports += stage_report_count

    expected = len(audit["sources"])
    if patched_calls != expected or patched_reports != expected:
        raise RuntimeError(
            "Every ExactMaterial source requires one strict R007 Cull audit: "
            f"sources={expected} calls={patched_calls} reports={patched_reports}"
        )
    if any((OLD_METHOD + "(") in stage["text"] for stage in scripts):
        raise RuntimeError("Generated scripts still call the R004 Cull-audit method")
    return scripts


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    audit = _predecessor_validate_job(path, require_outputs_absent=require_outputs_absent)
    plugin = _cull_audit_plugin()
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["cullAuditPlugin"] = str(plugin)
    audit["cullAuditPluginSha256"] = _sha256(plugin)
    audit["allPropertyDrivenCullOffAccepted"] = True
    audit["allFixedPassCullOffAccepted"] = True
    audit["mixedPropertyAndFixedPassCullRejected"] = True
    audit["unknownOrNonOffPassCullRejected"] = True
    audit["fingerprintAndFreshReopenContractsUnchanged"] = True
    return audit


_base.validate_job = validate_job
_base._build_scripts = _build_scripts
_base.COMPATIBILITY_RELEASE = COMPATIBILITY_RELEASE


def run_job(path: Path) -> dict[str, Any]:
    return _base.run_job(path)


def __getattr__(name: str):
    return getattr(_base, name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Apply ExactMaterial R006R004 with the unchanged R006R003 shader-commit "
            "fix and strict all-property-driven or all-fixed-pass Cull-Off evidence."
        )
    )
    parser.add_argument("job", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    result = validate_job(args.job) if args.validate_only else run_job(args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
