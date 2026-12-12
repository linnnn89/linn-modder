"""Offline replay tests: no controller transport or game writes are permitted."""
import copy
import importlib.util
from pathlib import Path

import pytest


TOOL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = TOOL_ROOT.parents[1]
SPEC = importlib.util.spec_from_file_location("replay_v001", TOOL_ROOT / "replay_v001.py")
replay = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(replay)
PARAMETERS = PROJECT_ROOT / "artifacts/sakuraba-ema-koikatu-port/25-game-material-params-20260905-v001/material-parameters-v001.json"
CONVERSION = PROJECT_ROOT / "artifacts/sakuraba-ema-koikatu-port/28-maintex-pskk-me-20260905-v001/conversion/conversion-manifest-v001.json"
INVENTORY = Path("<KK_GAME_ROOT>/UserData/KKChara/me-wearable-controller-v001/responses/codex-inventory-1788612364232082800.json")


@pytest.fixture(autouse=True)
def forbid_game_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline test attempted to create game controller transport")
    monkeypatch.setattr(replay.core, "FileControllerTransport", forbidden)


@pytest.fixture
def inputs():
    return replay.read(PARAMETERS), replay.read(CONVERSION), replay.read(INVENTORY)


def make(inputs):
    return replay.make_recipe(*inputs, "chaF_001", "ema_")


def test_actual_inputs_have_12_steps_15_bindings_and_12_operations(inputs):
    before = copy.deepcopy(inputs)
    recipe = make(inputs)
    assert len(recipe["steps"]) == 12
    assert sum(step["bindings"] for step in recipe["steps"]) == 15
    assert len({step["textureId"] for step in recipe["steps"]}) == 6
    operations = replay.operations(recipe, inputs[2])
    assert len(operations) == 12
    assert {action for _, action, _ in operations} == {"set-texture"}
    assert inputs == before
    assert not recipe["cardSaved"] and not recipe["zipmodChanged"]


def test_duplicate_character_name_is_rejected(inputs):
    duplicate = copy.deepcopy(inputs[2]["characters"][0])
    duplicate["characterId"] = "another-character"
    inputs[2]["characters"].append(duplicate)
    with pytest.raises(ValueError, match="exactly one loaded character"):
        make(inputs)


def test_conversion_source_sha_mismatch_is_rejected(inputs):
    inputs[1]["textures"]["Clothes01"]["sourceSha256"] = "0" * 64
    with pytest.raises(ValueError, match="does not match material source"):
        make(inputs)


def test_missing_material_is_rejected(inputs):
    part = next(obj for obj in inputs[2]["characters"][0]["objects"]
                if obj["objectType"] == "Clothing" and obj["slot"] == 0)
    part["materials"].pop()
    with pytest.raises(ValueError, match="material layout differs"):
        make(inputs)


def mark_applied(recipe, inventory):
    for step in recipe["steps"]:
        record = replay.core._find_target(inventory, step["signature"], "material")
        prop = replay.texture_property(record["target"])
        image = recipe["textures"][step["textureId"]]
        prop.update(textureOverridePresent=True, textureOverrideSha256=image["sha256"],
                    textureWidth=image["width"], textureHeight=image["height"])


def test_existing_correct_hash_and_uv_skip_all_operations(inputs):
    recipe = make(inputs)
    mark_applied(recipe, inputs[2])
    assert replay.operations(recipe, inputs[2]) == []
    assert len(replay.verify(recipe, inputs[2])) == 12


def test_different_uv_produces_only_required_scale_offset_operations(inputs):
    recipe = make(inputs)
    mark_applied(recipe, inputs[2])
    first = recipe["steps"][0]
    record = replay.core._find_target(inputs[2], first["signature"], "material")
    prop = replay.texture_property(record["target"])
    prop.update(scale="2,1", offset="0.1,0.2")
    operations = replay.operations(recipe, inputs[2])
    assert [(action, payload) for _, action, payload in operations] == [
        ("set-texture-scale", {"vectorX": 1.0, "vectorY": 1.0}),
        ("set-texture-offset", {"vectorX": 0.0, "vectorY": 0.0}),
    ]
    assert all(step == first for step, _, _ in operations)


def staging_fixture(tmp_path):
    source = tmp_path / "converted.png"
    source.write_bytes(b"test-content-sha-not-a-runtime-image")
    return {"steps": [{"textureId": "Main"}],
            "textures": {"Main": {"convertedPath": str(source), "sha256": replay.sha(source)}}}


def test_changed_cached_sha_file_is_rejected_without_overwrite(tmp_path):
    recipe = staging_fixture(tmp_path)
    controller = tmp_path / "offline-controller"
    staged = replay.stage_textures(recipe, controller)
    cached = Path(staged["Main"])
    cached.write_bytes(b"changed-cache")
    with pytest.raises(ValueError, match="Staged texture hash mismatch"):
        replay.stage_textures(recipe, controller)
    assert cached.read_bytes() == b"changed-cache"


def test_changed_converted_source_is_rejected(tmp_path):
    recipe = staging_fixture(tmp_path)
    Path(recipe["textures"]["Main"]["convertedPath"]).write_bytes(b"changed-source")
    with pytest.raises(ValueError, match="Converted file hash changed"):
        replay.stage_textures(recipe, tmp_path / "offline-controller")


def test_valid_existing_staged_file_is_reused(tmp_path):
    recipe = staging_fixture(tmp_path)
    controller = tmp_path / "offline-controller"
    staged = replay.stage_textures(recipe, controller)
    cached = Path(staged["Main"])
    before = cached.stat().st_mtime_ns
    assert replay.stage_textures(recipe, controller) == staged
    assert cached.stat().st_mtime_ns == before
