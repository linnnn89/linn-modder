from __future__ import annotations

"""Atomic V010 R003 clothing adapter with state-local material/texture closure.

R003 preserves the immutable R001 files and V3/V4 child terminal markers.  It
replaces the singular P3 material-handoff validator and the FBX texture-list
index assumption during validation, preparation, execution, and receipt reopen,
then records both state authorities and every consumed source texture in its
own atomic sidecar.
"""

import argparse
import json
import re
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping


TOOL_ROOT = Path(__file__).resolve().parent
ENTRY_PATH = Path(__file__).resolve()
MANIFEST_PATH = TOOL_ROOT / "release-manifest-v003.json"
STATE_VALIDATOR = TOOL_ROOT / "state_material_handoff_v010_r003.py"
SEMANTIC_TEXTURE_IMPORT = TOOL_ROOT / "semantic_texture_import_v010_r003.py"
R003_TEST = TOOL_ROOT / "test_run_p4_tutorial_v010_r003.py"
PREDECESSOR_MANIFEST = TOOL_ROOT / "release-manifest-v002.json"
PREDECESSOR_ENTRY = TOOL_ROOT / "run_p4_tutorial_v010_r002.py"
CORE_MANIFEST = TOOL_ROOT / "release-manifest-v001.json"
CORE_ENTRY = TOOL_ROOT / "run_p4_tutorial_v010.py"
CORE_BUILDER = TOOL_ROOT / "tutorial_clothing_v010.py"
CORE_IDENTITY = TOOL_ROOT / "release_identity_v010.py"

RELEASE_STATUS = "READY_NON_PRODUCTION_P4_CLOTHING_STATE_MATERIAL_AND_TEXTURE_ADAPTER_V010_R003"
PREPARED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R003_PREPARED"
VALIDATED_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R003_VALIDATED"
ADAPTER_RESULT_STATUS = "PASS_KKLIVE_P4_CLOTHING_ATOMIC_ADAPTER_V010_R003"
PREPARED_SCHEMA = "kkchara.p4-clothing-atomic-adapter-prepared.v3"
RESULT_SCHEMA = "kkchara.p4-clothing-atomic-adapter-result.v3"
PREPARED_NAME = "prepared-p4-tutorial-r003.json"
RESULT_NAME = "p4-clothing-atomic-adapter-result-r003.json"


def _imports() -> tuple[Any, Any, Any, Any, Any]:
    root = str(TOOL_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)
    import release_identity_v010 as identity
    import run_p4_tutorial_v010_r002 as predecessor
    import semantic_texture_import_v010_r003 as semantic_texture
    import state_material_handoff_v010_r003 as state_material
    import tutorial_clothing_v010 as core

    return core, identity, predecessor, semantic_texture, state_material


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
    _core, _identity, predecessor, _semantic_texture, _state_material = _imports()
    return predecessor.pin(path.resolve())


_FILE_ROLES = {
    "atomicAdapterR003": ENTRY_PATH,
    "stateMaterialValidatorR003": STATE_VALIDATOR,
    "semanticTextureImportR003": SEMANTIC_TEXTURE_IMPORT,
    "focusedRegressionR003": R003_TEST,
    "immutableAtomicPredecessorManifestR002": PREDECESSOR_MANIFEST,
    "immutableAtomicPredecessorEntryR002": PREDECESSOR_ENTRY,
    "immutableCoreReleaseManifestR001": CORE_MANIFEST,
    "immutableCoreEntryR001": CORE_ENTRY,
    "immutableCoreBuilderV010": CORE_BUILDER,
    "immutableCoreReleaseIdentityV010": CORE_IDENTITY,
}


