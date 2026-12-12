from __future__ import annotations

"""Atomic R005 orchestration adapter for the immutable V014 R004 core.

The R004 core intentionally remains byte-for-byte immutable.  This adapter
closes the public Controller ABI by owning validate -> prepare -> run as one
fresh-output operation.  It also accepts the current P3 R005 delivery receipt
without writing a compatibility job or changing any P3 authority: only the
legacy core's JSON reads receive a scoped, in-memory R003 header view while the
core runs.  Every serialized pin continues to identify the real R005 files.
"""

import argparse
import copy
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import runtime_parent_contract_v014 as core


TOOL_ROOT = Path(__file__).resolve().parent
ENTRY = Path(__file__).resolve()
MANIFEST = TOOL_ROOT / "release-manifest-v002.json"
CORE_ENTRY = TOOL_ROOT / "runtime_parent_contract_v014.py"
CORE_MANIFEST = TOOL_ROOT / "release-manifest-v001.json"
P3_R005_MANIFEST = (
    TOOL_ROOT.parent / "KKCharaP3FbxExporterV004" / "release-manifest-v005.json"
).resolve()

RELEASE = "R005"
RELEASE_STATUS = "READY_OFFLINE_ACCESSORY_RUNTIME_PARENT_V014_R005_ATOMIC_PENDING_CLEAN_GAME"
TERMINAL_STATUS = "PASS_OFFLINE_P4_ACCESSORY_RUNTIME_PARENT_AND_LIFECYCLE_V014_PENDING_CLEAN_GAME"
PREFLIGHT_STATUS = "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R005_ATOMIC_PREFLIGHT"
PREPARED_STATUS = "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R005_ATOMIC_PREPARED"
AUDIT_STATUS = "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_R005_ATOMIC_AUDIT"
RESULT_SCHEMA = "kkchara.accessory.runtime-parent-atomic-result.v014.r005"
PHASE_SCHEMA = "kkchara.accessory.runtime-parent-atomic-phase-authority.v014.r005"
PHASE_NAME = "p4-accessory-runtime-parent-atomic-phase-v014-r005.json"
RESULT_NAME = "p4-accessory-runtime-parent-atomic-result-v014-r005.json"
CORE_RESULT_NAME = "p4-accessory-runtime-parent-result-v014.json"
PREPARED_NAME = "prepared-p4-accessory-v014.json"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def load_json(path: Path) -> dict[str, Any]:
    path = path.resolve()
    require(path.is_file(), f"JSON is missing: {path}")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(value, dict), f"JSON root must be an object: {path}")
    return value


def pin(path: Path) -> dict[str, Any]:
    return core.pin(path.resolve())


def _assert_pin(row: Any, path: Path, label: str) -> None:
    require(isinstance(row, dict), f"{label} pin is missing")
    require(row == pin(path), f"{label} pin changed")


def _assert_pin_list(rows: Any, paths: list[Path], label: str) -> None:
    require(isinstance(rows, list), f"{label} pins are missing")
    expected = [pin(path) for path in sorted((item.resolve() for item in paths), key=lambda item: str(item).casefold())]
    require(rows == expected, f"{label} pin closure changed")


def _files(root: Path) -> list[Path]:
    require(root.is_dir(), f"Directory is missing: {root}")
    return [path.resolve() for path in root.rglob("*") if path.is_file()]


