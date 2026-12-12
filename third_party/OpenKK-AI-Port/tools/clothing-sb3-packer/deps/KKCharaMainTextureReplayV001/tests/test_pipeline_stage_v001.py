"""Offline pipeline integration tests; real game transport/conversion are blocked."""
import copy
import importlib.util
from pathlib import Path

import pytest


TOOL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = TOOL_ROOT.parents[1]
SPEC = importlib.util.spec_from_file_location("pipeline_stage_v001", TOOL_ROOT / "pipeline_stage_v001.py")
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)
PARAMETERS = PROJECT_ROOT / "artifacts/sakuraba-ema-koikatu-port/25-game-material-params-20260905-v001/material-parameters-v001.json"
CONVERSION = PROJECT_ROOT / "artifacts/sakuraba-ema-koikatu-port/28-maintex-pskk-me-20260905-v001/conversion/conversion-manifest-v001.json"
INVENTORY = Path("<KK_GAME_ROOT>/UserData/KKChara/me-wearable-controller-v001/responses/codex-inventory-1788612364232082800.json")
HOT_DEPLOYMENT = {"deployed": True, "diskDeployed": True, "reloadReported": True,
                  "reload": {"status": "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION",
                             "refreshedCharacters": 1, "failed": 0, "refreshFailures": 0,
                             "restoreWarnings": []}}


@pytest.fixture(autouse=True)
def block_external_work(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline stage test attempted actual LUT conversion or game transport")
    monkeypatch.setattr(stage.conversion, "convert_material_parameters", forbidden)
    monkeypatch.setattr(stage.replay, "Session", forbidden)
    monkeypatch.setattr(stage.replay.core, "FileControllerTransport", forbidden)


@pytest.fixture
def profile(tmp_path):
    game = tmp_path / "empty-game"
    game.mkdir()
    return {"deployment": {"gameRoot": str(game)}, "postMaterial": {
        "enabled": True, "materialParameters": stage.conversion.pin(PARAMETERS),
        "conversionManifest": stage.conversion.pin(CONVERSION),
        "character": "chaF_001", "rendererPrefix": "ema_", "applyInGame": True,
        "authorization": "用户明确授权当前衣物主贴图 ME 替换"}}


def repin_parameters(profile, tmp_path, mutate):
    doc = stage.replay.read(PARAMETERS)
    mutate(doc)
    path = tmp_path / "changed-parameters.json"
    stage.replay.write(path, doc)
    profile["postMaterial"]["materialParameters"] = stage.conversion.pin(path)


def repin_conversion(profile, tmp_path, mutate):
    doc = stage.replay.read(CONVERSION)
    mutate(doc)
    path = tmp_path / "changed-conversion.json"
    stage.replay.write(path, doc)
    profile["postMaterial"]["conversionManifest"] = stage.conversion.pin(path)


def test_unconfigured_legacy_profile_is_noop_and_does_not_create_output(tmp_path):
    assert stage.preflight_material_stage({})["status"] == "NOT_CONFIGURED"
    prepared = stage.prepare_material_stage({}, tmp_path / "run")
    assert prepared["status"] == "NOT_CONFIGURED"
    assert stage.finish_material_stage({}, prepared, None, tmp_path / "run") == prepared
    assert not (tmp_path / "run").exists()


def test_explicit_disabled_reason_is_preserved_without_outputs(tmp_path):
    profile = {"postMaterial": {"enabled": False, "disabledReason": "Already KK-color inputs"}}
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    assert prepared == {"status": "DISABLED_BY_PROFILE", "reason": "Already KK-color inputs"}
    assert stage.finish_material_stage(profile, prepared, None, tmp_path / "run") == prepared
    assert not (tmp_path / "run").exists()


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_disabled_without_actual_reason_is_rejected(reason):
    with pytest.raises(ValueError, match="reason"):
        stage.preflight_material_stage({"postMaterial": {"enabled": False, "disabledReason": reason}})


def test_real_cache_preflight_is_read_only(profile, tmp_path):
    before_profile = copy.deepcopy(profile)
    before_paths = set(tmp_path.rglob("*"))
    before_pins = [stage.conversion.pin(path) for path in (PARAMETERS, CONVERSION)]
    result = stage.preflight_material_stage(profile)
    assert result["status"] == "POST_MATERIAL_PREFLIGHT_READY"
    assert result["conversionCacheHit"] and result["textureCount"] == 6
    assert result["materialNameCount"] == 9 and result["runtimeRequestsSent"] is False
    assert profile == before_profile and set(tmp_path.rglob("*")) == before_paths
    assert [stage.conversion.pin(path) for path in (PARAMETERS, CONVERSION)] == before_pins


def test_prepare_reuses_cache_without_lut_and_writes_only_new_run(profile, tmp_path):
    first = stage.prepare_material_stage(profile, tmp_path / "first")
    second = stage.prepare_material_stage(profile, tmp_path / "second")
    assert first["status"] == "POST_MATERIAL_PREPARED_NOT_APPLIED"
    assert first["conversionCacheHit"] and first["conversionSeconds"] == 0
    assert first["conversionManifest"] == second["conversionManifest"] == stage.conversion.pin(CONVERSION)
    assert not first["runtimeApplied"] and not first["cardSaved"] and not first["gameVisibleProven"]
    assert {p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file()} == {
        "first/post-material/prepared.json", "second/post-material/prepared.json"}
    with pytest.raises(FileExistsError):
        stage.prepare_material_stage(profile, tmp_path / "first")


def test_fresh_conversion_routes_once_to_new_output(profile, tmp_path, monkeypatch):
    profile["postMaterial"].pop("conversionManifest")
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"test-only-never-executed")
    profile["postMaterial"]["ffmpeg"] = str(ffmpeg)
    calls = []
    def fake_convert(parameters, output, *, ffmpeg):
        calls.append((parameters, output, ffmpeg))
        output.mkdir(parents=True, exist_ok=False)
        manifest = stage.replay.read(CONVERSION)
        manifest.update(manifestPath=str(output / "conversion-manifest-v001.json"), seconds=1.25)
        stage.replay.write(manifest["manifestPath"], manifest)
        return manifest
    monkeypatch.setattr(stage.conversion, "convert_material_parameters", fake_convert)
    assert stage.preflight_material_stage(profile)["conversionCacheHit"] is False
    assert calls == []
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    assert len(calls) == 1 and calls[0][0] == PARAMETERS.resolve()
    assert calls[0][1] == tmp_path / "run/post-material/conversion"
    assert prepared["conversionSeconds"] == 1.25 and not prepared["conversionCacheHit"]


