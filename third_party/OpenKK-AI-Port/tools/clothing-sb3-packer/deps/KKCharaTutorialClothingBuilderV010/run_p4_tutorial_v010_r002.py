from __future__ import annotations

"""Atomic, self-closed adapter for the immutable V010 R001 clothing builder.

R001 deliberately exposes separate ``prepare`` and ``run`` commands.  R002
keeps that implementation and its V3/V4 terminal ABI immutable, but provides
one controller-safe ``build`` command and a file-backed ``audit-existing``
closure.  The adapter never repairs or rewrites a P4 job.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping


TOOL_ROOT = Path(__file__).resolve().parent
MANIFEST_PATH = TOOL_ROOT / "release-manifest-v002.json"
ENTRY_PATH = Path(__file__).resolve()
CORE_MANIFEST = TOOL_ROOT / "release-manifest-v001.json"
CORE_ENTRY = TOOL_ROOT / "run_p4_tutorial_v010.py"
CORE_BUILDER = TOOL_ROOT / "tutorial_clothing_v010.py"
CORE_IDENTITY = TOOL_ROOT / "release_identity_v010.py"
R002_TEST = TOOL_ROOT / "test_run_p4_tutorial_v010_r002.py"

RELEASE_STATUS = "READY_NON_PRODUCTION_P4_CLOTHING_ATOMIC_ADAPTER_V010_R002"
PREPARED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R002_PREPARED"
VALIDATED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R002_VALIDATED"
ADAPTER_RESULT_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R002"
PREPARED_SCHEMA = "kkchara.p4-clothing-atomic-adapter-prepared.v1"
RESULT_SCHEMA = "kkchara.p4-clothing-atomic-adapter-result.v1"
PREPARED_NAME = "prepared-p4-tutorial-r002.json"
RESULT_NAME = "p4-clothing-atomic-adapter-result-r002.json"

_FILE_ROLES = {
    "atomicAdapterR002": ENTRY_PATH,
    "immutableCoreReleaseManifestR001": CORE_MANIFEST,
    "immutableCoreEntryR001": CORE_ENTRY,
    "immutableCoreBuilderV010": CORE_BUILDER,
    "immutableCoreReleaseIdentityV010": CORE_IDENTITY,
    "focusedCoreApiRegressionR002": R002_TEST,
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def pin(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    _require(resolved.is_file(), f"Pinned file is missing: {resolved}")
    return {
        "path": str(resolved),
        "bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
    }


def _read_object(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    _require(resolved.is_file(), f"JSON file is missing: {resolved}")
    value = json.loads(resolved.read_text(encoding="utf-8-sig"))
    _require(isinstance(value, dict), f"JSON root must be an object: {resolved}")
    return value


def _verify_pin(value: Any, expected_path: Path, label: str) -> dict[str, Any]:
    _require(isinstance(value, dict), f"{label} is not a file descriptor")
    _require(set(value) == {"path", "bytes", "sha256"}, f"{label} fields are not closed")
    resolved = Path(str(value.get("path", ""))).resolve()
    expected = expected_path.resolve()
    digest = str(value.get("sha256", ""))
    _require(resolved == expected, f"{label} path changed")
    _require(type(value.get("bytes")) is int and int(value["bytes"]) >= 0, f"{label} bytes are invalid")
    _require(bool(re.fullmatch(r"[0-9A-F]{64}", digest)), f"{label} SHA-256 is invalid")
    _require(expected.is_file(), f"{label} is missing: {expected}")
    _require(expected.stat().st_size == value["bytes"], f"{label} byte count changed")
    _require(sha256_file(expected) == digest, f"{label} SHA-256 changed")
    return {"path": str(expected), "bytes": value["bytes"], "sha256": digest}


def _core_modules() -> tuple[Any, Any]:
    root = str(TOOL_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import release_identity_v010 as identity
    import tutorial_clothing_v010 as core

    return core, identity


def verify_release_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    manifest_path = path.resolve()
    document = _read_object(manifest_path)
    expected_fields = {
        "schema",
        "tool",
        "release",
        "status",
        "productionAuthority",
        "authorityRoot",
        "entry",
        "entrySha256",
        "entryBytes",
        "commands",
        "files",
        "underlyingAuthority",
        "boundaries",
    }
    _require(set(document) == expected_fields, "R002 release manifest fields are not closed")
    _require(document.get("schema") == "kkchara.p4-clothing-atomic-adapter-release-manifest.v1", "R002 release manifest schema mismatch")
    _require(document.get("tool") == "KKCharaTutorialClothingBuilderV010", "R002 release tool mismatch")
    _require(document.get("release") == "R002", "R002 release identity mismatch")
    _require(document.get("status") == RELEASE_STATUS, "R002 release is not READY")
    _require(document.get("productionAuthority") is False, "R002 must remain non-production")
    _require(Path(str(document.get("authorityRoot", ""))).resolve() == TOOL_ROOT, "R002 authority root changed")
    _require(Path(str(document.get("entry", ""))).resolve() == ENTRY_PATH, "R002 entry changed")
    _require(document.get("entrySha256") == sha256_file(ENTRY_PATH), "R002 entry SHA-256 changed")
    _require(document.get("entryBytes") == ENTRY_PATH.stat().st_size, "R002 entry byte count changed")
    _require(document.get("commands") == ["validate --job <job.json>", "build --job <job.json>", "audit-existing --job <job.json>"], "R002 command ABI changed")

    rows = document.get("files")
    _require(isinstance(rows, list) and len(rows) == len(_FILE_ROLES), "R002 file role count changed")
    by_role: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {"role", "path", "bytes", "sha256"}, "R002 file row is not closed")
        role = str(row.get("role", ""))
        _require(role in _FILE_ROLES and role not in by_role, f"R002 file role is unknown or duplicated: {role}")
        by_role[role] = row
    for role, expected_path in _FILE_ROLES.items():
        _verify_pin({key: by_role[role][key] for key in ("path", "bytes", "sha256")}, expected_path, f"R002 files.{role}")

    core, identity = _core_modules()
    del core
    core_release = identity.verify_release_manifest(CORE_MANIFEST)
    underlying = document.get("underlyingAuthority")
    _require(isinstance(underlying, dict), "R002 underlying authority is missing")
    _require(set(underlying) == {"toolRelease", "releaseManifest", "entry"}, "R002 underlying authority fields changed")
    _require(underlying.get("toolRelease") == "KKCharaTutorialClothingBuilderV010_R001", "R002 underlying release changed")
    _verify_pin(underlying.get("releaseManifest"), CORE_MANIFEST, "R002 underlying release manifest")
    _verify_pin(underlying.get("entry"), CORE_ENTRY, "R002 underlying entry")
    _require(core_release["manifest"] == pin(CORE_MANIFEST), "R002 underlying manifest does not reopen as R001")
    _require(core_release["entry"] == pin(CORE_ENTRY), "R002 underlying entry does not reopen as R001")

    boundaries = document.get("boundaries")
    _require(isinstance(boundaries, dict), "R002 boundaries are missing")
    expected_boundaries = {
        "coreAlgorithmModified": False,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    _require(boundaries == expected_boundaries, "R002 stage boundaries changed")
    return {
        "status": RELEASE_STATUS,
        "manifest": pin(manifest_path),
        "entry": pin(ENTRY_PATH),
        "underlyingManifest": pin(CORE_MANIFEST),
        "underlyingEntry": pin(CORE_ENTRY),
    }


def _output_paths(document: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    root = Path(str(document.get("outputRoot", ""))).resolve()
    return root, root / PREPARED_NAME, root / RESULT_NAME


def _write_json_new(path: Path, value: Mapping[str, Any]) -> None:
    _require(not path.exists(), f"fail-if-exists: {path}")
    path.write_text(json.dumps(dict(value), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_job(job_path: Path, *, require_output_absent: bool = True) -> dict[str, Any]:
    release = verify_release_manifest()
    core, _identity = _core_modules()
    job = job_path.resolve()
    audit = core.validate_p4_job_path(job, verify_files=True, require_output_absent=require_output_absent)
    return {
        **audit,
        "status": VALIDATED_STATUS,
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "underlyingReleaseManifest": release["underlyingManifest"],
        "underlyingEntry": release["underlyingEntry"],
    }


def _expected_scripts(core: Any, document: dict[str, Any]) -> dict[str, str]:
    scripts = core.make_p4_scripts(document)
    _require(isinstance(scripts, dict) and bool(scripts), "V010 core produced no preparation scripts")
    _require(all(isinstance(name, str) and isinstance(content, str) for name, content in scripts.items()), "V010 core script set is invalid")
    return scripts


def _verify_core_prepared(
    job_path: Path,
    document: dict[str, Any],
    *,
    require_stage_outputs_absent: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    core, _identity = _core_modules()
    paths = core._p4_paths(document)
    prepared_path = paths["root"] / "prepared-p4-tutorial-job.json"
    prepared = _read_object(prepared_path)
    _require(set(prepared) == {"job", "audit"}, "V010 core prepared manifest fields changed")
    _require(Path(str(prepared.get("job", ""))).resolve() == job_path.resolve(), "V010 core prepared manifest points to another job")
    current_audit = core.validate_p4_job(document, verify_files=True, require_output_absent=False)
    _require(prepared.get("audit") == current_audit, "V010 core prepared audit changed")

    expected = _expected_scripts(core, document)
    script_root = paths["scripts"].resolve()
    pins: list[dict[str, Any]] = []
    for name in sorted(expected):
        script = (script_root / name).resolve()
        _require(script.parent == script_root, f"V010 script escaped automation root: {name}")
        _require(script.is_file(), f"V010 prepared script is missing: {name}")
        _require(script.read_text(encoding="utf-8") == expected[name], f"V010 prepared script content changed: {name}")
        pins.append({"name": name, **pin(script)})
    actual_pre_run = {path.name for path in script_root.glob("*.txt") if path.name != "04_fresh_reopen_materials.sb3.txt"}
    _require(actual_pre_run == set(expected), "V010 prepared script inventory changed")
    if require_stage_outputs_absent:
        _require(not any(paths[key].exists() for key in ("stage01", "stage02", "stage03", "stage04", "stage05", "final")), "V010 stage output exists before atomic run")
    return {"path": str(prepared_path.resolve()), **pin(prepared_path)}, pins


def _prepared_receipt(job_path: Path, document: dict[str, Any]) -> dict[str, Any]:
    release = verify_release_manifest()
    core_prepared, scripts = _verify_core_prepared(job_path, document, require_stage_outputs_absent=True)
    return {
        "schema": PREPARED_SCHEMA,
        "status": PREPARED_STATUS,
        "job": pin(job_path),
        "outputRoot": str(Path(document["outputRoot"]).resolve()),
        "corePreparedManifest": core_prepared,
        "preparedScripts": scripts,
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "underlyingReleaseManifest": release["underlyingManifest"],
        "underlyingEntry": release["underlyingEntry"],
        "coreAlgorithmModified": False,
        "terminalMarkerChanged": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def _verify_prepared_receipt(job_path: Path, document: dict[str, Any], *, require_stage_outputs_absent: bool) -> dict[str, Any]:
    root, prepared_path, _result_path = _output_paths(document)
    receipt = _read_object(prepared_path)
    expected_fields = {
        "schema", "status", "job", "outputRoot", "corePreparedManifest", "preparedScripts",
        "adapterReleaseManifest", "adapterEntry", "underlyingReleaseManifest", "underlyingEntry",
        "coreAlgorithmModified", "terminalMarkerChanged", "p5Allowed", "packageAllowed", "deployAllowed",
    }
    _require(set(receipt) == expected_fields, "R002 prepared receipt fields are not closed")
    _require(receipt.get("schema") == PREPARED_SCHEMA and receipt.get("status") == PREPARED_STATUS, "R002 prepared receipt identity changed")
    _verify_pin(receipt.get("job"), job_path, "R002 prepared job")
    _require(Path(str(receipt.get("outputRoot", ""))).resolve() == root, "R002 prepared outputRoot changed")
    release = verify_release_manifest()
    _verify_pin(receipt.get("adapterReleaseManifest"), MANIFEST_PATH, "R002 prepared adapter manifest")
    _verify_pin(receipt.get("adapterEntry"), ENTRY_PATH, "R002 prepared adapter entry")
    _verify_pin(receipt.get("underlyingReleaseManifest"), CORE_MANIFEST, "R002 prepared core manifest")
    _verify_pin(receipt.get("underlyingEntry"), CORE_ENTRY, "R002 prepared core entry")
    _require(receipt["adapterReleaseManifest"] == release["manifest"], "R002 prepared adapter manifest pin changed")
    _require(receipt["adapterEntry"] == release["entry"], "R002 prepared adapter entry pin changed")
    core_prepared, script_pins = _verify_core_prepared(job_path, document, require_stage_outputs_absent=require_stage_outputs_absent)
    _require(receipt.get("corePreparedManifest") == core_prepared, "R002 core prepared manifest pin changed")
    _require(receipt.get("preparedScripts") == script_pins, "R002 prepared script pins changed")
    _require(receipt.get("coreAlgorithmModified") is False and receipt.get("terminalMarkerChanged") is False, "R002 prepared receipt claims a core mutation")
    _require(all(receipt.get(field) is False for field in ("p5Allowed", "packageAllowed", "deployAllowed")), "R002 prepared receipt crossed its stage boundary")
    return receipt


def _child_receipt_path(core: Any, document: dict[str, Any]) -> Path:
    root = core._p4_paths(document)["root"]
    if document.get("schema") == core.P4_JOB_SCHEMA_V3:
        return root / "p4-structure-authority-result-v3.json"
    if document.get("schema") == core.P4_JOB_SCHEMA_V4:
        return root / "p4-structure-authority-result-v4.json"
    raise RuntimeError("R002 supports only closed V010 V3/V4 jobs")


def _audit_child(job_path: Path, document: dict[str, Any]) -> dict[str, Any]:
    core, identity = _core_modules()
    core.validate_p4_job(document, verify_files=True, require_output_absent=False)
    child_path = _child_receipt_path(core, document)
    child = _read_object(child_path)
    reopened = core.validate_p4_structure_authority_result(child, verify_files=True)
    expected_status = core.P4_STRUCTURE_STATUS_V3 if document["schema"] == core.P4_JOB_SCHEMA_V3 else core.P4_STRUCTURE_STATUS_V4
    _require(reopened.get("status") == expected_status, "V010 child terminal marker changed")
    _verify_pin(child.get("p4JobAuthority"), job_path, "V010 child job authority")
    core_release = identity.verify_release_manifest(CORE_MANIFEST)
    _require(child.get("toolReleaseManifest") == core_release["manifest"], "V010 child no longer pins immutable R001 manifest")
    _require(child.get("toolEntry") == core_release["entry"], "V010 child no longer pins immutable R001 entry")
    final_bundle = Path(str(child.get("finalBundle", ""))).resolve()
    final_pin = pin(final_bundle)
    _require(final_pin["sha256"] == child.get("finalBundleSha256") and final_pin["bytes"] == child.get("finalBundleBytes"), "V010 child final bundle identity changed")
    return {
        "terminalStatus": expected_status,
        "structureVariant": reopened["structureVariant"],
        "statePolicy": reopened["statePolicy"],
        "childReceipt": pin(child_path),
        "finalBundle": final_pin,
        "underlyingReleaseManifest": core_release["manifest"],
        "underlyingEntry": core_release["entry"],
    }


def _adapter_result(job_path: Path, document: dict[str, Any], child: Mapping[str, Any]) -> dict[str, Any]:
    release = verify_release_manifest()
    _root, prepared_path, _result_path = _output_paths(document)
    return {
        "schema": RESULT_SCHEMA,
        "status": ADAPTER_RESULT_STATUS,
        "terminalStatus": child["terminalStatus"],
        "structureVariant": child["structureVariant"],
        "statePolicy": child["statePolicy"],
        "job": pin(job_path),
        "preparedReceipt": pin(prepared_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "underlyingReleaseManifest": child["underlyingReleaseManifest"],
        "underlyingEntry": child["underlyingEntry"],
        "coreAlgorithmModified": False,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def build_job(job_path: Path) -> dict[str, Any]:
    verify_release_manifest()
    core, _identity = _core_modules()
    job = job_path.resolve()
    document = _read_object(job)
    core.validate_p4_job(document, verify_files=True, require_output_absent=True)
    prepared = core.prepare_p4_job(job)
    _require(prepared.get("status") == "PASS_KKLIVE_P4_TUTORIAL_SCRIPTS_PREPARED", "V010 core preparation did not pass")
    _require(prepared.get("scriptCount") == len(_expected_scripts(core, document)), "V010 core preparation script count changed")
    _root, prepared_path, result_path = _output_paths(document)
    _write_json_new(prepared_path, _prepared_receipt(job, document))
    _verify_prepared_receipt(job, document, require_stage_outputs_absent=True)
    core_result = core.run_p4_job(job)
    expected_status = core.P4_STRUCTURE_STATUS_V3 if document["schema"] == core.P4_JOB_SCHEMA_V3 else core.P4_STRUCTURE_STATUS_V4
    _require(core_result.get("status") == expected_status, "V010 core run terminal changed")
    child = _audit_child(job, document)
    _write_json_new(result_path, _adapter_result(job, document, child))
    audited = audit_existing(job)
    return {
        **audited,
        "coreResult": {
            "status": core_result.get("status"),
            "authorityResult": core_result.get("authorityResult"),
            "authorityResultSha256": core_result.get("authorityResultSha256"),
        },
    }


def audit_existing(job_path: Path) -> dict[str, Any]:
    verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    _verify_prepared_receipt(job, document, require_stage_outputs_absent=False)
    child = _audit_child(job, document)
    _root, _prepared_path, result_path = _output_paths(document)
    recorded = _read_object(result_path)
    expected = _adapter_result(job, document, child)
    _require(recorded == expected, "R002 adapter result changed after build")
    return {
        "status": child["terminalStatus"],
        "terminalStatus": child["terminalStatus"],
        "adapterStatus": ADAPTER_RESULT_STATUS,
        "structureVariant": child["structureVariant"],
        "statePolicy": child["statePolicy"],
        "adapterReceipt": pin(result_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the V010 R002 atomic clothing adapter")
    parser.add_argument("action", choices=("validate", "build", "audit-existing"))
    parser.add_argument("--job", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.action == "validate":
        result = validate_job(args.job.resolve(), require_output_absent=True)
    elif args.action == "build":
        result = build_job(args.job.resolve())
    else:
        result = audit_existing(args.job.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(str(result["status"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
