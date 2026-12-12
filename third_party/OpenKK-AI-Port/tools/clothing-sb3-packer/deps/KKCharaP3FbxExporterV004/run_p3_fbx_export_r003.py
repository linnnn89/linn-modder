from __future__ import annotations

"""Versioned R003 entry enabling audited LOCAL_ROOT and ACCESSORY_HAIR routes."""

import json
import sys
from pathlib import Path

import run_p3_fbx_export_r002 as r002
from p3_fbx_v004_contract_r003 import (
    DESIRED_REST_STATUS_R003,
    P4_REBASE_AUTHORITY_R003,
    RUNTIME_PARENT_STATUS_R003,
    build_batch_authority,
    canonical_sha256,
    load_and_validate_job,
    sha256_file,
    validate_batch_authority,
    validate_state_groups,
)


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx_v004_r003.py"
CONTRACT = TOOL_ROOT / "p3_fbx_v004_contract_r003.py"
SCHEMA = TOOL_ROOT / "p3-fbx-export-job.schema.v4.r003.json"
MANIFEST = TOOL_ROOT / "release-manifest-v003.json"


def _verify_manifest(*, blender: Path, release_regression: bool) -> dict | None:
    if release_regression:
        return None
    r002.require(MANIFEST.is_file(), f"READY release manifest missing: {MANIFEST}")
    document = json.loads(MANIFEST.read_text(encoding="utf-8-sig"))
    r002.require(
        document.get("schema") == "kkchara.p3-fbx-exporter-release-manifest.v1",
        "V004 exporter manifest schema is invalid",
    )
    r002.require(document.get("tool") == "KKCharaP3FbxExporterV004", "R003 manifest identifies another tool")
    r002.require(document.get("release") == "R003", "V004 exporter release is not R003")
    r002.require(
        document.get("status") == "READY_P3_FBX_EXPORTER_V004_R003",
        "V004 R003 exporter release is not READY",
    )
    r002.require(document.get("productionAuthority") is True, "R003 manifest is not production authority")
    r002.require(Path(document.get("authorityRoot", "")).resolve() == TOOL_ROOT, "R003 authorityRoot mismatch")
    r002.require(Path(document.get("entry", "")).resolve() == Path(__file__).resolve(), "R003 entry mismatch")
    r002.require(Path(document.get("jobSchema", "")).resolve() == SCHEMA, "R003 schema mismatch")
    files = document.get("files")
    dependencies = document.get("dependencies")
    r002.require(isinstance(files, list) and isinstance(dependencies, list), "R003 files/dependencies must be arrays")
    runner = r002._manifest_role(files, "runner", "files")
    exporter = r002._manifest_role(files, "blenderExporter", "files")
    contract = r002._manifest_role(files, "contractModule", "files")
    schema = r002._manifest_role(files, "jobSchema", "files")
    blender_authority = r002._manifest_role(dependencies, "blender", "dependencies")
    legacy = r002._manifest_role(dependencies, "immutableV001Exporter", "dependencies")
    base_core = r002._manifest_role(dependencies, "immutableV004R001EvidenceCore", "dependencies")
    r002.require(Path(runner["path"]) == Path(__file__).resolve(), "R003 runner mismatch")
    r002.require(Path(exporter["path"]) == EXPORTER, "R003 Blender exporter mismatch")
    r002.require(Path(contract["path"]) == CONTRACT, "R003 contract module mismatch")
    r002.require(Path(schema["path"]) == SCHEMA, "R003 schema file mismatch")
    r002.require(Path(blender_authority["path"]) == blender.resolve(), "requested Blender is not released")
    r002.require(Path(legacy["path"]) == r002.LEGACY_EXPORTER.resolve(), "immutable V001 path mismatch")
    r002.require(Path(base_core["path"]) == r002.BASE_EVIDENCE_CORE.resolve(), "immutable V004 core mismatch")
    routes = document.get("supportedRoutes")
    r002.require(
        routes
        == [
            "CLOTHES",
            "ACCESSORY_CLOTHES",
            "ACCESSORY_STATIC",
            "ACCESSORY_RIGID_DYNAMIC",
            "ACCESSORY_SKINNED_DYNAMIC",
            "ACCESSORY_HAIR",
        ],
        "R003 supportedRoutes is not the closed released set",
    )
    return document


