from __future__ import annotations

"""Blender-side R003 LOCAL_ROOT source-placement overlay.

The immutable R002 exporter remains the hidden-source/roundtrip evidence core.
R003 changes only the local-accessory runtime-parent handoff: it records the P3
source placement and the separately declared native Maker Parent, and never
serializes the P3 source-anchor inverse as a P4 rebase matrix.
"""

import json
import sys
from pathlib import Path

import bpy

TOOL_ROOT = Path(__file__).resolve().parent
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

import export_p3_fbx_v004_r002 as r002
evidence_core = r002.base
from p3_fbx_v004_contract_r003 import (
    DESIRED_REST_STATUS_R003,
    P4_REBASE_AUTHORITY_R003,
    RUNTIME_COORDINATE_AUTHORITY_R003,
    RUNTIME_MODE_R003,
    RUNTIME_PARENT_STATUS_R003,
)


class _RuntimeParentCompat(dict):
    """Expose R002's read-only anchor lookup alias without changing job JSON."""

    def __getitem__(self, key):
        if key == "sourceAnchorName":
            key = "sourcePlacementAnchorName"
        return super().__getitem__(key)

    def get(self, key, default=None):
        if key == "sourceAnchorName":
            key = "sourcePlacementAnchorName"
        return super().get(key, default)


_original_read_job = evidence_core.read_job
_original_export = evidence_core.export


def _read_job_r003(path):
    document = _original_read_job(path)
    for slot in document["slots"]:
        runtime_parent = slot.get("runtimeParent")
        if runtime_parent is not None:
            slot["runtimeParent"] = _RuntimeParentCompat(runtime_parent)
    return document


def _find_source_placement_authority(slot, meshes, rig):
    declaration = slot.get("runtimeParent")
    if declaration is None:
        return None
    r002.require(slot["rootMode"] == "LOCAL_ROOT", "runtimeParent is only valid for LOCAL_ROOT")
    r002.require(declaration["mode"] == RUNTIME_MODE_R003, "unsupported R003 runtimeParent mode")
    r002.require(
        declaration["coordinateAuthority"] == RUNTIME_COORDINATE_AUTHORITY_R003,
        "unsupported R003 runtimeParent coordinate authority",
    )
    r002.require(
        declaration["p4RebaseAuthority"] == P4_REBASE_AUTHORITY_R003,
        "R003 P4 rebase authority mismatch",
    )
    r002.require(
        declaration["sourceAnchorInverseMayBeUsedAsP4Rebase"] is False,
        "R003 source anchor inverse must not be used as P4 rebase",
    )
    maker_parent = declaration["makerParentAnchor"]
    r002.require(maker_parent.startswith("a_n_"), "Maker Parent must be native a_n_*")

    kind = declaration["sourcePlacementAnchorKind"]
    name = declaration["sourcePlacementAnchorName"]
    if kind == "BONE":
        bone = rig.data.bones.get(name)
        r002.require(bone is not None, f"source placement bone is missing: {name}")
        local = (
            bone.parent.matrix_local.inverted() @ bone.matrix_local
            if bone.parent
            else bone.matrix_local.copy()
        )
        world = rig.matrix_world @ bone.matrix_local
        full_path = evidence_core.bone_path(bone)
    elif kind in {"OBJECT", "EMPTY"}:
        matches = [obj for obj in bpy.data.objects if obj.name == name]
        r002.require(
            len(matches) == 1,
            f"source placement object must resolve once: {name}",
        )
        obj = matches[0]
        if kind == "EMPTY":
            r002.require(obj.type == "EMPTY", f"source placement anchor is not an Empty: {name}")
        local = obj.matrix_local.copy()
        world = obj.matrix_world.copy()
        full_path = obj.name
    else:
        raise RuntimeError(f"unsupported sourcePlacementAnchorKind: {kind}")
    r002.require(
        full_path == declaration["sourcePlacementAnchorFullPath"],
        "source placement path mismatch: "
        f"expected={declaration['sourcePlacementAnchorFullPath']} actual={full_path}",
    )

    return {
        "schema": "kkchara.p3-runtime-parent-source-placement-authority.v2",
        "status": RUNTIME_PARENT_STATUS_R003,
        "mode": declaration["mode"],
        "coordinateAuthority": declaration["coordinateAuthority"],
        "makerParentAnchor": maker_parent,
        "sourcePlacementAnchorName": name,
        "sourcePlacementAnchorFullPath": full_path,
        "sourcePlacementAnchorKind": kind,
        "sourcePlacementAnchorLocalMatrixBlenderColumnVector": evidence_core.legacy.matrix_rows(local),
        "sourcePlacementAnchorWorldMatrixBlenderColumnVector": evidence_core.legacy.matrix_rows(world),
        "payloadRootName": declaration["payloadRootName"],
        "matrixConvention": declaration["matrixConvention"],
        "p4RebaseAuthority": declaration["p4RebaseAuthority"],
        "sourceAnchorInverseMayBeUsedAsP4Rebase": False,
        "p4PayloadRootLocalMatrix": None,
        "sourceObjectScaleMutated": False,
        "geometryWeightsBindposesMutated": False,
    }


