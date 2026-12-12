from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


TOOL_ROOT = Path(__file__).resolve().parent
PREDECESSOR = TOOL_ROOT / "apply_material_appearance_closure_v003_r006_r006.py"
PREDECESSOR_SHA256 = "61A5E75CAB8782479640062A1AB7992D31D542BA2B89B6CDFF4B26C417CE61E8"
COMPATIBILITY_RELEASE = "KKCharaExactMaterialClosureV003R006R007"
DIAGNOSTIC_AUTHORITY_FIELD = "postComponentDiagnosticsAuthority"
DIAGNOSTIC_SCHEMA = "kkchara.p5-post-component-diagnostics-authority.v1"
DIAGNOSTIC_STATUS = "READY_P5_POST_COMPONENT_DIAGNOSTICS_AUTHORITY_V001_NOT_P5_ACCEPTANCE"
DIAGNOSTIC_JOB_SCHEMA = "kkchara.p5-post-component-diagnostics-job.v1"
DIAGNOSTIC_STAGES = ("copy", "stage", "bind", "cleanup", "audit")
DIAGNOSTIC_PATTERN = re.compile(
    r"^Failed to load MonoBehaviour (?P<type>-?[0-9]+) PathID=(?P<path>-?[1-9][0-9]*) : (?P<message>.+)$"
)
SIZE_WARNING_PATTERN = re.compile(
    r"^Warning! MonoBehaviour PathID=(?P<path>-?[1-9][0-9]*) incorrectly loaded: "
    r"component size=[0-9]+ loaded=-?[0-9]+$"
)
KNOWN_FAILURE_MESSAGES = {
    "给定关键字不在字典中。",
    "The given key was not present in the dictionary.",
}
IDENTITIES = {
    "ChaClothesComponent": ("", "Assembly-CSharp.dll"),
    "BoneImplantProcess": ("ModBoneImplantor", "ModBoneImplantor.dll"),
    "DynamicBone": ("", "Assembly-CSharp.dll"),
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _fingerprint(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()


def _load_predecessor():
    if not PREDECESSOR.is_file() or _sha256(PREDECESSOR) != PREDECESSOR_SHA256:
        raise RuntimeError("Pinned ExactMaterial R006R006 predecessor is missing or changed")
    spec = importlib.util.spec_from_file_location("kkchara_exact_material_r006_r007_base", PREDECESSOR)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load pinned ExactMaterial R006R006 predecessor")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_r006 = _load_predecessor()
_base = _r006._base
AUTHORITY_FIELD = _r006.AUTHORITY_FIELD
P5_AUTHORITY_SCHEMA = _r006.P5_AUTHORITY_SCHEMA
P5_AUTHORITY_STATUS = _r006.P5_AUTHORITY_STATUS
ROUTE_CLOTHING = _r006.ROUTE_CLOTHING
ROUTE_ACCESSORY = _r006.ROUTE_ACCESSORY


def _read_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON root must be an object: {path}")
    return value


def _path(value: Any, field: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty path")
    return Path(value).expanduser().resolve()


def _sha(value: Any, field: str) -> str:
    token = str(value or "").upper()
    if not re.fullmatch(r"[0-9A-F]{64}", token):
        raise ValueError(f"{field} must be an uppercase SHA256")
    return token


def _pin(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256", "bytes"}:
        raise ValueError(f"{field} must be a closed path/SHA256/bytes pin")
    path = _path(value.get("path"), f"{field}.path")
    digest = _sha(value.get("sha256"), f"{field}.sha256")
    size = value.get("bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise ValueError(f"{field}.bytes is invalid")
    if not path.is_file() or path.stat().st_size != size or _sha256(path) != digest:
        raise ValueError(f"{field} changed")
    return {"path": str(path), "sha256": digest, "bytes": size}


def _pin2(path_value: Any, sha_value: Any, field: str) -> dict[str, Any]:
    path = _path(path_value, f"{field}.path")
    digest = _sha(sha_value, f"{field}.sha256")
    if not path.is_file() or _sha256(path) != digest:
        raise ValueError(f"{field} changed")
    return {"path": str(path), "sha256": digest}


def _diagnostic_map(value: Any, field: str) -> dict[str, list[str]]:
    if not isinstance(value, dict) or set(value) != set(DIAGNOSTIC_STAGES):
        raise ValueError(f"{field} stage set is not closed")
    result: dict[str, list[str]] = {}
    for stage in DIAGNOSTIC_STAGES:
        rows = value.get(stage)
        if not isinstance(rows, list) or any(not isinstance(row, str) or not row for row in rows):
            raise ValueError(f"{field}.{stage} is invalid")
        result[stage] = list(rows)
    return result


def _validate_diagnostic_authority(
    declared: Any,
    expected_diagnostics: dict[str, list[str]],
    p5_authority_path: Path,
    p5_authority_sha256: str,
    p5_closure: dict[str, Any],
) -> dict[str, Any]:
    authority_pin = _pin(declared, DIAGNOSTIC_AUTHORITY_FIELD)
    authority = _read_object(Path(authority_pin["path"]))
    expected_fields = {
        "schema", "status", "productionAuthority", "p5Accepted", "packageAllowed", "deployAllowed",
        "job", "jobSha256", "inputBundle", "inputBundleSha256", "inputBundleUnchanged",
        "sb3UtilityScriptExe", "sb3UtilityScriptExeSha256", "pluginDll", "pluginDllSha256",
        "producerEntry", "producerEntrySha256", "releaseManifest", "releaseManifestSha256", "releaseStatus",
        "allowedFailedMonoScripts", "notLoadedMonoBehaviourCount", "failedMonoBehaviourCount",
        "failedMonoBehaviours", "nativeDiagnostics", "monoBehaviourInventoryFingerprint",
        "nativeDiagnosticsFingerprint", "freshProcessProbeCount", "probeRuns", "readOnlyContract",
    }
    if set(authority) != expected_fields or authority.get("schema") != DIAGNOSTIC_SCHEMA or authority.get("status") != DIAGNOSTIC_STATUS:
        raise ValueError("Post-component diagnostics authority identity/fields changed")
    if (
        authority.get("freshProcessProbeCount") != 2
        or authority.get("inputBundleUnchanged") is not True
        or authority.get("p5Accepted") is not False
        or authority.get("packageAllowed") is not False
        or authority.get("deployAllowed") is not False
        or authority.get("productionAuthority") is not False
    ):
        raise ValueError("Post-component diagnostics authority weakened its fail-closed boundary")
    read_only = authority.get("readOnlyContract")
    if read_only != {
        "inputBundleCopied": False,
        "inputBundleSaved": False,
        "unityStarted": False,
        "inMemoryLoadOnly": True,
    }:
        raise ValueError("Post-component diagnostics authority is not a read-only SB3 probe")

    final_bundle = p5_closure["finalBundle"]
    if _path(authority.get("inputBundle"), "diagnostics.inputBundle") != Path(final_bundle["path"]) or _sha(authority.get("inputBundleSha256"), "diagnostics.inputBundleSha256") != final_bundle["sha256"]:
        raise ValueError("Post-component diagnostics authority was derived from another P5 component bundle")

    source_job_pin = _pin2(authority.get("job"), authority.get("jobSha256"), "diagnostics.sourceJob")
    source_job = _read_object(Path(source_job_pin["path"]))
    if source_job.get("schema") != DIAGNOSTIC_JOB_SCHEMA:
        raise ValueError("Post-component diagnostics source job schema changed")
    if _path(source_job.get("inputBundle"), "diagnostics.sourceJob.inputBundle") != Path(final_bundle["path"]) or _sha(source_job.get("inputBundleSha256"), "diagnostics.sourceJob.inputBundleSha256") != final_bundle["sha256"]:
        raise ValueError("Post-component diagnostics source job points to another P5 component bundle")
    _pin2(source_job.get("sb3UtilityScriptExe"), source_job.get("sb3UtilityScriptExeSha256"), "diagnostics.sourceJob.sb3")
    _pin2(source_job.get("pluginDll"), source_job.get("pluginDllSha256"), "diagnostics.sourceJob.plugin")
    if _path(authority.get("sb3UtilityScriptExe"), "diagnostics.sb3") != _path(source_job.get("sb3UtilityScriptExe"), "sourceJob.sb3") or _sha(authority.get("sb3UtilityScriptExeSha256"), "diagnostics.sb3Sha") != _sha(source_job.get("sb3UtilityScriptExeSha256"), "sourceJob.sb3Sha"):
        raise ValueError("Post-component diagnostics SB3 provenance differs from source job")
    if _path(authority.get("pluginDll"), "diagnostics.plugin") != _path(source_job.get("pluginDll"), "sourceJob.plugin") or _sha(authority.get("pluginDllSha256"), "diagnostics.pluginSha") != _sha(source_job.get("pluginDllSha256"), "sourceJob.pluginSha"):
        raise ValueError("Post-component diagnostics plugin provenance differs from source job")
    producer_pin = _pin2(authority.get("producerEntry"), authority.get("producerEntrySha256"), "diagnostics.producerEntry")
    manifest_pin = _pin2(authority.get("releaseManifest"), authority.get("releaseManifestSha256"), "diagnostics.releaseManifest")
    manifest = _read_object(Path(manifest_pin["path"]))
    if manifest.get("status") != authority.get("releaseStatus") or _path(manifest.get("entry"), "diagnostics.releaseManifest.entry") != Path(producer_pin["path"]):
        raise ValueError("Post-component diagnostics release provenance changed")

    component_report = _read_object(Path(p5_closure["componentReport"]["path"]))
    expected_count_map = {
        ("ChaClothesComponent", "", "Assembly-CSharp.dll"): 1,
        ("BoneImplantProcess", "ModBoneImplantor", "ModBoneImplantor.dll"): component_report.get("implantCount"),
        ("DynamicBone", "", "Assembly-CSharp.dll"): component_report.get("dynamicBoneCount"),
    }
    expected_allowed = [
        {"className": key[0], "namespace": key[1], "assemblyName": key[2], "expectedCount": count}
        for key, count in expected_count_map.items()
        if count > 0
    ]
    if source_job.get("allowedFailedMonoScripts") != expected_allowed or authority.get("allowedFailedMonoScripts") != expected_allowed:
        raise ValueError("Post-component diagnostics identity/count allowlist differs from P5 component report")
    rows = authority.get("failedMonoBehaviours")
    if not isinstance(rows, list) or authority.get("failedMonoBehaviourCount") != len(rows):
        raise ValueError("Post-component diagnostics failed MonoBehaviour rows are invalid")
    if authority.get("notLoadedMonoBehaviourCount") != len(rows):
        raise ValueError("Every CLOTHING_V008 NotLoaded MonoBehaviour must close as an approved native failure")
    seen: set[tuple[int, int]] = set()
    failed_from_rows: list[tuple[int, int]] = []
    class_counts: Counter[tuple[str, str, str]] = Counter()
    for index, row in enumerate(rows):
        fields = {"pathID", "typeIndex", "monoScriptFileID", "monoScriptPathID", "className", "namespace", "assemblyName", "identityStatus", "loadStatus"}
        if not isinstance(row, dict) or set(row) != fields:
            raise ValueError(f"Post-component diagnostics row {index} fields changed")
        try:
            path_id = int(row.get("pathID"))
            type_index = int(row.get("typeIndex"))
            script_file_id = int(row.get("monoScriptFileID"))
            script_path_id = int(row.get("monoScriptPathID"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Post-component diagnostics row {index} integer identity is invalid") from exc
        key = (path_id, type_index)
        if path_id == 0 or type_index < 0 or script_file_id != 0 or script_path_id == 0 or key in seen:
            raise ValueError(f"Post-component diagnostics row {index} identity is invalid")
        seen.add(key)
        class_name = row.get("className")
        if class_name not in IDENTITIES or (row.get("namespace"), row.get("assemblyName")) != IDENTITIES[class_name]:
            raise ValueError(f"Post-component diagnostics row {index} MonoScript identity is not approved")
        if row.get("identityStatus") != "RESOLVED" or row.get("loadStatus") != "NATIVE_LOAD_FAILED":
            raise ValueError(f"Post-component diagnostics row {index} load status changed")
        class_counts[(class_name, row["namespace"], row["assemblyName"])] += 1
        failed_from_rows.append(key)
    if class_counts != Counter(expected_count_map):
        raise ValueError("Post-component diagnostics MonoBehaviour rows do not close component counts")
    if _sha(authority.get("monoBehaviourInventoryFingerprint"), "diagnostics.monoBehaviourInventoryFingerprint") != _fingerprint(rows):
        raise ValueError("Post-component diagnostics MonoBehaviour inventory fingerprint changed")

    failed = authority.get("nativeDiagnostics")
    if not isinstance(failed, list) or any(not isinstance(line, str) or not line for line in failed):
        raise ValueError("Post-component diagnostics nativeDiagnostics is invalid")
    failed_keys: list[tuple[int, int]] = []
    warning_paths: list[int] = []
    for line in failed:
        match = DIAGNOSTIC_PATTERN.fullmatch(line)
        if match is not None:
            if match.group("message") not in KNOWN_FAILURE_MESSAGES:
                raise ValueError(f"Post-component diagnostics contains an unapproved failure reason: {line}")
            failed_keys.append((int(match.group("path")), int(match.group("type"))))
            continue
        warning = SIZE_WARNING_PATTERN.fullmatch(line)
        if warning is None:
            raise ValueError(f"Post-component diagnostics contains an unapproved line: {line}")
        warning_paths.append(int(warning.group("path")))
    if failed_keys != failed_from_rows:
        raise ValueError("Post-component diagnostic lines do not match FAILED_TO_LOAD rows")
    if any(path_id not in {row[0] for row in failed_from_rows} for path_id in warning_paths):
        raise ValueError("Post-component size warning does not belong to an approved failed MonoBehaviour")
    if _sha(authority.get("nativeDiagnosticsFingerprint"), "diagnostics.nativeDiagnosticsFingerprint") != _fingerprint(failed):
        raise ValueError("Post-component diagnostics native diagnostic fingerprint changed")

    derived = {
        "copy": [],
        "stage": [],
        "bind": list(failed),
        "cleanup": list(failed) + list(failed),
        "audit": list(failed),
    }
    if expected_diagnostics != derived:
        raise ValueError("ExactMaterial expectedDiagnostics were not deterministically derived after P5 components")
    probe_runs = authority.get("probeRuns")
    if not isinstance(probe_runs, list) or len(probe_runs) != 2:
        raise ValueError("Post-component diagnostics requires two fresh probe runs")
    for index, probe in enumerate(probe_runs):
        fields = {"ordinal", "script", "scriptSha256", "log", "logSha256", "report", "reportSha256", "returnCode"}
        if not isinstance(probe, dict) or set(probe) != fields or probe.get("ordinal") != index + 1 or probe.get("returnCode") != 0:
            raise ValueError(f"Post-component diagnostics probeRuns[{index}] fields changed")
        for role in ("script", "log", "report"):
            _pin2(probe.get(role), probe.get(role + "Sha256"), f"diagnostics.probeRuns[{index}].{role}")
    return {"pin": authority_pin, "authority": authority, "failedDiagnosticCount": len(failed)}


def _upgrade_accessory_audit(audit: dict[str, Any]) -> dict[str, Any]:
    if audit.get("hydrationRoute") != "P5_ACCESSORY_V014" or audit.get("targetFreshOpenHydrationRequired") is not True:
        raise ValueError("R006R007 accessory upgrade received another hydration route")
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["postComponentDiagnosticsAuthorityVerified"] = False
    audit["diagnosticsDerivedAfterNativeComponents"] = False
    audit["oldPathIdsReused"] = False
    return audit


def validate_job(path: Path, *, require_outputs_absent: bool = True) -> dict[str, Any]:
    path = path.resolve()
    document = _read_object(path)
    audit = _r006._r004_validate_job(path, require_outputs_absent=require_outputs_absent)
    authority_result_path = Path(audit["inputAuthorityResult"])
    authority_result = _read_object(authority_result_path)
    if authority_result.get("schema") != P5_AUTHORITY_SCHEMA:
        return _r006.validate_job(path, require_outputs_absent=require_outputs_absent)

    p5_closure = _r006._validate_p5_authority(authority_result)
    if p5_closure["route"] == ROUTE_ACCESSORY:
        if DIAGNOSTIC_AUTHORITY_FIELD in document:
            raise ValueError("ACCESSORY_V014 remains prehydrated and must not supply a diagnostic authority")
        return _upgrade_accessory_audit(
            _r006.validate_job(path, require_outputs_absent=require_outputs_absent)
        )

    if document.get(AUTHORITY_FIELD) != {"mode": _r006._r005.NO_HYDRATION_MODE}:
        raise ValueError("P5 CLOTHING_V008 ExactMaterial jobs must keep hydration mode NONE")
    diagnostics = _validate_diagnostic_authority(
        document.get(DIAGNOSTIC_AUTHORITY_FIELD),
        _diagnostic_map(audit.get("expectedDiagnostics"), "expectedDiagnostics"),
        authority_result_path,
        audit["inputAuthorityResultSha256"],
        p5_closure,
    )
    audit[AUTHORITY_FIELD] = {"mode": _r006._r005.NO_HYDRATION_MODE}
    audit["hydrationRoute"] = "P5_CLOTHING_V008"
    audit["targetFreshOpenHydrationRequired"] = False
    audit["p5AuthorityClosure"] = p5_closure
    audit["p5AuthorityV5Verified"] = True
    audit[DIAGNOSTIC_AUTHORITY_FIELD] = diagnostics["pin"]
    audit["postComponentDiagnosticsAuthorityVerified"] = True
    audit["postComponentFailedDiagnosticCount"] = diagnostics["failedDiagnosticCount"]
    audit["diagnosticsDerivedAfterNativeComponents"] = True
    audit["oldPathIdsReused"] = False
    audit["compatibilityRelease"] = COMPATIBILITY_RELEASE
    audit["allUnclassifiedSb3DiagnosticsRemainFatal"] = True
    audit["materialFingerprintCullRendererAuditsUnchanged"] = True
    return audit


_base.validate_job = validate_job
_base._build_scripts = _r006._build_scripts
_base.COMPATIBILITY_RELEASE = COMPATIBILITY_RELEASE


def _build_scripts(audit: dict[str, Any], plans: dict[str, Any]) -> list[dict[str, Any]]:
    return _r006._build_scripts(audit, plans)


def run_job(path: Path) -> dict[str, Any]:
    return _base.run_job(path)


def __getattr__(name: str):
    return getattr(_base, name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply ExactMaterial R006R007 with post-component diagnostic authority for clothing."
    )
    parser.add_argument("job", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    result = validate_job(args.job) if args.validate_only else run_job(args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
