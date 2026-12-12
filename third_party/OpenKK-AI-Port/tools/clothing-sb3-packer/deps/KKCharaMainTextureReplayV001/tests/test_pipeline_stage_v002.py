"""Offline V002 integration: snapshots are read-only, all game/converter I/O blocked."""
import copy
import importlib.util
from pathlib import Path

import pytest


TOOL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = TOOL_ROOT.parents[1]
SPEC = importlib.util.spec_from_file_location("tested_material_stage_v002", TOOL_ROOT / "pipeline_stage_v002.py")
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)
SNAPSHOT_ROOT = PROJECT_ROOT / "artifacts/sakuraba-ema-koikatu-port/32-me-nontexture-restore-20260905-v001"
TEXTURE_ROOT = PROJECT_ROOT / ("toolchain/KKCharaP3ToZipmodFastPipelineV001/qualification/runtime/"
    "ema-intake-v001/all-clothes-me-20260905-v001/run-20260905-141334-597903/post-material")
PARAMETERS = PROJECT_ROOT / ("artifacts/sakuraba-ema-koikatu-port/"
    "28-clothing-p3-socks-physical-fusion-20260905-v001/material-parameters-single-socks-v002.json")
HOT_DEPLOYMENT = {"deployed": True, "reloadReported": True, "reload": {
    "status": "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION",
    "refreshedCharacters": 1, "failed": 0, "refreshFailures": 0, "restoreWarnings": []}}


