"""Material tail V002: accepted Shader -> MainTex/ST -> appearance parameters.

Old profiles retain V001 behavior. Appearance is explicit, per-material data;
no outfit-specific values or shader replacements are global defaults.
"""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
import time


def _module(name):
    spec = importlib.util.spec_from_file_location('material_v002_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


legacy = _module('pipeline_stage_v001')
appearance = _module('appearance_v001')
replay = legacy.replay
EXTRA_KEYS = {'appearanceProfile', 'textureReplay', 'ensureMEOverrides'}


def _legacy_profile(profile):
    result = copy.deepcopy(profile)
    if isinstance(result.get('postMaterial'), dict):
        for key in EXTRA_KEYS:
            result['postMaterial'].pop(key, None)
    return result


def _config(profile):
    config = profile.get('postMaterial')
    if config is None:
        return None
    if not isinstance(config, dict) or set(config) - legacy.CONFIG_KEYS - EXTRA_KEYS:
        raise ValueError('Invalid/unknown postMaterial configuration fields')
    legacy._config(_legacy_profile(profile))
    if not config['enabled']:
        return config
    for name in ('textureReplay', 'ensureMEOverrides'):
        if name in config and type(config[name]) is not bool:
            raise ValueError('postMaterial.' + name + ' must be boolean')
    if not config.get('textureReplay', True) and not config.get('appearanceProfile'):
        raise ValueError('textureReplay=false requires an appearanceProfile')
    if config.get('ensureMEOverrides') and not config.get('appearanceProfile'):
        raise ValueError('ensureMEOverrides requires an appearanceProfile')
    return config


def _appearance(config):
    doc = replay.read(legacy._pinned(config['appearanceProfile']))
    appearance.validate_profile(doc)
    if doc['character'] != config['character'] or doc['rendererPrefix'] != config['rendererPrefix']:
        raise ValueError('Appearance profile character/rendererPrefix differs from material scope')
    return doc


def preflight_material_stage(profile):
    config = _config(profile)
    if not config or not config['enabled'] or not config.get('appearanceProfile'):
        return legacy.preflight_material_stage(_legacy_profile(profile))
    started = time.perf_counter()
    doc = _appearance(config)
    if config.get('textureReplay', True):
        result = legacy.preflight_material_stage(_legacy_profile(profile))
        parameters, _ = legacy._parameters(legacy._pinned(config['materialParameters']))
        expected = set()
        for state in parameters['states'].values():
            for part in state.values():
                expected.update((replay.SLOTS[part['makerSlot']], m['sourceMaterialName']) for m in part['usedMaterialOrder'])
        actual = {(t['signature']['slot'], t['signature']['materialName']) for t in doc['targets']}
        if actual != expected:
            raise ValueError('Appearance and MainTex target sets differ; update the material mapping')
    else:
        result = {'status':'POST_MATERIAL_PREFLIGHT_READY', 'conversionCacheHit':False,
                  'textureCount':0, 'runtimeRequestsSent':False}
    result.update(appearanceConfigured=True, appearanceTargets=len(doc['targets']),
                  appearanceParameters=sum(len(t['properties']) for t in doc['targets']),
                  textureReplay=config.get('textureReplay', True), seconds=round(time.perf_counter()-started, 3))
    return result


def prepare_material_stage(profile, run_root):
    config = _config(profile)
    if not config or not config['enabled'] or not config.get('appearanceProfile'):
        return legacy.prepare_material_stage(_legacy_profile(profile), run_root)
    preflight = preflight_material_stage(profile)
    started = time.perf_counter()
    if config.get('textureReplay', True):
        prepared = legacy.prepare_material_stage(_legacy_profile(profile), run_root)
    else:
        output = Path(run_root).resolve() / 'post-material'
        output.mkdir(parents=True, exist_ok=False)
        prepared = {'status':'POST_MATERIAL_PREPARED_NOT_APPLIED', 'conversionCacheHit':False,
                    'conversionSeconds':0, 'textureCount':0, 'runtimeApplied':False,
                    'preparedPath':str(output/'prepared.json'), 'cardSaved':False, 'gameVisibleProven':False}
    prepared.update(appearanceProfile=copy.deepcopy(config['appearanceProfile']),
                    textureReplay=config.get('textureReplay', True),
                    ensureMEOverrides=config.get('ensureMEOverrides', False),
                    appearanceTargets=preflight['appearanceTargets'], appearanceParameters=preflight['appearanceParameters'],
                    prepareSeconds=round(time.perf_counter()-started, 3))
    replay.write(prepared['preparedPath'], prepared)
    return prepared


def finish_material_stage(profile, prepared, deployment, run_root, *, explicit_runtime=False, defer=False):
    config = _config(profile)
    if not config or not config['enabled'] or not config.get('appearanceProfile'):
        return legacy.finish_material_stage(_legacy_profile(profile), prepared, deployment, run_root,
                                            explicit_runtime=explicit_runtime, defer=defer)
    result = dict(prepared)
    if defer or not config['applyInGame']:
        reason = 'Material changes deferred or applyInGame=false; no runtime commands sent'
    elif not explicit_runtime and not (deployment or {}).get('deployed', (deployment or {}).get('diskDeployed', False)):
        reason = 'Deployment is not confirmed'
    elif not explicit_runtime:
        reason = legacy._reload_pending_reason(deployment)
    else:
        reason = None
    if reason:
        result.update(status='POST_MATERIAL_PENDING_GAME_APPLY', reason=reason, runtimeApplied=False)
        return result
    preflight_material_stage(profile)
    for name in ('appearanceProfile', 'textureReplay', 'ensureMEOverrides'):
        expected = config.get(name, True if name == 'textureReplay' else False)
        if prepared.get(name) != expected:
            raise ValueError('Prepared appearance configuration changed: ' + name)
    doc = _appearance(config)
    output = Path(run_root).resolve()/'post-material'
    receipt_path = output/'appearance-pipeline-receipt.json'
    if receipt_path.exists():
        raise FileExistsError('Material output already exists; use a fresh run')
    controller_root = Path(profile['deployment']['gameRoot'])/'UserData/KKChara/me-wearable-controller-v001'
    started = time.perf_counter()
    result.update(status='APPLYING', receipt=str(receipt_path), phases={}, cardSaved=False, gameVisibleProven=False)
    phase = 'appearance-shader'
    try:
        shader_output = output/phase
        shader_output.mkdir(exist_ok=False)
        shader_session = replay.Session(controller_root, shader_output)
        inventory = shader_session.call('inventory')
        # Resolve the entire scope before any mutation, including the texture map.
        # Use the same decision as the actual Shader phase. Equal names can
        # still require replacement by ME's registry (R037); parameter-only
        # runs must reject that replacement before it resets any material.
        shader_pending, _ = appearance.plan_operations(doc, inventory, phase='shader')
        if not prepared['textureReplay'] and shader_pending:
            raise ValueError('Shader changes require textureReplay=true, including same-name ME registry replacement')
        if prepared['textureReplay']:
            if prepared['materialParameters'] != config['materialParameters']:
                raise ValueError('Prepared material configuration changed')
            parameters = replay.read(legacy._pinned(prepared['materialParameters']))
            selected = legacy.conversion.primary_textures(legacy._pinned(prepared['materialParameters']))
            converted = legacy._cached_manifest(legacy._pinned(prepared['conversionManifest']), selected)
            replay.make_recipe(parameters, converted, inventory, config['character'], config['rendererPrefix'])
        replay.write(receipt_path, result)
        shader = appearance.apply_profile(doc, shader_session, inventory, phase='shader')
        result['phases'][phase] = shader
        replay.write(receipt_path, result)
        if prepared['textureReplay']:
            phase = 'maintex'
            texture_result = legacy.finish_material_stage(_legacy_profile(profile), prepared, deployment, run_root,
                                                          explicit_runtime=True)
            result['phases'][phase] = texture_result
            result.update(materialTargets=texture_result['materialTargets'], bindings=texture_result['bindings'])
            replay.write(receipt_path, result)
        phase = 'appearance-properties'
        property_output = output/phase
        property_output.mkdir(exist_ok=False)
        session = replay.Session(controller_root, property_output)
        props = appearance.apply_profile(doc, session, phase='properties',
                                         ensure_overrides=prepared['ensureMEOverrides'])
        result['phases'][phase] = props
        # Parameters must not clobber the textures just restored by the preceding phase.
        if prepared['textureReplay']:
            texture_recipe = replay.read(output/'apply/recipe.json')
            replay.verify(texture_recipe, session.call('inventory'))
        result.update(status='APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW', runtimeApplied=True,
                      appearanceTargets=len(doc['targets']),
                      appearanceParameters=sum(len(t['properties']) for t in doc['targets']),
                      appearanceMutations=len(shader.get('operations', []))+len(props.get('operations', [])),
                      appearanceSkipped=shader.get('skippedCount', 0)+props.get('skippedCount', 0),
                      materialTargets=len(doc['targets']), bindings=sum(t['bindings'] for t in doc['targets']),
                      applySeconds=round(time.perf_counter()-started, 3),
                      runtimeNoop=(not shader.get('operations') and not props.get('operations')
                                   and not result['phases'].get('maintex', {}).get('mutations', 0)))
        replay.write(receipt_path, result)
        return result
    except Exception as exc:
        result.update(status='FAILED_POST_MATERIAL', failedStage=phase, reason=str(exc),
                      runtimeApplied=False, applySeconds=round(time.perf_counter()-started, 3),
                      partialChangesPossible=True)
        replay.write(receipt_path, result)
        raise
