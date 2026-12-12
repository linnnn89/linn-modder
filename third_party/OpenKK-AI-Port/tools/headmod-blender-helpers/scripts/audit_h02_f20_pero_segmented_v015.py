"""Fresh-open structural, recipe, spatial, and formal-render audit for H02 V015."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import bpy
import numpy as np


JOB_SCHEMA = "kkchara.headmod.h02-f20-pero-segmented-job.v15"
REVISION = "F20_WORKBOOK_BASE_PERO_SEGMENTED_V015"
EXPECTED_STATUS = "CANDIDATE_H02_V015_F20_FORMAL_RENDER_FRESH_OPEN_PENDING_USER_REVIEW_NOT_SB3_ACCEPTED"
AUDIT_STATUS = "CANDIDATE_H02_V015_F20_FRESH_OPEN_AUDITED_PENDING_USER_REVIEW_NOT_SB3_ACCEPTED"
TARGET_KEY = "kuti_face.f20_0"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SCRIPT_DIRECTORY = Path(__file__).resolve().parent
BUILDER = load_module(SCRIPT_DIRECTORY / "build_h02_f20_pero_segmented_v015.py", "h02_v015_builder")
BASE_AUDIT = load_module(SCRIPT_DIRECTORY / "audit_h02_tutorial_groups.py", "h02_v015_base_audit")


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    return parser.parse_args(argv)


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def audit_render_report(path: Path, output_hash: str) -> dict:
    report = read_json(path)
    expected_keys = [
        "kuti_face.f20_0",
        "kuti_face.f21_lick_op_0",
        "kuti_face.f2122_licksuck_cl_0",
        "kuti_face.f22_suck_op_0",
        "kuti_face.f23_kiss_0",
        "kuti_face.f24_optongue_op_0",
    ]
    if report.get("mode") != "candidate" or report.get("keys") != expected_keys:
        raise RuntimeError("V015 formal render report has wrong mode or key order")
    if str(report.get("sourceBlendSha256", "")).lower() != output_hash.lower():
        raise RuntimeError("V015 formal render source hash mismatch")
    expected_views = {(key, view) for key in expected_keys for view in ("front", "profile")}
    actual_views = {(entry.get("key"), entry.get("view")) for entry in report.get("renders", [])}
    if actual_views != expected_views:
        raise RuntimeError("V015 formal render coverage is incomplete")
    images = []
    for entry in report["renders"]:
        image = Path(entry["path"]).resolve()
        if not image.is_file() or image.stat().st_size < 100000:
            raise RuntimeError(f"V015 formal render is missing or too small: {image}")
        images.append({"path": str(image), "bytes": image.stat().st_size})
    return {"report": str(path), "images": images}


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("revision") != REVISION:
        raise RuntimeError(f"Unexpected V015 audit job: {job.get('schema')} / {job.get('revision')}")
    output = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output):
        raise RuntimeError(f"V015 audit must fresh-open the output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite V015 audit: {audit_path}")

    source_path = Path(job["sourceCandidateBlend"]).resolve()
    donor_path = Path(job["semanticDonorBlend"]).resolve()
    pinned = {
        "sourceCandidateSha256": (source_path, job["sourceCandidateSha256"]),
        "semanticDonorSha256": (donor_path, job["semanticDonorSha256"]),
        "authoritySha256": (Path(job["authorityDefinition"]).resolve(), job["authoritySha256"]),
        "tutorialBlendSha256": (Path(job["tutorialBlend"]).resolve(), job["tutorialBlendSha256"]),
        "tutorialVideoSha256": (Path(job["tutorialVideo"]).resolve(), job["tutorialVideoSha256"]),
        "recipeWorkbookSha256": (Path(job["recipeWorkbook"]).resolve(), job["recipeWorkbookSha256"]),
    }
    inputs = {}
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"V015 audit pinned input mismatch for {label}: {actual}")
        inputs[label] = {"path": str(path), "sha256": actual}

    scene = bpy.context.scene
    if scene.get("h02_tutorial_status") != EXPECTED_STATUS or scene.get("h02_f20_revision") != REVISION:
        raise RuntimeError("V015 scene receipt is missing or has the wrong status")
    if str(scene.get("h02_f20_source_candidate_sha256", "")).lower() != job["sourceCandidateSha256"].lower():
        raise RuntimeError("V015 stored source candidate hash mismatch")
    if str(scene.get("h02_f20_semantic_donor_sha256", "")).lower() != job["semanticDonorSha256"].lower():
        raise RuntimeError("V015 stored semantic donor hash mismatch")

    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V015 output carriers are missing")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V015 output armature is missing")
    if len(face.data.vertices) != 6026 or len(mayuge.data.vertices) != 162:
        raise RuntimeError("V015 carrier topology changed")

    authority = read_json(Path(job["authorityDefinition"]).resolve())
    face_entries = [entry for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}]
    mayuge_entries = [entry for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face_structure = BASE_AUDIT.inspect_shape_keys(face, face_entries)
    mayuge_structure = BASE_AUDIT.inspect_shape_keys(mayuge, mayuge_entries)
    materials = [slot.material.name for slot in face.material_slots if slot.material]
    required = {"faceA", "faceB", "tongue", "lower teeth", "upper teeth", "iris", "pupil"}
    if not required.issubset(set(materials)):
        raise RuntimeError(f"V015 required materials changed: {materials}")
    rig = BASE_AUDIT.armature_signature(armature)
    if rig["boneCount"] != 641 or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V015 armature signature mismatch: {rig}")

    source = BUILDER.append_face(source_path, job["faceCarrierObject"])
    donor = BUILDER.append_face(donor_path, job["faceCarrierObject"])
    source_keys = source.data.shape_keys.key_blocks
    current_keys = face.data.shape_keys.key_blocks
    if [key.name for key in source_keys] != [key.name for key in current_keys]:
        raise RuntimeError("V015 Shape Key order differs from V011")

    source_config = dict(job["f20Recipe"])
    source_materials = [slot.material.name for slot in source.material_slots if slot.material]
    material_aliases = {}
    for field in ("tongueMaterialName", "lowerTeethMaterialName", "upperTeethMaterialName"):
        canonical = str(source_config[field])
        resolved = next(
            (name for name in source_materials if name == canonical or name.startswith(canonical + ".")),
            None,
        )
        if resolved is None:
            raise RuntimeError(f"V015 loaded source material is missing: {canonical}")
        source_config[field] = resolved
        material_aliases[field] = {"canonical": canonical, "loaded": resolved}
    target, recipe = BUILDER.derive_target(source, donor, source_config)
    recipe["auditLibraryMaterialAliases"] = material_aliases
    actual = BUILDER.COMMON.key_coordinates(current_keys[TARGET_KEY])
    error = np.linalg.norm(actual - target, axis=1)
    maximum_error = float(error.max())
    if maximum_error > 1e-7:
        raise RuntimeError(f"V015 f20 recomputation mismatch: {maximum_error}")

    changed_unrelated = []
    for key in current_keys:
        if key.name == TARGET_KEY:
            continue
        source_hash = BUILDER.COMMON.coordinate_sha256(BUILDER.COMMON.key_coordinates(source_keys[key.name]))
        output_hash = BUILDER.COMMON.coordinate_sha256(BUILDER.COMMON.key_coordinates(key))
        if source_hash != output_hash:
            changed_unrelated.append(key.name)
    if changed_unrelated:
        raise RuntimeError(f"V015 changed unrelated Shape Keys: {changed_unrelated}")

    basis = BUILDER.COMMON.key_coordinates(current_keys["Basis"])
    topology = BUILDER.TONGUE.tongue_topology(face, job["f20Recipe"]["tongueMaterialName"])
    partition = BUILDER.TONGUE.tongue_axis_partition(basis, topology["vertices"], job["f20Recipe"])
    spatial = BUILDER.TONGUE.spatial_stats(basis, actual, topology, partition)
    if len(topology["vertices"]) != int(job["f20Recipe"]["expectedTongueVertices"]):
        raise RuntimeError("V015 tongue vertex count changed")
    if len(topology["connectedComponents"]) != 1:
        raise RuntimeError("V015 tongue is no longer connected")
    if spatial["rootMaxDelta"] > float(job["f20Recipe"]["maxRootDelta"]):
        raise RuntimeError(f"V015 tongue root escaped the mouth: {spatial['rootMaxDelta']}")
    if spatial["tipMeanDelta"] < float(job["f20Recipe"]["minimumTipMeanDelta"]):
        raise RuntimeError(f"V015 tongue tip is too weak: {spatial['tipMeanDelta']}")

    output_hash = sha256_file(output)
    render_audit = audit_render_report(Path(job["candidateFormalRenderReport"]).resolve(), output_hash)
    payload = {
        "schema": "kkchara.headmod.h02-f20-pero-segmented-fresh-open-audit.v15",
        "status": AUDIT_STATUS,
        "qualification": "F20_BLENDER_FORMAL_FRONT_PROFILE_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": inputs,
        "outputBlend": str(output),
        "outputBlendSha256": output_hash,
        "outputBytes": output.stat().st_size,
        "armature": rig,
        "structure": {
            "groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17},
            "gameShapeKeyCount": 92,
            "faceCarrier": face_structure,
            "mayugeCarrier": mayuge_structure,
            "materials": materials,
        },
        "targetKey": TARGET_KEY,
        "recipe": recipe,
        "maximumRecomputeError": maximum_error,
        "targetCoordinateSha256": BUILDER.COMMON.coordinate_sha256(actual),
        "unrelatedShapeKeyCount": len(current_keys) - 1,
        "unrelatedShapeKeysPreserved": True,
        "tongueTopology": {
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
        },
        "tongueSpatial": spatial,
        "formalRenders": render_audit,
        "assertions": {
            "workbookBaseMouthIsPointOneA": True,
            "stockTongueObjectSemanticKeptSeparateFromFaceKeys": True,
            "sourcePeroTongueUsed": True,
            "tongueRootAnchored": True,
            "f20RecomputedExactly": True,
            "allOtherShapeKeysPreserved": True,
            "armaturePreserved": True,
            "sixFrontProfileRenderPairsPresent": True,
        },
        "pendingGates": ["USER_BLENDER_FORMAL_FRONT_PROFILE_ACCEPTANCE", "FRESH_SB3_FBX_IMPORT", "GAME_RUNTIME_ACCEPTANCE"],
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": AUDIT_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