def _verify_manifest() -> dict[str, Any]:
    document = load_json(MANIFEST)
    require(document.get("schema") == "kkchara.tool-release-manifest.v1", "R005 manifest schema mismatch")
    require(document.get("tool") == "KKCharaAccessoryRuntimeV014", "R005 manifest tool mismatch")
    require(document.get("release") == RELEASE and document.get("status") == RELEASE_STATUS, "R005 release is not READY")
    require(document.get("productionAuthority") is False, "R005 cannot claim production authority")
    require(document.get("cleanGameRuntimeAccepted") is False, "R005 cannot claim clean-game acceptance")
    entry = document.get("entry")
    require(isinstance(entry, dict), "R005 manifest entry is missing")
    require(Path(str(entry.get("path", ""))).resolve() == ENTRY, "R005 manifest entry path mismatch")
    require(str(entry.get("sha256", "")).upper() == core.sha256(ENTRY), "R005 manifest entry hash mismatch")
    require(entry.get("commands") == [
        "validate --job <v5-job.json>",
        "build --job <v5-job.json>",
        "audit-existing --job <v5-job.json>",
    ], "R005 command ABI mismatch")
    predecessor = document.get("predecessor")
    require(isinstance(predecessor, dict), "R005 predecessor pin is missing")
    _assert_pin(predecessor.get("releaseManifest"), CORE_MANIFEST, "R004 release manifest")
    _assert_pin(predecessor.get("entry"), CORE_ENTRY, "R004 core entry")
    job_schema = document.get("jobSchema")
    require(isinstance(job_schema, dict), "R005 job schema pin is missing")
    _assert_pin(job_schema, TOOL_ROOT / "p4-accessory-job.schema.v5.runtime-parent-delta.json", "V014 job schema")
    plugin = document.get("plugin")
    require(isinstance(plugin, dict), "R005 plugin pin is missing")
    _assert_pin(plugin, TOOL_ROOT / "KKCharaAccessoryRuntimeV014R004.dll", "V014 R004 plugin")
    accepted = document.get("acceptedP3Releases")
    require(isinstance(accepted, list) and [row.get("release") for row in accepted] == ["R003", "R005"],
            "R005 accepted P3 release closure mismatch")
    r005 = accepted[1]
    require(r005.get("mode") == "R005_READ_ONLY_HEADER_VIEW_FOR_IMMUTABLE_R004_CORE",
            "P3 R005 compatibility mode changed")
    _assert_pin(r005.get("releaseManifest"), P3_R005_MANIFEST, "P3 R005 release manifest")
    require(r005.get("p3AuthorityFilesRewritten") is False and r005.get("compatibilityJobsWritten") is False,
            "R005 manifest permits a forbidden P3 or compatibility-job write")
    controller = document.get("controllerAbi")
    require(isinstance(controller, dict), "R005 Controller ABI is missing")
    require(controller.get("singlePublicCommand") == "build --job <v5-job.json>", "Controller build ABI changed")
    require(controller.get("publicTerminalStatus") == TERMINAL_STATUS, "Controller terminal marker changed")
    require(controller.get("publicOutputReceiptName") == CORE_RESULT_NAME, "Controller public receipt changed")
    require(controller.get("atomicReceiptName") == RESULT_NAME, "Atomic audit receipt name changed")
    require(controller.get("prepareIsInternal") is True and controller.get("partialOutputResumeAllowed") is False,
            "Controller atomic prepare policy changed")
    test = document.get("test")
    require(isinstance(test, dict), "R005 test authority is missing")
    test_path = TOOL_ROOT / "test_runtime_parent_contract_v014_r005.py"
    expected_test = pin(test_path)
    require(
        {key: test.get(key) for key in ("path", "bytes", "sha256")} == expected_test,
        "R005 test authority changed",
    )
    require(document.get("stageBoundary") == {
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }, "R005 stage boundary changed")
    return document


