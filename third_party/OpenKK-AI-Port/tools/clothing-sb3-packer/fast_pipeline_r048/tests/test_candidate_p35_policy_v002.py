import copy
import importlib.util
from pathlib import Path
import pytest

from fast_pipeline_v001.runtime_candidate_p35_v002 import validate_state_mapping, require_p4_policy


def producer_onoff_fixture(policy="REUSE_NORMAL_VERTEX_MAP"):
    path = Path(__file__).resolve().parents[2] / "KKCharaP35RuntimeCandidateV002/candidate_contract.py"
    spec = importlib.util.spec_from_file_location("onoff_producer_contract", path)
    producer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(producer)
    skin = {"orderedPaletteFullPaths": ["root/native", "root/aux"],
            "topologyFingerprint": "N", "positiveWeightFingerprint": "W"}
    state = {key: {"path": key, "sha256": "A" * 64}
             for key in ("fbx", "preparedSkin", "technicalEvidence", "source")}
    row = {"statePolicy": "ON_OFF_ONLY", "halfWeightPolicy": policy,
           "normal": state, "half": {**copy.deepcopy(state), "reusedNormal": True}}
    return row, producer.state_map(skin, skin, row), skin, copy.deepcopy(skin)


@pytest.mark.parametrize("policy", ["REUSE_NORMAL_VERTEX_MAP", "EXPLICIT_INDEPENDENT_HALF"])
def test_real_v2_producer_onoff_map_is_consumable(policy):
    row, mapping, a, b = producer_onoff_fixture(policy)
    validate_state_mapping(row, mapping, a, b)
    require_p4_policy(row, half_weight_policy=policy, supported_states=["normal"])


@pytest.mark.parametrize("field", ["schema", "statePolicy", "requiredP4Policy", "onOffOnly",
                                  "normalAliasIdentityVerified", "halfSourceRead", "halfSourceExported",
                                  "halfWeightPolicy", "halfToNormalPaletteIndices", "halfBoneFullPaths",
                                  "normalTopologyFingerprint", "halfTopologyFingerprint"])
def test_v2_onoff_rejects_corrupt_map(field):
    row, mapping, a, b = producer_onoff_fixture()
    mapping[field] = "wrong"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, b)


@pytest.mark.parametrize("key", ["fbx", "preparedSkin", "technicalEvidence", "source"])
def test_v2_onoff_rejects_independent_half_payload(key):
    row, mapping, a, b = producer_onoff_fixture()
    row["half"][key]["sha256"] = "wrong"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, b)


def test_v2_onoff_cannot_bypass_skin_or_slot_identity():
    row, mapping, a, b = producer_onoff_fixture()
    b["positiveWeightFingerprint"] = "wrong"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, b)
    row["statePolicy"] = "NORMAL_AND_HALF"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, a)


def fixture():
    row = {"halfWeightPolicy": "REUSE_NORMAL_VERTEX_MAP"}
    mapping = {"schema": "kkchara.p35-candidate-state-map.v2", **row,
               "requiredP4Policy": "REUSE_NORMAL_VERTEX_MAP",
               "normalTopologyFingerprint": "N", "halfTopologyFingerprint": "H"}
    return row, mapping, {"orderedPaletteFullPaths": ["root/new"], "topologyFingerprint": "N"}, {
        "orderedPaletteFullPaths": ["root/old"], "topologyFingerprint": "H"}


def test_explicit_reuse_preserves_different_source_palettes_without_fake_mapping():
    validate_state_mapping(*fixture())


@pytest.mark.parametrize("field", ["schema", "requiredP4Policy", "normalTopologyFingerprint", "halfTopologyFingerprint"])
def test_reuse_requires_all_proof_fields(field):
    row, mapping, a, b = fixture()
    mapping[field] = "wrong"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, b)


def test_legacy_independent_half_still_requires_actual_subset():
    _, _, a, b = fixture()
    with pytest.raises(ValueError):
        validate_state_mapping({}, {"halfToNormalPaletteIndices": [0]}, a, b)


def test_reuse_rejects_fake_palette_map_and_implicit_row():
    row, mapping, a, b = fixture()
    with pytest.raises(ValueError):
        validate_state_mapping({}, mapping, a, b)
    mapping["halfToNormalPaletteIndices"] = [0]
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, a, b)


@pytest.mark.parametrize("policy,legacy", [("EXPLICIT_INDEPENDENT_HALF", False), ("REUSE_NORMAL_VERTEX_MAP", True)])
def test_v2_cannot_bypass_p4_vertex_proof(policy, legacy):
    with pytest.raises(ValueError):
        require_p4_policy(fixture()[0], half_weight_policy=policy,
                          supported_states=["normal", "half"], legacy=legacy)


def test_onoff_must_not_create_half():
    with pytest.raises(ValueError):
        require_p4_policy({"statePolicy": "ON_OFF_ONLY"}, half_weight_policy="REUSE_NORMAL_VERTEX_MAP",
                          supported_states=["normal", "half"])


def test_onoff_alias_must_reuse_normal_bytes():
    state = {"fbx": {"sha256": "A"}, "preparedSkin": {"sha256": "B"}}
    row = {"statePolicy": "ON_OFF_ONLY", "normal": state,
           "half": {**copy.deepcopy(state), "reusedNormal": True}}
    mapping = {"halfToNormalPaletteIndices": [0]}
    skin = {"orderedPaletteFullPaths": ["root/native"]}
    validate_state_mapping(row, mapping, skin, skin)
    row["half"]["fbx"]["sha256"] = "wrong"
    with pytest.raises(ValueError):
        validate_state_mapping(row, mapping, skin, skin)
