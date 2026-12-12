from __future__ import annotations

"""R004 state-group overlay for independently accepted half-off renderers.

R003 correctly preserved hidden-source evaluation and LOCAL_ROOT placement, but
its inherited state-group validator required the normal and half-off rig/palette
fingerprints to be identical before it read the independent P3 receipt.  That
made the documented EXPLICIT_INDEPENDENT_ACCEPTED_P3 route unreachable for a
legitimate retained-face half-off mesh whose positive bone palette is a strict
subset of the normal renderer.

R004 keeps the old exact-equality gate for DEFAULT_REUSE_FULL_STATE_UNMODIFIED.
For EXPLICIT_INDEPENDENT_ACCEPTED_P3 it instead:

* keeps rendNormal01 as the only runtime/imported rig authority;
* loads the producer-owned detailed skin-authority evidence for both slots;
* maps the half-off compact palette to the normal palette by full bone path;
* requires an injective full-path subset map while preserving half palette
  order, plus exact shared rig-rest rows and exact bindposes;
* validates the existing user receipt against the real, unequal topology and
  positive-weight fingerprints; and
* emits the mapping and both distinct fingerprints without changing weights.
"""

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

import p3_fbx_v004_contract_r003 as r003


base = r003.base

STATE_AUTHORITY_REVISION_R004 = "R004_EXPLICIT_INDEPENDENT_PALETTE_PATH_MAPPING"
PALETTE_RELATION_R004 = "SUBSET_MAPPED_BY_FULL_BONE_PATH_PRESERVE_HALF_ORDER"
SKIN_AUTHORITY_SCHEMA = "kkchara.p3-skin-authority.v1"
SKIN_AUTHORITY_STATUS = "PASS_P3_SKIN_AUTHORITY_V004"


def _skin_evidence_path(job: Mapping[str, Any], slot_id: str) -> Path:
    return (
        Path(str(job["outputRoot"])).resolve()
        / slot_id
        / "evidence"
        / "skin-authority-v004.json"
    )


def _source_by_id(job: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row["id"]): row for row in job["sourceAuthorities"]}


def _unique_text_rows(value: Any, label: str) -> list[str]:
    rows = base._array(value, label, nonempty=True)
    result = [base._text(row, f"{label}[{index}]") for index, row in enumerate(rows)]
    base._require(len(result) == len(set(result)), f"{label} contains duplicate paths")
    return result


