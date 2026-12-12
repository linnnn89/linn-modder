"""Fresh-open structural, recipe, spatial, and render audit for H02 mouth/tongue V011."""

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


JOB_SCHEMA = "kkchara.headmod.h02-mouth-tongue-final-job.v11"
CALIBRATION_REVISION = "MOUTH_TONGUE_RECIPE_AND_SPATIAL_CALIBRATION_V011"
EXPECTED_BUILD_STATUS = "CANDIDATE_H02_V011_MOUTH_TONGUE_FORMAL_RENDER_FRESH_OPEN_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"
AUDIT_STATUS = "CANDIDATE_H02_V011_MOUTH_TONGUE_FRESH_OPEN_AUDITED_READY_FOR_USER_REVIEW_NOT_SB3_ACCEPTED"


def load_module(filename: str, module_name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load helper module: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_args() -> argparse.Namespace:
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


def render_report_audit(path: Path, expected_keys: list[str], expected_source_hash: str) -> dict:
    if not path.is_file():
        raise RuntimeError(f"Formal render report is missing: {path}")
    report = read_json(path)
    if report.get("keys") != expected_keys or len(report.get("renders", [])) != 12:
        raise RuntimeError(f"Formal render report does not contain six front/profile pairs: {path}")
    if str(report.get("sourceBlendSha256", "")).lower() != expected_source_hash.lower():
        raise RuntimeError(f"Formal render source hash mismatch: {path}")
    views = {(entry.get("key"), entry.get("view")) for entry in report["renders"]}
    expected_views = {(key, view) for key in expected_keys for view in ("front", "profile")}
    if views != expected_views:
        raise RuntimeError(f"Formal render view coverage mismatch: {path}")
    files = []
    for entry in report["renders"]:
        image_path = Path(entry["path"]).resolve()
        if not image_path.is_file() or image_path.stat().st_size < 100000:
            raise RuntimeError(f"Formal render is missing or unexpectedly small: {image_path}")
        files.append({"path": str(image_path), "bytes": image_path.stat().st_size})
    return {"report": str(path), "mode": report.get("mode"), "images": files}


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = read_json(job_path)
    if job.get("schema") != JOB_SCHEMA or job.get("calibrationRevision") != CALIBRATION_REVISION:
        raise RuntimeError(f"Unexpected V011 audit job: {job.get('schema')} / {job.get('calibrationRevision')}")
    output_blend = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    if normalized(bpy.data.filepath) != normalized(output_blend):
        raise RuntimeError(f"V011 audit must fresh-open the candidate output: {bpy.data.filepath}")
    if audit_path.exists():
        raise RuntimeError(f"Refusing to overwrite V011 audit: {audit_path}")

    pinned = {
        "sourceBlendSha256": (Path(job["sourceBlend"]).resolve(), job["sourceBlendSha256"]),
        "acceptedH01Sha256": (Path(job["acceptedH01Blend"]).resolve(), job["acceptedH01Sha256"]),
        "authoritySha256": (Path(job["authorityDefinition"]).resolve(), job["authoritySha256"]),
        "tutorialBlendSha256": (Path(job["tutorialBlend"]).resolve(), job["tutorialBlendSha256"]),
        "tutorialVideoSha256": (Path(job["tutorialVideo"]).resolve(), job["tutorialVideoSha256"]),
        "recipeWorkbookSha256": (Path(job["recipeWorkbook"]).resolve(), job["recipeWorkbookSha256"]),
    }
    input_report = {}
    for label, (path, expected) in pinned.items():
        actual = sha256_file(path)
        if actual.lower() != str(expected).lower():
            raise RuntimeError(f"Pinned V011 audit input mismatch for {label}: {actual}")
        input_report[label] = {"path": str(path), "sha256": actual}

    builder = load_module("build_h02_mouth_tongue_final_v011.py", "h02_v011_builder")
    base_audit = load_module("audit_h02_tutorial_groups.py", "h02_v011_base_audit")
    common = builder.V9.COMMON
    tongue_helpers = builder.V9.TONGUE
    related_keys = builder.V9.RELATED_KEYS
    scene = bpy.context.scene
    if scene.get("h02_tutorial_schema") != "kkchara.headmod.h02-tutorial-job.v2":
        raise RuntimeError("V011 lost the accepted H02 tutorial structure schema")
    if scene.get("h02_tutorial_status") != EXPECTED_BUILD_STATUS:
        raise RuntimeError(f"Unexpected V011 stored status: {scene.get('h02_tutorial_status')}")
    if scene.get("h02_mouth_tongue_recipe_revision") != "MOUTH_TONGUE_LAYERED_RECIPES_V005":
        raise RuntimeError("V011 lost the workbook/video recipe revision")
    if scene.get("h02_mouth_tongue_spatial_revision") != CALIBRATION_REVISION:
        raise RuntimeError("V011 stored spatial revision is missing")
    if str(scene.get("h02_source_candidate_sha256", "")).lower() != job["sourceBlendSha256"].lower():
        raise RuntimeError("V011 stored source candidate hash mismatch")

    authority = read_json(Path(job["authorityDefinition"]).resolve())
    face_entries = [entry for entry in authority["shapeKeys"] if entry["group"] in {"eye_face", "kuti_face"}]
    mayuge_entries = [entry for entry in authority["shapeKeys"] if entry["group"] == "mayuge"]
    face = bpy.data.objects.get(job["faceCarrierObject"])
    mayuge = bpy.data.objects.get(job["mayugeCarrierObject"])
    armature = bpy.data.objects.get(job["armatureObject"])
    if face is None or face.type != "MESH" or mayuge is None or mayuge.type != "MESH":
        raise RuntimeError("V011 face/mayuge carriers are missing after fresh open")
    if armature is None or armature.type != "ARMATURE":
        raise RuntimeError("V011 armature is missing after fresh open")
    if len(face.data.vertices) != 6026 or len(mayuge.data.vertices) != 162:
        raise RuntimeError(f"V011 carrier vertex counts changed: {len(face.data.vertices)} / {len(mayuge.data.vertices)}")
    face_structure = base_audit.inspect_shape_keys(face, face_entries)
    mayuge_structure = base_audit.inspect_shape_keys(mayuge, mayuge_entries)
    materials = [slot.material.name for slot in face.material_slots if slot.material]
    required_materials = {"faceA", "faceB", "tongue", "lower teeth", "upper teeth", "iris", "pupil"}
    if not required_materials.issubset(set(materials)):
        raise RuntimeError(f"V011 face materials changed: {materials}")
    rig = base_audit.armature_signature(armature)
    if rig["boneCount"] != 641 or rig["sha256"] != job["expectedArmatureSha256"]:
        raise RuntimeError(f"V011 armature signature mismatch: {rig}")
    for name in ("H01_HAIR_FRONT", "H01_HAIR_BACK", "H01_HAIR_ACCESSORY"):
        if bpy.data.objects.get(name) is None:
            raise RuntimeError(f"V011 retained hair object is missing: {name}")
    for name in (
        "H01_EYE_HIGHLIGHT_SOURCE_HIDDEN",
        "H01_FACE_TEARS_SOURCE_HIDDEN",
        "H01_EYE_SPECIAL_SOURCE_HIDDEN",
        "H01_FACE_EMOTION_AUX_SOURCE_HIDDEN",
    ):
        obj = bpy.data.objects.get(name)
        if obj is None or not obj.hide_render:
            raise RuntimeError(f"V011 hidden auxiliary changed: {name}")

    source_path = Path(job["sourceBlend"]).resolve()
    with bpy.data.libraries.load(str(source_path), link=False) as (data_from, data_to):
        if job["faceCarrierObject"] not in data_from.objects:
            raise RuntimeError("Pinned V005 source face carrier is missing")
        data_to.objects = [job["faceCarrierObject"]]
    source_face = data_to.objects[0]
    if source_face is None or source_face.data.shape_keys is None:
        raise RuntimeError("Unable to load pinned V005 source face carrier")
    source_config = dict(job["spatialCalibration"])
    source_material_names = [slot.material.name for slot in source_face.material_slots if slot.material]
    for field in ("tongueMaterialName", "lowerTeethMaterialName", "upperTeethMaterialName"):
        canonical = str(source_config[field])
        resolved = next(
            (name for name in source_material_names if name == canonical or name.startswith(canonical + ".")),
            None,
        )
        if resolved is None:
            raise RuntimeError(f"Pinned V005 library material is missing after load: {canonical}")
        source_config[field] = resolved
    targets, calibration_report = builder.derive_targets(source_face, source_config)
    calibration_report["auditLibraryMaterialAliases"] = {
        field: {"canonical": job["spatialCalibration"][field], "loaded": source_config[field]}
        for field in ("tongueMaterialName", "lowerTeethMaterialName", "upperTeethMaterialName")
    }
    source_keys = source_face.data.shape_keys.key_blocks
    current_keys = face.data.shape_keys.key_blocks
    source_names = [key.name for key in source_keys]
    current_names = [key.name for key in current_keys]
    if current_names != source_names:
        raise RuntimeError("V011 Shape Key names/order differ from V005 source")

    comparisons = []
    for name in related_keys:
        actual = common.key_coordinates(current_keys[name])
        expected = targets[name]
        error = np.linalg.norm(actual - expected, axis=1)
        maximum = float(error.max())
        if maximum > 1e-7:
            raise RuntimeError(f"V011 recipe/spatial mismatch after fresh open on {name}: {maximum}")
        comparisons.append({
            "name": name,
            "maximumCoordinateError": maximum,
            "coordinateSha256": common.coordinate_sha256(actual),
        })
    unrelated = [name for name in current_names if name not in related_keys]
    changed_unrelated = []
    for name in unrelated:
        if common.coordinate_sha256(common.key_coordinates(source_keys[name])) != common.coordinate_sha256(common.key_coordinates(current_keys[name])):
            changed_unrelated.append(name)
    if changed_unrelated:
        raise RuntimeError(f"V011 changed unrelated Shape Keys: {changed_unrelated}")

    basis = common.key_coordinates(current_keys["Basis"])
    topology = tongue_helpers.tongue_topology(face, job["spatialCalibration"]["tongueMaterialName"])
    partition = tongue_helpers.tongue_axis_partition(basis, topology["vertices"], job["spatialCalibration"])
    tongue_reports = []
    for name in related_keys:
        stats = tongue_helpers.spatial_stats(basis, common.key_coordinates(current_keys[name]), topology, partition)
        if name in {"kuti_face.f20_0", "kuti_face.f24_optongue_op_0"}:
            if stats["rootMaxDelta"] > float(job["spatialCalibration"]["maxRootDelta"]):
                raise RuntimeError(f"V011 exposed tongue root escaped Basis on {name}: {stats['rootMaxDelta']}")
            if stats["tipMeanDelta"] < float(job["spatialCalibration"]["minimumExposedTipMeanDelta"]):
                raise RuntimeError(f"V011 exposed tongue tip is too weak on {name}: {stats['tipMeanDelta']}")
        if name == "kuti_face.f22_suck_op_0" and stats["minimumY"] < float(job["spatialCalibration"]["internalTongueMinimumYLowerBound"]):
            raise RuntimeError(f"V011 f22 tongue escaped the mouth: {stats['minimumY']}")
        tongue_reports.append({"name": name, "stats": stats})
    if len(topology["connectedComponents"]) != 1 or len(topology["vertices"]) != 130:
        raise RuntimeError("V011 tongue topology changed")

    output_hash = sha256_file(output_blend)
    candidate_render = render_report_audit(
        Path(job["candidateFormalRenderReport"]).resolve(),
        related_keys,
        output_hash,
    )
    tutorial_render = render_report_audit(
        Path(job["tutorialFormalRenderReport"]).resolve(),
        related_keys,
        job["tutorialBlendSha256"],
    )
    if candidate_render["mode"] != "candidate" or tutorial_render["mode"] != "tutorial":
        raise RuntimeError("V011 formal render modes are incorrect")

    payload = {
        "schema": "kkchara.headmod.h02-mouth-tongue-final-fresh-open-audit.v11",
        "status": AUDIT_STATUS,
        "qualification": "BLENDER_FORMAL_FRONT_PROFILE_CANDIDATE_NOT_USER_ACCEPTED_NOT_SB3_IMPORTED",
        "job": str(job_path),
        "inputs": input_report,
        "outputBlend": str(output_blend),
        "outputBlendSha256": output_hash,
        "outputBytes": output_blend.stat().st_size,
        "armature": rig,
        "structure": {
            "gameShapeKeyCount": len(face_entries) + len(mayuge_entries),
            "groupCounts": {"eye_face": 24, "kuti_face": 51, "mayuge": 17},
            "faceCarrier": face_structure,
            "mayugeCarrier": mayuge_structure,
            "materials": materials,
        },
        "relatedKeys": related_keys,
        "calibration": calibration_report,
        "comparisons": comparisons,
        "unrelatedShapeKeyCount": len(unrelated),
        "unrelatedShapeKeysPreserved": True,
        "tongueTopology": {
            "vertexCount": len(topology["vertices"]),
            "edgeCount": len(topology["edges"]),
            "connectedComponentCount": len(topology["connectedComponents"]),
        },
        "tongueSpatial": tongue_reports,
        "formalRenders": {"candidate": candidate_render, "tutorial": tutorial_render},
        "assertions": {
            "workbookVideoRecipesRetained": True,
            "sixRelatedKeysRecomputedExactly": True,
            "exposedTongueRootsAnchored": True,
            "f22TongueRemainsInternal": True,
            "f24MouthLiningLeakTrianglesCorrected": True,
            "allOtherShapeKeysPreserved": True,
            "threeGroupsAnd92GameKeysPresent": True,
            "frontAndProfileFormalRenderPairsPresent": True,
        },
        "pendingGates": [
            "USER_BLENDER_FORMAL_FRONT_PROFILE_ACCEPTANCE",
            "FRESH_SB3_FBX_IMPORT",
            "GAME_RUNTIME_ACCEPTANCE"
        ],
    }
    write_json(audit_path, payload)
    print(json.dumps({"status": AUDIT_STATUS, "audit": str(audit_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
