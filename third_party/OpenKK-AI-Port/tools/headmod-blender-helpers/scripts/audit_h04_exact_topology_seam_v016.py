"""Fresh-open audit for the exact 65-to-65 official/target H04 seam."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import bpy

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from audit_h03_stock_template_alignment_v001 import armature_signature, load_source_objects
from audit_h04_official_neck_splice_v005 import group_indices
from build_h04_official_neck_splice_v005 import number_stats, shape_key_names, shape_key_payload_hash
from build_h04_symmetric_line_snap_v015 import ordered_boundary_chain

AUDIT_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-fresh-open-audit.v16"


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
    output = Path(job["outputBlend"]).resolve()
    input_blend = Path(job["inputBlend"]).resolve()
    report = json.loads(Path(job["buildReport"]).resolve().read_text(encoding="utf-8"))
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Auditor did not fresh-open H04 v016")
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open v016 output hash differs from build report")
    if sha256_file(job_path) != report["jobSha256"]:
        raise RuntimeError("H04 v016 job hash differs from build report")
    if audit_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v016 audit")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    mirror_modifiers = [
        f"{obj.name}:{modifier.name}"
        for obj in (target, donor)
        for modifier in obj.modifiers
        if modifier.type == "MIRROR"
    ]
    if mirror_modifiers:
        raise RuntimeError(f"Fresh-open seam objects contain an unexpected Mirror modifier: {mirror_modifiers}")
    if len(shape_key_names(target)) + len(shape_key_names(mayuge)) != 92:
        raise RuntimeError("Fresh-open target expression count failed")
    if shape_key_payload_hash(target) != report["target"]["shapeKeyPayloadSha256"]:
        raise RuntimeError("Fresh-open target Shape Key payload changed")
    if donor.data.shape_keys is not None:
        raise RuntimeError("Fresh-open official lower neck is not static")
    if armature_signature(armature) != report["sourceArmatureSignature"]:
        raise RuntimeError("Fresh-open source armature signature changed")

    target_chain = ordered_boundary_chain(target, group_indices(target, job["targetSeamVertexGroup"]))
    donor_chain = ordered_boundary_chain(donor, group_indices(donor, job["officialSeamVertexGroup"]))
    if len(target_chain) != 65 or len(donor_chain) != 65:
        raise RuntimeError(f"Fresh-open exact seam count failed: target={len(target_chain)}, official={len(donor_chain)}")
    target_world = [target.matrix_world @ target.data.vertices[index].co for index in target_chain]
    donor_world = [donor.matrix_world @ donor.data.vertices[index].co for index in donor_chain]
    direct_cost = float((donor_world[0] - target_world[0]).length + (donor_world[-1] - target_world[-1]).length)
    reversed_cost = float((donor_world[0] - target_world[-1]).length + (donor_world[-1] - target_world[0]).length)
    if reversed_cost < direct_cost:
        donor_chain.reverse()
        donor_world.reverse()
    pair_distances = [float((official - target_point).length) for official, target_point in zip(donor_world, target_world, strict=True)]
    tolerance = float(job["maximumPairedSeamDistance"])
    if max(pair_distances, default=math.inf) > tolerance:
        raise RuntimeError(f"Fresh-open exact paired seam distance failed: {max(pair_distances)}")
    inserted = group_indices(donor, job["insertedSeamVertexGroup"])
    if len(inserted) != 14:
        raise RuntimeError(f"Fresh-open inserted official seam count failed: {len(inserted)}")

    source_attribute = donor.data.attributes.get("h04_source_vertex_index")
    if source_attribute is None:
        raise RuntimeError("Fresh-open donor source-index attribute is missing")
    source_indices = [int(item.value) for item in source_attribute.data]
    preserved = group_indices(donor, job["preservedLowerNeckVertexGroup"])
    (source_donor,) = load_source_objects(input_blend, [job["outputOfficialNeckObject"]])
    preserved_drift = [
        float((donor.data.vertices[index].co - source_donor.data.vertices[source_indices[index]].co).length)
        for index in preserved
        if source_indices[index] >= 0
    ]
    if max(preserved_drift, default=math.inf) != 0.0:
        raise RuntimeError(f"Fresh-open preserved official lower neck drifted: {max(preserved_drift)}")
    payload = {
        "schema": AUDIT_SCHEMA,
        "status": job["auditStatus"],
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "target": {"verticesMoved": 0, "seamVertices": 65, "unmatchedSeamVertices": 0, "totalShapeKeys": 92},
        "officialLowerNeck": {
            "originalSeamVertices": 51,
            "insertedSeamVertices": len(inserted),
            "finalSeamVertices": 65,
            "unmatchedSeamVertices": 0,
            "pairedSeamDistanceWorld": number_stats(pair_distances),
            "preservedLowerNeckVertices": len(preserved),
            "preservedLowerNeckMaximumDriftLocal": max(preserved_drift, default=0.0),
        },
        "sourceArmatureSignaturePreserved": True,
        "eligibleForUserVisualAcceptance": True,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": payload["status"],
        "targetVerticesMoved": 0,
        "targetSeam": 65,
        "officialSeam": 65,
        "insertedOfficialVertices": len(inserted),
        "unmatchedTarget": 0,
        "unmatchedOfficial": 0,
        "pairedMax": max(pair_distances),
        "preservedLowerNeckVertices": len(preserved),
        "preservedMaxDrift": max(preserved_drift, default=0.0),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
