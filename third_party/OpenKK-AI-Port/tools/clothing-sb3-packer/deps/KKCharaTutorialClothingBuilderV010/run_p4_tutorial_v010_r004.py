from __future__ import annotations

"""V010 R004 atomic clothing adapter for missing state hosts and sole-rig PPtrs."""

import argparse
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping


TOOL_ROOT = Path(__file__).resolve().parent
ENTRY_PATH = Path(__file__).resolve()
MANIFEST_PATH = TOOL_ROOT / "release-manifest-v004.json"
STATE_ADAPTER = TOOL_ROOT / "state_host_and_rig_map_v010_r004.py"
STATE_PLUGIN_SOURCE = TOOL_ROOT / "KKCharaP4StateHostAndRigMapV001.cs"
STATE_PLUGIN = TOOL_ROOT / "KKCharaP4StateHostAndRigMapV001.dll"
STATE_PLUGIN_BUILD = TOOL_ROOT / "build_state_host_and_rig_map_v001.ps1"
R004_TEST = TOOL_ROOT / "test_run_p4_tutorial_v010_r004.py"
PREDECESSOR_MANIFEST = TOOL_ROOT / "release-manifest-v003.json"
PREDECESSOR_ENTRY = TOOL_ROOT / "run_p4_tutorial_v010_r003.py"
CORE_MANIFEST = TOOL_ROOT / "release-manifest-v001.json"
CORE_ENTRY = TOOL_ROOT / "run_p4_tutorial_v010.py"

RELEASE_STATUS = "READY_NON_PRODUCTION_P4_CLOTHING_STATE_HOST_AND_SOLE_RIG_ADAPTER_V010_R004"
VALIDATED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R004_VALIDATED"
PREPARED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R004_PREPARED"
ADAPTER_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R004"
PREPARED_SCHEMA = "kkchara.p4-clothing-atomic-adapter-prepared.v4"
RESULT_SCHEMA = "kkchara.p4-clothing-atomic-adapter-result.v4"
PREPARED_NAME = "prepared-p4-tutorial-r004.json"
RESULT_NAME = "p4-clothing-atomic-adapter-result-r004.json"