def _load_detailed_skin_authority(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    verdict: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Mapping[str, Any]], dict[str, Any]]:
    slot_id = str(slot["id"])
    path = _skin_evidence_path(job, slot_id)
    base._require(path.is_file(), f"stateGroups detailed skin authority is missing: {path}")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    base._require(
        document.get("schema") == SKIN_AUTHORITY_SCHEMA
        and document.get("status") == SKIN_AUTHORITY_STATUS,
        f"stateGroups[{slot_id}] detailed skin authority did not pass V004",
    )
    expected_fields = {
        "slot": slot_id,
        "sourceAuthorityId": slot.get("sourceAuthorityId"),
        "gameCategory": slot.get("gameCategory"),
        "slotSemantic": slot.get("slotSemantic"),
        "stateKind": slot.get("stateKind"),
    }
    for field, expected in expected_fields.items():
        base._require(
            document.get(field) == expected,
            f"stateGroups[{slot_id}] detailed skin authority {field} mismatch",
        )
    source = _source_by_id(job)[str(slot["sourceAuthorityId"])]
    base._require(
        Path(str(document.get("sourceBlend", ""))).resolve()
        == Path(str(source["sourceBlend"])).resolve(),
        f"stateGroups[{slot_id}] detailed skin authority source path mismatch",
    )
    base._require(
        str(document.get("sourceSha256", "")).upper()
        == str(source["sourceSha256"]).upper(),
        f"stateGroups[{slot_id}] detailed skin authority source hash mismatch",
    )
    for field in (
        "sourceObjectScaleMutated",
        "weightsGenerated",
        "weightsNormalized",
        "bindposesRecomputed",
    ):
        base._require(
            document.get(field) is False,
            f"stateGroups[{slot_id}] detailed skin authority reports mutation: {field}",
        )

    rows = base._array(
        document.get("renderers"),
        f"stateGroups[{slot_id}].detailedSkinAuthority.renderers",
        nonempty=True,
    )
    detailed = base._unique(
        [base._object(row, f"stateGroups[{slot_id}].detailedSkinAuthority.renderers") for row in rows],
        "rendererId",
        f"stateGroups[{slot_id}].detailedSkinAuthority.renderers",
    )
    observed = {row["rendererId"]: row for row in verdict["skinAuthorities"]}
    expected_ids = {str(row["rendererId"]) for row in slot["renderers"]}
    base._require(set(detailed) == expected_ids, f"stateGroups[{slot_id}] detailed renderer closure mismatch")
    base._require(set(observed) == expected_ids, f"stateGroups[{slot_id}] verdict renderer closure mismatch")
    for renderer_id, row in detailed.items():
        verdict_row = observed[renderer_id]
        for field in (
            "rigRestFingerprint",
            "bonePaletteFingerprint",
            "positiveWeightFingerprint",
            "topologyFingerprint",
        ):
            base._require(
                str(row.get(field, "")).upper() == str(verdict_row.get(field, "")).upper(),
                f"stateGroups[{slot_id}] detailed {field} does not join the slot verdict",
            )
        palette = _unique_text_rows(
            row.get("orderedPaletteFullPaths"),
            f"stateGroups[{slot_id}].{renderer_id}.orderedPaletteFullPaths",
        )
        bindposes = base._array(
            row.get("bindposes"),
            f"stateGroups[{slot_id}].{renderer_id}.bindposes",
            nonempty=True,
        )
        bind_paths = [
            base._text(base._object(item, "bindpose").get("bonePath"), "bindpose.bonePath")
            for item in bindposes
        ]
        base._require(
            bind_paths == palette,
            f"stateGroups[{slot_id}] bindposes do not follow orderedPaletteFullPaths",
        )
        rig_rows = base._array(
            row.get("rigRestRows"),
            f"stateGroups[{slot_id}].{renderer_id}.rigRestRows",
            nonempty=True,
        )
        rig_paths = [
            base._text(base._object(item, "rigRestRow").get("path"), "rigRestRow.path")
            for item in rig_rows
        ]
        base._require(
            len(rig_paths) == len(set(rig_paths)),
            f"stateGroups[{slot_id}] rigRestRows contain duplicate paths",
        )
    descriptor = {
        "path": str(path),
        "sha256": base.sha256_file(path),
        "schema": SKIN_AUTHORITY_SCHEMA,
        "status": SKIN_AUTHORITY_STATUS,
    }
    candidate_path = path.with_name("slot-candidate-v004.json")
    base._require(candidate_path.is_file(), f"stateGroups candidate is missing: {candidate_path}")
    candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
    base._require(
        Path(str(candidate.get("skinAuthority", ""))).resolve() == path
        and str(candidate.get("skinAuthoritySha256", "")).upper() == descriptor["sha256"],
        f"stateGroups[{slot_id}] candidate does not pin the detailed skin authority",
    )
    descriptor["candidatePath"] = str(candidate_path)
    descriptor["candidateSha256"] = base.sha256_file(candidate_path)
    return document, detailed, descriptor


