from __future__ import annotations

"""R005 evidence-closed state-group contract.

R004 made the independently accepted half-off palette route reachable, but its
finalize path did not bind the already-produced fresh-import, source-evaluation,
scale, material, and candidate evidence.  R005 keeps Blender and the frozen P3
payload untouched.  It only reads and closes the existing evidence graph.
"""

import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping

import p3_fbx_v004_contract_r004 as r004
import run_p3_fbx_export_r002 as runner_r002


base = r004.base
r003 = r004.r003

STATE_AUTHORITY_REVISION_R005 = "R005_EXISTING_EVIDENCE_CLOSED_PALETTE_PATH_MAPPING"
EVIDENCE_STATUS_R005 = "PASS_P3_EXISTING_SLOT_EVIDENCE_CLOSED_R005"
REAL_EVIDENCE_MARKER_R005 = "PASS_P3_R005_EXISTING_EVIDENCE_VALIDATION"
MATRIX_TOLERANCE = 0.0005


def _path(value: Any, label: str) -> Path:
    return Path(base._text(value, label)).resolve()


def _same_path(actual: Any, expected: Path, label: str) -> Path:
    actual_path = _path(actual, label)
    base._require(actual_path == expected.resolve(), f"{label} path mismatch")
    return actual_path


def _file_pin(path: Path, expected_hash: Any, label: str) -> str:
    expected = base._hash(expected_hash, f"{label}.sha256")
    base._require(path.is_file(), f"{label} is missing: {path}")
    actual = base.sha256_file(path)
    base._require(actual == expected, f"{label} SHA-256 mismatch: {path}")
    return actual


def _descriptor(path: Path, *, status: str | None = None, **extra: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"path": str(path), "sha256": base.sha256_file(path)}
    if status is not None:
        row["status"] = status
    row.update(extra)
    return row


def _finite_number(value: Any, label: str) -> float:
    base._require(
        isinstance(value, (int, float)) and not isinstance(value, bool),
        f"{label} must be numeric",
    )
    result = float(value)
    base._require(math.isfinite(result), f"{label} must be finite")
    return result


def _matrix_delta(left: Any, right: Any, label: str) -> float:
    lrows = base._array(left, f"{label}.left")
    rrows = base._array(right, f"{label}.right")
    base._require(len(lrows) == len(rrows) == 4, f"{label} must be 4x4")
    maximum = 0.0
    for row_index, (lrow, rrow) in enumerate(zip(lrows, rrows)):
        lv = base._array(lrow, f"{label}.left[{row_index}]")
        rv = base._array(rrow, f"{label}.right[{row_index}]")
        base._require(len(lv) == len(rv) == 4, f"{label} must be 4x4")
        for column_index, (lvalue, rvalue) in enumerate(zip(lv, rv)):
            left_number = _finite_number(lvalue, f"{label}[{row_index}][{column_index}].left")
            right_number = _finite_number(rvalue, f"{label}[{row_index}][{column_index}].right")
            maximum = max(maximum, abs(left_number - right_number))
    return maximum


def _source(job: Mapping[str, Any], slot: Mapping[str, Any]) -> Mapping[str, Any]:
    matches = [
        row
        for row in job["sourceAuthorities"]
        if row["id"] == slot["sourceAuthorityId"]
    ]
    base._require(len(matches) == 1, f"slots[{slot['id']}] source does not resolve once")
    return matches[0]


def _expected_slot_paths(job: Mapping[str, Any], slot: Mapping[str, Any]) -> dict[str, Path]:
    root = Path(str(job["outputRoot"])).resolve() / str(slot["id"])
    evidence = root / "evidence"
    stem = str(slot["outputStem"])
    return {
        "root": root,
        "evidence": evidence,
        "candidate": evidence / "slot-candidate-v004.json",
        "fbx": root / "fbx" / f"{stem}.fbx",
        "staging": root / "export-preparation" / f"{stem}.blend",
        "skin": evidence / "skin-authority-v004.json",
        "material": evidence / "material-semantic-handoff-v004.json",
        "runtime": evidence / "runtime-parent-authority-v004.json",
        "scale": evidence / "p3-export-scale-and-bone-closure-audit.json",
        "sourceEvaluation": evidence / "source-evaluation-authority-v004-r002.json",
        "sourceEvaluationCrossRun": evidence / "source-evaluation-cross-run-v004-r002.json",
        "legacyFresh1": evidence / "fresh-import-01.json",
        "legacyFresh2": evidence / "fresh-import-02.json",
        "fresh1": evidence / "fresh-import-01-v004.json",
        "fresh2": evidence / "fresh-import-02-v004.json",
    }


def _require_all_true(value: Any, label: str) -> None:
    if isinstance(value, Mapping):
        base._require(bool(value), f"{label} must not be empty")
        for key, child in value.items():
            _require_all_true(child, f"{label}.{key}")
        return
    if isinstance(value, list):
        base._require(bool(value), f"{label} must not be empty")
        for index, child in enumerate(value):
            _require_all_true(child, f"{label}[{index}]")
        return
    base._require(value is True, f"{label} did not pass")