@pytest.mark.parametrize("deployment,defer,offline", [
    (None, False, False),
    ({"deployed": False, "reloadReported": True}, False, False),
    ({"deployed": True}, False, False),
    ({"diskDeployed": True, "reloadReported": False}, False, False),
    (HOT_DEPLOYMENT, True, False),
    (HOT_DEPLOYMENT, False, True),
])
def test_pending_boundaries_never_start_me(profile, tmp_path, deployment, defer, offline):
    profile["postMaterial"]["applyInGame"] = not offline
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    result = stage.finish_material_stage(profile, prepared, deployment, tmp_path / "run", defer=defer)
    assert result["status"] == "POST_MATERIAL_PENDING_GAME_APPLY" and result["reason"]
    assert not result["runtimeApplied"]
    assert not (tmp_path / "run/post-material/apply").exists()


@pytest.mark.parametrize("reload", [
    None,
    {},
    {"status": "RELOADED", "refreshedCharacters": 1},
    {"status": "REGISTRY_REFRESH_REPORTED", "refreshedCharacters": 0},
    {"status": "FAILED", "refreshedCharacters": 1},
    {**HOT_DEPLOYMENT["reload"], "refreshedCharacters": 0},
    {**HOT_DEPLOYMENT["reload"], "failed": 1},
    {**HOT_DEPLOYMENT["reload"], "refreshFailures": 1},
    {**HOT_DEPLOYMENT["reload"], "restoreWarnings": ["clothes were not restored"]},
])
def test_reload_report_alone_or_failed_refresh_stays_pending(profile, tmp_path, reload):
    deployment = {**HOT_DEPLOYMENT, "reload": reload}
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    result = stage.finish_material_stage(profile, prepared, deployment, tmp_path / "run")
    assert result["status"] == "POST_MATERIAL_PENDING_GAME_APPLY" and result["reason"]
    assert not result["runtimeApplied"] and not result["gameVisibleProven"]
    assert not (tmp_path / "run/post-material/apply").exists()


@pytest.mark.parametrize("authorization", [None, "", "   ", False, True, 0, {}, []])
def test_authorization_missing_or_empty_is_rejected(profile, authorization):
    profile["postMaterial"]["authorization"] = authorization
    with pytest.raises(ValueError, match="authorization"):
        stage.preflight_material_stage(profile)


def test_absent_authorization_is_rejected(profile):
    del profile["postMaterial"]["authorization"]
    with pytest.raises(ValueError, match="authorization"):
        stage.preflight_material_stage(profile)


def test_unknown_configuration_is_rejected(profile):
    profile["postMaterial"]["arbitraryCommand"] = "not allowed"
    with pytest.raises(ValueError, match="unknown"):
        stage.preflight_material_stage(profile)


def test_incomplete_material_mapping_is_rejected(profile, tmp_path):
    repin_parameters(profile, tmp_path, lambda doc: doc["materials"].pop())
    with pytest.raises(ValueError, match="mapping differs"):
        stage.preflight_material_stage(profile)


def test_source_sha_change_is_rejected(profile, tmp_path):
    repin_parameters(profile, tmp_path, lambda doc: doc["textures"]["Clothes01"].update(sha256="0" * 64))
    with pytest.raises(ValueError, match="Source SHA256 differs"):
        stage.preflight_material_stage(profile)


def test_cache_source_sha_mismatch_is_rejected(profile, tmp_path):
    repin_conversion(profile, tmp_path, lambda doc: doc["textures"]["Clothes01"].update(sourceSha256="0" * 64))
    with pytest.raises(ValueError, match="Conversion source SHA256 differs"):
        stage.preflight_material_stage(profile)