def _load_candidate_and_fresh(
    job: Mapping[str, Any],
    slot: Mapping[str, Any],
    detailed: Mapping[str, Mapping[str, Any]],
    skin_descriptor: Mapping[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    slot_id = str(slot["id"])
    evidence_root = Path(str(job["outputRoot"])).resolve() / slot_id / "evidence"
    candidate_path = evidence_root / "slot-candidate-v004.json"
    base._require(candidate_path.is_file(), f"stateGroups candidate is missing: {candidate_path}")
    candidate = json.loads(candidate_path.read_text(encoding="utf-8-sig"))
    base._require(
        candidate.get("schema") == "kkchara.p3-p4-slot-candidate.v4"
        and candidate.get("status")
        == "READY_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V004_PENDING_BATCH_STATE_GATE",
        f"stateGroups[{slot_id}] candidate did not reach the batch state gate",
    )
    expected_fields = {
        "slot": slot_id,
        "sourceAuthorityId": slot.get("sourceAuthorityId"),
        "gameCategory": slot.get("gameCategory"),
        "slotSemantic": slot.get("slotSemantic"),
        "stateKind": slot.get("stateKind"),
    }
    for field, expected in expected_fields.items():
        base._require(candidate.get(field) == expected, f"stateGroups[{slot_id}] candidate {field} mismatch")
    base._require(
        Path(str(candidate.get("skinAuthority", ""))).resolve()
        == Path(str(skin_descriptor["path"])).resolve()
        and str(candidate.get("skinAuthoritySha256", "")).upper()
        == str(skin_descriptor["sha256"]).upper(),
        f"stateGroups[{slot_id}] candidate does not pin the detailed skin authority",
    )
    fbx = Path(str(candidate.get("fbx", ""))).resolve()
    base._require(
        fbx.is_file()
        and base.sha256_file(fbx) == str(candidate.get("fbxSha256", "")).upper(),
        f"stateGroups[{slot_id}] candidate FBX is absent or changed",
    )
    candidate_rows = base._unique(
        [base._object(row, "candidate renderer") for row in base._array(candidate.get("renderers"), "candidate.renderers", nonempty=True)],
        "rendererId",
        f"stateGroups[{slot_id}].candidate.renderers",
    )
    base._require(set(candidate_rows) == set(detailed), f"stateGroups[{slot_id}] candidate renderer closure mismatch")
    joined_fields = (
        "rigRestFingerprint",
        "bonePaletteFingerprint",
        "positiveWeightFingerprint",
        "bindposeFingerprint",
        "topologyFingerprint",
        "orderedPaletteFullPaths",
        "rigRestRows",
        "bindposes",
    )
    for renderer_id in detailed:
        for field in joined_fields:
            base._require(
                candidate_rows[renderer_id].get(field) == detailed[renderer_id].get(field),
                f"stateGroups[{slot_id}] candidate {field} does not join skin authority",
            )

    fresh_documents: list[dict[str, Any]] = []
    fresh_descriptors: list[dict[str, Any]] = []
    for ordinal in (1, 2):
        path = evidence_root / f"fresh-import-{ordinal:02d}-v004.json"
        base._require(path.is_file(), f"stateGroups fresh import is missing: {path}")
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        base._require(
            document.get("schema") == "kkchara.p3-p4-fresh-import.v4"
            and document.get("status") == "PASS_P3_EXPORT_FRESH_IMPORT_V004"
            and document.get("slot") == slot_id
            and int(document.get("ordinal", -1)) == ordinal,
            f"stateGroups[{slot_id}] fresh import {ordinal} did not pass",
        )
        base._require(
            Path(str(document.get("fbx", ""))).resolve() == fbx
            and str(document.get("fbxSha256", "")).upper() == base.sha256_file(fbx),
            f"stateGroups[{slot_id}] fresh import {ordinal} targets another FBX",
        )
        for field in ("sourceObjectScaleMutated", "postFbxScaleCompensation"):
            base._require(
                document.get(field) is False,
                f"stateGroups[{slot_id}] fresh import {ordinal} reports {field}",
            )
        base._require(
            int(document.get("scaleBoundaryCount", -1)) == 1,
            f"stateGroups[{slot_id}] fresh import {ordinal} scale boundary changed",
        )
        rows = base._unique(
            [base._object(row, "fresh renderer") for row in base._array(document.get("renderers"), "fresh.renderers", nonempty=True)],
            "rendererId",
            f"stateGroups[{slot_id}].fresh{ordinal}.renderers",
        )
        base._require(rows == candidate_rows, f"stateGroups[{slot_id}] fresh import {ordinal} renderer facts drifted")
        for renderer_id, row in rows.items():
            for flag in ("weightsGenerated", "weightsNormalized", "bindposesRecomputed"):
                base._require(row.get(flag) is False, f"stateGroups[{slot_id}] fresh import {ordinal} reports {flag}")
            imported_name = str(row["importedMeshName"])
            metrics = base._object(
                base._object(document.get("equivalenceMetrics"), "fresh.equivalenceMetrics").get(imported_name),
                f"fresh.equivalenceMetrics[{imported_name}]",
            )
            rig_metrics = base._object(metrics.get("rigRest"), "fresh.rigRest")
            base._require(
                float(rig_metrics.get("physicalSkinClosureMaxDelta", 1.0))
                <= float(rig_metrics.get("physicalSkinClosureTolerance", 0.0005))
                <= 0.0005,
                f"stateGroups[{slot_id}] fresh import {ordinal} physical skin closure failed",
            )
        fresh_documents.append(document)
        fresh_descriptors.append(
            {
                "ordinal": ordinal,
                "path": str(path),
                "sha256": base.sha256_file(path),
                "status": "PASS_P3_EXPORT_FRESH_IMPORT_V004",
            }
        )
    descriptor = {
        "candidate": {
            "path": str(candidate_path),
            "sha256": base.sha256_file(candidate_path),
            "status": candidate["status"],
        },
        "fbx": {"path": str(fbx), "sha256": base.sha256_file(fbx)},
        "freshImports": fresh_descriptors,
    }
    return candidate, fresh_documents, descriptor


def _matrix_max_delta(left: Any, right: Any, label: str) -> float:
    lrows = base._array(left, f"{label}.left")
    rrows = base._array(right, f"{label}.right")
    base._require(len(lrows) == len(rrows) == 4, f"{label} must be a 4x4 matrix")
    maximum = 0.0
    for row_index, (lrow, rrow) in enumerate(zip(lrows, rrows)):
        lv = base._array(lrow, f"{label}.left[{row_index}]")
        rv = base._array(rrow, f"{label}.right[{row_index}]")
        base._require(len(lv) == len(rv) == 4, f"{label} must be a 4x4 matrix")
        for lvalue, rvalue in zip(lv, rv):
            base._require(
                isinstance(lvalue, (int, float)) and not isinstance(lvalue, bool)
                and isinstance(rvalue, (int, float)) and not isinstance(rvalue, bool),
                f"{label} contains a non-number",
            )
            maximum = max(maximum, abs(float(lvalue) - float(rvalue)))
    return maximum


def _validate_fresh_cross_state(
    group_id: str,
    normal_documents: list[dict[str, Any]],
    half_documents: list[dict[str, Any]],
    normal_renderer_id: str,
    half_renderer_id: str,
) -> list[dict[str, Any]]:
    base._require(len(normal_documents) == len(half_documents) == 2, f"stateGroups[{group_id}] requires two fresh imports")
    results: list[dict[str, Any]] = []
    for ordinal, (normal_document, half_document) in enumerate(zip(normal_documents, half_documents), 1):
        normal_rows = {row["rendererId"]: row for row in normal_document["renderers"]}
        half_rows = {row["rendererId"]: row for row in half_document["renderers"]}
        normal = normal_rows[normal_renderer_id]
        half = half_rows[half_renderer_id]
        normal_palette = _unique_text_rows(normal["orderedPaletteFullPaths"], "fresh.normal.palette")
        half_palette = _unique_text_rows(half["orderedPaletteFullPaths"], "fresh.half.palette")
        base._require(set(half_palette).issubset(set(normal_palette)), f"stateGroups[{group_id}] fresh palette subset failed")
        normal_rest = _exact_row_map(normal["rigRestRows"], "path", "fresh.normal.rigRestRows")
        half_rest = _exact_row_map(half["rigRestRows"], "path", "fresh.half.rigRestRows")
        normal_bind = _exact_row_map(normal["bindposes"], "bonePath", "fresh.normal.bindposes")
        half_bind = _exact_row_map(half["bindposes"], "bonePath", "fresh.half.bindposes")
        max_rest = 0.0
        max_bind = 0.0
        for path, row in half_rest.items():
            base._require(path in normal_rest, f"stateGroups[{group_id}] fresh rig path missing from normal: {path}")
            base._require(
                row.get("parentPath") == normal_rest[path].get("parentPath"),
                f"stateGroups[{group_id}] fresh parent path differs: {path}",
            )
            max_rest = max(max_rest, _matrix_max_delta(row.get("matrix"), normal_rest[path].get("matrix"), "fresh rig-rest"))
        for path, row in half_bind.items():
            base._require(path in normal_bind, f"stateGroups[{group_id}] fresh bindpose path missing from normal: {path}")
            max_bind = max(max_bind, _matrix_max_delta(row.get("matrix"), normal_bind[path].get("matrix"), "fresh bindpose"))
        base._require(max_rest <= 0.0005, f"stateGroups[{group_id}] fresh shared rest delta exceeds 0.0005")
        base._require(max_bind <= 0.0005, f"stateGroups[{group_id}] fresh shared bindpose delta exceeds 0.0005")
        results.append(
            {
                "ordinal": ordinal,
                "sharedRestMatrixMaxDelta": max_rest,
                "sharedBindposeMatrixMaxDelta": max_bind,
                "tolerance": 0.0005,
                "paletteSubsetByFullPath": True,
            }
        )
    return results


def _exact_row_map(rows: Any, key: str, label: str) -> dict[str, Mapping[str, Any]]:
    values = base._array(rows, label, nonempty=True)
    result: dict[str, Mapping[str, Any]] = {}
    for index, value in enumerate(values):
        row = base._object(value, f"{label}[{index}]")
        path = base._text(row.get(key), f"{label}[{index}].{key}")
        base._require(path not in result, f"{label} contains duplicate {key}={path}")
        result[path] = row
    return result


def _validate_independent_mapping(
    group_id: str,
    normal: Mapping[str, Any],
    half: Mapping[str, Any],
) -> dict[str, Any]:
    normal_palette = _unique_text_rows(
        normal.get("orderedPaletteFullPaths"),
        f"stateGroups[{group_id}].normal.orderedPaletteFullPaths",
    )
    half_palette = _unique_text_rows(
        half.get("orderedPaletteFullPaths"),
        f"stateGroups[{group_id}].halfOff.orderedPaletteFullPaths",
    )
    normal_index = {path: index for index, path in enumerate(normal_palette)}
    missing = [path for path in half_palette if path not in normal_index]
    base._require(
        not missing,
        f"stateGroups[{group_id}] half-off palette is not a subset of the normal runtime rig: {missing[:3]}",
    )
    index_map = [normal_index[path] for path in half_palette]
    base._require(
        len(index_map) == len(set(index_map)),
        f"stateGroups[{group_id}] half-off palette mapping is not injective",
    )

    normal_rest = _exact_row_map(
        normal.get("rigRestRows"), "path", f"stateGroups[{group_id}].normal.rigRestRows"
    )
    half_rest = _exact_row_map(
        half.get("rigRestRows"), "path", f"stateGroups[{group_id}].halfOff.rigRestRows"
    )
    for path, row in half_rest.items():
        base._require(
            path in normal_rest,
            f"stateGroups[{group_id}] half-off rig-rest path is absent from normal runtime rig: {path}",
        )
        base._require(
            row.get("parentPath") == normal_rest[path].get("parentPath")
            and row.get("matrix") == normal_rest[path].get("matrix"),
            f"stateGroups[{group_id}] half-off rig-rest parent/matrix differs from normal runtime rig: {path}",
        )
        parent = str(row.get("parentPath", ""))
        base._require(
            not parent or parent in half_rest,
            f"stateGroups[{group_id}] half-off rig-rest parent closure is incomplete: {path}",
        )

    normal_bind = _exact_row_map(
        normal.get("bindposes"), "bonePath", f"stateGroups[{group_id}].normal.bindposes"
    )
    half_bind = _exact_row_map(
        half.get("bindposes"), "bonePath", f"stateGroups[{group_id}].halfOff.bindposes"
    )
    base._require(
        list(half_bind) == half_palette,
        f"stateGroups[{group_id}] half-off bindpose order does not match its palette",
    )
    for path, row in half_bind.items():
        base._require(
            path in normal_bind and row.get("matrix") == normal_bind[path].get("matrix"),
            f"stateGroups[{group_id}] half-off bindpose differs from normal runtime rig: {path}",
        )

    return {
        "paletteRelation": PALETTE_RELATION_R004,
        "normalPaletteCount": len(normal_palette),
        "halfOffPaletteCount": len(half_palette),
        "halfToNormalPaletteIndexMap": index_map,
        "halfToNormalPaletteIndexMapFingerprint": base.canonical_sha256(index_map),
        "normalRigRestRowCount": len(normal_rest),
        "halfOffRigRestRowCount": len(half_rest),
        "sharedRigRestRowsExact": True,
        "sharedBindposesExact": True,
    }


def validate_state_groups(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]] | Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    # Preserve every R003 job and slot-verdict gate.
    base.validate_job(job, verify_files=False, require_output_absent=False)
    verdicts = r003._slot_verdict_map_r003(job, slot_verdicts)
    sources = _source_by_id(job)
    slots = {str(row["id"]): row for row in job["slots"]}
    authorities: list[dict[str, Any]] = []

    for group in job["stateGroups"]:
        group_id = str(group["id"])
        normal_slot = slots[str(group["normalSlotId"])]
        half_slot = slots[str(group["halfOffSlotId"])]
        normal_skin = {row["rendererId"]: row for row in verdicts[normal_slot["id"]]["skinAuthorities"]}
        half_skin = {row["rendererId"]: row for row in verdicts[half_slot["id"]]["skinAuthorities"]}
        policy = str(group["halfOffWeightPolicy"])
        pair_authorities: list[dict[str, Any]] = []
        independent_receipt: dict[str, Any] | None = None

        acceptance: dict[str, Any] | None = None
        accepted_by_ids: dict[tuple[Any, Any], Mapping[str, Any]] = {}
        normal_details: dict[str, Mapping[str, Any]] = {}
        half_details: dict[str, Mapping[str, Any]] = {}
        normal_descriptor: dict[str, Any] | None = None
        half_descriptor: dict[str, Any] | None = None
        if policy == base.EXPLICIT_INDEPENDENT:
            acceptance = base._load_independent_acceptance(group, group_id)
            normal_source = sources[str(normal_slot["sourceAuthorityId"])]
            half_source = sources[str(half_slot["sourceAuthorityId"])]
            base._require(
                str(normal_source["sourceSha256"]).upper()
                == str(half_source["sourceSha256"]).upper(),
                f"stateGroups[{group_id}] independent states use different P3 rig sources without a shared-rig compatibility authority",
            )
            base._require(
                str(acceptance.get("normalSourceSha256", "")).upper()
                == str(normal_source["sourceSha256"]).upper(),
                f"stateGroups[{group_id}] independent acceptance normal source mismatch",
            )
            base._require(
                str(acceptance.get("halfOffSourceSha256", "")).upper()
                == str(half_source["sourceSha256"]).upper(),
                f"stateGroups[{group_id}] independent acceptance half-off source mismatch",
            )
            accepted_pairs = acceptance.get("rendererPairs")
            base._require(
                isinstance(accepted_pairs, list)
                and len(accepted_pairs) == len(group["rendererPairs"]),
                f"stateGroups[{group_id}] independent acceptance renderer pair count mismatch",
            )
            accepted_by_ids = {
                (row.get("normalRendererId"), row.get("halfOffRendererId")): row
                for row in accepted_pairs
                if isinstance(row, dict)
            }
            _, normal_details, normal_descriptor = _load_detailed_skin_authority(
                job, normal_slot, verdicts[normal_slot["id"]]
            )
            _, half_details, half_descriptor = _load_detailed_skin_authority(
                job, half_slot, verdicts[half_slot["id"]]
            )

        for pair in group["rendererPairs"]:
            normal_id = str(pair["normalRendererId"])
            half_id = str(pair["halfOffRendererId"])
            normal = normal_skin[normal_id]
            half = half_skin[half_id]
            base._require(
                normal["weightAuthority"] == "ACCEPTED_P3_STATE_UNMODIFIED",
                f"stateGroups[{group_id}] normal renderer lacks accepted-P3 weight authority",
            )

            if policy == base.DEFAULT_REUSE:
                base._require(
                    normal["rigRestFingerprint"].upper() == half["rigRestFingerprint"].upper(),
                    f"stateGroups[{group_id}] rigRestFingerprint drift",
                )
                base._require(
                    normal["bonePaletteFingerprint"].upper() == half["bonePaletteFingerprint"].upper(),
                    f"stateGroups[{group_id}] bonePaletteFingerprint drift",
                )
                base._require(
                    half["weightAuthority"] == "FULL_STATE_WEIGHTS_REUSED_UNMODIFIED",
                    f"stateGroups[{group_id}] default half-off weight authority is invalid",
                )
                base._require(
                    normal["topologyFingerprint"].upper() == half["topologyFingerprint"].upper(),
                    "BLOCKED_HALF_OFF_WEIGHT_REUSE_INCOMPATIBLE: topology differs",
                )
                base._require(
                    normal["positiveWeightFingerprint"].upper()
                    == half["positiveWeightFingerprint"].upper(),
                    "BLOCKED_HALF_OFF_WEIGHT_REUSE_INCOMPATIBLE: positive weights differ",
                )
                pair_authorities.append(
                    {
                        "normalRendererId": normal_id,
                        "halfOffRendererId": half_id,
                        "rigRestFingerprint": normal["rigRestFingerprint"].upper(),
                        "bonePaletteFingerprint": normal["bonePaletteFingerprint"].upper(),
                        "normalTopologyFingerprint": normal["topologyFingerprint"].upper(),
                        "halfOffTopologyFingerprint": half["topologyFingerprint"].upper(),
                        "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"].upper(),
                        "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"].upper(),
                        "normalWeightAuthority": normal["weightAuthority"],
                        "halfOffWeightAuthority": half["weightAuthority"],
                    }
                )
                continue

            base._require(
                half["weightAuthority"] == base.EXPLICIT_INDEPENDENT,
                f"stateGroups[{group_id}] independent half-off weight authority is invalid",
            )
            accepted = accepted_by_ids.get((normal_id, half_id))
            base._require(
                accepted is not None,
                f"stateGroups[{group_id}] independent acceptance misses renderer pair {(normal_id, half_id)}",
            )
            expected_receipt = {
                "rigRestFingerprint": normal["rigRestFingerprint"],
                "bonePaletteFingerprint": normal["bonePaletteFingerprint"],
                "normalTopologyFingerprint": normal["topologyFingerprint"],
                "halfOffTopologyFingerprint": half["topologyFingerprint"],
                "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"],
                "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"],
            }
            for field, value in expected_receipt.items():
                base._require(
                    str(accepted.get(field, "")).upper() == str(value).upper(),
                    f"stateGroups[{group_id}] independent acceptance {field} does not cover the observed payload",
                )
            mapping = _validate_independent_mapping(
                group_id, normal_details[normal_id], half_details[half_id]
            )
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
                    "normalTopologyFingerprint": normal["topologyFingerprint"].upper(),
                    "halfOffTopologyFingerprint": half["topologyFingerprint"].upper(),
                    "normalPositiveWeightFingerprint": normal["positiveWeightFingerprint"].upper(),
                    "halfOffPositiveWeightFingerprint": half["positiveWeightFingerprint"].upper(),
                    "normalWeightAuthority": normal["weightAuthority"],
                    "halfOffWeightAuthority": half["weightAuthority"],
                    **mapping,
                }
            )

        if policy == base.EXPLICIT_INDEPENDENT:
            independent_receipt = {
                "path": str(Path(group["independentP3Acceptance"]["path"]).resolve()),
                "sha256": str(group["independentP3Acceptance"]["sha256"]).upper(),
                "status": base.INDEPENDENT_ACCEPTANCE_STATUS,
                "schema": base.INDEPENDENT_ACCEPTANCE_SCHEMA,
                "userAccepted": True,
                "normalSkinAuthority": normal_descriptor,
                "halfOffSkinAuthority": half_descriptor,
            }

        authority: dict[str, Any] = {
            "schema": base.STATE_AUTHORITY_SCHEMA,
            "status": base.STATE_AUTHORITY_PASS,
            "stateContractRevision": STATE_AUTHORITY_REVISION_R004,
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
    base._require(
        dict(batch) == expected,
        "batch authority does not exactly match the V004 R004 slot/state facts",
    )
    return expected


# Keep the schema/job validation and R003 LOCAL_ROOT semantics immutable.
ContractError = base.ContractError
canonical_sha256 = base.canonical_sha256
sha256_file = base.sha256_file
validate_job = base.validate_job
load_and_validate_job = base.load_and_validate_job


__all__ = [
    "ContractError",
    "STATE_AUTHORITY_REVISION_R004",
    "build_batch_authority",
    "canonical_sha256",
    "load_and_validate_job",
    "sha256_file",
    "validate_batch_authority",
    "validate_job",
    "validate_state_groups",
]
