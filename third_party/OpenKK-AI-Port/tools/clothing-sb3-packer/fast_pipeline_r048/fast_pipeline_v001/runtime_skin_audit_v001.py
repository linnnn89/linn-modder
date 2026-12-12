"""Read-only checks of a KKLive same-frame renderer/bone capture.

This checks actual ordered renderer bindings, not bone-name conventions and not
appearance. No controller, Unity, filesystem, or model mutation is performed.
"""
from __future__ import annotations

import math


CAPTURE_SCHEMA = "kkchara.live-rig-capture.v1"
RESULT_SCHEMA = "kkchara.runtime-skin-binding-audit.v1"
WEIGHT_TOLERANCE = 0.001
EXPECTED_FIELDS = {
    "characterName": ("character", "name"),
    "coordinateType": ("character", "coordinateType"),
    "rendererName": ("renderer", "name"),
    "rendererPath": ("renderer", "path"),
    "rendererInstanceId": ("renderer", "instanceId"),
    "meshInstanceId": ("mesh", "instanceId"),
    "vertexCount": ("mesh", "vertexCount"),
}
COUNT_FIELDS = ("vertexWeightCount", "invalidPositiveIndexCount", "negativeWeightEntryCount", "zeroWeightVertexCount")


def _integer(value):
    return type(value) is int


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def audit_capture(doc, expected: dict | None = None) -> dict:
    """Audit one capture; missing evidence is INCOMPLETE, proven defects FAILED.

    ``expected`` accepts characterName, coordinateType, rendererName,
    rendererPath, rendererInstanceId, meshInstanceId, vertexCount. Unknown or
    malformed expected guards raise ValueError (caller configuration error).
    Capture defects are returned as structured issues, never auto-repaired.
    """
    expected = {} if expected is None else expected
    if not isinstance(expected, dict) or set(expected) - set(EXPECTED_FIELDS):
        raise ValueError("Unknown runtime skin expected identity fields")
    for key, value in expected.items():
        numeric = key in {"coordinateType", "rendererInstanceId", "meshInstanceId", "vertexCount"}
        if numeric:
            valid = _integer(value) and (value >= 0 if key == "coordinateType" else value > 0 if key == "vertexCount" else value != 0)
        else:
            valid = isinstance(value, str) and bool(value.strip())
        if not valid:
            raise ValueError("Invalid runtime skin expected guard: " + key)
    result = {"schema": RESULT_SCHEMA, "status": "INCOMPLETE_RUNTIME_SKIN_CAPTURE", "issues": [],
              "warnings": [], "identity": {}, "geometryIncluded": False,
              "inspectionMode": "INSUFFICIENT_CAPTURE", "cpuSkinningChecked": False,
              "visualProven": False, "weightTolerance": WEIGHT_TOLERANCE,
              "positiveNullBoneIndices": [], "positiveOutsideCharacterBoneIndices": [],
              "zeroWeightNullBoneIndices": [], "statsCrossChecked": False}

    def issue(code, message, *, incomplete=False, **details):
        result["issues"].append({"code": code, "message": message,
                                 "severity": "incomplete" if incomplete else "error", **details})

    def warn(code, message, **details):
        result["warnings"].append({"code": code, "message": message, **details})

    def finish():
        result["status"] = ("FAILED_RUNTIME_SKIN_BINDING" if any(i["severity"] == "error" for i in result["issues"])
            else "INCOMPLETE_RUNTIME_SKIN_CAPTURE" if result["issues"] else "PASS_RUNTIME_SKIN_BINDING_V001")
        return result

    if not isinstance(doc, dict) or doc.get("schema") != CAPTURE_SCHEMA:
        issue("INVALID_CAPTURE_SCHEMA", "Requires a KKLive renderer capture, not an inventory or inferred bone list")
        return finish()
    for key in ("frameStart", "frameEnd"):
        if key not in doc:
            issue("MISSING_FRAME", "Capture lacks " + key, incomplete=True)
        elif not _integer(doc[key]) or doc[key] < 0:
            issue("INVALID_FRAME", key + " must be a nonnegative integer")
    if all(_integer(doc.get(key)) for key in ("frameStart", "frameEnd")) and doc["frameStart"] != doc["frameEnd"]:
        issue("CROSS_FRAME_CAPTURE", "Renderer and skin data were not captured in one frame")
    if "captureMode" not in doc:
        issue("MISSING_CAPTURE_MODE", "Capture does not identify its read-only origin", incomplete=True)
    elif doc["captureMode"] != "READ_ONLY":
        issue("INVALID_CAPTURE_MODE", "Only READ_ONLY runtime captures are accepted")
    parts = {}
    for section in ("character", "renderer", "mesh"):
        raw = doc.get(section)
        parts[section] = raw if isinstance(raw, dict) else {}
        if not isinstance(raw, dict):
            issue("MISSING_IDENTITY", "Capture lacks " + section + " identity", incomplete=True)
    for key, (section, field) in EXPECTED_FIELDS.items():
        value = parts[section].get(field)
        result["identity"][key] = value
        if value is None:
            issue("MISSING_IDENTITY", "Missing " + section + "." + field, incomplete=True)
        elif key in {"coordinateType", "rendererInstanceId", "meshInstanceId", "vertexCount"}:
            if (not _integer(value) or (key == "coordinateType" and value < 0)
                    or (key == "vertexCount" and value <= 0)
                    or (key.endswith("InstanceId") and value == 0)):
                issue("INVALID_IDENTITY", "Invalid " + section + "." + field)
        elif not isinstance(value, str) or not value.strip():
            issue("INVALID_IDENTITY", "Invalid " + section + "." + field)
        if key in expected and value != expected[key]:
            issue("IDENTITY_GUARD_MISMATCH", key + " differs from the selected runtime target",
                  field=key, expected=expected[key], actual=value)
    vertex_count = parts["mesh"].get("vertexCount")
    if not _integer(vertex_count) or vertex_count <= 0:
        return finish()
    root = parts["renderer"].get("rootBone")
    if not isinstance(root, dict) or "isNull" not in root:
        issue("MISSING_ROOT_BONE_EVIDENCE", "Renderer rootBone was not captured", incomplete=True)
    elif root["isNull"] is True:
        issue("NULL_ROOT_BONE", "The actual renderer rootBone is null")
    elif (root["isNull"] is not False or not isinstance(root.get("path"), str) or not root["path"]
          or not _integer(root.get("instanceId")) or root["instanceId"] == 0):
        issue("INVALID_ROOT_BONE", "Non-null rootBone lacks a valid runtime identity")
    geometry = doc.get("geometryIncluded")
    if type(geometry) is not bool:
        issue("MISSING_GEOMETRY_MODE", "Capture must explicitly identify geometryIncluded", incomplete=True)
    else:
        result.update(geometryIncluded=geometry, inspectionMode="GEOMETRY_CROSS_CHECK" if geometry else "WEIGHT_STATS_ONLY")
    bones, binds = doc.get("bones"), doc.get("bindposes")
    if not isinstance(bones, list) or not bones:
        issue("MISSING_BONE_PALETTE", "Capture lacks a nonempty ordered bone palette", incomplete=True)
        return finish()
    result["boneCount"] = len(bones)
    if not isinstance(binds, list):
        issue("MISSING_BINDPOSES", "Capture lacks bindpose data", incomplete=True)
    elif len(binds) != len(bones):
        issue("BINDPOSE_COUNT_MISMATCH", "bindposes and bones counts differ")
    elif any(not isinstance(row, list) or len(row) != 16 or not all(_finite(x) for x in row) for row in binds):
        issue("INVALID_BINDPOSES", "Every bindpose must contain 16 finite numbers")
    stats = doc.get("weightStats")
    if not isinstance(stats, dict):
        stats = {}
        issue("MISSING_WEIGHT_STATS", "Capture lacks complete weight statistics", incomplete=True)
    stats_valid = True
    for key in COUNT_FIELDS + ("maxAbsoluteWeightSumError",):
        value = stats.get(key)
        if value is None:
            issue("MISSING_WEIGHT_STAT", "Missing weightStats." + key, incomplete=True)
            stats_valid = False
        elif not (_integer(value) if key in COUNT_FIELDS else _finite(value)) or value < 0:
            issue("INVALID_WEIGHT_STAT", "Invalid weightStats." + key)
            stats_valid = False
    if stats_valid:
        if stats["vertexWeightCount"] != vertex_count:
            issue("WEIGHT_VERTEX_COUNT_MISMATCH", "Mesh vertex count differs from weight count")
        for key, code in (("invalidPositiveIndexCount", "INVALID_POSITIVE_BONE_INDEX"),
                          ("negativeWeightEntryCount", "NEGATIVE_WEIGHT"), ("zeroWeightVertexCount", "UNWEIGHTED_VERTEX")):
            if stats[key]:
                issue(code, "Runtime weightStats reports " + key, count=stats[key])
        if stats["maxAbsoluteWeightSumError"] > WEIGHT_TOLERANCE:
            issue("NON_NORMALIZED_WEIGHTS", "Vertex weight sum error exceeds 0.001", maximum=stats["maxAbsoluteWeightSumError"])
    palette_stats_valid = True
    for index, bone in enumerate(bones):
        if not isinstance(bone, dict):
            issue("INVALID_BONE_ROW", "Bone palette row is not an object", boneIndex=index)
            palette_stats_valid = False
            continue
        if not _integer(bone.get("index")) or bone["index"] != index:
            issue("UNORDERED_BONE_PALETTE", "Bone row index differs from its array position", boneIndex=index)
        for field in ("isNull", "insideCharacter"):
            if field not in bone:
                issue("MISSING_BONE_STATE", "Missing bone." + field, incomplete=True, boneIndex=index)
            elif type(bone[field]) is not bool:
                issue("INVALID_BONE_STATE", "Invalid bone." + field, boneIndex=index)
        count, weight_sum = bone.get("positiveVertexCount"), bone.get("weightSum")
        if count is None or weight_sum is None:
            issue("MISSING_BONE_WEIGHT_STATS", "Bone lacks per-palette influence statistics", incomplete=True, boneIndex=index)
            palette_stats_valid = False
        elif not _integer(count) or not 0 <= count <= vertex_count or not _finite(weight_sum) or weight_sum < 0:
            issue("INVALID_BONE_WEIGHT_STATS", "Invalid per-palette influence statistics", boneIndex=index)
            palette_stats_valid = False
        elif (count == 0) != (weight_sum == 0) or weight_sum > count * (1 + WEIGHT_TOLERANCE) + 1e-6:
            issue("INCONSISTENT_BONE_WEIGHT_STATS", "Bone weightSum contradicts positiveVertexCount", boneIndex=index)
        if bone.get("isNull") is False:
            if not isinstance(bone.get("path"), str) or not bone["path"] or not _integer(bone.get("instanceId")) or bone["instanceId"] == 0:
                issue("INVALID_BONE_IDENTITY", "Non-null bone lacks actual runtime path/instanceId", boneIndex=index)
        if _integer(count) and count > 0:
            if bone.get("isNull") is True:
                result["positiveNullBoneIndices"].append(index)
                issue("POSITIVE_WEIGHT_NULL_BONE", "Positive weights reference a null renderer palette entry", boneIndex=index, positiveVertexCount=count)
            elif bone.get("insideCharacter") is False:
                result["positiveOutsideCharacterBoneIndices"].append(index)
                issue("POSITIVE_WEIGHT_OUTSIDE_CHARACTER", "Positive weights reference a bone outside the selected character", boneIndex=index)
        elif count == 0 and bone.get("isNull") is True:
            result["zeroWeightNullBoneIndices"].append(index)
            warn("UNUSED_NULL_PALETTE_ENTRY", "Null palette entry has no positive influence", boneIndex=index)
    if geometry is False and palette_stats_valid and stats_valid:
        sums = sum(b["weightSum"] for b in bones)
        if abs(sums - vertex_count) > vertex_count * WEIGHT_TOLERANCE + 1e-6:
            issue("INCONSISTENT_TOTAL_WEIGHT_STATS", "Per-bone weight sums contradict normalized vertex totals")
        counts = sum(b["positiveVertexCount"] for b in bones)
        if not vertex_count - stats["zeroWeightVertexCount"] <= counts <= 4 * vertex_count:
            issue("INCONSISTENT_TOTAL_INFLUENCE_COUNTS", "Per-bone influence counts contradict vertex totals")
        if any(doc.get(key) is not None for key in ("vertices", "boneIndices", "boneWeights")):
            issue("GEOMETRY_MODE_MISMATCH", "geometryIncluded=false capture unexpectedly contains geometry arrays")
    if geometry is not True:
        return finish()
    arrays = {}
    for key, width in (("vertices", 3), ("boneIndices", 4), ("boneWeights", 4)):
        rows = doc.get(key)
        if rows is None:
            issue("MISSING_GEOMETRY_ARRAY", "Missing " + key, incomplete=True)
        elif not isinstance(rows, list) or len(rows) != vertex_count or any(not isinstance(r, list) or len(r) != width for r in rows):
            issue("INVALID_GEOMETRY_SHAPE", key + " has the wrong vertex/column count")
        elif key != "boneIndices" and any(not _finite(value) for row in rows for value in row):
            issue("NONFINITE_GEOMETRY", key + " contains non-finite or nonnumeric values")
        else:
            arrays[key] = rows
    if len(arrays) != 3:
        return finish()
    computed = dict.fromkeys(COUNT_FIELDS, 0)
    computed.update(vertexWeightCount=vertex_count, maxAbsoluteWeightSumError=0.0)
    counts, sums, invalid_examples = [0] * len(bones), [0.0] * len(bones), []
    unused_invalid = 0
    for vertex, (indices, weights) in enumerate(zip(arrays["boneIndices"], arrays["boneWeights"])):
        total, seen = sum(weights), set()
        computed["maxAbsoluteWeightSumError"] = max(computed["maxAbsoluteWeightSumError"], abs(total - 1))
        computed["zeroWeightVertexCount"] += total <= 0
        for lane, (index, weight) in enumerate(zip(indices, weights)):
            computed["negativeWeightEntryCount"] += weight < 0
            valid_index = _integer(index) and 0 <= index < len(bones)
            if weight <= 0:
                unused_invalid += not valid_index
                continue
            if not valid_index:
                computed["invalidPositiveIndexCount"] += 1
                if len(invalid_examples) < 8:
                    invalid_examples.append({"vertexIndex": vertex, "lane": lane})
                continue
            sums[index] += weight
            seen.add(index)
        for index in seen:
            counts[index] += 1
    result["computedWeightStats"] = computed
    if unused_invalid:
        warn("UNUSED_INVALID_INDEX", "Invalid indices occur only in nonpositive lanes and do not establish a positive binding error", count=unused_invalid)
    for key, code in (("invalidPositiveIndexCount", "INVALID_POSITIVE_BONE_INDEX"),
                      ("negativeWeightEntryCount", "NEGATIVE_WEIGHT"), ("zeroWeightVertexCount", "UNWEIGHTED_VERTEX")):
        if computed[key]:
            issue(code, "Actual weight arrays contain " + key, count=computed[key], examples=invalid_examples if key == "invalidPositiveIndexCount" else [])
    if computed["maxAbsoluteWeightSumError"] > WEIGHT_TOLERANCE:
        issue("NON_NORMALIZED_WEIGHTS", "Actual vertex weights do not sum to one within 0.001", maximum=computed["maxAbsoluteWeightSumError"])
    if stats_valid:
        for key, value in computed.items():
            equal = value == stats[key] if key in COUNT_FIELDS else math.isclose(value, stats[key], rel_tol=1e-6, abs_tol=1e-6)
            if not equal:
                issue("WEIGHT_STATS_MISMATCH", "Captured summary differs from actual arrays: " + key, field=key)
    for index, bone in enumerate(bones):
        if not isinstance(bone, dict):
            continue
        if counts[index] > 0:
            if bone.get("isNull") is True and index not in result["positiveNullBoneIndices"]:
                result["positiveNullBoneIndices"].append(index)
                issue("POSITIVE_WEIGHT_NULL_BONE", "Actual positive array weights reference null bone", boneIndex=index)
            elif bone.get("isNull") is False and bone.get("insideCharacter") is False and index not in result["positiveOutsideCharacterBoneIndices"]:
                result["positiveOutsideCharacterBoneIndices"].append(index)
                issue("POSITIVE_WEIGHT_OUTSIDE_CHARACTER", "Actual positive array weights reference a foreign bone", boneIndex=index)
        if palette_stats_valid and (counts[index] != bone["positiveVertexCount"]
                or not math.isclose(sums[index], bone["weightSum"], rel_tol=1e-6, abs_tol=1e-6)):
            issue("BONE_WEIGHT_STATS_MISMATCH", "Per-bone statistics differ from actual arrays", boneIndex=index)
    result["statsCrossChecked"] = stats_valid and palette_stats_valid
    return finish()