def _imports() -> tuple[Any, Any, Any, Any, Any]:
    root = str(TOOL_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import release_identity_v010 as identity
    import run_p4_tutorial_v010_r002 as r002
    import run_p4_tutorial_v010_r003 as r003
    import state_host_and_rig_map_v010_r004 as state_adapter
    import tutorial_clothing_v010 as core

    return core, identity, r002, r003, state_adapter


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _read_object(path: Path) -> dict[str, Any]:
    resolved = path.resolve()
    _require(resolved.is_file(), f"JSON file is missing: {resolved}")
    value = json.loads(resolved.read_text(encoding="utf-8-sig"))
    _require(isinstance(value, dict), f"JSON root must be an object: {resolved}")
    return value


def _pin(path: Path) -> dict[str, Any]:
    _core, _identity, _r002, r003, _state_adapter = _imports()
    return r003._pin(path.resolve())


_FILE_ROLES = {
    "atomicAdapterR004": ENTRY_PATH,
    "stateHostAndRigMapAdapterR004": STATE_ADAPTER,
    "stateHostAndRigMapPluginSourceV001": STATE_PLUGIN_SOURCE,
    "stateHostAndRigMapPluginV001": STATE_PLUGIN,
    "stateHostAndRigMapPluginBuildV001": STATE_PLUGIN_BUILD,
    "focusedRegressionR004": R004_TEST,
    "immutableAtomicPredecessorManifestR003": PREDECESSOR_MANIFEST,
    "immutableAtomicPredecessorEntryR003": PREDECESSOR_ENTRY,
    "immutableCoreReleaseManifestR001": CORE_MANIFEST,
    "immutableCoreEntryR001": CORE_ENTRY,
}


def verify_release_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    core, identity, _r002, r003, _state_adapter = _imports()
    del core
    document = _read_object(path.resolve())
    expected = {
        "schema", "tool", "release", "status", "productionAuthority", "authorityRoot",
        "entry", "entrySha256", "entryBytes", "commands", "files", "predecessorAuthority",
        "underlyingAuthority", "fix", "boundaries",
    }
    _require(set(document) == expected, "R004 release manifest fields are not closed")
    _require(document.get("schema") == "kkchara.p4-clothing-atomic-adapter-release-manifest.v4", "R004 manifest schema mismatch")
    _require(document.get("tool") == "KKCharaTutorialClothingBuilderV010" and document.get("release") == "R004", "R004 release identity mismatch")
    _require(document.get("status") == RELEASE_STATUS and document.get("productionAuthority") is False, "R004 release status changed")
    _require(Path(str(document.get("authorityRoot", ""))).resolve() == TOOL_ROOT, "R004 authority root changed")
    _require(Path(str(document.get("entry", ""))).resolve() == ENTRY_PATH, "R004 entry changed")
    _require(document.get("entrySha256") == _r002.sha256_file(ENTRY_PATH) and document.get("entryBytes") == ENTRY_PATH.stat().st_size, "R004 entry identity changed")
    _require(document.get("commands") == ["validate --job <job.json>", "build --job <job.json>", "audit-existing --job <job.json>"], "R004 command ABI changed")

    rows = document.get("files")
    _require(isinstance(rows, list) and len(rows) == len(_FILE_ROLES), "R004 file role count changed")
    by_role: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {"role", "path", "bytes", "sha256"}, "R004 file row is not closed")
        role = str(row.get("role", ""))
        _require(role in _FILE_ROLES and role not in by_role, f"R004 file role is unknown or duplicated: {role}")
        by_role[role] = row
    for role, expected_path in _FILE_ROLES.items():
        _r002._verify_pin({key: by_role[role][key] for key in ("path", "bytes", "sha256")}, expected_path, f"R004 files.{role}")

    predecessor_release = r003.verify_release_manifest(PREDECESSOR_MANIFEST)
    predecessor = document.get("predecessorAuthority")
    _require(isinstance(predecessor, dict) and set(predecessor) == {"toolRelease", "releaseManifest", "entry"}, "R004 predecessor authority changed")
    _require(predecessor.get("toolRelease") == "KKCharaTutorialClothingBuilderV010_R003", "R004 predecessor release changed")
    _r002._verify_pin(predecessor.get("releaseManifest"), PREDECESSOR_MANIFEST, "R004 predecessor manifest")
    _r002._verify_pin(predecessor.get("entry"), PREDECESSOR_ENTRY, "R004 predecessor entry")
    _require(predecessor_release["manifest"] == _pin(PREDECESSOR_MANIFEST), "R004 predecessor manifest does not reopen")
    _require(predecessor_release["entry"] == _pin(PREDECESSOR_ENTRY), "R004 predecessor entry does not reopen")

    core_release = identity.verify_release_manifest(CORE_MANIFEST)
    underlying = document.get("underlyingAuthority")
    _require(isinstance(underlying, dict) and set(underlying) == {"toolRelease", "releaseManifest", "entry"}, "R004 underlying authority changed")
    _require(underlying.get("toolRelease") == "KKCharaTutorialClothingBuilderV010_R001", "R004 core release changed")
    _r002._verify_pin(underlying.get("releaseManifest"), CORE_MANIFEST, "R004 core manifest")
    _r002._verify_pin(underlying.get("entry"), CORE_ENTRY, "R004 core entry")
    _require(core_release["manifest"] == _pin(CORE_MANIFEST) and core_release["entry"] == _pin(CORE_ENTRY), "R004 core does not reopen")

    _require(document.get("fix") == {
        "missingHalfStateHostCompleted": True,
        "normalLocalTransformAndGameObjectAttributesCopied": True,
        "rendererMeshMaterialMonoBehaviourCloned": False,
        "independentHalfRendererPPtrsReboundByValidatedMap": True,
        "halfMeshMetadataModified": False,
    }, "R004 fix declaration changed")
    _require(document.get("boundaries") == {
        "immutableCoreFilesModified": False,
        "structureScriptAdapted": True,
        "projectJobRewrite": False,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }, "R004 boundaries changed")
    return {
        "status": RELEASE_STATUS,
        "manifest": _pin(path.resolve()),
        "entry": _pin(ENTRY_PATH),
        "stateAdapter": _pin(STATE_ADAPTER),
        "statePlugin": _pin(STATE_PLUGIN),
        "predecessorManifest": _pin(PREDECESSOR_MANIFEST),
        "predecessorEntry": _pin(PREDECESSOR_ENTRY),
        "underlyingManifest": _pin(CORE_MANIFEST),
        "underlyingEntry": _pin(CORE_ENTRY),
    }


