from __future__ import annotations

"""R002 Blender entry for the V004 P3-to-P4 FBX contract.

R001 could read a stale ``matrix_world`` when a declared source object was
saved hidden.  The immutable V001 core later made the object visible during
renderer canonicalisation, so the baseline and preparation geometry came from
different dependency-graph states.  R002 establishes one visible, evaluated
in-memory state before *any* source authority is captured.  It never saves the
frozen source and does not change authored transforms, mesh data, weights,
bindposes, tolerances, or the single FBX 0.01 boundary.
"""

import importlib.util
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix


TOOL_ROOT = Path(__file__).resolve().parent
BASE_EXPORTER = TOOL_ROOT / "export_p3_fbx_v004.py"
EVALUATION_STATUS = "READY_P3_SOURCE_EVALUATION_STATE_V004_R002"
EVALUATION_CROSS_RUN_STATUS = "PASS_P3_SOURCE_EVALUATION_CROSS_RUN_V004_R002"


def _load_base():
    spec = importlib.util.spec_from_file_location("kkchara_p3_exporter_v004_r001_core", BASE_EXPORTER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load immutable V004 R001 evidence core: {BASE_EXPORTER}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load_base()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _matrix_rows(matrix):
    return [[float(matrix[row][column]) for column in range(4)] for row in range(4)]


def _max_matrix_rows_delta(left, right):
    return max(
        abs(float(left[row][column]) - float(right[row][column]))
        for row in range(4)
        for column in range(4)
    )


def _authored_transform(obj):
    return {
        "parent": obj.parent.name if obj.parent is not None else None,
        "matrixBasis": _matrix_rows(obj.matrix_basis),
        "matrixParentInverse": _matrix_rows(obj.matrix_parent_inverse),
        "scale": [float(value) for value in obj.scale],
    }


def _parent_chain(obj):
    result = []
    current = obj.parent
    while current is not None:
        result.append(current)
        current = current.parent
    return result


def _unique_objects(objects):
    result = []
    seen = set()
    for obj in objects:
        if obj is None or obj.as_pointer() in seen:
            continue
        seen.add(obj.as_pointer())
        result.append(obj)
    return result


def _layer_collection_for(layer_collection, collection):
    if layer_collection.collection == collection:
        return layer_collection
    for child in layer_collection.children:
        match = _layer_collection_for(child, collection)
        if match is not None:
            return match
    return None


def _evaluation_snapshot(meshes, rigs, anchors):
    matrices = {
        obj.name: _matrix_rows(obj.matrix_world)
        for obj in sorted(_unique_objects([*meshes, *rigs, *anchors]), key=lambda item: item.name)
    }
    vertices = {
        obj.name: base.legacy.sorted_world_vertices([obj])
        for obj in sorted(meshes, key=lambda item: item.name)
    }
    bounds = {
        obj.name: base.legacy.world_bounds([obj])
        for obj in sorted(meshes, key=lambda item: item.name)
    }
    rig_rest = {
        rig.name: {
            bone.name: _matrix_rows(rig.matrix_world @ bone.matrix_local)
            for bone in sorted(rig.data.bones, key=lambda item: item.name)
        }
        for rig in sorted(rigs, key=lambda item: item.name)
    }
    return {
        "matrices": matrices,
        "vertices": vertices,
        "bounds": bounds,
        "rigRest": rig_rest,
    }


def _snapshot_metrics(first, second):
    require(set(first["matrices"]) == set(second["matrices"]), "evaluation matrix object inventory changed")
    require(set(first["vertices"]) == set(second["vertices"]), "evaluation mesh inventory changed")
    require(set(first["rigRest"]) == set(second["rigRest"]), "evaluation rig inventory changed")
    matrix_delta = max(
        (_max_matrix_rows_delta(first["matrices"][name], second["matrices"][name]) for name in first["matrices"]),
        default=0.0,
    )
    vertex_delta = max(
        (
            base.legacy.max_sorted_vertex_delta(first["vertices"][name], second["vertices"][name])
            for name in first["vertices"]
        ),
        default=0.0,
    )
    bounds_delta = max(
        (
            base.legacy.max_bounds_delta(first["bounds"][name], second["bounds"][name])
            for name in first["bounds"]
        ),
        default=0.0,
    )
    rig_delta = 0.0
    for rig_name, first_bones in first["rigRest"].items():
        second_bones = second["rigRest"].get(rig_name)
        require(second_bones is not None and set(first_bones) == set(second_bones), f"evaluation rig-rest inventory changed: {rig_name}")
        rig_delta = max(
            rig_delta,
            max(
                (_max_matrix_rows_delta(first_bones[name], second_bones[name]) for name in first_bones),
                default=0.0,
            ),
        )
    return {
        "matrixMaxDelta": matrix_delta,
        "worldVertexMaxDelta": vertex_delta,
        "worldBoundsMaxDelta": bounds_delta,
        "rigRestMaxDelta": rig_delta,
    }


def _public_snapshot(snapshot):
    return {
        "objectWorldMatrices": snapshot["matrices"],
        "meshWorldBounds": snapshot["bounds"],
        "meshWorldVertexCounts": {name: len(rows) for name, rows in snapshot["vertices"].items()},
        "meshWorldVertexCloudSha256": {
            name: base.legacy.vertex_cloud_sha256(rows)
            for name, rows in snapshot["vertices"].items()
        },
        "rigRestWorldEvaluationSnapshotSha256": {
            name: base.canonical_sha256(rows)
            for name, rows in snapshot["rigRest"].items()
        },
        "rigRestWorldEvaluationSnapshotAlgorithm": "CANONICAL_BONE_NAME_TO_RIG_WORLD_REST_MATRIX_JSON_SHA256",
    }


def _attach_contract_hash(payload):
    result = dict(payload)
    result.pop("contractSha256", None)
    result["contractSha256"] = base.canonical_sha256(result)
    return result


def _require_contract_hash(payload, label):
    expected = payload.get("contractSha256")
    require(isinstance(expected, str) and len(expected) == 64, f"{label} lacks contractSha256")
    unsigned = dict(payload)
    unsigned.pop("contractSha256", None)
    require(base.canonical_sha256(unsigned) == expected.upper(), f"{label} contractSha256 mismatch")


def _matrix_domain_deltas(left, right):
    linear = max(abs(float(left[row][column]) - float(right[row][column])) for row in range(3) for column in range(3))
    translation = max(abs(float(left[row][3]) - float(right[row][3])) for row in range(3))
    homogeneous = max(abs(float(left[3][column]) - float(right[3][column])) for column in range(4))
    return linear, translation, homogeneous


def _absolute_rest_rows(rows):
    by_path = {row["path"]: row for row in rows}
    absolute = {}

    def resolve(path):
        if path in absolute:
            return absolute[path]
        row = by_path[path]
        relative = Matrix(row["matrix"])
        parent_path = row["parentPath"]
        result = resolve(parent_path) @ relative if parent_path else relative
        absolute[path] = result
        return result

    for path in sorted(by_path, key=lambda value: (value.count("/"), value)):
        resolve(path)
    return absolute


def _physical_skin_closure_equivalence(baseline, observed):
    baseline_rest = {row["path"]: row for row in baseline["rigRestRows"]}
    observed_rest = {row["path"]: row for row in observed["rigRestRows"]}
    rest_paths_equal = set(baseline_rest) == set(observed_rest)
    parent_paths_equal = rest_paths_equal and all(
        baseline_rest[path]["parentPath"] == observed_rest[path]["parentPath"]
        for path in baseline_rest
    )
    baseline_bind = {row["bonePath"]: row for row in baseline["bindposes"]}
    observed_bind = {row["bonePath"]: row for row in observed["bindposes"]}
    bind_paths_equal = set(baseline_bind) == set(observed_bind)
    palette_is_rest_subset = bind_paths_equal and set(baseline_bind) <= set(baseline_rest) and set(observed_bind) <= set(observed_rest)

    rest_linear = rest_translation = rest_homogeneous = float("inf")
    bind_linear = bind_translation = bind_homogeneous = float("inf")
    closure_delta = float("inf")
    if rest_paths_equal and parent_paths_equal:
        rest_metrics = [
            _matrix_domain_deltas(baseline_rest[path]["matrix"], observed_rest[path]["matrix"])
            for path in baseline_rest
        ]
        rest_linear = max((row[0] for row in rest_metrics), default=0.0)
        rest_translation = max((row[1] for row in rest_metrics), default=0.0)
        rest_homogeneous = max((row[2] for row in rest_metrics), default=0.0)
    if bind_paths_equal:
        bind_metrics = [
            _matrix_domain_deltas(baseline_bind[path]["matrix"], observed_bind[path]["matrix"])
            for path in baseline_bind
        ]
        bind_linear = max((row[0] for row in bind_metrics), default=0.0)
        bind_translation = max((row[1] for row in bind_metrics), default=0.0)
        bind_homogeneous = max((row[2] for row in bind_metrics), default=0.0)
    if rest_paths_equal and parent_paths_equal and bind_paths_equal and palette_is_rest_subset:
        baseline_absolute = _absolute_rest_rows(baseline["rigRestRows"])
        observed_absolute = _absolute_rest_rows(observed["rigRestRows"])
        closure_delta = max(
            (
                _max_matrix_rows_delta(
                    baseline_absolute[path] @ Matrix(baseline_bind[path]["matrix"]),
                    observed_absolute[path] @ Matrix(observed_bind[path]["matrix"]),
                )
                for path in baseline_bind
            ),
            default=0.0,
        )

    serialization_pass = (
        rest_linear <= base.legacy.BINDPOSE_LINEAR_TOLERANCE
        and rest_translation <= base.legacy.BINDPOSE_TRANSLATION_TOLERANCE
        and rest_homogeneous <= base.MATRIX_TOLERANCE
        and bind_linear <= base.legacy.BINDPOSE_LINEAR_TOLERANCE
        and bind_translation <= base.legacy.BINDPOSE_TRANSLATION_TOLERANCE
        and bind_homogeneous <= base.MATRIX_TOLERANCE
    )
    passed = (
        rest_paths_equal
        and parent_paths_equal
        and bind_paths_equal
        and palette_is_rest_subset
        and serialization_pass
        and closure_delta <= base.MATRIX_TOLERANCE
    )
    return passed, {
        "bonePathsEqual": rest_paths_equal,
        "parentPathsEqual": parent_paths_equal,
        "orderedBindposePathsEqual": bind_paths_equal,
        "bindposePaletteIsRestSubset": palette_is_rest_subset,
        "rawRestLinearMaxDelta": rest_linear,
        "rawRestTranslationMaxDelta": rest_translation,
        "rawRestHomogeneousMaxDelta": rest_homogeneous,
        "rawBindposeLinearMaxDelta": bind_linear,
        "rawBindposeTranslationMaxDelta": bind_translation,
        "rawBindposeHomogeneousMaxDelta": bind_homogeneous,
        "fbxLinearSerializationTolerance": base.legacy.BINDPOSE_LINEAR_TOLERANCE,
        "fbxTranslationSerializationTolerance": base.legacy.BINDPOSE_TRANSLATION_TOLERANCE,
        "physicalSkinClosureMaxDelta": closure_delta,
        "physicalSkinClosureTolerance": base.MATRIX_TOLERANCE,
        "globalMatrixToleranceUnchanged": base.MATRIX_TOLERANCE,
        "boneLengthAndUseConnectInformationalOnly": True,
    }


def _r002_rig_rest_equivalence(baseline, observed):
    passed, metrics = _physical_skin_closure_equivalence(baseline, observed)
    return passed, {"comparison": "PHYSICAL_ABSOLUTE_REST_TIMES_BINDPOSE", **metrics}


def _r002_bindpose_equivalence(baseline, observed):
    passed, metrics = _physical_skin_closure_equivalence(baseline, observed)
    return passed, {"comparison": "PHYSICAL_ABSOLUTE_REST_TIMES_BINDPOSE", **metrics}


def establish_visible_evaluated_source_state(job, slot):
    source = base.source_row(job, slot["sourceAuthorityId"])
    source_path = Path(source["sourceBlend"]).resolve()
    require(Path(bpy.data.filepath).resolve() == source_path, "wrong source opened before source evaluation stabilisation")
    source_hash_before = base.sha256_file(source_path)
    require(source_hash_before == str(source["sourceSha256"]).upper(), "source hash changed before source evaluation stabilisation")

    collection = bpy.data.collections.get(slot["collection"])
    require(collection is not None, f"missing source collection: {slot['collection']}")
    declared_names = [name for renderer in slot["renderers"] for name in renderer["sourceObjects"]]
    require(len(declared_names) == len(set(declared_names)), "source object ownership repeats a name")
    direct_meshes = {obj.name: obj for obj in collection.objects if obj.type == "MESH"}
    missing = sorted(set(declared_names) - set(direct_meshes))
    require(not missing, f"declared source object is not a direct mesh of {slot['collection']}: {missing}")
    meshes = [direct_meshes[name] for name in declared_names]

    rigs = _unique_objects(
        modifier.object
        for mesh in meshes
        for modifier in mesh.modifiers
        if modifier.type == "ARMATURE" and modifier.object is not None
    )
    require(len(rigs) == 1, f"expected one armature before source evaluation stabilisation, found {len(rigs)}")

    reference_collection = bpy.data.collections.get(source["referenceCollection"])
    require(reference_collection is not None, f"missing reference collection: {source['referenceCollection']}")
    reference_meshes = [obj for obj in reference_collection.objects if obj.type == "MESH"]
    require(reference_meshes, f"reference collection has no direct meshes: {source['referenceCollection']}")

    anchors = []
    runtime_parent = slot.get("runtimeParent")
    if runtime_parent is not None:
        anchor_object = bpy.data.objects.get(runtime_parent["sourceAnchorName"])
        if anchor_object is not None:
            anchors.append(anchor_object)

    evaluation_meshes = _unique_objects([*meshes, *reference_meshes])
    primary = _unique_objects([*evaluation_meshes, *rigs, *anchors])
    support = _unique_objects(
        [
            *primary,
            *reference_meshes,
            *(parent for obj in [*primary, *reference_meshes] for parent in _parent_chain(obj)),
        ]
    )
    authored_before = {obj.name: _authored_transform(obj) for obj in support}
    visibility_before = {
        obj.name: {
            "hideGet": bool(obj.hide_get()),
            "hideViewport": bool(obj.hide_viewport),
            "hideRender": bool(obj.hide_render),
        }
        for obj in support
    }

    support_name = f"__KKP3V004_R002_{slot['id']}_VISIBLE_EVALUATION_SUPPORT"
    require(bpy.data.collections.get(support_name) is None, f"source evaluation support collection already exists: {support_name}")
    support_collection = bpy.data.collections.new(support_name)
    bpy.context.scene.collection.children.link(support_collection)
    support_collection.hide_viewport = False
    support_collection.hide_render = False
    layer_collection = _layer_collection_for(bpy.context.view_layer.layer_collection, support_collection)
    require(layer_collection is not None, "source evaluation support LayerCollection is missing")
    layer_collection.exclude = False
    layer_collection.hide_viewport = False

    for obj in support:
        if support_collection.objects.get(obj.name) is None:
            support_collection.objects.link(obj)
        obj.hide_viewport = False
        obj.hide_render = False
        obj.hide_set(False)

    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    for obj in primary:
        obj.evaluated_get(depsgraph).matrix_world.copy()
    bpy.context.view_layer.update()
    first = _evaluation_snapshot(evaluation_meshes, rigs, anchors)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()
    for obj in primary:
        obj.evaluated_get(depsgraph).matrix_world.copy()
    bpy.context.view_layer.update()
    second = _evaluation_snapshot(evaluation_meshes, rigs, anchors)
    metrics = _snapshot_metrics(first, second)

    require(metrics["matrixMaxDelta"] <= base.MATRIX_TOLERANCE, f"source evaluation matrix did not settle: {metrics}")
    require(metrics["worldVertexMaxDelta"] <= base.legacy.GEOMETRY_TOLERANCE, f"source evaluation vertices did not settle: {metrics}")
    require(metrics["worldBoundsMaxDelta"] <= base.legacy.GEOMETRY_TOLERANCE, f"source evaluation bounds did not settle: {metrics}")
    require(metrics["rigRestMaxDelta"] <= base.MATRIX_TOLERANCE, f"source evaluation rig rest did not settle: {metrics}")
    require(all(obj.visible_get(view_layer=bpy.context.view_layer) for obj in primary), "declared source evaluation closure is not visible")
    authored_after = {obj.name: _authored_transform(obj) for obj in support}
    require(authored_after == authored_before, "source evaluation stabilisation mutated authored transforms")
    require(base.sha256_file(source_path) == source_hash_before, "source changed during source evaluation stabilisation")

    report = _attach_contract_hash({
        "schema": "kkchara.p3-source-evaluation-authority.v1",
        "status": EVALUATION_STATUS,
        "release": "KKCharaP3FbxExporterV004-R002",
        "jobContractSha256": base.canonical_sha256(job),
        "slot": slot["id"],
        "sourceBlend": str(source_path),
        "sourceSha256": source_hash_before,
        "policy": "VISIBLE_DECLARED_SOURCE_SINGLE_DEPSGRAPH_BASELINE",
        "supportCollection": support_name,
        "declaredMeshes": declared_names,
        "rigs": [obj.name for obj in rigs],
        "anchors": [obj.name for obj in anchors],
        "referenceMeshes": sorted(obj.name for obj in reference_meshes),
        "supportObjects": sorted(obj.name for obj in support),
        "visibilityBefore": visibility_before,
        "authoritativeSnapshot": _public_snapshot(second),
        "stability": {**metrics, "snapshotCount": 2, "stable": True},
        "sourceObjectTransformMutated": False,
        "sourceObjectScaleMutated": False,
        "sourceMeshDataMutated": False,
        "sourceFileMutationPerformed": False,
        "preVisibilityMatricesUsedAsAuthority": False,
    })
    print("P3_SOURCE_EVALUATION_STATE_INFO=" + json.dumps(report, ensure_ascii=False, separators=(",", ":")))
    return report


def _evaluation_report_path(job, slot):
    return base.paths_for(job, slot)["root"] / "evidence" / "source-evaluation-authority-v004-r002.json"


def _evaluation_cross_run_path(job, slot):
    return base.paths_for(job, slot)["root"] / "evidence" / "source-evaluation-cross-run-v004-r002.json"


def preflight(job, slot):
    establish_visible_evaluated_source_state(job, slot)
    base.preflight(job, slot)


def export(job, slot):
    report = establish_visible_evaluated_source_state(job, slot)
    base.export(job, slot)
    source_path = Path(report["sourceBlend"])
    require(base.sha256_file(source_path) == report["sourceSha256"], "frozen source changed during R002 export")
    base.write_json(_evaluation_report_path(job, slot), report)


def audit(job, slot, ordinal):
    # FBX may re-express a bone's local orthonormal basis while applying the
    # inverse change to its bindpose.  R002 keeps the global 5e-4 matrix gate
    # for the physically effective absolute-rest x bindpose closure, retains
    # V001's established per-domain FBX serialization limits, and lets the
    # immutable V004 candidate require both raw fresh imports to be identical.
    base._rig_rest_equivalence = _r002_rig_rest_equivalence
    base._bindpose_equivalence = _r002_bindpose_equivalence
    base.audit(job, slot, ordinal)


def candidate(job, slot):
    report_path = _evaluation_report_path(job, slot)
    require(report_path.is_file(), f"R002 source evaluation authority is missing: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8-sig"))
    _require_contract_hash(report, "R002 source evaluation authority")
    source = base.source_row(job, slot["sourceAuthorityId"])
    declared_names = [name for renderer in slot["renderers"] for name in renderer["sourceObjects"]]
    require(report.get("schema") == "kkchara.p3-source-evaluation-authority.v1", "R002 source evaluation authority schema mismatch")
    require(report.get("status") == EVALUATION_STATUS, "R002 source evaluation authority status mismatch")
    require(report.get("release") == "KKCharaP3FbxExporterV004-R002", "R002 source evaluation authority release mismatch")
    require(report.get("policy") == "VISIBLE_DECLARED_SOURCE_SINGLE_DEPSGRAPH_BASELINE", "R002 source evaluation policy mismatch")
    require(report.get("jobContractSha256") == base.canonical_sha256(job), "R002 source evaluation job mismatch")
    require(report.get("slot") == slot["id"], "R002 source evaluation slot mismatch")
    require(Path(report.get("sourceBlend", "")).resolve() == Path(source["sourceBlend"]).resolve(), "R002 source evaluation source path mismatch")
    require(report.get("sourceSha256") == str(source["sourceSha256"]).upper(), "R002 source evaluation source hash mismatch")
    require(report.get("declaredMeshes") == declared_names, "R002 source evaluation declared mesh mismatch")
    require(report.get("stability", {}).get("stable") is True, "R002 source evaluation authority is not stable")
    metrics = report["stability"]
    require(float(metrics.get("matrixMaxDelta", 1.0)) <= base.MATRIX_TOLERANCE, "R002 source evaluation matrix instability")
    require(float(metrics.get("worldVertexMaxDelta", 1.0)) <= base.legacy.GEOMETRY_TOLERANCE, "R002 source evaluation vertex instability")
    require(float(metrics.get("worldBoundsMaxDelta", 1.0)) <= base.legacy.GEOMETRY_TOLERANCE, "R002 source evaluation bounds instability")
    require(float(metrics.get("rigRestMaxDelta", 1.0)) <= base.MATRIX_TOLERANCE, "R002 source evaluation rig-rest instability")
    require(report.get("sourceObjectTransformMutated") is False, "R002 source evaluation mutated transforms")
    require(report.get("sourceObjectScaleMutated") is False, "R002 source evaluation mutated scale")
    require(report.get("sourceMeshDataMutated") is False, "R002 source evaluation mutated mesh data")
    require(report.get("sourceFileMutationPerformed") is False, "R002 source evaluation mutated the source file")
    require(report.get("preVisibilityMatricesUsedAsAuthority") is False, "R002 used stale hidden matrices as authority")
    require(base.sha256_file(report["sourceBlend"]) == report["sourceSha256"], "frozen source changed after R002 export")
    cross_run_path = _evaluation_cross_run_path(job, slot)
    require(cross_run_path.is_file(), f"R002 cross-run source evaluation authority is missing: {cross_run_path}")
    cross_run = json.loads(cross_run_path.read_text(encoding="utf-8-sig"))
    _require_contract_hash(cross_run, "R002 cross-run source evaluation authority")
    require(cross_run.get("schema") == "kkchara.p3-source-evaluation-cross-run.v1", "R002 cross-run schema mismatch")
    require(cross_run.get("status") == EVALUATION_CROSS_RUN_STATUS, "R002 cross-run status mismatch")
    require(cross_run.get("jobContractSha256") == base.canonical_sha256(job), "R002 cross-run job mismatch")
    require(cross_run.get("slot") == slot["id"], "R002 cross-run slot mismatch")
    require(cross_run.get("sourceEvaluationContractSha256") == report["contractSha256"], "R002 cross-run report mismatch")
    require(cross_run.get("authoritativeSnapshotEquivalent") is True, "R002 preflight/export source evaluation differs")
    base.candidate(job, slot)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    require(len(argv) >= 4 and argv[0] == "--job", "usage: -- --job JOB ACTION SLOT [ORDINAL]")
    job = base.read_job(argv[1])
    action = argv[2]
    slot = base.slot_row(job, argv[3])
    if action == "preflight" and len(argv) == 4:
        preflight(job, slot)
    elif action == "export" and len(argv) == 4:
        export(job, slot)
    elif action == "audit" and len(argv) == 5:
        audit(job, slot, int(argv[4]))
    elif action == "candidate" and len(argv) == 4:
        candidate(job, slot)
    else:
        raise RuntimeError(f"unsupported action: {argv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
