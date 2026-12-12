"""Headless texture export/import through the existing KKLive ME file controller."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, shutil, time

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('me_texture_replay', ROOT / 'toolchain/KKCharaMainTextureReplayV001/replay_v001.py')
replay = importlib.util.module_from_spec(spec); spec.loader.exec_module(replay)
_read_json = replay.core._load_json


def _read_complete_response(path):
    deadline = time.monotonic() + 3
    while True:
        try:
            return _read_json(path)
        except (json.JSONDecodeError, PermissionError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.05)


replay.core._load_json = _read_complete_response


def target(inventory, character, object_type, slot, material, region=None):
    records, _ = replay.core._inventory_index(inventory)
    found = [r for r in records.values() if r['character']['name'] == character
             and r['object']['objectType'] == object_type and r['object']['slot'] == slot
             and r['target']['name'] == material
             and (not region or set(r['target']['regions']) == {region})]
    if len(found) != 1:
        raise ValueError(f'Expected one exact ME material, found {len(found)}')
    return found[0]


def command_fields(session, inventory, record, action, property_name):
    fields = dict(characterId=record['character']['characterId'], objectType=record['object']['objectType'],
                  slot=record['object']['slot'], materialId=record['target']['materialId'],
                  propertyName=property_name, plannedAction=action)
    selected = session.call('resolve', fields)['selection']
    if selected['targetCount'] != 1:
        raise ValueError('Selection is no longer unique')
    return dict(fields, expectedInventoryId=inventory['inventoryId'], expectedTargetCount=1,
                expectedSelectionDigest=selected['selectionDigest'])


def export_texture(session, inventory, record, property_name, color_space):
    if tuple(map(int, inventory['bridgeVersion'].split('.'))) < (0, 8, 3):
        raise ValueError('Runtime export requires KK ME controller 0.8.3 or newer')
    fields = command_fields(session, inventory, record, 'export-texture', property_name)
    response = session.call('export-texture', dict(fields, textureColorSpace=color_space))
    result = response['textureExport']
    for binding in result['bindings']:
        if replay.sha(binding['path']) != binding['sha256']:
            raise ValueError('Exported texture checksum mismatch')
    return result


def import_texture(session, inventory, record, property_name, texture, controller_root):
    texture = Path(texture).resolve(); digest = replay.sha(texture)
    if texture.suffix.lower() not in {'.png', '.jpg', '.jpeg'}:
        raise ValueError('Texture must be PNG or JPEG')
    destination = Path(controller_root) / 'texture_staging' / 'texture-transfer-v0083' / (digest + texture.suffix.lower())
    destination.parent.mkdir(exist_ok=True, parents=True)
    if not destination.exists():
        with texture.open('rb') as src, destination.open('xb') as dst:
            shutil.copyfileobj(src, dst)
    if replay.sha(destination) != digest:
        raise ValueError('Staged texture checksum mismatch')
    fields = command_fields(session, inventory, record, 'set-texture', property_name)
    response = session.call('set-texture', dict(fields, texturePath=str(destination), textureSha256=digest))
    time.sleep(.3)
    after = session.call('inventory')
    signature = replay.core._signature(record, 'material')
    material = replay.core._find_target(after, signature, 'material')['target']
    old_prop = next(p for p in record['target']['properties'] if p['name'] == property_name)
    new_prop = next(p for p in material['properties'] if p['name'] == property_name)
    if new_prop['textureOverrideSha256'] != digest or new_prop['scale'] != old_prop['scale'] or new_prop['offset'] != old_prop['offset']:
        raise AssertionError('Import texture/ST readback failed; inspect the saved transaction before retrying')
    return dict(transactionId=response['mutation']['transactionId'], textureSha256=digest,
                stagedPath=str(destination), scale=new_prop['scale'], offset=new_prop['offset'],
                cardSaved=False, readbackPassed=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['export', 'import'])
    p.add_argument('--controller', type=Path, default=Path(os.environ.get('KK_GAME_ROOT', '.')) / 'UserData/KKChara/me-wearable-controller-v001')
    p.add_argument('--character', required=True)
    p.add_argument('--object-type', required=True, choices=['Character','Clothing','Accessory','Hair'])
    p.add_argument('--slot', type=int, required=True)
    p.add_argument('--material', required=True)
    p.add_argument('--region', choices=['body','head','character-other'])
    p.add_argument('--property', default='MainTex')
    p.add_argument('--color-space', choices=['srgb','linear'])
    p.add_argument('--texture', type=Path)
    p.add_argument('--output', required=True, type=Path)
    args=p.parse_args()
    if args.action=='export' and not args.color_space: p.error('export requires --color-space')
    if args.action=='import' and not args.texture: p.error('import requires --texture')
    args.output.mkdir(parents=True, exist_ok=False)
    session=replay.Session(args.controller,args.output);inventory=session.call('inventory')
    replay.write(args.output/'before.json',inventory)
    record=target(inventory,args.character,args.object_type,args.slot,args.material,args.region)
    if args.action=='export':
        result=export_texture(session,inventory,record,args.property,args.color_space)
    else:
        result=import_texture(session,inventory,record,args.property,args.texture,args.controller)
    replay.write(args.output/'result.json',result)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