@contextmanager
def _r004_core(document: Mapping[str, Any]) -> Iterator[tuple[Any, Any, Any, Any]]:
    _core, _identity, r002, r003, state_adapter = _imports()
    with r003._state_local_core(document) as (core, identity, predecessor_r002):
        _require(predecessor_r002 is r002, "R004 R002 dependency identity changed")
        inherited_make_scripts = core.make_p4_scripts

        def r004_scripts(job_document: dict[str, Any]) -> dict[str, str]:
            return state_adapter.patch_scripts(job_document, inherited_make_scripts(job_document), core)

        core.make_p4_scripts = r004_scripts
        try:
            yield core, identity, r002, r003
        finally:
            core.make_p4_scripts = inherited_make_scripts


def _paths(document: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    root = Path(str(document.get("outputRoot", ""))).resolve()
    return root, root / PREPARED_NAME, root / RESULT_NAME


def _state_closure(document: Mapping[str, Any], core: Any) -> dict[str, Any] | None:
    _core, _identity, _r002, _r003, state_adapter = _imports()
    return state_adapter.closure(document, core)


def _prepared_receipt(
    job: Path,
    document: dict[str, Any],
    core: Any,
    r002: Any,
    *,
    require_stage_outputs_absent: bool,
) -> dict[str, Any]:
    release = verify_release_manifest()
    core_prepared, scripts = r002._verify_core_prepared(
        job,
        document,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )
    _root, _prepared, _result = _paths(document)
    return {
        "schema": PREPARED_SCHEMA,
        "status": PREPARED_STATUS,
        "job": _pin(job),
        "outputRoot": str(Path(document["outputRoot"]).resolve()),
        "corePreparedManifest": core_prepared,
        "preparedScripts": scripts,
        "stateMaterialHandoffClosure": _imports()[3]._state_handoff_pins(document),
        "stateMaterialTextureClosure": _imports()[3]._texture_source_pins(document),
        "stateHostAndRigClosure": _state_closure(document, core),
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateHostAndRigAdapter": release["stateAdapter"],
        "stateHostAndRigPlugin": release["statePlugin"],
        "predecessorReleaseManifest": release["predecessorManifest"],
        "predecessorEntry": release["predecessorEntry"],
        "underlyingReleaseManifest": release["underlyingManifest"],
        "underlyingEntry": release["underlyingEntry"],
        "immutableCoreFilesModified": False,
        "structureScriptAdapted": True,
        "terminalMarkerChanged": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def _verify_prepared(job: Path, document: dict[str, Any], core: Any, r002: Any, *, require_stage_outputs_absent: bool) -> dict[str, Any]:
    _root, prepared_path, _result = _paths(document)
    receipt = _read_object(prepared_path)
    expected = _prepared_receipt(
        job,
        document,
        core,
        r002,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )
    _require(receipt == expected, "R004 prepared receipt or state-host/rig closure changed")
    return receipt


def _adapter_result(job: Path, document: dict[str, Any], core: Any, child: Mapping[str, Any]) -> dict[str, Any]:
    release = verify_release_manifest()
    _root, prepared_path, _result = _paths(document)
    r003 = _imports()[3]
    return {
        "schema": RESULT_SCHEMA,
        "status": ADAPTER_STATUS,
        "terminalStatus": child["terminalStatus"],
        "structureVariant": child["structureVariant"],
        "statePolicy": child["statePolicy"],
        "job": _pin(job),
        "preparedReceipt": _pin(prepared_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "stateMaterialHandoffClosure": r003._state_handoff_pins(document),
        "stateMaterialTextureClosure": r003._texture_source_pins(document),
        "stateHostAndRigClosure": _state_closure(document, core),
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateHostAndRigAdapter": release["stateAdapter"],
        "stateHostAndRigPlugin": release["statePlugin"],
        "predecessorReleaseManifest": release["predecessorManifest"],
        "predecessorEntry": release["predecessorEntry"],
        "underlyingReleaseManifest": child["underlyingReleaseManifest"],
        "underlyingEntry": child["underlyingEntry"],
        "immutableCoreFilesModified": False,
        "structureScriptAdapted": True,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def validate_job(job_path: Path, *, require_output_absent: bool = True) -> dict[str, Any]:
    release = verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    with _r004_core(document) as (core, _identity, _r002, r003):
        audit = core.validate_p4_job(document, verify_files=True, require_output_absent=require_output_absent)
        state_closure = _state_closure(document, core)
    return {
        **audit,
        "status": VALIDATED_STATUS,
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateMaterialHandoffClosure": r003._state_handoff_pins(document),
        "stateMaterialTextureClosure": r003._texture_source_pins(document),
        "stateHostAndRigClosure": state_closure,
        "stateHostAndRigPlugin": release["statePlugin"],
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def build_job(job_path: Path) -> dict[str, Any]:
    verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    with _r004_core(document) as (core, identity, r002, r003):
        core.validate_p4_job(document, verify_files=True, require_output_absent=True)
        prepared = core.prepare_p4_job(job)
        _require(prepared.get("status") == "PASS_KKLIVE_P4_TUTORIAL_SCRIPTS_PREPARED", "V010 core preparation did not pass")
        _require(prepared.get("scriptCount") == len(r002._expected_scripts(core, document)), "V010 prepared script count changed")
        _root, prepared_path, result_path = _paths(document)
        r002._write_json_new(
            prepared_path,
            _prepared_receipt(
                job,
                document,
                core,
                r002,
                require_stage_outputs_absent=True,
            ),
        )
        _verify_prepared(job, document, core, r002, require_stage_outputs_absent=True)
        core_result = core.run_p4_job(job)
        expected_status = core.P4_STRUCTURE_STATUS_V3 if document["schema"] == core.P4_JOB_SCHEMA_V3 else core.P4_STRUCTURE_STATUS_V4
        _require(core_result.get("status") == expected_status, "V010 child terminal changed")
        child = r003._audit_child(job, document, core, identity, r002)
        r002._write_json_new(result_path, _adapter_result(job, document, core, child))
    audited = audit_existing(job)
    return {**audited, "coreResult": {"status": core_result.get("status"), "authorityResult": core_result.get("authorityResult"), "authorityResultSha256": core_result.get("authorityResultSha256")}}


def audit_existing(job_path: Path) -> dict[str, Any]:
    verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    with _r004_core(document) as (core, identity, r002, r003):
        _verify_prepared(job, document, core, r002, require_stage_outputs_absent=False)
        child = r003._audit_child(job, document, core, identity, r002)
        _root, _prepared, result_path = _paths(document)
        recorded = _read_object(result_path)
        expected = _adapter_result(job, document, core, child)
        _require(recorded == expected, "R004 adapter result changed after build")
        material_handoff_closure = r003._state_handoff_pins(document)
        material_texture_closure = r003._texture_source_pins(document)
        state_closure = _state_closure(document, core)
    return {
        "status": child["terminalStatus"],
        "terminalStatus": child["terminalStatus"],
        "adapterStatus": ADAPTER_STATUS,
        "structureVariant": child["structureVariant"],
        "statePolicy": child["statePolicy"],
        "adapterReceipt": _pin(result_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "stateMaterialHandoffClosure": material_handoff_closure,
        "stateMaterialTextureClosure": material_texture_closure,
        "stateHostAndRigClosure": state_closure,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the V010 R004 state-host and sole-rig clothing adapter")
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