@pytest.fixture(autouse=True)
def prohibit_actual_game_and_conversion(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline material test attempted real controller or LUT conversion")
    monkeypatch.setattr(stage.legacy.conversion, "convert_material_parameters", forbidden)
    monkeypatch.setattr(stage.replay, "Session", forbidden)
    monkeypatch.setattr(stage.replay.core, "FileControllerTransport", forbidden)
    monkeypatch.setattr(stage.appearance, "Session", forbidden)
    monkeypatch.setattr(stage.appearance.replay, "Session", forbidden)
    monkeypatch.setattr(stage.appearance.core, "FileControllerTransport", forbidden)


@pytest.fixture
def inventory():
    return stage.replay.read(SNAPSHOT_ROOT / "apply-after-inventory.json")


@pytest.fixture
def accepted(inventory):
    scope = stage.replay.read(TEXTURE_ROOT / "apply/recipe.json")
    return stage.appearance.capture_profile(inventory, scope, "User accepted stage 32 appearance; offline test fixture")


@pytest.fixture
def profile(tmp_path, accepted):
    game = tmp_path / "empty-game"
    game.mkdir()
    path = tmp_path / "accepted-appearance.json"
    stage.replay.write(path, accepted)
    return {"deployment": {"gameRoot": str(game)}, "postMaterial": {
        "enabled": True, "character": "chaF_001", "rendererPrefix": "ema_",
        "applyInGame": True, "authorization": "Only this clothing material scope is authorized",
        "appearanceProfile": stage.legacy.conversion.pin(path), "textureReplay": False}}


def with_textures(profile):
    profile["postMaterial"].update(textureReplay=True,
        materialParameters=stage.legacy.conversion.pin(PARAMETERS),
        conversionManifest=stage.legacy.conversion.pin(TEXTURE_ROOT / "conversion/conversion-manifest-v001.json"))
    return profile


def repin_appearance(profile, mutate):
    pin = profile["postMaterial"]["appearanceProfile"]
    doc = stage.replay.read(pin["path"])
    mutate(doc)
    stage.replay.write(pin["path"], doc)
    profile["postMaterial"]["appearanceProfile"] = stage.legacy.conversion.pin(Path(pin["path"]))


def fake_runtime(monkeypatch, inventory, *, noop=False, texture_mutations=0, fail_phase=None):
    """Mock only I/O and phase implementations, preserving real profile/preflight guards."""
    events = []

    class FakeSession:
        def __init__(self, root, output):
            assert "empty-game" in Path(root).parts
            self.output = Path(output)
        def call(self, action, *args, **kwargs):
            assert action == "inventory", "The integration mock must never mutate runtime"
            events.append("inventory")
            return copy.deepcopy(inventory)

    def fake_appearance(doc, session, before=None, *, phase, ensure_overrides=False):
        events.append(phase)
        rows = ([{"kind": "Shader"}] if phase == "shader" else [{"kind": "Float"}, {"kind": "Color"}])
        receipt = {"operations": [] if noop else rows, "skippedCount": 11 if noop else 0,
                   "phase": phase, "ensureOverrides": ensure_overrides}
        if phase == fail_phase:
            receipt.update(status="PARTIAL_APPLY_FAILED_NO_AUTOMATIC_RETRY", operations=rows[:1])
            stage.replay.write(session.output / (phase + "-receipt.json"), receipt)
            raise RuntimeError("simulated " + phase + " phase failed after a write")
        return receipt

    def fake_texture(profile, prepared, deployment, run_root, *, explicit_runtime=False, defer=False):
        assert explicit_runtime and not defer
        events.append("maintex")
        output = Path(run_root) / "post-material/apply"
        output.mkdir(parents=True)
        stage.replay.write(output / "recipe.json", stage.replay.read(TEXTURE_ROOT / "apply/recipe.json"))
        if fail_phase == "maintex":
            stage.replay.write(output / "receipt.json", {"status": "FAILED", "transactions": ["partial-maintex"]})
            raise RuntimeError("simulated maintex phase failed after a write")
        return {"status": "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW", "materialTargets": 11,
                "bindings": 14, "mutations": texture_mutations, "runtimeApplied": True}

    monkeypatch.setattr(stage.replay, "Session", FakeSession)
    monkeypatch.setattr(stage.appearance, "apply_profile", fake_appearance)
    monkeypatch.setattr(stage.legacy, "finish_material_stage", fake_texture)
    monkeypatch.setattr(stage.replay, "verify", lambda recipe, inv: events.append("verify-textures"))
    return events


def test_real_capture_has_all_eleven_accepted_materials_and_no_texture_properties(accepted):
    assert len(accepted["targets"]) == 11
    assert sum(t["bindings"] for t in accepted["targets"]) == 14
    assert sum(len(t["properties"]) for t in accepted["targets"]) == 125
    assert {t["signature"]["slot"] for t in accepted["targets"]} == {0, 1, 3, 4, 6, 7}
    assert all(p["type"] != "Texture" for t in accepted["targets"] for p in t["properties"])
    assert [t["shader"] for t in accepted["targets"] if t["signature"]["slot"] == 6] == ["Shader Forge/main_item"]


def test_unconfigured_and_disabled_legacy_profiles_remain_noop(tmp_path):
    for profile, expected in [({}, "NOT_CONFIGURED"),
            ({"postMaterial": {"enabled": False, "disabledReason": "Material tail not requested"}}, "DISABLED_BY_PROFILE")]:
        prepared = stage.prepare_material_stage(profile, tmp_path / "never-created")
        assert prepared["status"] == expected
        assert stage.finish_material_stage(profile, prepared, None, tmp_path / "never-created") == prepared
    assert not (tmp_path / "never-created").exists()


def test_texture_only_legacy_profile_keeps_original_preflight_and_prepare(profile, tmp_path):
    with_textures(profile)
    del profile["postMaterial"]["appearanceProfile"]
    del profile["postMaterial"]["textureReplay"]
    ready = stage.preflight_material_stage(profile)
    assert ready["textureCount"] == 5 and ready["conversionCacheHit"]
    assert "appearanceConfigured" not in ready
    prepared = stage.prepare_material_stage(profile, tmp_path / "legacy")
    assert "appearanceProfile" not in prepared
    assert prepared["conversionSeconds"] == 0 and not prepared["runtimeApplied"]


def test_appearance_pin_is_checked_offline(profile):
    profile["postMaterial"]["appearanceProfile"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SHA256"):
        stage.preflight_material_stage(profile)


def test_unaccepted_profile_is_rejected_before_prepare(profile):
    repin_appearance(profile, lambda doc: doc.update(userAccepted=False))
    with pytest.raises(ValueError, match="userAccepted"):
        stage.preflight_material_stage(profile)


@pytest.mark.parametrize("key,value", [("character", "another_character"), ("rendererPrefix", "another_")])
def test_appearance_scope_must_match_config(profile, key, value):
    profile["postMaterial"][key] = value
    with pytest.raises(ValueError, match="character/rendererPrefix"):
        stage.preflight_material_stage(profile)


def test_appearance_must_cover_exact_maintex_target_set(profile):
    with_textures(profile)
    repin_appearance(profile, lambda doc: doc["targets"].pop())
    with pytest.raises(ValueError, match="target sets differ"):
        stage.preflight_material_stage(profile)


def test_properties_only_prepare_needs_no_texture_files_or_converter(profile, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Properties-only mode reached the texture preparation path")
    for name in ("_parameters", "_ffmpeg", "_cached_manifest"):
        monkeypatch.setattr(stage.legacy, name, forbidden)
    monkeypatch.setattr(stage.legacy.conversion, "primary_textures", forbidden)
    assert "materialParameters" not in profile["postMaterial"]
    result = stage.prepare_material_stage(profile, tmp_path / "properties")
    assert not result["textureReplay"] and result["textureCount"] == result["conversionSeconds"] == 0
    assert result["appearanceTargets"] == 11 and result["appearanceParameters"] == 125
    assert not result["runtimeApplied"] and not result["cardSaved"]
    assert [p.name for p in (tmp_path / "properties/post-material").iterdir()] == ["prepared.json"]


@pytest.mark.parametrize("defer,offline,deployment,explicit", [
    (True, False, HOT_DEPLOYMENT, True), (False, True, HOT_DEPLOYMENT, True),
    (False, False, None, False), (False, False, {"deployed": True}, False),
    (False, False, {**HOT_DEPLOYMENT, "reload": {"failed": 1}}, False)])
def test_pending_or_offline_never_starts_runtime(profile, tmp_path, defer, offline, deployment, explicit):
    profile["postMaterial"]["applyInGame"] = not offline
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    result = stage.finish_material_stage(profile, prepared, deployment, tmp_path / "run",
                                        defer=defer, explicit_runtime=explicit)
    assert result["status"] == "POST_MATERIAL_PENDING_GAME_APPLY" and not result["runtimeApplied"]
    assert not (tmp_path / "run/post-material/appearance-shader").exists()


@pytest.mark.parametrize("changed", ["appearanceProfile", "textureReplay", "ensureMEOverrides"])
def test_changed_prepared_configuration_is_rejected_before_any_session(profile, tmp_path, changed):
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    if changed == "appearanceProfile":
        repin_appearance(profile, lambda doc: doc["source"].update(acceptanceNote="A different accepted receipt"))
    else:
        prepared[changed] = not prepared[changed]
    with pytest.raises(ValueError, match="Prepared appearance configuration changed"):
        stage.finish_material_stage(profile, prepared, None, tmp_path / "run", explicit_runtime=True)
    assert not (tmp_path / "run/post-material/appearance-shader").exists()


def test_mutated_pinned_file_after_prepare_is_rejected_before_runtime(profile, tmp_path):
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    path = profile["postMaterial"]["appearanceProfile"]["path"]
    doc = stage.replay.read(path)
    doc["source"]["acceptanceNote"] = "Modified without updating pin"
    stage.replay.write(path, doc)
    with pytest.raises(ValueError, match="SHA256"):
        stage.finish_material_stage(profile, prepared, None, tmp_path / "run", explicit_runtime=True)


@pytest.mark.parametrize("explicit", [False, True])
def test_runtime_orders_shader_maintex_properties_and_then_texture_verification(profile, tmp_path, inventory, monkeypatch, explicit):
    with_textures(profile)
    profile["postMaterial"]["ensureMEOverrides"] = True
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    events = fake_runtime(monkeypatch, inventory, texture_mutations=5)
    result = stage.finish_material_stage(profile, prepared, None if explicit else HOT_DEPLOYMENT,
                                        tmp_path / "run", explicit_runtime=explicit)
    assert [e for e in events if e != "inventory"] == ["shader", "maintex", "properties", "verify-textures"]
    assert result["materialTargets"] == 11 and result["bindings"] == 14
    assert result["appearanceParameters"] == 125 and result["appearanceMutations"] == 3
    assert result["phases"]["appearance-properties"]["ensureOverrides"]
    assert result["runtimeApplied"] and not result["runtimeNoop"]
    assert not result["cardSaved"] and not result["gameVisibleProven"]


def test_properties_only_rejects_shader_change_before_any_mutation(profile, tmp_path, inventory, monkeypatch):
    repin_appearance(profile, lambda doc: doc["targets"][0].update(shader="Shader Forge/main_item"))
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    events = fake_runtime(monkeypatch, inventory)
    with pytest.raises(ValueError, match="Shader changes require textureReplay=true"):
        stage.finish_material_stage(profile, prepared, None, tmp_path / "run", explicit_runtime=True)
    assert events == ["inventory"]
    result = stage.replay.read(tmp_path / "run/post-material/appearance-pipeline-receipt.json")
    assert result["failedStage"] == "appearance-shader" and not result["runtimeApplied"]


@pytest.mark.parametrize("textures,texture_mutations", [(False, 0), (True, 0), (True, 1)])
def test_noop_and_mutation_counts_include_maintex_result(profile, tmp_path, inventory, monkeypatch, textures, texture_mutations):
    if textures:
        with_textures(profile)
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    events = fake_runtime(monkeypatch, inventory, noop=True, texture_mutations=texture_mutations)
    result = stage.finish_material_stage(profile, prepared, None, tmp_path / "run", explicit_runtime=True)
    assert result["runtimeNoop"] is (texture_mutations == 0)
    assert result["appearanceMutations"] == 0 and result["appearanceSkipped"] == 22
    assert ("maintex" in events) is textures
    assert result["status"] == "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW"


@pytest.mark.parametrize("failed", ["shader", "maintex", "properties"])
def test_failure_keeps_failed_phase_completed_phases_and_partial_detail(profile, tmp_path, inventory, monkeypatch, failed):
    with_textures(profile)
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    events = fake_runtime(monkeypatch, inventory, fail_phase=failed)
    with pytest.raises(RuntimeError, match="simulated " + failed):
        stage.finish_material_stage(profile, prepared, None, tmp_path / "run", explicit_runtime=True)
    root = tmp_path / "run/post-material"
    result = stage.replay.read(root / "appearance-pipeline-receipt.json")
    expected = failed if failed == "maintex" else "appearance-" + failed
    assert result["status"] == "FAILED_POST_MATERIAL" and result["failedStage"] == expected
    assert result["partialChangesPossible"] and not result["runtimeApplied"]
    assert "after a write" in result["reason"]
    if failed != "shader":
        assert result["phases"]["appearance-shader"]["operations"]
    if failed == "properties":
        assert "maintex" in result["phases"]
    detail = root / ("apply/receipt.json" if failed == "maintex" else "appearance-" + failed + "/" + failed + "-receipt.json")
    assert stage.replay.read(detail).get("transactions", stage.replay.read(detail).get("operations"))
    assert "verify-textures" not in events
