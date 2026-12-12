from __future__ import annotations

"""R003 LOCAL_ROOT overlay for the immutable V004 contract core.

R002 incorrectly required the P3 source-placement anchor and the native Maker
Parent to have the same name.  R003 keeps every existing V004 gate, but splits
those identities and explicitly forbids treating the source-anchor inverse as
the runtime rebase.  P4 V014 owns the native Maker-anchor inverse.
"""

import math
from typing import Any, Iterable, Mapping

import p3_fbx_v004_contract as base


RUNTIME_PARENT_STATUS_R003 = (
    "PASS_P3_RUNTIME_PARENT_SOURCE_PLACEMENT_AUTHORITY_V004_R003"
)
RUNTIME_MODE_R003 = "P3_DESIRED_REST_FOR_NATIVE_MAKER_ANCHOR"
RUNTIME_COORDINATE_AUTHORITY_R003 = "P3_ACCEPTED_RENDERER_DESIRED_REST_WORLD"
P4_REBASE_AUTHORITY_R003 = "NATIVE_MAKER_ANCHOR_INVERSE_OWNED_BY_P4_V014"
DESIRED_REST_STATUS_R003 = "PASS_P3_RUNTIME_PARENT_RENDERER_DESIRED_REST_WORLD_V004_R003"


def _validate_runtime_parent_r003(slot: Mapping[str, Any], label: str) -> None:
    runtime_parent = slot.get("runtimeParent")
    if slot["route"] in base.LOCAL_ACCESSORY_ROUTES:
        runtime_parent = base._object(runtime_parent, f"{label}.runtimeParent")
        base._closed(
            runtime_parent,
            {
                "mode",
                "coordinateAuthority",
                "makerParentAnchor",
                "sourcePlacementAnchorName",
                "sourcePlacementAnchorFullPath",
                "sourcePlacementAnchorKind",
                "payloadRootName",
                "matrixConvention",
                "p4RebaseAuthority",
                "sourceAnchorInverseMayBeUsedAsP4Rebase",
            },
            f"{label}.runtimeParent",
        )
        base._require(
            runtime_parent.get("mode") == RUNTIME_MODE_R003,
            f"{label}.runtimeParent.mode is invalid for R003",
        )
        base._require(
            runtime_parent.get("coordinateAuthority")
            == RUNTIME_COORDINATE_AUTHORITY_R003,
            f"{label}.runtimeParent.coordinateAuthority is invalid for R003",
        )
        maker = base._text(
            runtime_parent.get("makerParentAnchor"),
            f"{label}.runtimeParent.makerParentAnchor",
        )
        base._require(
            maker.startswith("a_n_"),
            f"{label}.runtimeParent.makerParentAnchor must be a native a_n_* anchor",
        )
        source = base._text(
            runtime_parent.get("sourcePlacementAnchorName"),
            f"{label}.runtimeParent.sourcePlacementAnchorName",
        )
        full_path = base._text(
            runtime_parent.get("sourcePlacementAnchorFullPath"),
            f"{label}.runtimeParent.sourcePlacementAnchorFullPath",
        )
        base._require(
            full_path.replace("\\", "/").rstrip("/").split("/")[-1] == source,
            f"{label}.runtimeParent sourcePlacementAnchorFullPath does not end at sourcePlacementAnchorName",
        )
        base._require(
            runtime_parent.get("sourcePlacementAnchorKind")
            in {"OBJECT", "BONE", "EMPTY"},
            f"{label}.runtimeParent.sourcePlacementAnchorKind is invalid",
        )
        base._require(
            runtime_parent.get("payloadRootName") == "__kk_runtime_parent_rebase",
            f"{label}.runtimeParent.payloadRootName is invalid",
        )
        base._require(
            runtime_parent.get("matrixConvention")
            == "SB3_UNITY_ROW_MAJOR_M41_M42_M43",
            f"{label}.runtimeParent.matrixConvention is invalid",
        )
        base._require(
            runtime_parent.get("p4RebaseAuthority") == P4_REBASE_AUTHORITY_R003,
            f"{label}.runtimeParent.p4RebaseAuthority is invalid",
        )
        base._require(
            runtime_parent.get("sourceAnchorInverseMayBeUsedAsP4Rebase") is False,
            f"{label}.runtimeParent must forbid source-anchor inverse as the P4 rebase",
        )
    else:
        base._require(
            runtime_parent is None,
            f"{label}.runtimeParent is forbidden for {slot['route']}",
        )