def _export_r003(job, slot):
    _original_export(job, slot)
    runtime_path = evidence_core.paths_for(job, slot)["runtimeParent"]
    if not runtime_path.is_file():
        return
    document = json.loads(runtime_path.read_text(encoding="utf-8-sig"))
    paths = evidence_core.paths_for(job, slot)
    scale_audit_path = paths["scaleBoneAudit"]
    skin_path = paths["skinAuthority"]
    scale_audit = json.loads(scale_audit_path.read_text(encoding="utf-8-sig"))
    skin = json.loads(skin_path.read_text(encoding="utf-8-sig"))
    r002.require(scale_audit.get("sourceObjectScaleMutated") is False, "desired-rest source scale mutated")
    r002.require(scale_audit.get("scaleBoundaryCount") == 1, "desired-rest scale boundary is not one")
    r002.require(scale_audit.get("postFbxScaleCompensation") is False, "desired-rest used post-FBX compensation")
    audit_by_mesh = {
        str(row["importedMeshName"]): row for row in scale_audit.get("rendererContracts", [])
    }
    skin_by_id = {str(row["rendererId"]): row for row in skin.get("renderers", [])}
    declared_by_id = {str(row["rendererId"]): row for row in slot["renderers"]}
    r002.require(set(skin_by_id) == set(declared_by_id), "desired-rest renderer skin closure mismatch")
    desired_rows = []
    for renderer_id in sorted(declared_by_id):
        declared = declared_by_id[renderer_id]
        imported_name = str(declared["importedMeshName"])
        r002.require(imported_name in audit_by_mesh, f"desired-rest scale audit lacks {imported_name}")
        audit_row = audit_by_mesh[imported_name]
        matrix = audit_row["worldMatrix"]
        sb3_matrix = [float(matrix[column][row]) for row in range(4) for column in range(4)]
        desired_rows.append(
            {
                "rendererId": renderer_id,
                "importedMeshName": imported_name,
                "desiredRestWorldMatrixBlenderColumnVector": matrix,
                "desiredRestWorldMatrixSb3RowVector": sb3_matrix,
                "worldGeometryFingerprint": audit_row["worldVertexCloudSha256"],
                "worldVertexCount": int(audit_row["worldVertexCount"]),
                "sourceToPreparationWorldVertexMaxDelta": float(
                    audit_row["sourceToPreparationWorldVertexMaxDelta"]
                ),
                "sourceToPreparationWorldBoundsMaxDelta": float(
                    audit_row["sourceToPreparationWorldBoundsMaxDelta"]
                ),
                "rigRestFingerprint": skin_by_id[renderer_id]["rigRestFingerprint"],
                "bonePaletteFingerprint": skin_by_id[renderer_id]["bonePaletteFingerprint"],
                "positiveWeightFingerprint": skin_by_id[renderer_id]["positiveWeightFingerprint"],
                "topologyFingerprint": skin_by_id[renderer_id]["topologyFingerprint"],
            }
        )
    document.update(
        {
            "desiredRestStatus": DESIRED_REST_STATUS_R003,
            "desiredRestWorldMatrixAuthority": (
                "EXPORT_PREPARATION_RENDERER_WORLD_PRESERVES_P3_ACCEPTED_WORLD_GEOMETRY"
            ),
            "desiredRestMatrixConversion": (
                "TRANSPOSE_BLENDER_COLUMN_VECTOR_WORLD_TO_SB3_SLIMDX_ROW_VECTOR_WORLD"
            ),
            "desiredRestRendererCount": len(desired_rows),
            "desiredRestRenderersFingerprint": evidence_core.canonical_sha256(desired_rows),
            "renderers": desired_rows,
            "desiredRestScaleAndBoneAudit": str(scale_audit_path),
            "desiredRestScaleAndBoneAuditSha256": evidence_core.sha256_file(scale_audit_path),
            "desiredRestSkinAuthority": str(skin_path),
            "desiredRestSkinAuthoritySha256": evidence_core.sha256_file(skin_path),
        }
    )
    document.update(
        {
            "producer": str(Path(__file__).resolve()),
            "producerSha256": evidence_core.sha256_file(Path(__file__).resolve()),
            "immutableEvidenceCore": str(Path(evidence_core.__file__).resolve()),
            "immutableEvidenceCoreSha256": evidence_core.sha256_file(Path(evidence_core.__file__).resolve()),
        }
    )
    replacement = runtime_path.with_name(runtime_path.name + ".r003.tmp")
    r002.require(not replacement.exists(), f"fail-if-exists: {replacement}")
    evidence_core.write_json(replacement, document)
    replacement.replace(runtime_path)


def main():
    evidence_core.read_job = _read_job_r003
    evidence_core._find_source_anchor = _find_source_placement_authority
    evidence_core.export = _export_r003
    return r002.main()


if __name__ == "__main__":
    raise SystemExit(main())
