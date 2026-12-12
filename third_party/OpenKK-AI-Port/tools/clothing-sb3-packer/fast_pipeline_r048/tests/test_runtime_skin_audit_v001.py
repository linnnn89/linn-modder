"""No game commands: synthetic defects plus an immutable historical KKLive capture."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("runtime_skin_audit", ROOT / "fast_pipeline_v001/runtime_skin_audit_v001.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
GOOD_SOCKS_CAPTURE = Path("<KK_GAME_ROOT>/UserData/KKChara/live/rig/captures/cf87f315-4118-415b-b20b-ace5043e17cf.json")
PASS = "PASS_RUNTIME_SKIN_BINDING_V001"
FAILED = "FAILED_RUNTIME_SKIN_BINDING"
INCOMPLETE = "INCOMPLETE_RUNTIME_SKIN_CAPTURE"


@pytest.fixture
def capture():
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    return {"schema": audit.CAPTURE_SCHEMA, "frameStart": 12, "frameEnd": 12,
        "captureMode": "READ_ONLY", "geometryIncluded": True,
        "character": {"name": "character[chosen]", "coordinateType": 0, "instanceId": -1, "path": "character[0]"},
        "renderer": {"name": "pants", "path": "character[0]/clothing[2]/pants[0]", "instanceId": -20,
                     "rootBone": {"isNull": False, "path": "character[0]/hips[0]", "instanceId": -3}},
        "mesh": {"name": "mesh", "instanceId": -30, "vertexCount": 2},
        "bones": [
            {"index": 0, "isNull": False, "path": "character[0]/hinge[0]", "instanceId": -4,
             "name": "NotAKoikatuPrefix_A", "insideCharacter": True, "positiveVertexCount": 1, "weightSum": 1.0},
            {"index": 1, "isNull": False, "path": "character[0]/hinge[1]", "instanceId": -5,
             "name": "NotAKoikatuPrefix_B", "insideCharacter": True, "positiveVertexCount": 1, "weightSum": 1.0},
            {"index": 2, "isNull": True, "path": None, "instanceId": 0, "name": None,
             "insideCharacter": False, "positiveVertexCount": 0, "weightSum": 0.0}],
        "bindposes": [identity[:] for _ in range(3)],
        "weightStats": {"vertexWeightCount": 2, "invalidPositiveIndexCount": 0, "negativeWeightEntryCount": 0,
                        "zeroWeightVertexCount": 0, "maxAbsoluteWeightSumError": 0.0},
        "vertices": [[0, 0, 0], [0, 1, 0]], "boneIndices": [[0, 0, 0, 0], [1, 0, 0, 0]],
        "boneWeights": [[1, 0, 0, 0], [1, 0, 0, 0]]}


def stats_only(capture):
    capture["geometryIncluded"] = False
    for key in ("vertices", "boneIndices", "boneWeights"):
        capture[key] = None
    return capture


def codes(result):
    return {row["code"] for row in result["issues"]}


def test_synthetic_valid_capture_uses_actual_palette_not_names(capture):
    before = copy.deepcopy(capture)
    result = audit.audit_capture(capture)
    assert result["status"] == PASS and result["statsCrossChecked"]
    assert result["zeroWeightNullBoneIndices"] == [2]
    assert result["warnings"][0]["code"] == "UNUSED_NULL_PALETTE_ENTRY"
    assert not result["cpuSkinningChecked"] and not result["visualProven"]
    assert capture == before


@pytest.mark.parametrize("geometry", [True, False])
def test_real_accepted_socks_capture_has_twelve_resolved_bones(geometry):
    capture = json.loads(GOOD_SOCKS_CAPTURE.read_text(encoding="utf-8-sig"))
    if not geometry:
        stats_only(capture)
    result = audit.audit_capture(capture, {"characterName": "chaF_001", "coordinateType": 0,
        "rendererName": "ema_socks_normal_v001", "rendererPath": capture["renderer"]["path"],
        "rendererInstanceId": -397150, "meshInstanceId": 882714, "vertexCount": 41172})
    assert result["status"] == PASS, result
    assert result["boneCount"] == 12 and result["positiveNullBoneIndices"] == []
    assert result["statsCrossChecked"] is geometry
    assert result["inspectionMode"] == ("GEOMETRY_CROSS_CHECK" if geometry else "WEIGHT_STATS_ONLY")


@pytest.mark.parametrize("schema", [None, "kkchara.live-rig-inventory.v1", "body-native-snapshot.v1"])
def test_inventory_or_guessed_bone_list_is_not_a_renderer_capture(capture, schema):
    capture["schema"] = schema
    assert audit.audit_capture(capture)["status"] == FAILED


@pytest.mark.parametrize("field,value", [("characterName", "other"), ("coordinateType", 1),
    ("rendererName", "other"), ("rendererPath", "other[0]/mesh[0]"),
    ("rendererInstanceId", -999), ("meshInstanceId", -999), ("vertexCount", 3)])
def test_each_fresh_target_guard_is_enforced(capture, field, value):
    result = audit.audit_capture(capture, {field: value})
    assert result["status"] == FAILED and "IDENTITY_GUARD_MISMATCH" in codes(result)


@pytest.mark.parametrize("expected", [{"guessedBoneName": "x"}, {"vertexCount": True}, {"meshInstanceId": 0},
    {"characterName": " "}, {"coordinateType": -1}, [], {"rendererPath": None}])
def test_invalid_expected_configuration_is_a_caller_error(capture, expected):
    with pytest.raises(ValueError):
        audit.audit_capture(capture, expected)


@pytest.mark.parametrize("field", ["frameStart", "frameEnd", "captureMode", "geometryIncluded"])
def test_missing_capture_header_cannot_pass(capture, field):
    del capture[field]
    assert audit.audit_capture(capture)["status"] == INCOMPLETE


def test_different_frames_fail(capture):
    capture["frameEnd"] += 1
    assert "CROSS_FRAME_CAPTURE" in codes(audit.audit_capture(capture))


@pytest.mark.parametrize("section,field", [("character", "name"), ("character", "coordinateType"),
    ("renderer", "path"), ("renderer", "instanceId"), ("mesh", "instanceId"), ("mesh", "vertexCount")])
def test_missing_target_identity_is_incomplete(capture, section, field):
    del capture[section][field]
    assert audit.audit_capture(capture)["status"] == INCOMPLETE


@pytest.mark.parametrize("root,expected_status", [(None, INCOMPLETE), ({"isNull": True}, FAILED),
    ({"isNull": False, "path": "bone", "instanceId": 0}, FAILED)])
def test_missing_or_null_renderer_root_is_rejected(capture, root, expected_status):
    capture["renderer"]["rootBone"] = root
    assert audit.audit_capture(capture)["status"] == expected_status


@pytest.mark.parametrize("geometry", [True, False])
def test_actual_positive_null_bone_rejected_even_with_blendshapes_and_nonfour_skin_quality(capture, geometry):
    capture["bones"][0].update(isNull=True, insideCharacter=False, path=None, instanceId=0)
    capture["renderer"].update(blendShapeWeights=[100], quality=1, qualityBlendWeights=1)
    if not geometry:
        stats_only(capture)
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and result["positiveNullBoneIndices"] == [0]
    assert "POSITIVE_WEIGHT_NULL_BONE" in codes(result)


@pytest.mark.parametrize("geometry", [True, False])
def test_foreign_character_bone_with_positive_weight_is_rejected(capture, geometry):
    capture["bones"][1]["insideCharacter"] = False
    if not geometry:
        stats_only(capture)
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and result["positiveOutsideCharacterBoneIndices"] == [1]


def test_geometry_crosscheck_catches_false_zero_summary_for_null_bone(capture):
    capture["bones"][0].update(isNull=True, insideCharacter=False, positiveVertexCount=0, weightSum=0)
    result = audit.audit_capture(capture)
    assert "POSITIVE_WEIGHT_NULL_BONE" in codes(result) and "BONE_WEIGHT_STATS_MISMATCH" in codes(result)


@pytest.mark.parametrize("index", [-1, 999, 0.5, True, "0"])
def test_illegal_positive_palette_indices_fail(capture, index):
    capture["boneIndices"][0][0] = index
    assert "INVALID_POSITIVE_BONE_INDEX" in codes(audit.audit_capture(capture))


def test_illegal_unused_palette_index_is_warning_not_positive_bone_failure(capture):
    capture["boneIndices"][0][3] = 999
    result = audit.audit_capture(capture)
    assert result["status"] == PASS
    assert "UNUSED_INVALID_INDEX" in {r["code"] for r in result["warnings"]}


def test_repeated_positive_lanes_count_one_vertex_per_bone(capture):
    capture["boneWeights"][0] = [0.4, 0.6, 0, 0]
    assert audit.audit_capture(capture)["status"] == PASS


@pytest.mark.parametrize("weights,code", [([1.1, -0.1, 0, 0], "NEGATIVE_WEIGHT"),
    ([0, 0, 0, 0], "UNWEIGHTED_VERTEX"), ([0.998, 0, 0, 0], "NON_NORMALIZED_WEIGHTS")])
def test_actual_bad_weights_are_rejected_despite_clean_summary(capture, weights, code):
    capture["boneWeights"][0] = weights
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and code in codes(result)


@pytest.mark.parametrize("geometry", [True, False])
def test_weight_tolerance_is_one_thousandth(capture, geometry):
    capture["boneWeights"][0][0] = 0.9995
    capture["bones"][0]["weightSum"] = 0.9995
    capture["weightStats"]["maxAbsoluteWeightSumError"] = 0.0005
    if not geometry:
        stats_only(capture)
    assert audit.audit_capture(capture)["status"] == PASS


@pytest.mark.parametrize("mutate,code", [
    (lambda c: c["bones"][1].update(index=0), "UNORDERED_BONE_PALETTE"),
    (lambda c: c["bindposes"].pop(), "BINDPOSE_COUNT_MISMATCH"),
    (lambda c: c["bindposes"][0].__setitem__(0, float("nan")), "INVALID_BINDPOSES"),
    (lambda c: c["boneWeights"][0].__setitem__(0, float("inf")), "NONFINITE_GEOMETRY"),
    (lambda c: c["weightStats"].update(vertexWeightCount=1), "WEIGHT_VERTEX_COUNT_MISMATCH"),
    (lambda c: c["bones"][0].update(positiveVertexCount=2), "BONE_WEIGHT_STATS_MISMATCH"),
    (lambda c: c["bones"][0].update(weightSum=0.5), "BONE_WEIGHT_STATS_MISMATCH")])
def test_array_palette_and_summary_inconsistencies_fail(capture, mutate, code):
    mutate(capture)
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and code in codes(result)


@pytest.mark.parametrize("field", list(audit.COUNT_FIELDS) + ["maxAbsoluteWeightSumError"])
def test_fast_capture_requires_all_weight_stats(capture, field):
    stats_only(capture)
    del capture["weightStats"][field]
    assert audit.audit_capture(capture)["status"] == INCOMPLETE


@pytest.mark.parametrize("field", ["isNull", "insideCharacter", "positiveVertexCount", "weightSum"])
def test_fast_capture_requires_all_bone_binding_stats(capture, field):
    stats_only(capture)
    del capture["bones"][0][field]
    assert audit.audit_capture(capture)["status"] == INCOMPLETE


def test_fast_capture_rejects_summary_zero_totals(capture):
    stats_only(capture)
    for bone in capture["bones"]:
        bone.update(positiveVertexCount=0, weightSum=0)
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and "INCONSISTENT_TOTAL_WEIGHT_STATS" in codes(result)


@pytest.mark.parametrize("field", ["vertices", "boneIndices", "boneWeights"])
def test_geometry_true_missing_arrays_cannot_pass(capture, field):
    del capture[field]
    assert audit.audit_capture(capture)["status"] == INCOMPLETE


def test_geometry_false_with_arrays_is_inconsistent(capture):
    capture["geometryIncluded"] = False
    assert "GEOMETRY_MODE_MISMATCH" in codes(audit.audit_capture(capture))


def test_confirmed_error_takes_priority_over_missing_evidence(capture):
    stats_only(capture)
    del capture["weightStats"]
    capture["bones"][0].update(isNull=True, insideCharacter=False)
    result = audit.audit_capture(capture)
    assert result["status"] == FAILED and "MISSING_WEIGHT_STATS" in codes(result)
