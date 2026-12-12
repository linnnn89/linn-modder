"""Fresh-open audit and optional acceptance finalizer for H01 outputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import bpy


SCHEMA = "kkchara.headmod.h01-job.v1"
PASS_STATUS = "PASS_H01_SOURCE_HEAD_ACCEPTED_FOR_SHAPEKEY_PREPARATION"


def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", required=True)
    parser.add_argument("--finalize", action="store_true")
    return parser.parse_args(argv)


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def rounded_vector(vector) -> list[float]:
    return [round(float(value), 8) for value in vector]


def armature_signature(obj: bpy.types.Object) -> dict:
    bones = []
    for bone in sorted(obj.data.bones, key=lambda item: item.name):
        bones.append(
            {
                "name": bone.name,
                "parent": bone.parent.name if bone.parent else None,
                "headLocal": rounded_vector(bone.head_local),
                "tailLocal": rounded_vector(bone.tail_local),
                "roll": round(float(bone.matrix_local.to_euler().z), 8),
                "matrixLocal": [rounded_vector(row) for row in bone.matrix_local],
            }
        )
    canonical = json.dumps(bones, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return {
        "boneCount": len(bones),
        "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
    }


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_is_packed(image: bpy.types.Image) -> bool:
    if getattr(image, "packed_file", None) is not None:
        return True
    return bool(getattr(image, "packed_files", None))


def main() -> None:
    args = parse_args()
    job_path = Path(args.job).resolve()
    job = load_json(job_path)
    if job.get("schema") != SCHEMA:
        raise RuntimeError(f"Unsupported job schema: {job.get('schema')}")

    output_path = Path(job["outputBlend"]).resolve()
    audit_path = Path(job["freshOpenAudit"]).resolve()
    build_report_path = Path(job["buildReport"]).resolve()
    if norm(bpy.data.filepath) != norm(output_path):
        raise RuntimeError(f"Fresh-open audit is not running on the job output: {bpy.data.filepath}")
    build_report = load_json(build_report_path)

    expected_visibility: dict[str, bool] = {}
    expected_materials: dict[str, str] = {}
    for material_name, item in job["partition"]["materialObjects"].items():
        expected_visibility[item["name"]] = bool(item["visible"])
        expected_materials[item["name"]] = material_name
    for group in ("hairObjects", "faceAuxiliaryObjects"):
        for item in job["source"].get(group, {}).values():
            expected_visibility[item["name"]] = bool(item["visible"])

    source_spec = job["source"]
    expected_objects = (
        set(source_spec.get("rootObjects", []))
        | {source_spec["armatureObject"]}
        | set(expected_visibility)
    )
    actual_objects = set(bpy.data.objects.keys())
    errors: list[str] = []
    if actual_objects != expected_objects:
        errors.append(
            f"Object inventory mismatch; missing={sorted(expected_objects - actual_objects)}, extra={sorted(actual_objects - expected_objects)}"
        )

    armature = bpy.data.objects.get(source_spec["armatureObject"])
    if armature is None or armature.type != "ARMATURE":
        errors.append("Complete source armature object is missing")
        rig = {"boneCount": 0, "sha256": None}
    else:
        rig = armature_signature(armature)
        expected_rig = build_report["armature"]
        if rig["boneCount"] != expected_rig["boneCount"] or rig["sha256"] != expected_rig["sha256"]:
            errors.append(
                f"Armature signature mismatch: {rig} != {{'boneCount': {expected_rig['boneCount']}, 'sha256': '{expected_rig['sha256']}'}}"
            )
        if bool(job.get("hideArmatureByDefault", True)) and not armature.hide_viewport:
            errors.append("Armature is not hidden by default")

    discard = set(job["partition"]["discardMaterials"])
    mesh_inventory = []
    for obj in sorted((item for item in bpy.data.objects if item.type == "MESH"), key=lambda item: item.name):
        used_materials = {
            slot.material.name
            for slot in obj.material_slots
            if slot.material is not None
        }
        if used_materials & discard:
            errors.append(f"Body-only material survives on {obj.name}: {sorted(used_materials & discard)}")
        if len(obj.data.polygons) == 0:
            errors.append(f"Retained mesh has zero polygons: {obj.name}")
        if obj.name in expected_materials and used_materials != {expected_materials[obj.name]}:
            errors.append(
                f"Partition material mismatch on {obj.name}: {sorted(used_materials)} != {[expected_materials[obj.name]]}"
            )
        mesh_inventory.append(
            {
                "object": obj.name,
                "vertices": len(obj.data.vertices),
                "polygons": len(obj.data.polygons),
                "materials": sorted(used_materials),
                "hiddenViewport": bool(obj.hide_viewport),
                "hiddenRender": bool(obj.hide_render),
                "vertexGroups": len(obj.vertex_groups),
                "uvLayers": len(obj.data.uv_layers),
            }
        )

    visibility = []
    for object_name, visible in sorted(expected_visibility.items()):
        obj = bpy.data.objects.get(object_name)
        if obj is None:
            continue
        actual_visible = not obj.hide_viewport and not obj.hide_render
        if actual_visible != visible:
            errors.append(f"Default visibility mismatch on {object_name}: {actual_visible} != {visible}")
        visibility.append({"object": object_name, "visible": actual_visible})

    collection_names = set(bpy.data.collections.keys())
    if collection_names != {job["outputCollection"]}:
        errors.append(f"Unexpected collections survive: {sorted(collection_names)}")

    image_inventory = []
    for image in sorted(bpy.data.images, key=lambda item: item.name):
        packed = image_is_packed(image)
        if image.source in {"FILE", "TILED"} and not packed:
            errors.append(f"Retained file image is not packed: {image.name}")
        image_inventory.append(
            {"name": image.name, "source": image.source, "packed": packed, "size": list(image.size)}
        )

    for preview in build_report.get("previews", []):
        preview_path = Path(preview["path"])
        if not preview_path.is_file() or preview_path.stat().st_size == 0:
            errors.append(f"Preview is missing or empty: {preview_path}")

    scene = bpy.context.scene
    if scene.get("h01_schema") != SCHEMA:
        errors.append("Scene H01 schema metadata is missing or wrong")
    if scene.get("h01_source_sha256") != build_report.get("sourceSha256"):
        errors.append("Scene source hash metadata does not match the build report")

    if errors:
        report = {
            "schema": "kkchara.headmod.h01-fresh-open-audit.v1",
            "status": "FAIL_H01_SOURCE_HEAD_AUDIT",
            "freshOpen": True,
            "finalized": False,
            "outputBlend": str(output_path),
            "errors": errors,
            "armature": rig,
            "objects": sorted(actual_objects),
            "meshes": mesh_inventory,
            "visibility": visibility,
            "images": image_inventory,
        }
        write_json(audit_path, report)
        raise RuntimeError("H01 fresh-open audit failed: " + " | ".join(errors))

    finalized = False
    if args.finalize:
        scene["h01_status"] = PASS_STATUS
        scene["h01_fresh_open_audit"] = str(audit_path)
        bpy.ops.wm.save_as_mainfile(filepath=str(output_path), compress=True, check_existing=False)
        finalized = True
    elif scene.get("h01_status") != PASS_STATUS:
        raise RuntimeError("H01 is structurally valid but has not been finalized by a fresh-open audit")

    report = {
        "schema": "kkchara.headmod.h01-fresh-open-audit.v1",
        "status": PASS_STATUS,
        "freshOpen": True,
        "finalized": finalized,
        "outputBlend": str(output_path),
        "outputBytes": output_path.stat().st_size,
        "outputSha256": sha256_file(output_path),
        "errors": [],
        "armature": rig,
        "objects": sorted(actual_objects),
        "meshes": mesh_inventory,
        "visibility": visibility,
        "images": image_inventory,
    }
    write_json(audit_path, report)
    print(json.dumps({"status": PASS_STATUS, "output": str(output_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

