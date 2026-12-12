"""Synthetic pipeline regression: no game, converter, or historical case assets."""
import copy
import importlib.util
from pathlib import Path

import pytest


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


ROOT = Path(__file__).resolve().parents[1]
stage = module('source_guard_stage', ROOT / 'pipeline_stage_v002.py')
fixtures = module('source_guard_fixtures', ROOT / 'tests/test_appearance_v001.py')


@pytest.mark.parametrize('state', ['different-name', 'missing-override', 'wrong-override', 'absent-flag'])
def test_parameter_only_rejects_every_shader_replacement_before_any_write(tmp_path, monkeypatch, state):
    inv, profile, prepared = setup(tmp_path)
    material = inv['characters'][0]['objects'][0]['materials'][0]
    if state == 'different-name':
        material['shader'] = 'Native/B'
        material['bindings'][0]['shader'] = 'Native/B'
    if state in ('wrong-override', 'absent-flag'):
        material['shaderOverridePresent'] = state == 'wrong-override'
        material['shaderMeOverride'] = 'Native/B' if state == 'wrong-override' else 'Native/A'
    sessions = install_fake(monkeypatch, inv)
    with pytest.raises(ValueError, match='Shader changes require textureReplay=true'):
        stage.finish_material_stage(profile, prepared, None, tmp_path / 'run', explicit_runtime=True)
    assert len(sessions) == 1
    assert sessions[0].writes == []
    assert [action for action, _ in sessions[0].calls] == ['inventory']


@pytest.mark.parametrize('require_registry', [True, False])
def test_unchanged_native_or_legacy_parameter_replay_stays_noop(tmp_path, monkeypatch, require_registry):
    inv, profile, prepared = setup(tmp_path, require_registry)
    if require_registry:
        material = inv['characters'][0]['objects'][0]['materials'][0]
        material.update(shaderOverridePresent=True, shaderMeOverride='Native/A')
    sessions = install_fake(monkeypatch, inv)
    result = stage.finish_material_stage(profile, prepared, None, tmp_path / 'run', explicit_runtime=True)
    assert result['runtimeNoop'] and result['runtimeApplied']
    assert not result['cardSaved'] and not result['gameVisibleProven']
    assert all(session.writes == [] for session in sessions)


def setup(tmp_path, require_registry=True):
    inv, scope = fixtures.fixture()
    accepted = stage.appearance.capture_profile(inv, scope, 'Synthetic fixture only; no real user acceptance')
    accepted['targets'][0]['resolveShaderFromME'] = require_registry
    path = tmp_path / 'appearance.json'
    stage.replay.write(path, accepted)
    game = tmp_path / 'game'
    game.mkdir()
    profile = {'deployment': {'gameRoot': str(game)}, 'postMaterial': {
        'enabled': True, 'character': 'actor', 'rendererPrefix': 'model_',
        'applyInGame': True, 'authorization': 'Offline synthetic regression',
        'appearanceProfile': stage.legacy.conversion.pin(path), 'textureReplay': False}}
    prepared = stage.prepare_material_stage(profile, tmp_path / 'run')
    return inv, profile, prepared


def install_fake(monkeypatch, inv):
    sessions = []
    def session(root, output):
        result = fixtures.Fake(copy.deepcopy(inv), Path(output))
        sessions.append(result)
        return result
    def forbidden(*args, **kwargs):
        pytest.fail('Attempted actual ME or texture conversion')
    monkeypatch.setattr(stage.replay, 'Session', session)
    monkeypatch.setattr(stage.replay.core, 'FileControllerTransport', forbidden)
    monkeypatch.setattr(stage.appearance.core, 'FileControllerTransport', forbidden)
    monkeypatch.setattr(stage.legacy.conversion, 'convert_material_parameters', forbidden)
    return sessions
