"""Fresh-open audit for the boundary-only H04 snap and two-ring feather."""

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
from build_h04_boundary_snap_smooth_v014 import boundary_segments
from build_h04_official_neck_splice_v005 import nearest_point_on_segments, number_stats, shape_key_names, shape_key_payload_hash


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
        raise RuntimeError("Auditor did not fresh-open H04 v014")
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from build report")
    if sha256_file(job_path) != report["jobSha256"]:
        raise RuntimeError("H04 v014 job hash differs from build report")
    if audit_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v014 audit")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["outputOfficialNeckObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    if len(shape_key_names(target)) + len(shape_key_names(mayuge)) != 92:
        raise RuntimeError("Fresh-open target expression count failed")
    if shape_key_payload_hash(target) != report["target"]["shapeKeyPayloadSha256"]:
        raise RuntimeError("Fresh-open target Shape Key payload changed")
    if donor.data.shape_keys is not None:
        raise RuntimeError("Fresh-open official lower neck is not static")
    if armature_signature(armature) != report["sourceArmatureSignature"]:
        raise RuntimeError("Fresh-open source armature signature changed")

    target_seam = group_indices(target, job["targetSeamVertexGroup"])
    donor_seam = group_indices(donor, job["officialSeamVertexGroup"])
    segments = boundary_segments(target, target_seam)
    seam_distances = [
        nearest_point_on_segments(donor.matrix_world @ donor.data.vertices[index].co, segments)[1]
        for index in donor_seam
    ]
    tolerance = float(job["maximumSeamDistance"])
    if max(seam_distances, default=math.inf) > tolerance:
        raise RuntimeError(f"Fresh-open boundary snap distance failed: {max(seam_distances)}")

    preserved = group_indices(donor, job["preservedLowerNeckVertexGroup"])
    (source_donor,) = load_source_objects(input_blend, [job["outputOfficialNeckObject"]])
    if len(source_donor.data.vertices) != len(donor.data.vertices):
        raise RuntimeError("Fresh-open donor topology differs from cut-only input")
    preserved_drift = [
        float((donor.data.vertices[index].co - source_donor.data.vertices[index].co).length)
        for index in preserved
    ]
    if max(preserved_drift, default=math.inf) != 0.0:
        raise RuntimeError(f"Fresh-open preserved lower neck drifted: {max(preserved_drift)}")
    payload = {
        "schema": "kkchara.headmod.h04-boundary-snap-smooth-fresh-open-audit.v14",
        "status": job["auditStatus"],
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "targetTotalShapeKeys": 92,
        "officialDonorShapeKeyDataBlock": None,
        "seam": {
            "targetVertices": len(target_seam),
            "officialVertices": len(donor_seam),
            "distanceWorld": number_stats(seam_distances),
            "maximumAllowed": tolerance,
        },
        "preservedLowerNeck": {
            "vertices": len(preserved),
            "maximumLocalDriftFromCutOnlyInput": max(preserved_drift, default=0.0),
        },
        "sourceArmatureSignaturePreserved": True,
        "eligibleForUserVisualAcceptance": True,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "seamMax": max(seam_distances), "preservedLowerNeckVertices": len(preserved), "preservedMaxDrift": max(preserved_drift, default=0.0)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
