"""Evidence-gated P3 weight removal. Ordinary Python can validate and plan.

Blender use: --background --factory-startup --disable-autoexec --python THIS
            -- --job job.json [--verify receipt.json]
No model-specific names, runtime commands, FBX export, or in-place source saves.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys

SCHEMA = "kkchara.p3-null-weight-repair.v1"
STRATEGY = "REMOVE_PROVEN_NULL_RENORMALIZE_EXISTING"


class RepairError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise RepairError(message)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest().upper()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def pinned_file(pin, label):
    require(isinstance(pin, dict), f"{label}: expected path/sha256 pin")
    raw = pin.get("path")
    require(isinstance(raw, str) and Path(raw).is_absolute(), f"{label}: absolute path required")
    path = Path(raw).resolve()
    require(path.is_file(), f"{label}: missing file {path}")
    expected = pin.get("sha256", "")
    require(isinstance(expected, str) and len(expected) == 64, f"{label}: SHA256 required")
    require(sha256(path) == expected.upper(), f"{label}: SHA256 mismatch")
    return path


def validate_job(job, *, for_verify=False):
    require(isinstance(job, dict) and job.get("schema") == SCHEMA, "Unsupported job schema")
    require(job.get("strategy") == STRATEGY, "Only proven-null removal/renormalization is supported")
    require(job.get("qualificationOnly") in (None, "SYNTHETIC_NOT_RUNTIME_PROOF"),
            "Unknown qualification evidence label")
    source = pinned_file(job.get("sourceBlend"), "sourceBlend")
    require(source.suffix.lower() == ".blend", "sourceBlend must be a .blend file")
    raw = job.get("outputBlend")
    require(isinstance(raw, str) and Path(raw).is_absolute(), "outputBlend must be absolute")
    output = Path(raw).resolve()
    require(output.suffix.lower() == ".blend", "outputBlend must be a .blend file")
    require(output != source and output.parent not in source.parents,
            "Output root overlaps source; use a new disjoint directory")
    require(output.parent != Path(output.anchor), "Output root cannot be a drive/filesystem root")
    if not for_verify:
        require(not output.exists() and not output.parent.exists(),
                "Output directory must be new and absent; never overwrite or resume partial output")
    targets = job.get("targets")
    require(isinstance(targets, list) and targets, "At least one explicit target is required")
    names = set()
    for target in targets:
        require(isinstance(target, dict), "Target must be an object")
        name = target.get("objectName")
        require(isinstance(name, str) and name and name not in names, "Duplicate/empty objectName")
        names.add(name)
        require(isinstance(target.get("armatureObject"), str) and target["armatureObject"],
                f"{name}: explicit armatureObject required")
        groups = target.get("invalidGroups")
        require(isinstance(groups, list) and groups, f"{name}: invalidGroups required")
        group_names = set()
        for group in groups:
            require(isinstance(group, dict), f"{name}: invalid group must be an object")
            bone = group.get("name")
            require(isinstance(bone, str) and bone and bone not in group_names,
                    f"{name}: duplicate/empty invalid group")
            group_names.add(bone)
            renderer, index, bone_path = group.get("renderer"), group.get("paletteIndex"), group.get("bonePath")
            require(isinstance(renderer, str) and renderer and type(index) is int and index >= 0,
                    f"{name}/{bone}: exact renderer/paletteIndex required")
            require(isinstance(bone_path, str) and bone_path and bone_path.split("/")[-1] == bone,
                    f"{name}/{bone}: exact full bonePath required")
            evidence = read_json(pinned_file(group.get("evidence"), f"{name}/{bone} evidence"))
            if evidence.get("evidenceKind") == "SYNTHETIC_NOT_RUNTIME_PROOF":
                require(job.get("qualificationOnly") == "SYNTHETIC_NOT_RUNTIME_PROOF",
                        "Synthetic evidence requires an explicitly synthetic qualification job")
            reports = evidence.get("reports")
            require(isinstance(reports, list), "Null-bone evidence must contain reports[]")
            matching_reports = [r for r in reports if r.get("renderer") == renderer]
            require(len(matching_reports) == 1, f"{name}/{bone}: evidence renderer missing/ambiguous")
            nulls = matching_reports[0].get("nullBones", [])
            matches = [r for r in nulls if r.get("index") == index]
            require(len(matches) == 1 and matches[0].get("name") == bone and matches[0].get("path") == bone_path,
                    f"{name}/{bone}: exact null palette entry missing/ambiguous")
            count = matches[0].get("positiveVertices")
            require(type(count) is int and count > 0, f"{name}/{bone}: no proven positive null-bone weights")
    return source, output


def float32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def plan_weights(vertices, invalid_names, resolvable_names):
    """Only change affected vertices; no new groups or recipient influences."""
    invalid, resolvable = set(invalid_names), set(resolvable_names)
    require(invalid, "No invalid groups declared")
    planned, affected, seen = [], [], set()
    for index, original in enumerate(vertices):
        require(isinstance(original, dict), f"Vertex {index}: weights must be named")
        for name, weight in original.items():
            require(isinstance(name, str) and type(weight) in (int, float)
                    and math.isfinite(weight) and 0 <= weight <= 1,
                    f"Vertex {index}: invalid weight {name}")
        removed = {name for name, weight in original.items() if name in invalid and weight > 0}
        remaining = {name: weight for name, weight in original.items() if weight > 0 and name not in invalid}
        require(set(remaining) <= resolvable, f"Vertex {index}: undeclared unresolved positive group")
        total = sum(remaining.values())
        require(total > 0, f"Vertex {index}: no existing valid recipient; repair refused")
        require(len(remaining) <= 4, f"Vertex {index}: more than four remaining influences")
        if removed:
            # Keep unrelated zero memberships; remove only explicitly proven entries.
            result = {name: weight for name, weight in original.items() if name not in invalid}
            result.update({name: float32(weight / total) for name, weight in remaining.items()})
            require(all(result[name] > 0 for name in remaining), f"Vertex {index}: float32 underflow")
            affected.append(index)
            seen.update(removed)
        else:
            require(abs(total - 1.0) <= 1e-4, f"Vertex {index}: unrelated non-normalized weights")
            result = dict(original)
        planned.append(result)
    require(seen == invalid, f"Declared groups absent/zero in Blender target: {sorted(invalid - seen)}")
    return {"weights": planned, "affectedVertices": affected, "removedGroups": sorted(invalid)}


def _value(value):
    if value is None or type(value) in (bool, int, str):
        return value
    if isinstance(value, float):
        return round(value, 9)
    if hasattr(value, "bl_rna"):
        return {"type": value.bl_rna.identifier, "name": getattr(value, "name", None)}
    if isinstance(value, set):
        return sorted(_value(v) for v in value)
    if hasattr(value, "items"):
        return {str(k): _value(v) for k, v in value.items()}
    try:
        return [_value(v) for v in value]
    except TypeError:
        return str(value)


def _rna(item):
    result = {}
    for prop in item.bl_rna.properties:
        if prop.identifier == "rna_type" or prop.is_readonly or prop.type == "COLLECTION":
            continue
        try:
            value = getattr(item, prop.identifier)
            if prop.type == "STRING" and prop.subtype in ("FILE_PATH", "DIR_PATH") and value:
                import bpy
                value = str(Path(bpy.path.abspath(value, library=getattr(item, "library", None))).resolve())
            result[prop.identifier] = _value(value)
        except (AttributeError, TypeError):
            continue
    if hasattr(item, "keys"):
        try:
            result["customProperties"] = {key: _value(item[key]) for key in item.keys()}
        except TypeError:
            pass  # Some bpy_struct types expose keys() but cannot hold ID properties.
    return result


def object_weights(obj):
    names = {g.index: g.name for g in obj.vertex_groups}
    return [{names[g.group]: g.weight for g in v.groups} for v in obj.data.vertices]


def protected_snapshot(bpy, target_names):
    """Serialized domain snapshot; only target deform memberships are excluded."""
    result = {"objects": {}, "meshes": {}, "armatures": {}, "materials": {}, "images": {}}
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        entry = {"properties": _rna(obj), "matrix": _value(obj.matrix_local),
                 "groups": [_rna(g) for g in obj.vertex_groups],
                 "modifiers": [_rna(m) for m in obj.modifiers],
                 "constraints": [_rna(c) for c in obj.constraints],
                 "materials": [(s.link, s.material.name if s.material else None) for s in obj.material_slots]}
        if obj.type == "MESH" and obj.name not in target_names:
            entry["weights"] = object_weights(obj)
        if obj.pose:
            entry["pose"] = [{"name": b.name, "basis": _value(b.matrix_basis),
                              "properties": _rna(b), "constraints": [_rna(c) for c in b.constraints]}
                             for b in obj.pose.bones]
        result["objects"][obj.name] = entry
    for mesh in sorted(bpy.data.meshes, key=lambda d: d.name):
        entry = {"properties": _rna(mesh), "vertices": [_value(v.co) for v in mesh.vertices],
                 "edges": [list(e.vertices) for e in mesh.edges],
                 "polygons": [(list(p.vertices), p.material_index, p.use_smooth) for p in mesh.polygons],
                 "materials": [m.name if m else None for m in mesh.materials],
                 "attributes": [{"name": a.name, "domain": a.domain, "type": a.data_type,
                                 "values": [_rna(v) for v in a.data]} for a in mesh.attributes],
                 "uvActiveIndex": mesh.uv_layers.active_index,
                 "uv": [{"name": uv.name, "activeRender": uv.active_render,
                         "data": [_value(v.uv) for v in uv.data]}
                        for uv in mesh.uv_layers]}
        if mesh.shape_keys:
            entry["shapeKeys"] = {"properties": _rna(mesh.shape_keys),
                                 "blocks": [{"properties": _rna(k), "coords": [_value(v.co) for v in k.data]}
                                            for k in mesh.shape_keys.key_blocks]}
        result["meshes"][mesh.name] = entry
    for rig in sorted(bpy.data.armatures, key=lambda d: d.name):
        result["armatures"][rig.name] = {"properties": _rna(rig), "bones": [
            {"properties": _rna(b), "name": b.name, "parent": b.parent.name if b.parent else None,
             "matrix": _value(b.matrix_local), "head": _value(b.head_local), "tail": _value(b.tail_local)}
            for b in rig.bones]}
    for mat in sorted(bpy.data.materials, key=lambda d: d.name):
        entry = {"properties": _rna(mat)}
        if mat.node_tree:
            entry["nodes"] = [{"properties": _rna(n), "name": n.name,
                               "inputs": [_rna(s) for s in n.inputs], "outputs": [_rna(s) for s in n.outputs]}
                              for n in mat.node_tree.nodes]
            entry["links"] = [(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                              for l in mat.node_tree.links]
        result["materials"][mat.name] = entry
    for image in sorted(bpy.data.images, key=lambda d: d.name):
        result["images"][image.name] = {"properties": _rna(image), "size": list(image.size),
                                       "packed": [hashlib.sha256(p.packed_file.data).hexdigest()
                                                  for p in image.packed_files]}
    return result


def _write_json_new(path, data):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)


def _load_blend(bpy, path):
    require(bpy.context.mode == "OBJECT", "Run in a fresh factory-startup Blender process")
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    require(bpy.context.mode == "OBJECT", "Source is saved in edit/pose mode; explicit handoff required")


def repair_in_blender(job_path):
    import bpy
    job_path = Path(job_path).resolve()
    job = read_json(job_path)
    source, output = validate_job(job)
    _load_blend(bpy, source)
    target_names = {t["objectName"] for t in job["targets"]}
    before = protected_snapshot(bpy, target_names)
    before_digest = digest(before)
    plans = {}
    for target in job["targets"]:
        obj = bpy.data.objects.get(target["objectName"])
        rig = bpy.data.objects.get(target["armatureObject"])
        require(obj is not None and obj.type == "MESH", "Target must be an existing mesh object")
        require(obj.library is None and obj.data.library is None and obj.data.users == 1,
                f"{obj.name}: linked/shared mesh unsupported; preserve non-target data")
        require(rig is not None and rig.type == "ARMATURE", f"{obj.name}: explicit armature missing")
        modifiers = [m for m in obj.modifiers if m.type == "ARMATURE"]
        require(len(modifiers) == 1 and modifiers[0].object == rig,
                f"{obj.name}: expected exactly the declared armature modifier")
        names = [g["name"] for g in target["invalidGroups"]]
        require(all(obj.vertex_groups.get(name) is not None for name in names), f"{obj.name}: group missing")
        require(all(not g.lock_weight for g in obj.vertex_groups), f"{obj.name}: locked groups unsupported")
        plans[obj.name] = plan_weights(object_weights(obj), names, {b.name for b in rig.data.bones if b.use_deform})
    # All targets and vertices pass before the first Blender membership write.
    require(sha256(source) == job["sourceBlend"]["sha256"].upper(), "Source changed during planning")
    for name, plan in plans.items():
        obj = bpy.data.objects[name]
        for index in plan["affectedVertices"]:
            for group in plan["removedGroups"]:
                obj.vertex_groups[group].remove([index])
            for group, weight in plan["weights"][index].items():
                if weight > 0:
                    obj.vertex_groups[group].add([index], weight, "REPLACE")
        require(object_weights(obj) == plan["weights"], f"{name}: in-memory weights differ from plan")
    require(digest(protected_snapshot(bpy, target_names)) == before_digest, "Protected model data changed")
    output.parent.mkdir(parents=True, exist_ok=False)
    receipt_path = output.with_suffix(".repair-receipt.json")
    # Keep external-image/library references pointing at the same source files
    # when the new Blend lives in another directory. Fingerprints compare the
    # resolved identity rather than spelling of relative FILE_PATH properties.
    bpy.ops.wm.save_as_mainfile(filepath=str(output), copy=True, relative_remap=True)
    require(sha256(source) == job["sourceBlend"]["sha256"].upper(), "Source changed during save")
    receipt = {"schema": SCHEMA, "status": "P3_REPAIR_SAVED_FRESH_VERIFY_REQUIRED",
               "evidenceKind": job.get("qualificationOnly", "OFFLINE_RUNTIME_EVIDENCE_DERIVATIVE"),
               "job": {"path": str(job_path), "sha256": sha256(job_path)},
               "sourceBlend": job["sourceBlend"], "outputBlend": {"path": str(output), "sha256": sha256(output)},
               "protectedDigest": before_digest, "targetWeights": {n: digest(p["weights"]) for n, p in plans.items()},
               "targets": {n: {"affectedVertices": len(p["affectedVertices"]), "removedGroups": p["removedGroups"]}
                           for n, p in plans.items()},
               "blenderVersion": bpy.app.version_string, "handoffRequired": True,
               "fbxExported": False, "deployed": False, "runtimeAccepted": False}
    _write_json_new(receipt_path, receipt)
    return {"receipt": str(receipt_path), "status": receipt["status"]}


def verify_in_blender(job_path, receipt_path):
    import bpy
    job_path, receipt_path = Path(job_path).resolve(), Path(receipt_path).resolve()
    job, receipt = read_json(job_path), read_json(receipt_path)
    source, output = validate_job(job, for_verify=True)
    require(receipt.get("schema") == SCHEMA and receipt.get("status") == "P3_REPAIR_SAVED_FRESH_VERIFY_REQUIRED",
            "Not a repair receipt")
    require(pinned_file(receipt.get("job"), "receipt job") == job_path, "Receipt job path mismatch")
    require(pinned_file(receipt.get("outputBlend"), "outputBlend") == output, "Output pin/path mismatch")
    require(receipt.get("sourceBlend") == job["sourceBlend"], "Source authority mismatch")
    require(receipt.get("evidenceKind") == job.get("qualificationOnly", "OFFLINE_RUNTIME_EVIDENCE_DERIVATIVE"),
            "Receipt evidence classification mismatch")
    target_names = {t["objectName"] for t in job["targets"]}
    # Recompute expected results from immutable source rather than trusting a receipt alone.
    _load_blend(bpy, source)
    source_digest = digest(protected_snapshot(bpy, target_names))
    require(source_digest == receipt.get("protectedDigest"), "Source protected fingerprint mismatch")
    expected = {}
    for target in job["targets"]:
        obj, rig = bpy.data.objects[target["objectName"]], bpy.data.objects[target["armatureObject"]]
        plan = plan_weights(object_weights(obj), [g["name"] for g in target["invalidGroups"]],
                            {b.name for b in rig.data.bones if b.use_deform})
        expected[obj.name] = digest(plan["weights"])
    require(expected == receipt.get("targetWeights"), "Receipt plan fingerprint mismatch")
    _load_blend(bpy, output)
    require(digest(protected_snapshot(bpy, target_names)) == source_digest, "Fresh-open protected data mismatch")
    for name, expected_digest in expected.items():
        require(digest(object_weights(bpy.data.objects[name])) == expected_digest, f"{name}: fresh weights mismatch")
    report = {"schema": SCHEMA, "status": "P3_NULL_WEIGHT_REPAIR_VERIFIED_HANDOFF_REQUIRED",
              "evidenceKind": receipt.get("evidenceKind"),
              "receipt": {"path": str(receipt_path), "sha256": sha256(receipt_path)},
              "outputBlend": receipt["outputBlend"], "handoffRequired": True,
              "requiredNextStage": "P3 user review and new P3.5 FBX handoff",
              "fbxExported": False, "deployed": False, "runtimeAccepted": False}
    verify_path = output.with_suffix(".fresh-verify.json")
    _write_json_new(verify_path, report)
    return {"report": str(verify_path), "status": report["status"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--verify", metavar="REPAIR_RECEIPT")
    args = parser.parse_args(argv)
    require(not (args.validate_only and args.verify), "Select validation or fresh verification")
    if args.validate_only:
        validate_job(read_json(args.job))
        result = {"status": "JOB_VALID_NOT_EXECUTED", "modelRead": False}
    elif args.verify:
        result = verify_in_blender(args.job, args.verify)
    else:
        result = repair_in_blender(args.job)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
        main(args)
    except Exception as error:
        print(json.dumps({"status": "FAILED_P3_NULL_WEIGHT_REPAIR", "error": str(error)}, ensure_ascii=False))
        raise
