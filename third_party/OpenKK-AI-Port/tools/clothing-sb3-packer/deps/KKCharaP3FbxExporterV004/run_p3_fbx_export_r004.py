from __future__ import annotations

"""Versioned R004 entry for one-normal-rig independent half-off states."""

import json
from pathlib import Path

import run_p3_fbx_export_r002 as r002
import run_p3_fbx_export_r003 as r003
from p3_fbx_v004_contract_r004 import (
    build_batch_authority,
    load_and_validate_job,
    validate_batch_authority,
    validate_state_groups,
)


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r003.py"
CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r004.py"
SCHEMA = TOOL_ROOT / "p3-fbx-export-job.schema.v4.r003.json"
MANIFEST = TOOL_ROOT / "release-manifest-v004.json"


def _verify_manifest(*, blender: Path, release_regression: bool) -> dict | None:
    if release_regression:
        return None
    r002.require(MANIFEST.is_file(), f"READY release manifest missing: {MANIFEST}")
    document = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    r002.require(
        document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1",
        "V004 exporter manifest schema is invalid",
    )
    r002.require(document.get("tool") == "KKCharaP3FbxExporterV004", "R004 manifest identifies another tool")
    r002.require(document.get("release") == "R004", "V004 exporter release is not R004")
    r002.require(
        document.get("status") == "READY_P3_FBX_EXPORTER_V004_R004",
        "V004 R004 exporter release is not READY",
    )
    r002.require(document.get("productionAuthority") is True, "R004 manifest is not production authority")
    r002.require(Path(document.get("authorityRoot", "")).resolve() == TOOL_ROOT, "R004 authorityRoot mismatch")
    r002.require(Path(document.get("entry", "")).resolve() == Path(__file__).resolve(), "R004 entry mismatch")
    r002.require(Path(document.get("jobSchema", "")).resolve() == SCHEMA, "R004 schema mismatch")
    files = document.get("files")
    dependencies = document.get("dependencies")
    r002.require(isinstance(files, list) and isinstance(dependencies, list), "R004 files/dependencies must be arrays")
    runner = r002._manifest_role(files, "runner", "files")
    contract = r002._manifest_role(files, "contractModule", "files")
    tests = r002._manifest_role(files, "targetedTests", "files")
    schema = r002._manifest_role(dependencies, "immutableR003JobSchema", "dependencies")
    exporter = r002._manifest_role(dependencies, "immutableR003BlenderExporter", "dependencies")
    previous = r002._manifest_role(dependencies, "immutableR003Runner", "dependencies")
    blender_authority = r002._manifest_role(dependencies, "blender", "dependencies")
    for row in files + dependencies:
        path = Path(str(row.get("path", ""))).resolve()
        r002.require(path.is_file(), f"R004 manifest dependency is missing: {path}")
        r002.require(r002.sha256_file(path) == str(row.get("sha256", "")).upper(), f"R004 manifest hash mismatch: {path}")
    r002.require(Path(runner["path"]).resolve() == Path(__file__).resolve(), "R004 runner mismatch")
    r002.require(Path(contract["path"]).resolve() == CONTRACT, "R004 contract mismatch")
    r002.require(Path(tests["path"]).name == "test_kklive_p3_fbx_exporter_v004_r004.py", "R004 tests mismatch")
    r002.require(Path(schema["path"]).resolve() == SCHEMA, "R004 immutable schema mismatch")
    r002.require(Path(exporter["path"]).resolve() == EXPORTER, "R004 immutable exporter mismatch")
    r002.require(Path(previous["path"]).resolve() == (TOOL_ROOT / "run_p3_fbx_export_r003.py"), "R004 predecessor mismatch")
    r002.require(Path(blender_authority["path"]).resolve() == blender.resolve(), "requested Blender is not released")
    r002.require(
        document.get("supportedRoutes")
        == [
            "CLOTHES",
            "ACCESSORY_CLOTHES",
            "ACCESSORY_STATIC",
            "ACCESSORY_RIGID_DYNAMIC",
            "ACCESSORY_SKINNED_DYNAMIC",
            "ACCESSORY_HAIR",
        ],
        "R004 supportedRoutes is not the closed released set",
    )
    return document


def main() -> int:
    # Reuse the released R003 exporter/orchestration.  Only dependency pointers
    # and state-group validation are replaced; no Blender/model operation is new.
    r003.__file__ = __file__
    r003.EXPORTER = EXPORTER
    r003.CONTRACT = CONTRACT
    r003.SCHEMA = SCHEMA
    r003.MANIFEST = MANIFEST
    r003.load_and_validate_job = load_and_validate_job
    r003.validate_state_groups = validate_state_groups
    r003.build_batch_authority = build_batch_authority
    r003.validate_batch_authority = validate_batch_authority
    r003._verify_manifest = _verify_manifest
    return r003.main()


if __name__ == "__main__":
    raise SystemExit(main())
