"""Thin head/companion target adapter for the installed KKLive ME controller."""
from pathlib import Path
import importlib.util
import time
import json
from head_builder import require, dump

REPLAY = Path(__file__).resolve().parents[1]/'KKCharaMainTextureReplayV001/replay_v001.py'


def backend():
    spec = importlib.util.spec_from_file_location('head_existing_me_replay', REPLAY)
    replay = importlib.util.module_from_spec(spec); spec.loader.exec_module(replay)
    original = replay.core._load_json
    def read_complete(path):
        end = time.monotonic()+3
        while True:
            try: return original(path)
            except (json.JSONDecodeError, PermissionError):
                if time.monotonic() >= end: raise
                time.sleep(.05)
    replay.core._load_json = read_complete
    return replay


def targets(j, inventory, core):
    chars = [c for c in inventory['characters'] if c['name'] == j['live']['character']]
    require(len(chars) == 1 and chars[0]['coordinateIndex'] == j['live']['coordinate'], 'Live character/coordinate mismatch')
    records, _ = core._inventory_index(inventory); result = []
    for a in j['appearance']:
        if a['objectType'] != 'Character' and a['coordinates'] != 'all' and j['live']['coordinate'] not in a['coordinates']: continue
        found = [r for r in records.values() if r['character']['characterId'] == chars[0]['characterId'] and r['object']['objectType'] == a['objectType'] and r['object']['slot'] == a['slot'] and r['target']['name'] == a['material']]
        require(len(found) == 1, 'Missing/ambiguous material: '+a['material']); r = found[0]; m = r['target']
        require(m['shader'] == a['shader'], 'Shader mismatch: '+a['material'])
        actual = {b['rendererPath'].split('/')[-1] for b in m['bindings']}
        require(actual == set(a['renderers']), 'Renderer scope mismatch: '+a['material'])
        if a['objectType'] == 'Character': require(m['regions'] == ['head'], 'Character material also affects non-head regions')
        props = [p for p in m['properties'] if p['name'] == a['property']]
        require(len(props) == 1 and props[0]['supportedBindings'] == props[0]['totalBindings'], 'Unsupported material property')
        require(props[0]['type'].lower() == a['type'], 'Property type mismatch')
        require(props[0]['uniformAcrossBindings'] or a.get('allowHeterogeneous') is True, 'Mixed bindings require explicit mapping consent')
        result.append((a, r, props[0]))
    require(result, 'No active appearance targets')
    return result


def matches(a, p, replay):
    if not p.get('uniformAcrossBindings'): return False
    if a['type'] == 'texture': return (p.get('textureOverrideSha256') or '').upper() == replay.sha(Path(a['value']))
    actual = [float(v) for v in p['current'].split(',')]
    desired = a['value'] if a['type'] == 'color' else [a['value']]
    return len(actual) == len(desired) and all(abs(x-y)<1e-6 for x,y in zip(actual, desired))


def apply(j):
    require('live' in j, 'ME apply requires live controller identity')
    out = Path(j['outputDirectory']); require(not out.exists(), 'Refusing existing output directory')
    out.mkdir(parents=True); dump(out/'resolved-job.json', j)
    replay = backend(); core = replay.core; s = replay.Session(Path(j['live']['controllerRoot']), out)
    before = s.call('inventory'); dump(out/'before-inventory.json', before)
    selected = targets(j, before, core); pending = [(a,r,p) for a,r,p in selected if not matches(a,p,replay)]
    require(len(pending) <= 20, 'Split batch: existing controller retains 20 undo transactions')
    receipt = dict(status='APPLYING', transactions=[], cardSaved=False, visualAccepted=False)
    try:
        for a,r,p in pending:
            current = s.call('inventory'); targets(j, current, core)
            require(current['inventoryId'] == before['inventoryId'], 'Worn structure changed during apply')
            r = core._find_target(current, core._signature(r, 'material'), 'material')
            action = 'set-'+a['type']; payload = dict(propertyName=a['property'])
            if a['type'] == 'texture':
                digest = replay.sha(Path(a['value'])); stage = Path(j['live']['controllerRoot'])/'texture_staging/head-profile-v001'; stage.mkdir(parents=True, exist_ok=True)
                dest = stage/(digest+'.png')
                if not dest.exists():
                    with dest.open('xb') as f: f.write(Path(a['value']).read_bytes())
                require(replay.sha(dest) == digest, 'Staged texture mismatch')
                payload.update(texturePath=str(dest), textureSha256=digest)
            elif a['type'] == 'float': payload['floatValue'] = a['value']
            else: payload.update(dict(zip(('colorR','colorG','colorB','colorA'), a['value'])))
            fields = core._resolve_fields(dict(action=action, targets=[dict(kind='material')], payload=dict(propertyName=a['property'])), r)
            selection = s.call('resolve', fields)['selection']; require(selection['targetCount'] == 1, 'Expected one material selection')
            fields.update(payload, expectedInventoryId=current['inventoryId'], expectedSelectionDigest=selection['selectionDigest'], expectedTargetCount=1)
            changed = s.call(action, fields); receipt['transactions'].append(changed['mutation']['transactionId']); dump(out/'build-result.json', receipt)
        after = s.call('inventory'); dump(out/'after-inventory.json', after)
        require(all(matches(a,p,replay) for a,r,p in targets(j,after,core)), 'ME readback failed')
        # Texture ST is deliberately not edited: pupil gaze owns dynamic ST.
        receipt.update(status='ME_READBACK_PASS_PENDING_VISUAL_REVIEW', targets=len(selected))
    except Exception as error:
        receipt.update(status='FAILED', error=str(error))
        try: replay.undo_transactions(s,receipt['transactions']); receipt['rollback']='OWN_TRANSACTIONS_REVERTED'
        except Exception as rollback: receipt['rollback']='FAILED: '+str(rollback)
        raise
    finally: dump(out/'build-result.json', receipt)
    return receipt
