"""Create the H04 cut-only manual handoff without moving either seam."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import bpy

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature, mesh_local_receipt
from build_h04_official_neck_splice_v005 import (
    add_seam_group,
    component_ids,
    delete_vertices,
    shape_key_names,
    shape_key_payload_hash,
    subset_plan,
)


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True, type=Path)
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    args = arguments()
    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8"))
    if job.get("schema") != "kkchara.headmod.h04-cut-only-job.v13":
        raise RuntimeError(f"Unexpected job schema: {job.get('schema')}")
    input_blend = Path(job["inputBlend"]).resolve()
    output = Path(job["outputBlend"]).resolve()
    report_path = Path(job["buildReport"]).resolve()
    if Path(bpy.data.filepath).resolve() != input_blend:
        raise RuntimeError("Builder did not open the pinned H03 input")
    if sha256_file(input_blend) != job["inputBlendSha256"]:
        raise RuntimeError("Pinned H03 input hash mismatch")
    if output.exists() or report_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v013 output or report")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    source_armature = bpy.data.objects[job["sourceArmatureObject"]]
    donor = bpy.data.objects[job["stockFaceObject"]]
    donor_armature = bpy.data.objects[job["stockArmatureObject"]]
    target_names = shape_key_names(target)
    mayuge_names = shape_key_names(mayuge)
    if len(target_names) + len(mayuge_names) != 92:
        raise RuntimeError("Expected 92 target Shape Keys before H04 cut")
    target_payload_before = shape_key_payload_hash(target)
    mayuge_receipt_before = mesh_local_receipt(mayuge)
    armature_before = armature_signature(source_armature)

    slope = float(job["profileCut"]["slope"])
    intercept = float(job["profileCut"]["intercept"])
    line = lambda point: slope * float(point.y) + intercept
    target_component = int(job["profileCut"]["targetOuterNeckComponent"])
    donor_component = int(job["profileCut"]["officialMainFaceNeckComponent"])
    target_basis = target.data.shape_keys.key_blocks[0]
    donor_basis = donor.data.shape_keys.key_blocks[0]
    target_world = [target.matrix_world @ datum.co for datum in target_basis.data]
    donor_world = [donor.matrix_world @ datum.co for datum in donor_basis.data]
    target_ids = component_ids(target.data)
    donor_ids = component_ids(donor.data)
    target_plan = subset_plan(
        target.data,
        [
            not (target_ids[index] == target_component and float(point.z) < line(point))
            for index, point in enumerate(target_world)
        ],
    )
    donor_plan = subset_plan(
        donor.data,
        [
            donor_ids[index] == donor_component and float(point.z) <= line(point)
            for index, point in enumerate(donor_world)
        ],
    )
    target_survivors = sorted(target_plan["used"])
    donor_survivors = sorted(donor_plan["used"])
    target_expected_payload = shape_key_payload_hash(target, target_survivors)
    target_old_to_new = {old: new for new, old in enumerate(target_survivors)}
    donor_old_to_new = {old: new for new, old in enumerate(donor_survivors)}
    target_frontier = sorted(
        target_old_to_new[index] for index in target_plan["frontier"] if index in target_old_to_new
    )
    donor_frontier = sorted(
        donor_old_to_new[index] for index in donor_plan["frontier"] if index in donor_old_to_new
    )
    target_counts_before = (len(target.data.vertices), len(target.data.polygons))
    donor_counts_before = (len(donor.data.vertices), len(donor.data.polygons))

    delete_vertices(target, set(range(target_counts_before[0])) - target_plan["used"])
    delete_vertices(donor, set(range(donor_counts_before[0])) - donor_plan["used"])
    if shape_key_payload_hash(target) != target_expected_payload:
        raise RuntimeError("Target surviving Shape Key payload changed during cut")

    baked_donor_basis = [datum.co.copy() for datum in donor.data.shape_keys.key_blocks[0].data]
    bpy.ops.object.select_all(action="DESELECT")
    donor.select_set(True)
    bpy.context.view_layer.objects.active = donor
    result = bpy.ops.object.shape_key_remove(all=True)
    if result != {"FINISHED"} or donor.data.shape_keys is not None:
        raise RuntimeError(f"Failed to make the cut official neck static: {result}")
    for vertex, coordinate in zip(donor.data.vertices, baked_donor_basis, strict=True):
        vertex.co = coordinate
    donor.data.update()

    donor.name = job["outputOfficialNeckObject"]
    donor.data.name = f"{job['outputOfficialNeckObject']}_MESH"
    add_seam_group(target, job["targetSeamVertexGroup"], target_frontier)
    add_seam_group(donor, job["officialSeamVertexGroup"], donor_frontier)
    for obj in (target, mayuge, donor):
        obj.show_in_front = False
        obj.display_type = "TEXTURED"
    donor["h04_role"] = "CUT_ONLY_STATIC_OFFICIAL_LOWER_NECK"
    target["h04_role"] = "TARGET_HEAD_WITH_SOURCE_NECK_REMOVED_UNSNAPPED"
    bpy.context.scene["h04_cut_only_status"] = job["buildStatus"]
    bpy.context.scene["h04_cut_only_job"] = str(job_path)
    bpy.context.view_layer.update()

    if shape_key_names(target) != target_names or shape_key_names(mayuge) != mayuge_names:
        raise RuntimeError("Target Shape Key names/order changed during cut-only handoff")
    if mesh_local_receipt(mayuge) != mayuge_receipt_before:
        raise RuntimeError("Target brow payload changed during cut-only handoff")
    if armature_signature(source_armature) != armature_before:
        raise RuntimeError("Source armature changed during cut-only handoff")
    if donor.parent != donor_armature:
        raise RuntimeError("Official lower neck lost its official armature parent")

    output.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(output), compress=True, check_existing=False)
    if result != {"FINISHED"} or not output.is_file():
        raise RuntimeError(f"H04 v013 save failed: {result}")
    payload = {
        "schema": "kkchara.headmod.h04-cut-only-build-report.v13",
        "status": job["buildStatus"],
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "inputBlend": {"path": str(input_blend), "sha256": sha256_file(input_blend)},
        "method": "cut target lower neck and official upper head only; no seam vertex moved",
        "profileCut": job["profileCut"],
        "target": {
            "verticesBefore": target_counts_before[0],
            "verticesAfter": len(target.data.vertices),
            "polygonsBefore": target_counts_before[1],
            "polygonsAfter": len(target.data.polygons),
            "seamVertices": len(target_frontier),
            "totalShapeKeys": len(target_names) + len(mayuge_names),
            "survivingShapeKeyPayloadSha256": target_expected_payload,
        },
        "officialLowerNeck": {
            "verticesBefore": donor_counts_before[0],
            "verticesAfter": len(donor.data.vertices),
            "polygonsBefore": donor_counts_before[1],
            "polygonsAfter": len(donor.data.polygons),
            "seamVertices": len(donor_frontier),
            "shapeKeyDataBlock": None,
            "verticesMovedAfterCut": 0,
        },
        "sourceArmatureSignature": armature_before,
        "outputBlend": {"path": str(output), "sha256": sha256_file(output), "bytes": output.stat().st_size},
        "manualHandoffReady": True,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "targetSeam": len(target_frontier), "officialSeam": len(donor_frontier), "verticesMoved": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
