"""Fresh-open audit for the direct H04 donor-to-target vertex snap."""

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

from audit_h03_stock_template_alignment_v001 import armature_signature
from build_h04_direct_vertex_snap_v012 import target_bvh
from build_h04_official_neck_splice_v005 import number_stats, shape_key_names, shape_key_payload_hash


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
    report = json.loads(Path(job["buildReport"]).resolve().read_text(encoding="utf-8"))
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if Path(bpy.data.filepath).resolve() != output:
        raise RuntimeError("Audit did not open the H04 v012 output")
    if sha256_file(output) != report["outputBlend"]["sha256"]:
        raise RuntimeError("Fresh-open output hash differs from build report")
    if audit_path.exists():
        raise FileExistsError("Refusing to overwrite H04 v012 audit")

    target = bpy.data.objects[job["targetFaceObject"]]
    mayuge = bpy.data.objects[job["targetMayugeObject"]]
    donor = bpy.data.objects[job["officialDonorObject"]]
    armature = bpy.data.objects[job["sourceArmatureObject"]]
    if len(shape_key_names(target)) + len(shape_key_names(mayuge)) != 92:
        raise RuntimeError("Fresh-open target expression count failed")
    if shape_key_payload_hash(target) != report["target"]["shapeKeyPayloadSha256"]:
        raise RuntimeError("Fresh-open target Shape Key payload changed")
    if donor.data.shape_keys is not None:
        raise RuntimeError("Fresh-open official donor is not static")
    if armature_signature(armature) != report["sourceArmatureSignature"]:
        raise RuntimeError("Fresh-open source armature signature changed")

    bvh = target_bvh(target)
    distances = []
    for vertex in donor.data.vertices:
        nearest, _normal, _face, distance = bvh.find_nearest(donor.matrix_world @ vertex.co)
        if nearest is None:
            raise RuntimeError(f"Fresh-open target lookup failed for donor vertex {vertex.index}")
        distances.append(float(distance))
    tolerance = float(job["maximumSurfaceDistance"])
    if max(distances, default=float("inf")) > tolerance:
        raise RuntimeError(f"Fresh-open direct snap distance failed: {max(distances)}")
    payload = {
        "schema": "kkchara.headmod.h04-direct-vertex-snap-fresh-open-audit.v12",
        "status": job["auditStatus"],
        "outputBlend": {"path": str(output), "sha256": sha256_file(output)},
        "targetTotalShapeKeys": 92,
        "officialDonorShapeKeyDataBlock": None,
        "officialDonorVertexToTargetSurfaceDistanceWorld": number_stats(distances),
        "maximumAllowed": tolerance,
        "sourceArmatureSignaturePreserved": True,
        "eligibleForUserVisualAcceptance": True,
        "packageAllowed": False,
        "sb3Allowed": False,
    }
    with audit_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({"status": payload["status"], "vertices": len(distances), "maximumDistance": max(distances)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
