from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
PREDECESSOR_RUNNER_NAME = "apply_material_appearance_closure_v003_r006_r004.py"
PREDECESSOR_RUNNER_SHA256 = "954D13D472A505B44B6BE547C52C2D5E61C39E900390B296A4C2AD22538A4F3B"
HYDRATOR_PLUGIN = (
    TOOL_ROOT.parent / "KKCharaAccessoryRuntimeV011" / "KKCharaAccessoryRuntimeV011.dll"
)
HYDRATOR_PLUGIN_SHA256 = "9319E28A63A73A896B4C46B1BC1B770F01BBB90561006DA316EE6988D0039A21"
HYDRATOR_METHOD = "PrehydrateAccessoryMonoBehavioursV004"
HYDRATOR_MODE = "ACCESSORY_V014_PREHYDRATE_V004"
NO_HYDRATION_MODE = "NONE"
AUTHORITY_FIELD = "monoBehaviourHydrationAuthority"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R005"

ACCESSORY_AUTHORITY_SCHEMA = "kkchara.accessory.runtime-parent-result.v014"
CLOTHING_AUTHORITY_SCHEMA = "kkchara.kklive.p4-structure-authority-result.v4.v010"
DIAGNOSTIC_STAGES = ("copy", "stage", "bind", "cleanup", "audit")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _load_predecessor():
    path = TOOL_ROOT / PREDECESSOR_RUNNER_NAME
    if not path.is_file() or _sha256(path) != PREDECESSOR_RUNNER_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R004 predecessor is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_r005_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006R004 predecessor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_predecessor = _load_predecessor()
_base = _predecessor._base
_predecessor_validate_job = _predecessor.validate_job
_predecessor_build_scripts = _base._build_scripts


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _require_empty_diagnostics(audit: dict[str, Any]) -> None:
    diagnostics = audit.get("expectedDiagnostics")
    if not isinstance(diagnostics, dict) or set(diagnostics) != set(DIAGNOSTIC_STAGES):
        raise ValueError("R006R005 requires the closed diagnostic stage set")
    non_empty = [stage for stage in DIAGNOSTIC_STAGES if diagnostics.get(stage)]
    if non_empty:
        raise ValueError(
            "R006R005 does not whitelist SB3 diagnostics; all Failed/Warning/Error lines remain fatal: "
            + ",".join(non_empty)
        )


def _verified_hydrator(authority: Any) -> dict[str, str]:
    fields = {"mode", "pluginDll", "pluginDllSha256", "method"}
    if not isinstance(authority, dict) or set(authority) != fields:
        raise ValueError("Accessory monoBehaviourHydrationAuthority fields are not closed")
    if authority.get("mode") != HYDRATOR_MODE or authority.get("method") != HYDRATOR_METHOD:
        raise ValueError("Accessory MonoBehaviour hydration mode or method changed")
    plugin = Path(str(authority.get("pluginDll", ""))).resolve()
    declared_sha = str(authority.get("pluginDllSha256", "")).upper()
    if plugin != HYDRATOR_PLUGIN.resolve():
        raise ValueError("Accessory MonoBehaviour hydrator path is not the pinned V011 plugin")
    if declared_sha != HYDRATOR_PLUGIN_SHA256:
        raise ValueError("Accessory MonoBehaviour hydrator declared hash changed")
    if not plugin.is_file():
        raise FileNotFoundError(f"Accessory MonoBehaviour hydrator is missing: {plugin}")
    if _sha256(plugin) != HYDRATOR_PLUGIN_SHA256:
        raise ValueError("Accessory MonoBehaviour hydrator file hash changed")
    return {
        "mode": HYDRATOR_MODE,
        "pluginDll": str(plugin),
        "pluginDllSha256": HYDRATOR_PLUGIN_SHA256,
        "method": HYDRATOR_METHOD,
    }


def _validate_hydration_authority(
    document: dict[str, Any], audit: dict[str, Any]
) -> dict[str, Any]:
    _require_empty_diagnostics(audit)
    authority_result = _read_object(Path(audit["inputAuthorityResult"]))
    schema = authority_result.get("schema")
    authority = document.get(AUTHORITY_FIELD)
    if schema == ACCESSORY_AUTHORITY_SCHEMA:
        return {
            "route": "ACCESSORY_V014_R005",
            "authority": _verified_hydrator(authority),
            "targetFreshOpenHydrationRequired": True,
        }
    if schema == CLOTHING_AUTHORITY_SCHEMA:
        if authority != {"mode": NO_HYDRATION_MODE}:
            raise ValueError("Clothing ExactMaterial jobs must declare hydration mode NONE")
        return {
            "route": "CLOTHING_V010_R004",
            "authority": {"mode": NO_HYDRATION_MODE},
            "targetFreshOpenHydrationRequired": False,
        }
    raise ValueError(
        "R006R005 cannot infer a supported P4 route from inputAuthorityResult schema: "
        + str(schema)
    )


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    path = path.resolve()
    audit = _predecessor_validate_job(path, require_outputs_absent=require_outputs_absent)
    document = _read_object(path)
    hydration = _validate_hydration_authority(document, audit)
    audit[AUTHORITY_FIELD] = hydration["authority"]
    audit["hydrationRoute"] = hydration["route"]
    audit["targetFreshOpenHydrationRequired"] = hydration[
        "targetFreshOpenHydrationRequired"
    ]
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["allSb3FailedDiagnosticsRemainFatal"] = True
    audit["materialFingerprintCullRendererAuditsUnchanged"] = True
    return audit


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    scripts = _predecessor_build_scripts(audit, plans)
    if not audit.get("targetFreshOpenHydrationRequired"):
        if audit.get(AUTHORITY_FIELD) != {"mode": NO_HYDRATION_MODE}:
            raise RuntimeError("Non-accessory hydration authority drifted")
        return scripts

    authority = audit.get(AUTHORITY_FIELD)
    verified = _verified_hydrator(authority)
    plugin_load = f"LoadPlugin({_base._quote(verified['pluginDll'])})"
    unity_load = 'LoadPlugin(PluginDirectory+"UnityPlugin.dll")'
    editor_line = "unityEditor=Unity3dEditor(parser=parser)"
    hydrate_call = f"{HYDRATOR_METHOD}(sourceEditor=unityEditor)"
    patched = 0
    for stage in scripts:
        text = stage["text"]
        if text.count(unity_load) != 1 or text.count(editor_line) != 1:
            raise RuntimeError(
                "ExactMaterial target-open stage shape drifted before MonoBehaviour hydration: "
                + stage["name"]
            )
        if plugin_load in text or hydrate_call in text:
            raise RuntimeError("ExactMaterial stage already contains accessory hydration")
        text = text.replace(unity_load, unity_load + "\n" + plugin_load, 1)
        text = text.replace(editor_line, editor_line + "\n" + hydrate_call, 1)
        stage["text"] = text
        stage["monoBehaviourHydration"] = HYDRATOR_MODE
        patched += 1
    if patched != len(scripts) or patched == 0:
        raise RuntimeError("Every ExactMaterial target fresh-open stage must be hydrated")
    return scripts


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
            "Apply ExactMaterial R006R005. ACCESSORY_V014 target bundles are hydrated "
            "with the hash-pinned V011 MonoBehaviour loader in every fresh SB3 process."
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