@pytest.mark.parametrize("change", [
    {"alphaExactlyPreserved": False},
    {"conversionApplied": "PS_TO_KK_LUT_TWICE"},
    {"width": 1},
    {"sha256": "0" * 64},
])
def test_bad_cached_conversion_proof_is_not_reused(profile, tmp_path, change):
    repin_conversion(profile, tmp_path, lambda doc: doc["textures"]["Clothes01"].update(change))
    with pytest.raises(ValueError):
        stage.preflight_material_stage(profile)


def test_cache_can_contain_unused_old_cuff_but_only_five_inputs_are_consumed(profile, tmp_path):
    removed = "Mt_SakurabaEma_SockCuff_White_v005"
    def remove_cuff(doc):
        doc["materials"] = [m for m in doc["materials"] if m["sourceMaterialName"] != removed]
        for state in doc["states"].values():
            for part in state.values():
                part["usedMaterialOrder"] = [m for m in part["usedMaterialOrder"] if m["sourceMaterialName"] != removed]
    repin_parameters(profile, tmp_path, remove_cuff)
    result = stage.preflight_material_stage(profile)
    assert result["conversionCacheHit"] and result["textureCount"] == 5
    assert result["materialNameCount"] == 8
    parameters = stage.replay.read(profile["postMaterial"]["materialParameters"]["path"])
    inventory = stage.replay.read(INVENTORY)
    for character in inventory["characters"]:
        for obj in character["objects"]:
            if obj["objectType"] == "Clothing" and obj["slot"] == 6:
                obj["materials"] = [m for m in obj["materials"] if m["name"] != removed]
                for renderer in obj["renderers"]:
                    renderer["meshSubmeshes"] = 1
                    renderer["bindings"] = [b for b in renderer["bindings"] if b["materialName"] != removed]
    recipe = stage.replay.make_recipe(parameters, stage.replay.read(CONVERSION), inventory, "chaF_001", "ema_")
    assert len(recipe["steps"]) == 11
    assert sum(step["bindings"] for step in recipe["steps"]) == 14
    assert "SockCuffWhite" not in {step["textureId"] for step in recipe["steps"]}
    assert [step["textureId"] for step in recipe["steps"] if step["signature"]["slot"] == 6] == ["SocksFlat"]
    # The old runtime layout cannot consume the new single-material recipe.
    with pytest.raises(ValueError, match="Slot 6 material layout differs"):
        stage.replay.make_recipe(parameters, stage.replay.read(CONVERSION), stage.replay.read(INVENTORY), "chaF_001", "ema_")


def test_changed_parameter_pin_after_preparation_never_starts_me(profile, tmp_path):
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    repin_parameters(profile, tmp_path, lambda doc: doc.update(testOnlyChangedMetadata=True))
    with pytest.raises(ValueError, match="Prepared material configuration changed"):
        stage.finish_material_stage(profile, prepared, HOT_DEPLOYMENT, tmp_path / "run")
    assert not (tmp_path / "run/post-material/apply").exists()


def test_authorization_is_rechecked_after_preparation(profile, tmp_path):
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    profile["postMaterial"]["authorization"] = None
    with pytest.raises(ValueError, match="authorization"):
        stage.finish_material_stage(profile, prepared, HOT_DEPLOYMENT, tmp_path / "run", explicit_runtime=True)
    assert not (tmp_path / "run/post-material/apply").exists()


@pytest.mark.parametrize("explicit", [False, True])
def test_confirmed_hot_reload_or_explicit_continuation_routes_to_mock_me(profile, tmp_path, monkeypatch, explicit):
    prepared = stage.prepare_material_stage(profile, tmp_path / "run")
    calls = []
    class FakeSession:
        def __init__(self, root, output):
            assert root.is_relative_to(tmp_path)
            self.output = output
            calls.append(("session", root))
        def call(self, action):
            assert action == "inventory"
            calls.append(("call", action))
            return stage.replay.read(INVENTORY)
    def fake_apply(recipe, session, before):
        assert len(recipe["steps"]) == 12
        assert sum(step["bindings"] for step in recipe["steps"]) == 15
        calls.append(("apply", recipe["character"]))
        return {"status": "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW",
                "verifiedTargets": [{"bindings": step["bindings"]} for step in recipe["steps"]],
                "transactions": list(range(12))}
    monkeypatch.setattr(stage.replay, "Session", FakeSession)
    monkeypatch.setattr(stage.replay, "apply_recipe", fake_apply)
    result = stage.finish_material_stage(profile, prepared, None if explicit else HOT_DEPLOYMENT,
                                         tmp_path / "run", explicit_runtime=explicit)
    assert result["runtimeApplied"] and result["materialTargets"] == 12
    assert result["bindings"] == 15 and result["mutations"] == 12
    assert not result["gameVisibleProven"] and not result["cardSaved"]
    assert [name for name, _ in calls] == ["session", "call", "apply"]
    assert (tmp_path / "run/post-material/apply/recipe.json").is_file()