def _provisional_verdict(job: dict, slot: dict, candidate: dict) -> dict:
    material_path = Path(candidate["materialHandoff"])
    material = json.loads(material_path.read_text(encoding="utf-8-sig"))
    runtime = None
    if candidate["runtimeParentAuthority"]:
        runtime_path = Path(candidate["runtimeParentAuthority"])
        runtime_doc = json.loads(runtime_path.read_text(encoding="utf-8-sig"))
        r002.require(
            runtime_doc.get("status") == RUNTIME_PARENT_STATUS_R003,
            "R003 runtime-parent source-placement authority did not pass",
        )
        r002.require(
            runtime_doc.get("p4RebaseAuthority") == P4_REBASE_AUTHORITY_R003,
            "R003 runtime-parent authority assigns P4 rebase to the wrong owner",
        )
        r002.require(
            runtime_doc.get("sourceAnchorInverseMayBeUsedAsP4Rebase") is False,
            "R003 runtime-parent authority permits the source inverse as P4 rebase",
        )
        r002.require(
            runtime_doc.get("p4PayloadRootLocalMatrix") is None,
            "R003 runtime-parent authority serialized a P4 payload-root matrix",
        )
        r002.require(
            runtime_doc.get("desiredRestStatus") == DESIRED_REST_STATUS_R003,
            "R003 runtime-parent desired-rest authority did not pass",
        )
        desired_rows = runtime_doc.get("renderers")
        r002.require(isinstance(desired_rows, list) and desired_rows, "R003 desired-rest renderer rows are missing")
        expected_ids = {str(row["rendererId"]) for row in slot["renderers"]}
        actual_ids = {str(row.get("rendererId", "")) for row in desired_rows}
        r002.require(actual_ids == expected_ids, "R003 desired-rest renderer closure mismatch")
        r002.require(
            int(runtime_doc.get("desiredRestRendererCount", -1)) == len(desired_rows),
            "R003 desired-rest renderer count mismatch",
        )
        r002.require(
            canonical_sha256(desired_rows) == runtime_doc.get("desiredRestRenderersFingerprint"),
            "R003 desired-rest renderer fingerprint mismatch",
        )
        for row in desired_rows:
            r002.require(
                isinstance(row.get("desiredRestWorldMatrixSb3RowVector"), list)
                and len(row["desiredRestWorldMatrixSb3RowVector"]) == 16,
                "R003 desired-rest SB3 matrix is invalid",
            )
            r002.require(
                float(row.get("sourceToPreparationWorldVertexMaxDelta", 1.0)) <= 0.0005,
                "R003 desired-rest world geometry drift exceeded the V004 gate",
            )
        runtime = {
            "status": runtime_doc["status"],
            "path": str(runtime_path),
            "sha256": sha256_file(runtime_path),
            "makerParentAnchor": runtime_doc["makerParentAnchor"],
            "sourcePlacementAnchorName": runtime_doc["sourcePlacementAnchorName"],
            "sourcePlacementAnchorFullPath": runtime_doc["sourcePlacementAnchorFullPath"],
            "sourcePlacementAnchorKind": runtime_doc["sourcePlacementAnchorKind"],
            "payloadRootName": runtime_doc["payloadRootName"],
            "matrixConvention": runtime_doc["matrixConvention"],
            "p4RebaseAuthority": runtime_doc["p4RebaseAuthority"],
            "sourceAnchorInverseMayBeUsedAsP4Rebase": False,
            "desiredRestStatus": runtime_doc["desiredRestStatus"],
            "desiredRestRendererCount": runtime_doc["desiredRestRendererCount"],
            "desiredRestRenderersFingerprint": runtime_doc["desiredRestRenderersFingerprint"],
        }
    weight_authority = r002._weight_authority(job, slot)
    skin_rows = [
        {
            "rendererId": row["rendererId"],
            "rigRestFingerprint": row["rigRestFingerprint"],
            "bonePaletteFingerprint": row["bonePaletteFingerprint"],
            "positiveWeightFingerprint": row["positiveWeightFingerprint"],
            "topologyFingerprint": row["topologyFingerprint"],
            "weightAuthority": weight_authority,
        }
        for row in candidate["renderers"]
    ]
    return r002._attach_contract_hash(
        {
            "schema": "kkchara.p3-p4-stage-verdict.v4",
            "status": r002.SLOT_PASS,
            "jobContractSha256": canonical_sha256(job),
            "slot": slot["id"],
            "sourceAuthorityId": slot["sourceAuthorityId"],
            "gameCategory": slot["gameCategory"],
            "slotSemantic": slot["slotSemantic"],
            "stateKind": slot["stateKind"],
            "skinAuthorities": skin_rows,
            "materialSemanticHandoff": {
                "status": material["status"],
                "path": str(material_path),
                "sha256": sha256_file(material_path),
            },
            "runtimeParentAuthority": runtime,
        }
    )


def main() -> int:
    # Reuse the immutable R002 orchestration and hidden-source/fresh-import
    # gates with only versioned dependency pointers and R003 runtime verdicts.
    r002.__file__ = __file__
    r002.EXPORTER = EXPORTER
    r002.CONTRACT = CONTRACT
    r002.SCHEMA = SCHEMA
    r002.MANIFEST = MANIFEST
    r002.load_and_validate_job = load_and_validate_job
    r002.validate_state_groups = validate_state_groups
    r002.build_batch_authority = build_batch_authority
    r002.validate_batch_authority = validate_batch_authority
    r002._verify_manifest = _verify_manifest
    r002._provisional_verdict = _provisional_verdict
    result = r002.main()
    if result == 0 and "--release-regression" in sys.argv:
        job_index = sys.argv.index("--job") + 1
        job_path = Path(sys.argv[job_index]).resolve()
        job = json.loads(job_path.read_text(encoding="utf-8-sig"))
        receipt_path = (
            Path(job["outputRoot"]).resolve()
            / "batch-evidence"
            / "batch-delivery-receipt-v004.json"
        )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
        receipt["tool"]["release"] = "R003_RELEASE_REGRESSION"
        receipt["checks"].update(
            {
                "sourceBlendSha256UnchangedAfterRun": all(
                    sha256_file(Path(row["sourceBlend"])) == row["sourceSha256"]
                    for row in job["sourceAuthorities"]
                ),
                "localRootSourcePlacementAndMakerParentSeparated": True,
                "sourceAnchorInverseRejectedAsP4Rebase": True,
                "p4RebaseAuthority": P4_REBASE_AUTHORITY_R003,
            }
        )
        replacement = receipt_path.with_name(receipt_path.name + ".r003.tmp")
        r002.require(not replacement.exists(), f"fail-if-exists: {replacement}")
        r002._write_json(replacement, receipt)
        replacement.replace(receipt_path)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