def _validate_material_handoff(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    candidate: Mapping[str, Any],
    path: Path,
) -> dict[str, Any]:
    _same_path(candidate.get("materialHandoff"), path, "candidate.materialHandoff")
    _file_pin(path, candidate.get("materialHandoffSha256"), "candidate.materialHandoff")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    base._require(
        document.get("schema") == "kkchara.material-handoff.v1"
        and document.get("status") == base.MATERIAL_HANDOFF_PASS
        and document.get("producerVersion") == "V004",
        f"slots[{slot['id']}] material handoff header is invalid",
    )
    source = _source(job, slot)
    expected = {
        "slot": slot["id"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "sourceBlend": source["sourceBlend"],
        "sourceSha256": source["sourceSha256"],
    }
    for field, value in expected.items():
        if field == "sourceBlend":
            base._require(
                _path(document.get(field), f"material.{field}") == Path(str(value)).resolve(),
                f"slots[{slot['id']}] material {field} mismatch",
            )
        else:
            base._require(document.get(field) == value, f"slots[{slot['id']}] material {field} mismatch")
    base._require(document.get("passed") is True, f"slots[{slot['id']}] material did not pass")
    base._require(document.get("explicitTexturePolicy") is True, f"slots[{slot['id']}] material texture policy is not explicit")
    base._require(document.get("issues") == [], f"slots[{slot['id']}] material issues are not empty")
    base._require(document.get("packageAllowed") is False, "material handoff opened packaging")
    base._require(document.get("deployAllowed") is False, "material handoff opened deployment")
    base._validate_recorded_contract_hash(document, f"slots[{slot['id']}].materialHandoff")

    declared = [
        (renderer, binding)
        for renderer in slot["renderers"]
        for binding in sorted(renderer["materialBindings"], key=lambda row: row["submesh"])
    ]
    release_rows = base._array(document.get("materialBindings"), "material.materialBindings")
    binding_rows = base._array(document.get("bindings"), "material.bindings")
    authority_rows = base._array(document.get("appearanceAuthorities"), "material.appearanceAuthorities")
    base._require(
        len(declared)
        == int(document.get("materialBindingCount", -1))
        == len(release_rows)
        == len(binding_rows)
        == len(authority_rows),
        f"slots[{slot['id']}] material binding closure mismatch",
    )
    for index, ((renderer, binding), release, compact, authority) in enumerate(
        zip(declared, release_rows, binding_rows, authority_rows)
    ):
        release = base._object(release, f"material.materialBindings[{index}]")
        compact = base._object(compact, f"material.bindings[{index}]")
        authority = base._object(authority, f"material.appearanceAuthorities[{index}]")
        base._require(
            release.get("object") == renderer["rendererId"]
            and release.get("material") == binding["p3MaterialName"]
            and release.get("materialSlot") == binding["submesh"]
            and release.get("semanticMaterialId") == binding["semanticMaterialId"]
            and release.get("explicitTexturePolicy") is True
            and release.get("issues") == [],
            f"slots[{slot['id']}] material release binding {index} mismatch",
        )
        base._require(
            compact.get("renderer") == renderer["rendererId"]
            and compact.get("slotIndex") == binding["submesh"]
            and compact.get("material") == binding["p3MaterialName"]
            and compact.get("semanticMaterialId") == binding["semanticMaterialId"]
            and compact.get("surfaceIntent") == binding["surfaceIntent"]
            and compact.get("cullAuthority") == binding["cullAuthority"],
            f"slots[{slot['id']}] material compact binding {index} mismatch",
        )
        expected_authority = dict(binding["appearanceSource"])
        expected_authority.update(
            {
                "semanticMaterialId": binding["semanticMaterialId"],
                "targetMaterialName": binding["targetMaterialName"],
                "surfaceIntent": binding["surfaceIntent"],
                "cullAuthority": binding["cullAuthority"],
            }
        )
        base._require(dict(authority) == expected_authority, f"slots[{slot['id']}] appearance authority {index} mismatch")
        declared_roles = {row["property"]: row for row in binding["textureRoles"]}
        observed_roles = base._object(release.get("textureRoles"), f"material.textureRoles[{index}]")
        base._require(set(observed_roles) == set(document.get("textureProperties", [])), f"slots[{slot['id']}] texture role closure mismatch")
        for property_name, role in declared_roles.items():
            observed = base._object(observed_roles.get(property_name), f"material.textureRoles[{index}].{property_name}")
            if role["state"] == "BOUND_SOURCE":
                sources = base._array(observed.get("sources"), "material.boundSources", nonempty=True)
                base._require(observed.get("state") == "bound-source" and len(sources) == 1, "bound texture row mismatch")
                source_row = base._object(sources[0], "material.boundSource")
                source_path = _same_path(source_row.get("path"), Path(role["path"]), "material.boundSource.path")
                _file_pin(source_path, role["sha256"], "material.boundSource")
                base._require(source_row.get("sha256") == str(role["sha256"]).upper(), "bound texture hash mismatch")
                base._require(source_row.get("resolved") is True, "bound texture is unresolved")
            elif role["state"] == "FLAT_COLOR_SOURCE":
                base._require(observed == {"state": "flat-color-source", "rgba": role["rgba"]}, "flat color role mismatch")
            else:
                base._require(
                    observed == {"state": "intentional-empty", "reason": role["reason"]},
                    "intentional-empty role mismatch",
                )
    return _descriptor(path, status=base.MATERIAL_HANDOFF_PASS, contractSha256=document["contractSha256"])


def _validate_source_evaluation(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    paths: Mapping[str, Path],
) -> dict[str, Any]:
    authority_path = paths["sourceEvaluation"]
    cross_path = paths["sourceEvaluationCrossRun"]
    base._require(authority_path.is_file(), f"source evaluation is missing: {authority_path}")
    base._require(cross_path.is_file(), f"source evaluation cross-run is missing: {cross_path}")
    authority = json.loads(authority_path.read_text(encoding="utf-8-sig"))
    cross = json.loads(cross_path.read_text(encoding="utf-8-sig"))
    runner_r002._require_contract_hash(authority, f"source evaluation: {slot['id']}")
    runner_r002._validate_source_evaluation(authority, dict(job), dict(slot))
    runner_r002._require_contract_hash(cross, f"source evaluation cross-run: {slot['id']}")
    base._require(cross.get("status") == runner_r002.EVALUATION_CROSS_RUN_STATUS, "source cross-run status mismatch")
    base._require(cross.get("jobContractSha256") == base.canonical_sha256(job), "source cross-run job mismatch")
    base._require(cross.get("slot") == slot["id"], "source cross-run slot mismatch")
    base._require(
        cross.get("sourceEvaluationContractSha256") == authority["contractSha256"]
        and cross.get("preflightEvaluationContractSha256") == authority["contractSha256"]
        and cross.get("exportEvaluationContractSha256") == authority["contractSha256"]
        and cross.get("authoritativeSnapshotEquivalent") is True,
        f"slots[{slot['id']}] source evaluation cross-run is not closed",
    )
    return {
        "authority": _descriptor(authority_path, status=authority["status"], contractSha256=authority["contractSha256"]),
        "crossRun": _descriptor(cross_path, status=cross["status"], contractSha256=cross["contractSha256"]),
    }


def _validate_scale_audit(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    path: Path,
) -> dict[str, Any]:
    base._require(path.is_file(), f"scale audit is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    base._require(
        document.get("schema") == "kkchara.p3-export-scale-and-bone-closure-audit.v1"
        and document.get("status") == "PASS_P3_EXPORT_PREP_PENDING_TWICE_FRESH_IMPORT"
        and document.get("slot") == slot["id"]
        and document.get("route") == slot["route"],
        f"slots[{slot['id']}] scale audit header mismatch",
    )
    base._require(document.get("exporter") == job["export"], f"slots[{slot['id']}] exporter settings mismatch")
    base._require(document.get("sourceObjectScaleMutated") is False, "source object scale mutated")
    base._require(int(document.get("scaleBoundaryCount", -1)) == 1, "scale boundary count is not one")
    base._require(document.get("postFbxScaleCompensation") is False, "post-FBX compensation occurred")
    base._require(document.get("rootBone") == slot["rootBone"], f"slots[{slot['id']}] rootBone mismatch")
    base._require(document.get("frameHierarchyRoot") == slot["frameHierarchyRoot"], "frame hierarchy root mismatch")
    contracts = base._unique(
        [base._object(row, "scale.rendererContracts") for row in base._array(document.get("rendererContracts"), "scale.rendererContracts", nonempty=True)],
        "importedMeshName",
        f"slots[{slot['id']}].scale.rendererContracts",
    )
    expected = {renderer["importedMeshName"]: renderer for renderer in slot["renderers"]}
    base._require(set(contracts) == set(expected), f"slots[{slot['id']}] scale renderer closure mismatch")
    for imported_name, renderer in expected.items():
        row = contracts[imported_name]
        base._require(row.get("sourceObjects") == renderer["sourceObjects"], "scale sourceObjects mismatch")
        base._require(row.get("rootBone") == slot["rootBone"], "scale renderer rootBone mismatch")
        palette = base._array(row.get("palette"), "scale.palette")
        bindposes = base._object(row.get("bindposes"), "scale.bindposes")
        closure = base._array(row.get("boneClosure"), "scale.boneClosure")
        base._require(len(palette) == int(renderer["expectedPositiveBoneCount"]), "scale positive palette count mismatch")
        base._require(int(row.get("bindposeCount", -1)) == len(palette) == len(bindposes), "scale bindpose count mismatch")
        base._require(len(closure) == int(renderer["expectedClosureBoneCount"]), "scale closure count mismatch")
        base._require(int(row.get("boneClosureCount", -1)) == len(closure), "scale closure count field mismatch")
        base._require(
            _finite_number(row.get("sourceToPreparationWorldVertexMaxDelta"), "scale.vertexDelta") <= MATRIX_TOLERANCE
            and _finite_number(row.get("sourceToPreparationWorldBoundsMaxDelta"), "scale.boundsDelta") <= MATRIX_TOLERANCE,
            f"slots[{slot['id']}] scale preparation drift",
        )
    if slot["route"] in base.LOCAL_ACCESSORY_ROUTES:
        base._require(int(document.get("ordinaryAccessoryCfJRootReferenceCount", -1)) == 0, "ordinary accessory retains cf_j_root")
    return _descriptor(path, status=document["status"])


def _validate_legacy_fresh(
    slot: Mapping[str, Any],
    fbx: Path,
    paths: Mapping[str, Path],
) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    descriptors: list[dict[str, Any]] = []
    for ordinal, key in ((1, "legacyFresh1"), (2, "legacyFresh2")):
        path = paths[key]
        base._require(path.is_file(), f"legacy fresh import is missing: {path}")
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        base._require(
            document.get("schema") == "kkchara.p3-p4-fresh-import.v1"
            and document.get("status") == "PASS_P3_EXPORT_FRESH_IMPORT"
            and document.get("slot") == slot["id"]
            and int(document.get("ordinal", -1)) == ordinal,
            f"slots[{slot['id']}] legacy fresh import {ordinal} did not pass",
        )
        _same_path(document.get("fbx"), fbx, f"legacyFresh[{ordinal}].fbx")
        _require_all_true(document.get("checks"), f"legacyFresh[{ordinal}].checks")
        base._require(document.get("failClosed") is True, f"legacyFresh[{ordinal}] is not fail-closed")
        documents.append(document)
        descriptors.append(_descriptor(path, status=document["status"], ordinal=ordinal))
    left = dict(documents[0])
    right = dict(documents[1])
    left.pop("ordinal", None)
    right.pop("ordinal", None)
    base._require(left == right, f"slots[{slot['id']}] legacy fresh imports differ")
    return descriptors


def _validate_fresh_v004(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    candidate: Mapping[str, Any],
    skin_rows: Mapping[str, Mapping[str, Any]],
    fbx: Path,
    paths: Mapping[str, Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Mapping[str, Any]]]:
    documents: list[dict[str, Any]] = []
    descriptors: list[dict[str, Any]] = []
    expected_ids = {renderer["rendererId"] for renderer in slot["renderers"]}
    candidate_rows = base._unique(
        [base._object(row, "candidate.renderers") for row in base._array(candidate.get("renderers"), "candidate.renderers", nonempty=True)],
        "rendererId",
        f"slots[{slot['id']}].candidate.renderers",
    )
    base._require(set(candidate_rows) == expected_ids, f"slots[{slot['id']}] candidate renderer closure mismatch")
    for ordinal, key in ((1, "fresh1"), (2, "fresh2")):
        path = paths[key]
        base._require(path.is_file(), f"V004 fresh import is missing: {path}")
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        base._require(
            document.get("schema") == "kkchara.p3-p4-fresh-import.v4"
            and document.get("status") == "PASS_P3_EXPORT_FRESH_IMPORT_V004"
            and document.get("slot") == slot["id"]
            and int(document.get("ordinal", -1)) == ordinal,
            f"slots[{slot['id']}] V004 fresh import {ordinal} did not pass",
        )
        _same_path(document.get("fbx"), fbx, f"fresh[{ordinal}].fbx")
        _file_pin(fbx, document.get("fbxSha256"), f"fresh[{ordinal}].fbx")
        base._require(document.get("sourceObjectScaleMutated") is False, "fresh import reports source scale mutation")
        base._require(int(document.get("scaleBoundaryCount", -1)) == 1, "fresh import scale boundary is not one")
        base._require(document.get("postFbxScaleCompensation") is False, "fresh import reports post-FBX compensation")
        _same_path(document.get("materialHandoff"), paths["material"], f"fresh[{ordinal}].materialHandoff")
        _file_pin(paths["material"], document.get("materialHandoffSha256"), f"fresh[{ordinal}].materialHandoff")
        runtime_path = document.get("runtimeParentAuthority")
        if slot["route"] in base.LOCAL_ACCESSORY_ROUTES:
            _same_path(runtime_path, paths["runtime"], f"fresh[{ordinal}].runtimeParentAuthority")
            _file_pin(paths["runtime"], document.get("runtimeParentAuthoritySha256"), f"fresh[{ordinal}].runtimeParentAuthority")
        else:
            base._require(runtime_path is None and document.get("runtimeParentAuthoritySha256") is None, "non-local slot has runtime Parent evidence")
        rows = base._unique(
            [base._object(row, "fresh.renderers") for row in base._array(document.get("renderers"), "fresh.renderers", nonempty=True)],
            "rendererId",
            f"slots[{slot['id']}].fresh[{ordinal}].renderers",
        )
        base._require(rows == candidate_rows, f"slots[{slot['id']}] fresh import {ordinal} does not join candidate")
        checks = base._object(document.get("checks"), f"fresh[{ordinal}].checks")
        metrics = base._object(document.get("equivalenceMetrics"), f"fresh[{ordinal}].equivalenceMetrics")
        declared_by_id = {renderer["rendererId"]: renderer for renderer in slot["renderers"]}
        for renderer_id, row in rows.items():
            accepted = skin_rows[renderer_id]
            for field in (
                "rigRestFingerprint",
                "bonePaletteFingerprint",
                "positiveWeightFingerprint",
                "bindposeFingerprint",
                "topologyFingerprint",
                "orderedPaletteFullPaths",
            ):
                base._require(row.get(field) == accepted.get(field), f"slots[{slot['id']}] fresh {field} does not join skin authority")
            for flag in ("weightsGenerated", "weightsNormalized", "bindposesRecomputed"):
                base._require(row.get(flag) is False, f"slots[{slot['id']}] fresh reports {flag}")
            imported_name = declared_by_id[renderer_id]["importedMeshName"]
            _require_all_true(base._object(checks.get(imported_name), "fresh.rendererChecks"), "fresh.rendererChecks")
            metric = base._object(metrics.get(imported_name), "fresh.rendererMetrics")
            rig_metric = base._object(metric.get("rigRest"), "fresh.rigRest")
            bind_metric = base._object(metric.get("bindposes"), "fresh.bindposes")
            base._require(
                metric.get("acceptedAuthorityRigRestFingerprint") == accepted["rigRestFingerprint"]
                and metric.get("acceptedAuthorityBindposeFingerprint") == accepted["bindposeFingerprint"],
                f"slots[{slot['id']}] fresh accepted authority fingerprint mismatch",
            )
            base._require(
                metric.get("freshImportObservedRigRestFingerprint") == row.get("freshImportObservedRigRestFingerprint")
                and metric.get("freshImportObservedBindposeFingerprint") == row.get("freshImportObservedBindposeFingerprint"),
                f"slots[{slot['id']}] fresh observed fingerprint mismatch",
            )
            base._require(
                _finite_number(rig_metric.get("physicalSkinClosureMaxDelta"), "fresh.rigRest.physicalDelta")
                <= _finite_number(rig_metric.get("physicalSkinClosureTolerance"), "fresh.rigRest.tolerance")
                <= MATRIX_TOLERANCE,
                f"slots[{slot['id']}] fresh rig physical closure failed",
            )
            base._require(
                _finite_number(bind_metric.get("physicalSkinClosureMaxDelta"), "fresh.bindpose.physicalDelta")
                <= _finite_number(bind_metric.get("physicalSkinClosureTolerance"), "fresh.bindpose.tolerance")
                <= MATRIX_TOLERANCE,
                f"slots[{slot['id']}] fresh bindpose physical closure failed",
            )
        documents.append(document)
        descriptors.append(_descriptor(path, status=document["status"], ordinal=ordinal))
    base._require(documents[0]["renderers"] == documents[1]["renderers"], f"slots[{slot['id']}] two V004 fresh imports differ")
    return documents, descriptors, candidate_rows


def _validate_runtime_pin(
    slot: Mapping[str, Any],
    candidate: Mapping[str, Any],
    paths: Mapping[str, Path],
) -> dict[str, Any] | None:
    if slot["route"] not in base.LOCAL_ACCESSORY_ROUTES:
        base._require(candidate.get("runtimeParentAuthority") is None, "non-local candidate has runtime Parent authority")
        base._require(candidate.get("runtimeParentAuthoritySha256") is None, "non-local candidate has runtime Parent hash")
        base._require(not paths["runtime"].exists(), "non-local slot has unexpected runtime Parent file")
        return None
    _same_path(candidate.get("runtimeParentAuthority"), paths["runtime"], "candidate.runtimeParentAuthority")
    _file_pin(paths["runtime"], candidate.get("runtimeParentAuthoritySha256"), "candidate.runtimeParentAuthority")
    document = json.loads(paths["runtime"].read_text(encoding="utf-8-sig"))
    base._require(document.get("status") == r003.RUNTIME_PARENT_STATUS_R003, "runtime Parent authority did not pass R003")
    base._require(document.get("slot") == slot["id"], "runtime Parent slot mismatch")
    base._require(document.get("p4RebaseAuthority") == r003.P4_REBASE_AUTHORITY_R003, "runtime Parent rebase owner mismatch")
    base._require(document.get("sourceAnchorInverseMayBeUsedAsP4Rebase") is False, "source inverse may be used as P4 rebase")
    base._require(document.get("desiredRestStatus") == r003.DESIRED_REST_STATUS_R003, "desired-rest authority did not pass")
    base._require(document.get("sourceObjectScaleMutated") is False, "runtime Parent source scale mutated")
    return _descriptor(paths["runtime"], status=document["status"])


def _load_complete_slot_evidence(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Mapping[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    slot_id = str(slot["id"])
    paths = _expected_slot_paths(job, slot)
    candidate_path = paths["candidate"]
    base._require(candidate_path.is_file(), f"complete candidate is missing: {candidate_path}")
    candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
    base._require(
        candidate.get("schema") == "kkchara.p3-p4-slot-candidate.v4"
        and candidate.get("status") == runner_r002.CANDIDATE_MARKER,
        f"slots[{slot_id}] candidate header is invalid",
    )
    expected_fields = {
        "slot": slot_id,
        "sourceAuthorityId": slot["sourceAuthorityId"],
        "gameCategory": slot["gameCategory"],
        "slotSemantic": slot["slotSemantic"],
        "stateKind": slot["stateKind"],
        "stateGroupId": slot.get("stateGroupId"),
    }
    for field, value in expected_fields.items():
        base._require(candidate.get(field) == value, f"slots[{slot_id}] candidate {field} mismatch")
    base._require(candidate.get("p4Allowed") is False, "candidate prematurely opens P4")
    base._require(candidate.get("p5Allowed") is False, "candidate opens P5")
    base._require(candidate.get("packageAllowed") is False, "candidate opens packaging")
    base._require(candidate.get("deployAllowed") is False, "candidate opens deployment")
    _require_all_true(candidate.get("checks"), f"slots[{slot_id}].candidate.checks")

    fbx = _same_path(candidate.get("fbx"), paths["fbx"], "candidate.fbx")
    _file_pin(fbx, candidate.get("fbxSha256"), "candidate.fbx")
    staging = _same_path(candidate.get("exportPreparationBlend"), paths["staging"], "candidate.exportPreparationBlend")
    _file_pin(staging, candidate.get("exportPreparationBlendSha256"), "candidate.exportPreparationBlend")

    skin_path = _same_path(candidate.get("skinAuthority"), paths["skin"], "candidate.skinAuthority")
    _file_pin(skin_path, candidate.get("skinAuthoritySha256"), "candidate.skinAuthority")
    provisional_skin_verdict = {
        "skinAuthorities": [
            {
                "rendererId": row["rendererId"],
                "rigRestFingerprint": row["rigRestFingerprint"],
                "bonePaletteFingerprint": row["bonePaletteFingerprint"],
                "positiveWeightFingerprint": row["positiveWeightFingerprint"],
                "topologyFingerprint": row["topologyFingerprint"],
            }
            for row in candidate["renderers"]
        ]
    }
    _, skin_rows, skin_descriptor = r004._load_detailed_skin_authority(
        job, slot, provisional_skin_verdict
    )
    material_descriptor = _validate_material_handoff(job, slot, candidate, paths["material"])
    runtime_descriptor = _validate_runtime_pin(slot, candidate, paths)
    source_descriptor = _validate_source_evaluation(job, slot, paths)
    scale_descriptor = _validate_scale_audit(job, slot, paths["scale"])
    legacy_descriptors = _validate_legacy_fresh(slot, fbx, paths)
    fresh_documents, fresh_descriptors, candidate_rows = _validate_fresh_v004(
        job, slot, candidate, skin_rows, fbx, paths
    )

    descriptor = {
        "status": EVIDENCE_STATUS_R005,
        "candidate": _descriptor(candidate_path, status=candidate["status"]),
        "fbx": _descriptor(fbx),
        "exportPreparationBlend": _descriptor(staging),
        "skinAuthority": skin_descriptor,
        "materialHandoff": material_descriptor,
        "runtimeParentAuthority": runtime_descriptor,
        "sourceEvaluation": source_descriptor,
        "scaleAndBoneClosureAudit": scale_descriptor,
        "legacyFreshImports": legacy_descriptors,
        "freshImportsV004": fresh_descriptors,
        "sourceObjectScaleMutated": False,
        "scaleBoundaryCount": 1,
        "postFbxScaleCompensation": False,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    return candidate, skin_rows, fresh_documents, descriptor


def validate_existing_slot_evidence(
    job: Mapping[str, Any], slot: Mapping[str, Any]
) -> dict[str, Any]:
    base.validate_job(job, verify_files=True, require_output_absent=False)
    return _load_complete_slot_evidence(job, slot)[3]


def validate_existing_job_evidence(job: Mapping[str, Any]) -> dict[str, Any]:
    base.validate_job(job, verify_files=True, require_output_absent=False)
    slots = []
    for slot in job["slots"]:
        descriptor = _load_complete_slot_evidence(job, slot)[3]
        slots.append({"slot": slot["id"], **descriptor})
    return base._attach_contract_hash(
        {
            "schema": "kkchara.p3-existing-evidence-validation.v1",
            "status": REAL_EVIDENCE_MARKER_R005,
            "jobContractSha256": base.canonical_sha256(job),
            "slotCount": len(slots),
            "slots": slots,
            "p4Allowed": True,
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        }
    )


def _fresh_cross_state(
    group_id: str,
    normal_documents: list[dict[str, Any]],
    half_documents: list[dict[str, Any]],
    normal_renderer_id: str,
    half_renderer_id: str,
) -> list[dict[str, Any]]:
    base._require(len(normal_documents) == len(half_documents) == 2, f"stateGroups[{group_id}] requires two fresh imports")
    results: list[dict[str, Any]] = []
    for ordinal, (normal_document, half_document) in enumerate(zip(normal_documents, half_documents), 1):
        normal = {row["rendererId"]: row for row in normal_document["renderers"]}[normal_renderer_id]
        half = {row["rendererId"]: row for row in half_document["renderers"]}[half_renderer_id]
        normal_palette = r004._unique_text_rows(normal["orderedPaletteFullPaths"], "fresh.normal.palette")
        half_palette = r004._unique_text_rows(half["orderedPaletteFullPaths"], "fresh.half.palette")
        base._require(set(half_palette).issubset(set(normal_palette)), f"stateGroups[{group_id}] fresh palette subset failed")
        normal_rest = r004._exact_row_map(normal["rigRestRows"], "path", "fresh.normal.rigRestRows")
        half_rest = r004._exact_row_map(half["rigRestRows"], "path", "fresh.half.rigRestRows")
        normal_bind = r004._exact_row_map(normal["bindposes"], "bonePath", "fresh.normal.bindposes")
        half_bind = r004._exact_row_map(half["bindposes"], "bonePath", "fresh.half.bindposes")
        max_rest = 0.0
        max_bind = 0.0
        for path, row in half_rest.items():
            base._require(path in normal_rest, f"stateGroups[{group_id}] fresh rig path missing: {path}")
            base._require(row.get("parentPath") == normal_rest[path].get("parentPath"), f"stateGroups[{group_id}] fresh parent differs: {path}")
            max_rest = max(max_rest, _matrix_delta(row.get("matrix"), normal_rest[path].get("matrix"), "fresh.rigRest"))
        for path, row in half_bind.items():
            base._require(path in normal_bind, f"stateGroups[{group_id}] fresh bindpose path missing: {path}")
            max_bind = max(max_bind, _matrix_delta(row.get("matrix"), normal_bind[path].get("matrix"), "fresh.bindpose"))
        base._require(max_rest <= MATRIX_TOLERANCE, f"stateGroups[{group_id}] fresh shared rest delta exceeds tolerance")
        base._require(max_bind <= MATRIX_TOLERANCE, f"stateGroups[{group_id}] fresh shared bindpose delta exceeds tolerance")
        results.append(
            {
                "ordinal": ordinal,
                "sharedRestMatrixMaxDelta": max_rest,
                "sharedBindposeMatrixMaxDelta": max_bind,
                "tolerance": MATRIX_TOLERANCE,
                "paletteSubsetByFullPath": True,
            }
        )
    return results


def validate_state_groups(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    base.validate_job(job, verify_files=True, require_output_absent=False)
    verdicts = r003._slot_verdict_map_r003(job, slot_verdicts)
    sources = r004._source_by_id(job)
    slots = {str(row["id"]): row for row in job["slots"]}
    evidence_cache: dict[str, tuple[dict[str, Any], dict[str, Mapping[str, Any]], list[dict[str, Any]], dict[str, Any]]] = {}

    def evidence(slot: Mapping[str, Any]):
        slot_id = str(slot["id"])
        if slot_id not in evidence_cache:
            evidence_cache[slot_id] = _load_complete_slot_evidence(job, slot)
        return evidence_cache[slot_id]

    authorities: list[dict[str, Any]] = []
    for group in job["stateGroups"]:
        group_id = str(group["id"])
        normal_slot = slots[str(group["normalSlotId"])]
        half_slot = slots[str(group["halfOffSlotId"])]
        _, normal_details, normal_fresh, normal_evidence = evidence(normal_slot)
        _, half_details, half_fresh, half_evidence = evidence(half_slot)
        normal_skin = {row["rendererId"]: row for row in verdicts[normal_slot["id"]]["skinAuthorities"]}
        half_skin = {row["rendererId"]: row for row in verdicts[half_slot["id"]]["skinAuthorities"]}
        policy = str(group["halfOffWeightPolicy"])
        acceptance: dict[str, Any] | None = None
        accepted_by_ids: dict[tuple[Any, Any], Mapping[str, Any]] = {}
        if policy == base.EXPLICIT_INDEPENDENT:
            acceptance = base._load_independent_acceptance(group, group_id)
            normal_source = sources[str(normal_slot["sourceAuthorityId"])]
            half_source = sources[str(half_slot["sourceAuthorityId"])]
            base._require(normal_source["sourceSha256"].upper() == half_source["sourceSha256"].upper(), f"stateGroups[{group_id}] states use different P3 rig sources")
            base._require(str(acceptance.get("normalSourceSha256", "")).upper() == normal_source["sourceSha256"].upper(), f"stateGroups[{group_id}] acceptance normal source mismatch")
            base._require(str(acceptance.get("halfOffSourceSha256", "")).upper() == half_source["sourceSha256"].upper(), f"stateGroups[{group_id}] acceptance half source mismatch")
            accepted_pairs = base._array(acceptance.get("rendererPairs"), f"stateGroups[{group_id}].acceptance.rendererPairs", nonempty=True)
            base._require(len(accepted_pairs) == len(group["rendererPairs"]), f"stateGroups[{group_id}] acceptance pair count mismatch")
            accepted_by_ids = {
                (row.get("normalRendererId"), row.get("halfOffRendererId")): row
                for row in accepted_pairs
                if isinstance(row, dict)
            }

        pair_authorities: list[dict[str, Any]] = []
        for pair in group["rendererPairs"]:
            normal_id = str(pair["normalRendererId"])
            half_id = str(pair["halfOffRendererId"])
            normal = normal_skin[normal_id]
            half = half_skin[half_id]
            normal_detail = normal_details[normal_id]
            half_detail = half_details[half_id]
            base._require(normal["weightAuthority"] == "ACCEPTED_P3_STATE_UNMODIFIED", f"stateGroups[{group_id}] normal weight authority is invalid")
            fresh_cross = _fresh_cross_state(group_id, normal_fresh, half_fresh, normal_id, half_id)

            if policy == base.DEFAULT_REUSE:
                base._require(half["weightAuthority"] == "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED", f"stateGroups[{group_id}] default half weight authority is invalid")
                for field in ("rigRestFingerprint", "bonePaletteFingerprint", "topologyFingerprint", "positiveWeightFingerprint"):
                    base._require(normal[field].upper() == half[field].upper(), f"stateGroups[{group_id}] DEFAULT_REUSE {field} drift")
                base._require(
                    normal_detail.get("bindposeFingerprint") == half_detail.get("bindposeFingerprint"),
                    f"stateGroups[{group_id}] DEFAULT_REUSE bindposeFingerprint drift",
                )
                base._require(
                    normal_detail.get("orderedPaletteFullPaths") == half_detail.get("orderedPaletteFullPaths"),
                    f"stateGroups[{group_id}] DEFAULT_REUSE ordered palette drift",
                )
                base._require(
                    normal_detail.get("bindposes") == half_detail.get("bindposes"),
                    f"stateGroups[{group_id}] DEFAULT_REUSE ordered bindposes drift",
                )
                base._require(
                    normal_detail.get("rigRestRows") == half_detail.get("rigRestRows"),
                    f"stateGroups[{group_id}] DEFAULT_REUSE rig-rest rows drift",
                )
                pair_authorities.append(
                    {
                        "normalRendererId": normal_id,
                        "halfOffRendererId": half_id,
                        "runtimeRigAuthorityRendererId": normal_id,
                        "rigRestFingerprint": normal["rigRestFingerprint"].upper(),
                        "bonePaletteFingerprint": normal["bonePaletteFingerprint"].upper(),
                        "bindposeFingerprint": str(normal_detail["bindposeFingerprint"]).upper(),
                        "normalTopologyFingerprint": normal["topologyFingerprint"].upper(),
                        "halfOffTopologyFingerprint": half["topologyFingerprint"].upper(),
                        "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"].upper(),
                        "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"].upper(),
                        "normalWeightAuthority": normal["weightAuthority"],
                        "halfOffWeightAuthority": half["weightAuthority"],
                        "orderedPaletteExact": True,
                        "orderedBindposesExact": True,
                        "rigRestRowsExact": True,
                        "freshImportCrossState": fresh_cross,
                    }
                )
                continue

            base._require(half["weightAuthority"] == base.EXPLICIT_INDEPENDENT, f"stateGroups[{group_id}] independent half weight authority is invalid")
            accepted = accepted_by_ids.get((normal_id, half_id))
            base._require(accepted is not None, f"stateGroups[{group_id}] acceptance misses renderer pair")
            expected_receipt = {
                "rigRestFingerprint": normal["rigRestFingerprint"],
                "bonePaletteFingerprint": normal["bonePaletteFingerprint"],
                "normalTopologyFingerprint": normal["topologyFingerprint"],
                "halfOffTopologyFingerprint": half["topologyFingerprint"],
                "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"],
                "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"],
            }
            for field, value in expected_receipt.items():
                base._require(str(accepted.get(field, "")).upper() == str(value).upper(), f"stateGroups[{group_id}] acceptance {field} mismatch")
            mapping = r004._validate_independent_mapping(group_id, normal_detail, half_detail)
            pair_authorities.append(
                {
                    "normalRendererId": normal_id,
                    "halfOffRendererId": half_id,
                    "runtimeRigAuthorityRendererId": normal_id,
                    "rigRestFingerprint": normal["rigRestFingerprint"].upper(),
                    "bonePaletteFingerprint": normal["bonePaletteFingerprint"].upper(),
                    "normalRigRestFingerprint": normal["rigRestFingerprint"].upper(),
                    "halfOffRigRestFingerprint": half["rigRestFingerprint"].upper(),
                    "normalBonePaletteFingerprint": normal["bonePaletteFingerprint"].upper(),
                    "halfOffBonePaletteFingerprint": half["bonePaletteFingerprint"].upper(),
                    "normalBindposeFingerprint": str(normal_detail["bindposeFingerprint"]).upper(),
                    "halfOffBindposeFingerprint": str(half_detail["bindposeFingerprint"]).upper(),
                    "normalTopologyFingerprint": normal["topologyFingerprint"].upper(),
                    "halfOffTopologyFingerprint": half["topologyFingerprint"].upper(),
                    "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"].upper(),
                    "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"].upper(),
                    "normalWeightAuthority": normal["weightAuthority"],
                    "halfOffWeightAuthority": half["weightAuthority"],
                    "freshImportCrossState": fresh_cross,
                    **mapping,
                }
            )

        independent_receipt = None
        if policy == base.EXPLICIT_INDEPENDENT:
            independent_receipt = {
                "path": str(Path(group["independentP3Acceptance"]["path"]).resolve()),
                "sha256": str(group["independentP3Acceptance"]["sha256"]).upper(),
                "status": base.INDEPENDENT_ACCEPTANCE_STATUS,
                "schema": base.INDEPENDENT_ACCEPTANCE_SCHEMA,
                "userAccepted": True,
            }
        authority = {
            "schema": base.STATE_AUTHORITY_SCHEMA,
            "status": base.STATE_AUTHORITY_PASS,
            "stateContractRevision": STATE_AUTHORITY_REVISION_R005,
            "stateGroupId": group_id,
            "gameCategory": group["gameCategory"],
            "slotSemantic": group["slotSemantic"],
            "mode": "ONE_RIG_FROM_REND_NORMAL01",
            "runtimeRigAuthoritySlotId": normal_slot["id"],
            "normalSlotId": normal_slot["id"],
            "halfOffSlotId": half_slot["id"],
            "halfOffRigImportAllowed": False,
            "halfOffWeightPolicy": policy,
            "rendererPairs": pair_authorities,
            "independentP3Acceptance": independent_receipt,
            "normalSlotEvidence": normal_evidence,
            "halfOffSlotEvidence": half_evidence,
            "secondSkeletonImported": False,
            "weightsGenerated": False,
            "weightsNormalized": False,
            "bindposesRecomputed": False,
            "p4Allowed": True,
            "p5Allowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        }
        authorities.append(base._attach_contract_hash(authority))
    return authorities


def build_batch_authority(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    verdicts = r003._slot_verdict_map_r003(job, slot_verdicts)
    batch = {
        "schema": base.BATCH_SCHEMA,
        "status": base.BATCH_PASS,
        "jobContractSha256": base.canonical_sha256(job),
        "slotCount": len(verdicts),
        "slots": [
            {
                "slot": slot_id,
                "status": verdicts[slot_id]["status"],
                "verdictContractSha256": verdicts[slot_id]["contractSha256"],
            }
            for slot_id in sorted(verdicts)
        ],
        "stateAuthorities": validate_state_groups(job, verdicts),
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    return base._attach_contract_hash(batch)


def validate_batch_authority(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
    batch: Mapping[str, Any],
) -> dict[str, Any]:
    expected = build_batch_authority(job, slot_verdicts)
    base._validate_recorded_contract_hash(batch, "batch")
    base._require(dict(batch) == expected, "batch authority does not exactly match R005 evidence")
    return expected


ContractError = base.ContractError
canonical_sha256 = base.canonical_sha256
load_and_validate_job = base.load_and_validate_job
sha256_file = base.sha256_file
validate_job = base.validate_job


__all__ = [
    "ContractError",
    "EVIDENCE_STATUS_R005",
    "REAL_EVIDENCE_MARKER_R005",
    "STATE_AUTHORITY_REVISION_R005",
    "build_batch_authority",
    "canonical_sha256",
    "load_and_validate_job",
    "sha256_file",
    "validate_batch_authority",
    "validate_existing_job_evidence",
    "validate_existing_slot_evidence",
    "validate_job",
    "validate_state_groups",
]