def verify_release_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    core, identity, predecessor, _semantic_texture, _state_material = _imports()
    del core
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
        "predecessorAuthority",
        "underlyingAuthority",
        "fix",
        "boundaries",
    }
    _require(set(document) == expected_fields, "R003 release manifest fields are not closed")
    _require(document.get("schema") == "kkchara.p4-clothing-atomic-adapter-release-manifest.v3", "R003 release manifest schema mismatch")
    _require(document.get("tool") == "KKCharaTutorialClothingBuilderV010", "R003 release tool mismatch")
    _require(document.get("release") == "R003", "R003 release identity mismatch")
    _require(document.get("status") == RELEASE_STATUS, "R003 release is not READY")
    _require(document.get("productionAuthority") is False, "R003 must remain non-production")
    _require(Path(str(document.get("authorityRoot", ""))).resolve() == TOOL_ROOT, "R003 authority root changed")
    _require(Path(str(document.get("entry", ""))).resolve() == ENTRY_PATH, "R003 entry changed")
    _require(document.get("entrySha256") == predecessor.sha256_file(ENTRY_PATH), "R003 entry SHA-256 changed")
    _require(document.get("entryBytes") == ENTRY_PATH.stat().st_size, "R003 entry byte count changed")
    _require(
        document.get("commands") == [
            "validate --job <job.json>",
            "build --job <job.json>",
            "audit-existing --job <job.json>",
        ],
        "R003 command ABI changed",
    )

    rows = document.get("files")
    _require(isinstance(rows, list) and len(rows) == len(_FILE_ROLES), "R003 file role count changed")
    by_role: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {"role", "path", "bytes", "sha256"}, "R003 file row is not closed")
        role = str(row.get("role", ""))
        _require(role in _FILE_ROLES and role not in by_role, f"R003 file role is unknown or duplicated: {role}")
        by_role[role] = row
    for role, expected_path in _FILE_ROLES.items():
        predecessor._verify_pin(
            {key: by_role[role][key] for key in ("path", "bytes", "sha256")},
            expected_path,
            f"R003 files.{role}",
        )

    predecessor_release = predecessor.verify_release_manifest(PREDECESSOR_MANIFEST)
    predecessor_authority = document.get("predecessorAuthority")
    _require(isinstance(predecessor_authority, dict) and set(predecessor_authority) == {"toolRelease", "releaseManifest", "entry"}, "R003 predecessor authority changed")
    _require(predecessor_authority.get("toolRelease") == "KKCharaTutorialClothingBuilderV010_R002", "R003 predecessor release changed")
    predecessor._verify_pin(predecessor_authority.get("releaseManifest"), PREDECESSOR_MANIFEST, "R003 predecessor manifest")
    predecessor._verify_pin(predecessor_authority.get("entry"), PREDECESSOR_ENTRY, "R003 predecessor entry")
    _require(predecessor_release["manifest"] == _pin(PREDECESSOR_MANIFEST), "R003 predecessor manifest does not reopen")
    _require(predecessor_release["entry"] == _pin(PREDECESSOR_ENTRY), "R003 predecessor entry does not reopen")

    core_release = identity.verify_release_manifest(CORE_MANIFEST)
    underlying = document.get("underlyingAuthority")
    _require(isinstance(underlying, dict) and set(underlying) == {"toolRelease", "releaseManifest", "entry"}, "R003 underlying authority changed")
    _require(underlying.get("toolRelease") == "KKCharaTutorialClothingBuilderV010_R001", "R003 underlying core release changed")
    predecessor._verify_pin(underlying.get("releaseManifest"), CORE_MANIFEST, "R003 underlying core manifest")
    predecessor._verify_pin(underlying.get("entry"), CORE_ENTRY, "R003 underlying core entry")
    _require(core_release["manifest"] == _pin(CORE_MANIFEST), "R003 underlying manifest does not reopen")
    _require(core_release["entry"] == _pin(CORE_ENTRY), "R003 underlying entry does not reopen")

    expected_fix = {
        "stateLocalMaterialSlotValidation": True,
        "normalAnchorMustMatchStateAuthority": True,
        "halfOffFallbackToNormalForbidden": True,
        "rendererIdentityClosure": True,
        "semanticTextureSourceImport": True,
        "fbxImportedTextureIndexAssumed": False,
        "sourceTextureHashClosure": True,
        "semanticClosureLoosened": False,
    }
    _require(document.get("fix") == expected_fix, "R003 fix declaration changed")
    expected_boundaries = {
        "coreStructureAlgorithmModified": False,
        "p3MaterialHandoffValidationModified": True,
        "structureTextureImportModified": True,
        "projectJobRewrite": False,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    _require(document.get("boundaries") == expected_boundaries, "R003 stage boundaries changed")
    return {
        "status": RELEASE_STATUS,
        "manifest": _pin(manifest_path),
        "entry": _pin(ENTRY_PATH),
        "stateValidator": _pin(STATE_VALIDATOR),
        "semanticTextureImport": _pin(SEMANTIC_TEXTURE_IMPORT),
        "predecessorManifest": _pin(PREDECESSOR_MANIFEST),
        "predecessorEntry": _pin(PREDECESSOR_ENTRY),
        "underlyingManifest": _pin(CORE_MANIFEST),
        "underlyingEntry": _pin(CORE_ENTRY),
    }


@contextmanager
def _state_local_core(document: Mapping[str, Any]) -> Iterator[tuple[Any, Any, Any]]:
    core, identity, predecessor, semantic_texture, state_material = _imports()
    original_validator = core._validate_p3_material_handoff
    original_make_scripts = core.make_p4_scripts

    def state_local(path: Path, expected_hash: str, **kwargs: Any) -> dict[str, Any]:
        return state_material.validate_state_local_material_handoffs(
            document,
            original_validator,
            path,
            expected_hash,
            **kwargs,
        )

    def state_semantic_scripts(job_document: dict[str, Any]) -> dict[str, str]:
        return semantic_texture.patch_scripts(job_document, original_make_scripts(job_document))

    core._validate_p3_material_handoff = state_local
    core.make_p4_scripts = state_semantic_scripts
    try:
        yield core, identity, predecessor
    finally:
        core._validate_p3_material_handoff = original_validator
        core.make_p4_scripts = original_make_scripts


def _output_paths(document: Mapping[str, Any]) -> tuple[Path, Path, Path]:
    root = Path(str(document.get("outputRoot", ""))).resolve()
    return root, root / PREPARED_NAME, root / RESULT_NAME


def _state_handoff_pins(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    _core, _identity, _predecessor, _semantic_texture, state_material = _imports()
    return state_material.source_handoff_closure(document)


def _texture_source_pins(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    _core, _identity, _predecessor, semantic_texture, _state_material = _imports()
    return semantic_texture.source_texture_closure(document)


def validate_job(job_path: Path, *, require_output_absent: bool = True) -> dict[str, Any]:
    release = verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    with _state_local_core(document) as (core, _identity, _predecessor):
        audit = core.validate_p4_job(document, verify_files=True, require_output_absent=require_output_absent)
    return {
        **audit,
        "status": VALIDATED_STATUS,
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateMaterialValidator": release["stateValidator"],
        "stateMaterialHandoffClosure": _state_handoff_pins(document),
        "semanticTextureImport": release["semanticTextureImport"],
        "stateMaterialTextureClosure": _texture_source_pins(document),
        "predecessorReleaseManifest": release["predecessorManifest"],
        "predecessorEntry": release["predecessorEntry"],
        "underlyingReleaseManifest": release["underlyingManifest"],
        "underlyingEntry": release["underlyingEntry"],
    }


def _core_prepared(
    job_path: Path,
    document: dict[str, Any],
    predecessor: Any,
    *,
    require_stage_outputs_absent: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    return predecessor._verify_core_prepared(
        job_path,
        document,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )


def _prepared_receipt(
    job_path: Path,
    document: dict[str, Any],
    predecessor: Any,
    *,
    require_stage_outputs_absent: bool,
) -> dict[str, Any]:
    release = verify_release_manifest()
    core_prepared, scripts = _core_prepared(
        job_path,
        document,
        predecessor,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )
    return {
        "schema": PREPARED_SCHEMA,
        "status": PREPARED_STATUS,
        "job": _pin(job_path),
        "outputRoot": str(Path(document["outputRoot"]).resolve()),
        "corePreparedManifest": core_prepared,
        "preparedScripts": scripts,
        "stateMaterialHandoffClosure": _state_handoff_pins(document),
        "stateMaterialTextureClosure": _texture_source_pins(document),
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateMaterialValidator": release["stateValidator"],
        "semanticTextureImport": release["semanticTextureImport"],
        "predecessorReleaseManifest": release["predecessorManifest"],
        "predecessorEntry": release["predecessorEntry"],
        "underlyingReleaseManifest": release["underlyingManifest"],
        "underlyingEntry": release["underlyingEntry"],
        "coreStructureAlgorithmModified": False,
        "p3MaterialHandoffValidationModified": True,
        "structureTextureImportModified": True,
        "semanticClosureLoosened": False,
        "terminalMarkerChanged": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def _verify_prepared(
    job_path: Path,
    document: dict[str, Any],
    predecessor: Any,
    *,
    require_stage_outputs_absent: bool,
) -> dict[str, Any]:
    root, prepared_path, _result_path = _output_paths(document)
    receipt = _read_object(prepared_path)
    expected = _prepared_receipt(
        job_path,
        document,
        predecessor,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )
    _require(receipt == expected, "R003 prepared receipt or state material closure changed")
    _require(Path(str(receipt.get("outputRoot", ""))).resolve() == root, "R003 prepared outputRoot changed")
    _core_prepared(
        job_path,
        document,
        predecessor,
        require_stage_outputs_absent=require_stage_outputs_absent,
    )
    return receipt


def _child_receipt_path(core: Any, document: Mapping[str, Any]) -> Path:
    root = core._p4_paths(document)["root"]
    if document.get("schema") == core.P4_JOB_SCHEMA_V3:
        return root / "p4-structure-authority-result-v3.json"
    if document.get("schema") == core.P4_JOB_SCHEMA_V4:
        return root / "p4-structure-authority-result-v4.json"
    raise RuntimeError("R003 supports only closed V010 V3/V4 jobs")


def _audit_child(job_path: Path, document: dict[str, Any], core: Any, identity: Any, predecessor: Any) -> dict[str, Any]:
    core.validate_p4_job(document, verify_files=True, require_output_absent=False)
    child_path = _child_receipt_path(core, document)
    child = _read_object(child_path)
    reopened = core.validate_p4_structure_authority_result(child, verify_files=True)
    expected_status = core.P4_STRUCTURE_STATUS_V3 if document["schema"] == core.P4_JOB_SCHEMA_V3 else core.P4_STRUCTURE_STATUS_V4
    _require(reopened.get("status") == expected_status, "V010 child terminal marker changed")
    predecessor._verify_pin(child.get("p4JobAuthority"), job_path, "V010 child job authority")
    core_release = identity.verify_release_manifest(CORE_MANIFEST)
    _require(child.get("toolReleaseManifest") == core_release["manifest"], "V010 child no longer pins immutable R001 manifest")
    _require(child.get("toolEntry") == core_release["entry"], "V010 child no longer pins immutable R001 entry")
    final_bundle = Path(str(child.get("finalBundle", ""))).resolve()
    final_pin = _pin(final_bundle)
    _require(final_pin["sha256"] == child.get("finalBundleSha256") and final_pin["bytes"] == child.get("finalBundleBytes"), "V010 child final bundle identity changed")
    return {
        "terminalStatus": expected_status,
        "structureVariant": reopened["structureVariant"],
        "statePolicy": reopened["statePolicy"],
        "childReceipt": _pin(child_path),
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
        "job": _pin(job_path),
        "preparedReceipt": _pin(prepared_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "stateMaterialHandoffClosure": _state_handoff_pins(document),
        "stateMaterialTextureClosure": _texture_source_pins(document),
        "adapterReleaseManifest": release["manifest"],
        "adapterEntry": release["entry"],
        "stateMaterialValidator": release["stateValidator"],
        "semanticTextureImport": release["semanticTextureImport"],
        "predecessorReleaseManifest": release["predecessorManifest"],
        "predecessorEntry": release["predecessorEntry"],
        "underlyingReleaseManifest": child["underlyingReleaseManifest"],
        "underlyingEntry": child["underlyingEntry"],
        "coreStructureAlgorithmModified": False,
        "p3MaterialHandoffValidationModified": True,
        "structureTextureImportModified": True,
        "semanticClosureLoosened": False,
        "terminalMarkerChanged": False,
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def build_job(job_path: Path) -> dict[str, Any]:
    verify_release_manifest()
    job = job_path.resolve()
    document = _read_object(job)
    with _state_local_core(document) as (core, identity, predecessor):
        core.validate_p4_job(document, verify_files=True, require_output_absent=True)
        prepared = core.prepare_p4_job(job)
        _require(prepared.get("status") == "PASS_KKLIVE_P4_TUTORIAL_SCRIPTS_PREPARED", "V010 core preparation did not pass")
        _require(prepared.get("scriptCount") == len(predecessor._expected_scripts(core, document)), "V010 core preparation script count changed")
        _root, prepared_path, result_path = _output_paths(document)
        predecessor._write_json_new(
            prepared_path,
            _prepared_receipt(
                job,
                document,
                predecessor,
                require_stage_outputs_absent=True,
            ),
        )
        _verify_prepared(job, document, predecessor, require_stage_outputs_absent=True)
        core_result = core.run_p4_job(job)
        expected_status = core.P4_STRUCTURE_STATUS_V3 if document["schema"] == core.P4_JOB_SCHEMA_V3 else core.P4_STRUCTURE_STATUS_V4
        _require(core_result.get("status") == expected_status, "V010 core run terminal changed")
        child = _audit_child(job, document, core, identity, predecessor)
        predecessor._write_json_new(result_path, _adapter_result(job, document, child))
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
    with _state_local_core(document) as (core, identity, predecessor):
        _verify_prepared(job, document, predecessor, require_stage_outputs_absent=False)
        child = _audit_child(job, document, core, identity, predecessor)
        _root, _prepared_path, result_path = _output_paths(document)
        recorded = _read_object(result_path)
        expected = _adapter_result(job, document, child)
        _require(recorded == expected, "R003 adapter result changed after build")
    return {
        "status": child["terminalStatus"],
        "terminalStatus": child["terminalStatus"],
        "adapterStatus": ADAPTER_RESULT_STATUS,
        "structureVariant": child["structureVariant"],
        "statePolicy": child["statePolicy"],
        "adapterReceipt": _pin(result_path),
        "childReceipt": child["childReceipt"],
        "finalBundle": child["finalBundle"],
        "stateMaterialHandoffClosure": _state_handoff_pins(document),
        "stateMaterialTextureClosure": _texture_source_pins(document),
        "productionAuthority": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the V010 R003 state-local material clothing adapter")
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