def _slot_verdict_map_r003(
    job: Mapping[str, Any],
    slot_verdicts: Iterable[Mapping[str, Any]]
    | Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    rows = (
        list(slot_verdicts.values())
        if isinstance(slot_verdicts, Mapping)
        else list(slot_verdicts)
    )
    result: dict[str, Mapping[str, Any]] = {}
    expected_job_hash = base.canonical_sha256(job)
    slots = {slot["id"]: slot for slot in job["slots"]}
    for index, value in enumerate(rows):
        verdict = base._object(value, f"slotVerdicts[{index}]")
        base._closed(
            verdict,
            {
                "schema",
                "status",
                "slot",
                "jobContractSha256",
                "sourceAuthorityId",
                "gameCategory",
                "slotSemantic",
                "stateKind",
                "skinAuthorities",
                "materialSemanticHandoff",
                "runtimeParentAuthority",
                "contractSha256",
            },
            f"slotVerdicts[{index}]",
        )
        base._require(
            verdict.get("schema") == base.SLOT_VERDICT_SCHEMA,
            f"slotVerdicts[{index}] schema is not V004",
        )
        base._require(
            verdict.get("status") == base.SLOT_PASS,
            f"slotVerdicts[{index}] did not pass V004",
        )
        slot_id = base._atom(verdict.get("slot"), f"slotVerdicts[{index}].slot")
        base._require(
            slot_id in slots and slot_id not in result,
            f"slotVerdicts contains an unknown or duplicate slot={slot_id}",
        )
        slot = slots[slot_id]
        base._require(
            base._hash(
                verdict.get("jobContractSha256"),
                f"slotVerdicts[{slot_id}].jobContractSha256",
            )
            == expected_job_hash,
            f"slotVerdicts[{slot_id}] belongs to another job",
        )
        for field in ("sourceAuthorityId", "gameCategory", "slotSemantic", "stateKind"):
            base._require(
                verdict.get(field) == slot.get(field),
                f"slotVerdicts[{slot_id}].{field} mismatch",
            )
        base._validate_recorded_contract_hash(verdict, f"slotVerdicts[{slot_id}]")

        skin_rows = [
            base._object(
                row,
                f"slotVerdicts[{slot_id}].skinAuthorities[{skin_index}]",
            )
            for skin_index, row in enumerate(
                base._array(
                    verdict.get("skinAuthorities"),
                    f"slotVerdicts[{slot_id}].skinAuthorities",
                    nonempty=True,
                )
            )
        ]
        skin_map = base._unique(
            skin_rows, "rendererId", f"slotVerdicts[{slot_id}].skinAuthorities"
        )
        expected_renderers = {
            renderer["rendererId"] for renderer in slot["renderers"]
        }
        base._require(
            set(skin_map) == expected_renderers,
            f"slotVerdicts[{slot_id}] skinAuthorities do not cover every renderer",
        )
        for renderer_id, skin in skin_map.items():
            base._closed(
                skin,
                {
                    "rendererId",
                    "rigRestFingerprint",
                    "bonePaletteFingerprint",
                    "positiveWeightFingerprint",
                    "topologyFingerprint",
                    "weightAuthority",
                },
                f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}]",
            )
            for fingerprint in (
                "rigRestFingerprint",
                "bonePaletteFingerprint",
                "positiveWeightFingerprint",
                "topologyFingerprint",
            ):
                base._hash(
                    skin.get(fingerprint),
                    f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}].{fingerprint}",
                )
            base._require(
                skin.get("weightAuthority") in base.WEIGHT_AUTHORITIES,
                f"slotVerdicts[{slot_id}].skinAuthorities[{renderer_id}].weightAuthority is invalid",
            )

        material = base._object(
            verdict.get("materialSemanticHandoff"),
            f"slotVerdicts[{slot_id}].materialSemanticHandoff",
        )
        base._closed(
            material,
            {"status", "path", "sha256"},
            f"slotVerdicts[{slot_id}].materialSemanticHandoff",
        )
        base._require(
            material.get("status") == base.MATERIAL_HANDOFF_PASS,
            f"slotVerdicts[{slot_id}] material handoff did not pass",
        )
        base._text(
            material.get("path"),
            f"slotVerdicts[{slot_id}].materialSemanticHandoff.path",
        )
        base._hash(
            material.get("sha256"),
            f"slotVerdicts[{slot_id}].materialSemanticHandoff.sha256",
        )

        runtime = verdict.get("runtimeParentAuthority")
        if slot["route"] in base.LOCAL_ACCESSORY_ROUTES:
            runtime = base._object(
                runtime, f"slotVerdicts[{slot_id}].runtimeParentAuthority"
            )
            fields = {
                "status",
                "path",
                "sha256",
                "makerParentAnchor",
                "sourcePlacementAnchorName",
                "sourcePlacementAnchorFullPath",
                "sourcePlacementAnchorKind",
                "payloadRootName",
                "matrixConvention",
                "p4RebaseAuthority",
                "sourceAnchorInverseMayBeUsedAsP4Rebase",
                "desiredRestStatus",
                "desiredRestRendererCount",
                "desiredRestRenderersFingerprint",
            }
            base._closed(
                runtime, fields, f"slotVerdicts[{slot_id}].runtimeParentAuthority"
            )
            base._require(
                runtime.get("status") == RUNTIME_PARENT_STATUS_R003,
                f"slotVerdicts[{slot_id}] runtime Parent source-placement authority did not pass",
            )
            base._text(
                runtime.get("path"),
                f"slotVerdicts[{slot_id}].runtimeParentAuthority.path",
            )
            base._hash(
                runtime.get("sha256"),
                f"slotVerdicts[{slot_id}].runtimeParentAuthority.sha256",
            )
            job_runtime = slot["runtimeParent"]
            evidence_only = {
                "status",
                "path",
                "sha256",
                "desiredRestStatus",
                "desiredRestRendererCount",
                "desiredRestRenderersFingerprint",
            }
            for field in fields - evidence_only:
                base._require(
                    runtime.get(field) == job_runtime.get(field),
                    f"slotVerdicts[{slot_id}].runtimeParentAuthority.{field} mismatch",
                )
            base._require(
                runtime.get("desiredRestStatus") == DESIRED_REST_STATUS_R003,
                f"slotVerdicts[{slot_id}] desired-rest authority did not pass",
            )
            base._require(
                runtime.get("desiredRestRendererCount") == len(slot["renderers"]),
                f"slotVerdicts[{slot_id}] desired-rest renderer count mismatch",
            )
            base._hash(
                runtime.get("desiredRestRenderersFingerprint"),
                f"slotVerdicts[{slot_id}].runtimeParentAuthority.desiredRestRenderersFingerprint",
            )
            base._require(
                "payloadRootLocalMatrix" not in runtime,
                f"slotVerdicts[{slot_id}] must not expose a source inverse as P4 rebase",
            )
        else:
            base._require(
                runtime is None,
                f"slotVerdicts[{slot_id}] unexpectedly carries a runtime Parent authority",
            )
        result[slot_id] = verdict
    base._require(
        set(result) == set(slots),
        "slotVerdicts must contain exactly one V004 verdict for every job slot",
    )
    return result


# Patch only this import process.  The immutable R002 file remains unchanged.
base._validate_runtime_parent = _validate_runtime_parent_r003
base._slot_verdict_map = _slot_verdict_map_r003


ContractError = base.ContractError
canonical_sha256 = base.canonical_sha256
sha256_file = base.sha256_file
validate_job = base.validate_job
load_and_validate_job = base.load_and_validate_job
validate_state_groups = base.validate_state_groups
build_batch_authority = base.build_batch_authority
validate_batch_authority = base.validate_batch_authority
