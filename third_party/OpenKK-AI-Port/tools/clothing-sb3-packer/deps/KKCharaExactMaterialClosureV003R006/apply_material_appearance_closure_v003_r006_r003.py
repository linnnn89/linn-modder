from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

PREDECESSOR_RUNNER_NAME = "apply_material_appearance_closure_v003_r006_r002.py"
PREDECESSOR_RUNNER_SHA256 = "7D5AF28F9269A6218486E743A8C5FB1E8B0795C5DD154B51183CF03758DEAD6C"
PATCH_PLUGIN_NAME = "KKLiveMaterialAppearanceClosureV003R006R006R002.dll"
PATCH_PLUGIN_SHA256 = "114371608D496E3B43CEF208A5910BF4FE06A117846326B3936A441FC29A1BEC"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R003"
OLD_METHOD = "RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R004"
NEW_METHOD = "RehydrateOrReuseCopiedShaderClosuresFromSourceV003R006R006"
OLD_STATUS = "PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R004"
NEW_STATUS = "PASS_KKLIVE_SHADER_CLOSURE_REHYDRATE_V003_R006_R006"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _load_predecessor():
    path = Path(__file__).resolve().with_name(PREDECESSOR_RUNNER_NAME)
    if not path.is_file() or _sha256(path) != PREDECESSOR_RUNNER_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R002 predecessor is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_r003_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006R002 predecessor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_predecessor = _load_predecessor()
_base = _predecessor._base
_predecessor_validate_job = _predecessor.validate_job
_predecessor_build_scripts = _base._build_scripts


def _patch_plugin() -> Path:
    path = Path(__file__).resolve().with_name(PATCH_PLUGIN_NAME)
    if not path.is_file() or _sha256(path) != PATCH_PLUGIN_SHA256:
        raise RuntimeError("ExactMaterial R006 R006 shader batch-dedup plugin is missing or changed")
    return path


def _replace_report_path(text: str, old: Path, new: Path) -> str:
    old_escaped = str(old).replace("\\", "\\\\").replace('"', '\\"')
    new_escaped = str(new).replace("\\", "\\\\").replace('"', '\\"')
    if text.count(old_escaped) != 1:
        raise RuntimeError("Shader rehydrate report path is not unique in the generated stage")
    return text.replace(old_escaped, new_escaped)


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    scripts = _predecessor_build_scripts(audit, plans)
    plugin = _patch_plugin()
    plugin_load = f"LoadPlugin({_base._quote(plugin)})"
    patched = 0
    for stage in scripts:
        text = stage["text"]
        if OLD_METHOD not in text:
            continue
        if text.count(OLD_METHOD) != 1 or NEW_METHOD in text:
            raise RuntimeError("ExactMaterial shader-rehydrate stage shape drifted")
        appearance_load = f"LoadPlugin({_base._quote(audit['appearancePlugin'])})"
        if text.count(appearance_load) != 1 or plugin_load in text:
            raise RuntimeError("ExactMaterial appearance plugin load shape drifted")
        text = text.replace(appearance_load, appearance_load + "\n" + plugin_load)
        text = text.replace(OLD_METHOD, NEW_METHOD)

        reports: list[tuple[Path, str]] = []
        replaced_report = False
        for report, status in stage["reports"]:
            report = Path(report)
            if status == OLD_STATUS:
                if replaced_report:
                    raise RuntimeError("Shader rehydrate report is duplicated in one stage")
                if not report.name.endswith("-r004.tsv"):
                    raise RuntimeError("Shader rehydrate report filename shape drifted")
                new_report = report.with_name(report.name[: -len("-r004.tsv")] + "-r006.tsv")
                text = _replace_report_path(text, report, new_report)
                reports.append((new_report, NEW_STATUS))
                replaced_report = True
            else:
                reports.append((report, status))
        if not replaced_report:
            raise RuntimeError("Shader rehydrate report contract is missing from generated stage")
        stage["reports"] = reports
        stage["text"] = text
        patched += 1
    if patched != len(audit["sources"]):
        raise RuntimeError(
            "Every ExactMaterial source requires one R006 shader batch-dedup stage: "
            f"sources={len(audit['sources'])} patched={patched}"
        )
    if any(OLD_METHOD in stage["text"] for stage in scripts):
        raise RuntimeError("Generated scripts still call the defective R004 shader batch method")
    return scripts


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    audit = _predecessor_validate_job(path, require_outputs_absent=require_outputs_absent)
    plugin = _patch_plugin()
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["shaderBatchDedupPlugin"] = str(plugin)
    audit["shaderBatchDedupPluginSha256"] = _sha256(plugin)
    audit["sameInvocationPendingShaderReuseSupported"] = True
    audit["preExistingShaderMarkerRequiresCommittedPathId"] = True
    audit["freshReopenShaderMarkerFinalizerUnchanged"] = True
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
            "Apply ExactMaterial R006 with V014 receipt compatibility and safe "
            "same-invocation shared-shader deduplication."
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