def _verify_p3_r005_manifest(path: Path, expected_sha: str) -> dict[str, Any]:
    path = path.resolve()
    require(path == P3_R005_MANIFEST, "P3 R005 must use the canonical release manifest")
    require(path.is_file() and core.sha256(path) == expected_sha, "P3 R005 release manifest changed")
    document = load_json(path)
    require(document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1", "P3 R005 manifest schema mismatch")
    require(document.get("tool") == "KKCharaP3FbxExporterV004", "P3 R005 manifest tool mismatch")
    require(document.get("release") == "R005", "P3 release is not R005")
    require(document.get("status") == "READY_P3_FBX_EXPORTER_V004_R005", "P3 R005 release is not READY")
    require(document.get("productionAuthority") is True, "P3 R005 is not production authority")
    require(Path(str(document.get("authorityRoot", ""))).resolve() == path.parent, "P3 R005 authority root mismatch")
    for section in ("files", "dependencies"):
        rows = document.get(section)
        require(isinstance(rows, list) and rows, f"P3 R005 manifest {section} is empty")
        for index, row in enumerate(rows):
            require(isinstance(row, dict), f"P3 R005 {section}[{index}] is invalid")
            dependency = Path(str(row.get("path", ""))).resolve()
            expected = core.require_sha(row.get("sha256"), f"P3 R005 {section}[{index}].sha256")
            require(dependency.is_file() and core.sha256(dependency) == expected, f"P3 R005 dependency changed: {dependency}")
    return document


def _p3_mode(document: dict[str, Any]) -> str:
    release_path = Path(str(document.get("p3ReleaseManifest", ""))).resolve()
    release_hash = core.require_sha(document.get("p3ReleaseManifestSha256"), "p3ReleaseManifestSha256")
    receipt_path = Path(str(document.get("p3DeliveryReceipt", ""))).resolve()
    receipt_hash = core.require_sha(document.get("p3DeliveryReceiptSha256"), "p3DeliveryReceiptSha256")
    require(release_path.is_file() and core.sha256(release_path) == release_hash, "P3 release manifest changed")
    require(receipt_path.is_file() and core.sha256(receipt_path) == receipt_hash, "P3 delivery receipt changed")
    release = load_json(release_path)
    receipt = load_json(receipt_path)
    if release.get("release") == "R003":
        require(release.get("status") == core.P3_RELEASE_STATUS, "P3 R003 release is not READY")
        return "DIRECT_R003"
    require(release.get("release") == "R005", "Only P3 R003 and R005 are supported")
    _verify_p3_r005_manifest(release_path, release_hash)
    require(receipt.get("schema") == "kkchara.p3-p4-fbx-delivery-receipt.v4", "P3 R005 receipt schema mismatch")
    require(receipt.get("status") == core.P3_RECEIPT_STATUS, "P3 R005 receipt is not ready for P4")
    tool = receipt.get("tool")
    require(isinstance(tool, dict) and tool.get("release") == "R005", "P3 delivery receipt is not R005")
    require(Path(str(tool.get("releaseManifest", ""))).resolve() == release_path, "P3 R005 receipt manifest path mismatch")
    require(str(tool.get("releaseManifestSha256", "")).upper() == release_hash, "P3 R005 receipt manifest hash mismatch")
    if "releaseRegression" in tool:
        require(tool.get("releaseRegression") is False, "P3 R005 regression evidence is forbidden")
    require(receipt.get("p4Allowed") is True, "P3 R005 receipt does not allow P4")
    require(receipt.get("p5Allowed") is False and receipt.get("packageAllowed") is False and receipt.get("deployAllowed") is False,
            "P3 R005 receipt crossed its stage boundary")
    require(isinstance(receipt.get("slots"), list) and receipt["slots"], "P3 R005 receipt has no slots")
    return "R005_READ_ONLY_HEADER_VIEW_FOR_IMMUTABLE_R004_CORE"


@contextmanager
def _core_compatibility_view(document: dict[str, Any], mode: str) -> Iterator[None]:
    """Expose R005 headers as R003 only inside the immutable core's JSON reads."""
    if mode == "DIRECT_R003":
        yield
        return
    release_path = Path(str(document["p3ReleaseManifest"])).resolve()
    receipt_path = Path(str(document["p3DeliveryReceipt"])).resolve()
    original = core.load_json

    def compatible(path: Path) -> dict[str, Any]:
        resolved = path.resolve()
        value = original(resolved)
        if resolved == release_path:
            value = copy.deepcopy(value)
            value["release"] = "R003"
            value["status"] = core.P3_RELEASE_STATUS
        elif resolved == receipt_path:
            value = copy.deepcopy(value)
            value.setdefault("tool", {})["release"] = "R003"
            value["tool"]["releaseRegression"] = False
        return value

    core.load_json = compatible
    try:
        yield
    finally:
        core.load_json = original


def _paths(document: dict[str, Any]) -> dict[str, Path]:
    return core.legacy._p4_paths(core.base_v1(document))


def _p3_authority_paths(document: dict[str, Any]) -> list[Path]:
    paths = {
        Path(str(document["p3ReleaseManifest"])).resolve(),
        Path(str(document["p3DeliveryReceipt"])).resolve(),
        Path(str(document["materialContract"]["p3MaterialHandoff"])).resolve(),
    }
    for item in document["items"]:
        paths.add(Path(str(item["runtimeParent"]["p3RuntimeParentAuthority"])).resolve())
    return sorted(paths, key=lambda item: str(item).casefold())


def _validate(job_path: Path, *, require_output_absent: bool) -> tuple[dict[str, Any], dict[str, Any], str]:
    _verify_manifest()
    job_path = job_path.resolve()
    document = load_json(job_path)
    mode = _p3_mode(document)
    with _core_compatibility_view(document, mode):
        audit = core.validate_job(document, verify_files=True, require_output_absent=require_output_absent)
    return document, audit, mode


def validate_job(job_path: Path) -> dict[str, Any]:
    document, audit, mode = _validate(job_path, require_output_absent=True)
    return {
        **audit,
        "status": PREFLIGHT_STATUS,
        "release": RELEASE,
        "p3CompatibilityMode": mode,
        "releaseManifest": pin(MANIFEST),
        "entry": pin(ENTRY),
        "legacyCore": pin(CORE_ENTRY),
        "outputRoot": str(_paths(document)["root"]),
    }


def _verify_prepared(job_path: Path, document: dict[str, Any], mode: str) -> tuple[Path, list[Path]]:
    paths = _paths(document)
    prepared = paths["root"] / PREPARED_NAME
    require(prepared.is_file(), "Immutable V014 core did not create its prepared authority")
    prepared_document = load_json(prepared)
    _assert_pin(prepared_document.get("job"), job_path, "prepared job")
    audit = prepared_document.get("audit")
    require(isinstance(audit, dict) and audit.get("status") == "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_PREFLIGHT",
            "Immutable V014 core prepared audit did not pass")
    _assert_pin(audit.get("p3ReleaseManifest"), Path(document["p3ReleaseManifest"]), "prepared P3 release")
    _assert_pin(audit.get("p3DeliveryReceipt"), Path(document["p3DeliveryReceipt"]), "prepared P3 receipt")
    with _core_compatibility_view(document, mode):
        expected_scripts = core.make_scripts(document)
    actual_paths: list[Path] = []
    for name, expected in expected_scripts.items():
        path = paths["scripts"] / name
        require(path.is_file() and path.read_text(encoding="utf-8") == expected, f"Prepared script changed: {name}")
        actual_paths.append(path.resolve())
    require({path.name for path in _files(paths["scripts"])} == set(expected_scripts), "Prepared script set is stale or incomplete")
    require(not any(paths[key].exists() for key in ("stage01", "stage02", "stage03", "stage04", "stage05", "final")),
            "A prepared output root already contains a stage bundle")
    return prepared.resolve(), sorted(actual_paths, key=lambda item: str(item).casefold())


def _write_phase_authority(job_path: Path, document: dict[str, Any], mode: str, prepared: Path, scripts: list[Path]) -> Path:
    paths = _paths(document)
    phase_path = paths["root"] / PHASE_NAME
    require(not phase_path.exists(), "Atomic phase authority already exists; use a new outputRoot")
    phase = {
        "schema": PHASE_SCHEMA,
        "status": PREPARED_STATUS,
        "release": RELEASE,
        "job": pin(job_path),
        "outputRoot": str(paths["root"]),
        "releaseManifest": pin(MANIFEST),
        "entry": pin(ENTRY),
        "legacyCore": pin(CORE_ENTRY),
        "legacyReleaseManifest": pin(CORE_MANIFEST),
        "prepared": pin(prepared),
        "preparedScripts": [pin(path) for path in scripts],
        "p3CompatibilityMode": mode,
        "p3Authorities": [pin(path) for path in _p3_authority_paths(document)],
        "p3AuthorityFilesRewritten": False,
        "compatibilityJobsWritten": False,
        "corePrepareCompleted": True,
        "coreRunStarted": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    phase_path.write_text(json.dumps(phase, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return phase_path.resolve()


def _build_atomic_receipt(
    job_path: Path,
    document: dict[str, Any],
    mode: str,
    phase_path: Path,
    run_result: dict[str, Any],
) -> Path:
    paths = _paths(document)
    child_path = paths["root"] / CORE_RESULT_NAME
    result_path = paths["root"] / RESULT_NAME
    require(child_path.is_file(), "Immutable V014 child result is missing")
    require(paths["final"].is_file(), "Immutable V014 final bundle is missing")
    require(not result_path.exists(), "Atomic result already exists; use a new outputRoot")
    child = load_json(child_path)
    require(child.get("schema") == core.RESULT_SCHEMA and child.get("status") == TERMINAL_STATUS,
            "Immutable V014 child result did not reach its terminal")
    _assert_pin(child.get("job"), job_path, "child job")
    _assert_pin(child.get("runner"), CORE_ENTRY, "child core runner")
    _assert_pin(child.get("finalBundle"), paths["final"], "child final bundle")
    require(run_result.get("status") == TERMINAL_STATUS, "Immutable V014 run returned the wrong terminal")
    _assert_pin(run_result.get("receipt"), child_path, "returned child result")
    receipt = {
        "schema": RESULT_SCHEMA,
        "status": TERMINAL_STATUS,
        "atomicAuditStatus": AUDIT_STATUS,
        "release": RELEASE,
        "productionAuthority": False,
        "cleanGameRuntimeAccepted": False,
        "job": pin(job_path),
        "outputRoot": str(paths["root"]),
        "releaseManifest": pin(MANIFEST),
        "entry": pin(ENTRY),
        "legacyCore": pin(CORE_ENTRY),
        "legacyReleaseManifest": pin(CORE_MANIFEST),
        "phaseAuthority": pin(phase_path),
        "prepared": pin(paths["root"] / PREPARED_NAME),
        "childResult": pin(child_path),
        "finalBundle": pin(paths["final"]),
        "scripts": [pin(path) for path in sorted(_files(paths["scripts"]), key=lambda item: str(item).casefold())],
        "reports": [pin(path) for path in sorted(_files(paths["reports"]), key=lambda item: str(item).casefold())],
        "logs": [pin(path) for path in sorted(_files(paths["logs"]), key=lambda item: str(item).casefold())],
        "stages": run_result.get("stages"),
        "p3CompatibilityMode": mode,
        "p3Authorities": [pin(path) for path in _p3_authority_paths(document)],
        "p3AuthorityFilesRewritten": False,
        "compatibilityJobsWritten": False,
        "coreValidatePrepareRunAtomic": True,
        "controllerPublicOutputReceipt": pin(child_path),
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    result_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result_path.resolve()


def build_job(job_path: Path) -> dict[str, Any]:
    job_path = job_path.resolve()
    document, _, mode = _validate(job_path, require_output_absent=True)
    original_job_pin = pin(job_path)
    with _core_compatibility_view(document, mode):
        prepared_result = core.prepare_job(job_path)
    require(prepared_result.get("status") == "PASS_P4_ACCESSORY_RUNTIME_PARENT_V014_PREPARED",
            "Immutable V014 core did not finish prepare")
    prepared, scripts = _verify_prepared(job_path, document, mode)
    phase_path = _write_phase_authority(job_path, document, mode, prepared, scripts)
    require(pin(job_path) == original_job_pin, "Job changed between atomic validate and run")
    with _core_compatibility_view(document, mode):
        run_result = core.run_job(job_path)
    require(pin(job_path) == original_job_pin, "Job changed while the immutable V014 core ran")
    atomic_path = _build_atomic_receipt(job_path, document, mode, phase_path, run_result)
    audit = audit_existing(job_path)
    return {
        **run_result,
        "status": TERMINAL_STATUS,
        "release": RELEASE,
        "receipt": pin(_paths(document)["root"] / CORE_RESULT_NAME),
        "atomicReceipt": pin(atomic_path),
        "atomicAuditStatus": audit["atomicAuditStatus"],
        "p3CompatibilityMode": mode,
    }


def audit_existing(job_path: Path) -> dict[str, Any]:
    job_path = job_path.resolve()
    document, core_audit, mode = _validate(job_path, require_output_absent=False)
    paths = _paths(document)
    prepared_path = paths["root"] / PREPARED_NAME
    phase_path = paths["root"] / PHASE_NAME
    child_path = paths["root"] / CORE_RESULT_NAME
    result_path = paths["root"] / RESULT_NAME
    for path, label in (
        (prepared_path, "prepared authority"),
        (phase_path, "atomic phase authority"),
        (child_path, "immutable child result"),
        (result_path, "atomic result"),
        (paths["final"], "final bundle"),
    ):
        require(path.is_file(), f"{label} is missing: {path}")

    phase = load_json(phase_path)
    require(phase.get("schema") == PHASE_SCHEMA and phase.get("status") == PREPARED_STATUS,
            "Atomic phase authority header mismatch")
    _assert_pin(phase.get("job"), job_path, "phase job")
    _assert_pin(phase.get("releaseManifest"), MANIFEST, "phase manifest")
    _assert_pin(phase.get("entry"), ENTRY, "phase entry")
    _assert_pin(phase.get("legacyCore"), CORE_ENTRY, "phase legacy core")
    _assert_pin(phase.get("legacyReleaseManifest"), CORE_MANIFEST, "phase legacy manifest")
    _assert_pin(phase.get("prepared"), prepared_path, "phase prepared")
    require(phase.get("p3CompatibilityMode") == mode, "Phase P3 compatibility mode changed")
    _assert_pin_list(phase.get("p3Authorities"), _p3_authority_paths(document), "phase P3 authorities")
    require(phase.get("p3AuthorityFilesRewritten") is False and phase.get("compatibilityJobsWritten") is False,
            "Phase authority claims a forbidden P3 or compatibility-job write")
    prepared = load_json(prepared_path)
    _assert_pin(prepared.get("job"), job_path, "prepared job")
    prepared_script_paths = [Path(row["path"]).resolve() for row in phase.get("preparedScripts", [])]
    _assert_pin_list(phase.get("preparedScripts"), prepared_script_paths, "prepared scripts")

    child = load_json(child_path)
    require(child.get("schema") == core.RESULT_SCHEMA and child.get("status") == TERMINAL_STATUS,
            "Immutable child result header mismatch")
    _assert_pin(child.get("job"), job_path, "child job")
    _assert_pin(child.get("runner"), CORE_ENTRY, "child core runner")
    _assert_pin(child.get("p3ReleaseManifest"), Path(document["p3ReleaseManifest"]), "child P3 release")
    _assert_pin(child.get("p3DeliveryReceipt"), Path(document["p3DeliveryReceipt"]), "child P3 receipt")
    _assert_pin(child.get("finalBundle"), paths["final"], "child final bundle")
    child_reports = child.get("reports")
    require(isinstance(child_reports, list) and child_reports, "Immutable child reports are missing")
    for index, row in enumerate(child_reports):
        require(isinstance(row, dict) and "path" in row, f"Child report pin is invalid: {index}")
        _assert_pin(row, Path(row["path"]), f"child report {index}")

    result = load_json(result_path)
    require(result.get("schema") == RESULT_SCHEMA and result.get("status") == TERMINAL_STATUS,
            "Atomic result header mismatch")
    require(result.get("atomicAuditStatus") == AUDIT_STATUS and result.get("release") == RELEASE,
            "Atomic result release marker mismatch")
    require(result.get("productionAuthority") is False and result.get("cleanGameRuntimeAccepted") is False,
            "Atomic result crossed the runtime acceptance boundary")
    require(Path(str(result.get("outputRoot", ""))).resolve() == paths["root"].resolve(), "Atomic outputRoot mismatch")
    _assert_pin(result.get("job"), job_path, "atomic job")
    _assert_pin(result.get("releaseManifest"), MANIFEST, "atomic manifest")
    _assert_pin(result.get("entry"), ENTRY, "atomic entry")
    _assert_pin(result.get("legacyCore"), CORE_ENTRY, "atomic legacy core")
    _assert_pin(result.get("legacyReleaseManifest"), CORE_MANIFEST, "atomic legacy manifest")
    _assert_pin(result.get("phaseAuthority"), phase_path, "atomic phase")
    _assert_pin(result.get("prepared"), prepared_path, "atomic prepared")
    _assert_pin(result.get("childResult"), child_path, "atomic child result")
    _assert_pin(result.get("controllerPublicOutputReceipt"), child_path, "Controller public child result")
    _assert_pin(result.get("finalBundle"), paths["final"], "atomic final bundle")
    _assert_pin_list(result.get("scripts"), _files(paths["scripts"]), "atomic scripts")
    _assert_pin_list(result.get("reports"), _files(paths["reports"]), "atomic reports")
    _assert_pin_list(result.get("logs"), _files(paths["logs"]), "atomic logs")
    _assert_pin_list(result.get("p3Authorities"), _p3_authority_paths(document), "atomic P3 authorities")
    require(result.get("p3CompatibilityMode") == mode, "Atomic P3 compatibility mode changed")
    require(result.get("p3AuthorityFilesRewritten") is False and result.get("compatibilityJobsWritten") is False,
            "Atomic result claims a forbidden P3 or compatibility-job write")
    require(result.get("coreValidatePrepareRunAtomic") is True, "Atomic core phase closure is absent")
    require(result.get("p5Allowed") is False and result.get("packageAllowed") is False and result.get("deployAllowed") is False,
            "Atomic result crossed its stage boundary")
    return {
        **core_audit,
        "status": TERMINAL_STATUS,
        "release": RELEASE,
        "atomicAuditStatus": AUDIT_STATUS,
        "p3CompatibilityMode": mode,
        "receipt": pin(child_path),
        "atomicReceipt": pin(result_path),
        "finalBundle": str(paths["final"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the atomic R005 adapter for immutable Accessory V014 R004")
    parser.add_argument("command", choices=("validate", "build", "audit-existing"))
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args()
    functions = {
        "validate": validate_job,
        "build": build_job,
        "audit-existing": audit_existing,
    }
    result = functions[args.command](args.job.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
