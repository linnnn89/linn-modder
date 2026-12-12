"""Head calibration/card profile. Uses existing card/ABMX and ME implementations."""
from pathlib import Path
import json
import math
import struct

from head_builder import require, keys, path, dump
import card_cover
import shoe_binding
import card_delivery

SCHEMA = 'kkchara.head-runtime-profile.v1'
ME = 'com.deathweasel.bepinex.materialeditor'
ME_TYPES = {'Character': 4, 'Accessory': 2, 'Hair': 3}


def number(value):
    require(type(value) in (float, int) and math.isfinite(value), 'Expected finite number')
    return float(value)


def coordinates(value, count):
    result = list(range(count)) if value == 'all' else value
    require(isinstance(result, list) and result and all(type(i) is int and 0 <= i < count for i in result), 'Invalid coordinates')
    require(len(result) == len(set(result)), 'Duplicate coordinates')
    return result


def validate_parameter(row):
    keys(row, ['binding', 'value'], ['binding', 'value'], 'parameter')
    b = row['binding']; kind = b.get('kind'); number(row['value'])
    if kind in ('face', 'body'):
        keys(b, ['kind', 'index'], ['kind', 'index'], 'native binding')
        require(type(b['index']) is int and 0 <= b['index'] < (52 if kind == 'face' else 44), 'Native index out of range')
    elif kind == 'pupil':
        keys(b, ['kind', 'field'], ['kind', 'field'], 'pupil binding')
        require(b['field'] in ('pupilX', 'pupilY', 'pupilWidth', 'pupilHeight'), 'Unknown pupil field')
    elif kind == 'abmx':
        keys(b, ['kind', 'bone', 'field', 'axis', 'boneLocation'], ['kind', 'bone', 'field', 'axis', 'boneLocation'], 'ABMX binding')
        require(bool(b['bone']) and b['field'] in ('scale', 'position', 'rotation') and type(b['axis']) is int and b['axis'] in range(3), 'Invalid ABMX binding')
        require(type(b['boneLocation']) is int and b['boneLocation'] >= 0, 'Invalid boneLocation')
        if b['field'] == 'scale': require(row['value'] > 0, 'Scale must be positive')
    elif kind == 'accessory':
        keys(b, ['kind', 'slot', 'coordinates', 'adjustment', 'field', 'axis'], ['kind', 'slot', 'coordinates', 'adjustment', 'field', 'axis'], 'accessory binding')
        require(type(b['slot']) is int and b['slot'] >= 0 and b['adjustment'] in (0, 1) and b['field'] in ('position', 'rotation', 'scale') and b['axis'] in (0, 1, 2), 'Invalid accessory binding')
        if b['field'] == 'scale': require(row['value'] > 0, 'Scale must be positive')
    else:
        raise ValueError('Unknown parameter binding: ' + str(kind))


def load_job(filename, output_override=None, check_files=True, *, versioned=False):
    filename = Path(filename).resolve(); j = json.loads(filename.read_text(encoding='utf-8-sig'))
    keys(j, ['schema', 'name', 'templateCard', 'outputDirectory', 'cardName', 'delivery', 'parameters', 'accessoryGuards', 'appearance', 'cardCover', 'shoeBinding', 'live', 'notes'],
         ['schema', 'name', 'templateCard', 'outputDirectory', 'parameters', 'accessoryGuards', 'appearance'], 'runtime profile')
    require(j['schema'] == SCHEMA, 'Unsupported runtime profile')
    j['templateCard'] = path(j['templateCard'], filename.parent)
    j['outputDirectory'] = str(Path(output_override).resolve()) if output_override else path(j['outputDirectory'], filename.parent)
    require(not versioned or 'delivery' in j, '--versioned requires a delivery configuration')
    if 'delivery' in j:
        if versioned:
            j['delivery']['versioned'] = True
        j['delivery'] = card_delivery.resolve(card_delivery.validate(j['delivery'], filename.parent, check_files))
        generated = card_delivery.filename(j['delivery'])
        compatible_names = {generated}
        if versioned:
            compatible_names.add(j['delivery']['characterName'] + '.png')
        require('cardName' not in j or j['cardName'] in compatible_names, 'cardName conflicts with character/version naming')
        j['cardName'] = generated
    require(isinstance(j.get('cardName'), str) and Path(j['cardName']).name == j['cardName'] and '/' not in j['cardName'] and '\\' not in j['cardName'] and j['cardName'].lower().endswith('.png'), 'cardName must be a plain PNG filename (or configure delivery)')
    j['cardCover'] = card_cover.validate(j.get('cardCover', {}), filename.parent, check_files)
    if 'shoeBinding' in j: j['shoeBinding'] = shoe_binding.validate(j['shoeBinding'])
    require(isinstance(j['parameters'], list) and isinstance(j['appearance'], list) and isinstance(j['accessoryGuards'], list), 'Expected profile lists')
    seen = set()
    for row in j['parameters']:
        validate_parameter(row)
        token = json.dumps(row['binding'], sort_keys=True)
        require(token not in seen, 'Duplicate parameter'); seen.add(token)
    for g in j['accessoryGuards']:
        keys(g, ['slot', 'coordinates', 'category', 'id', 'parent'], ['slot', 'coordinates', 'category', 'id', 'parent'], 'accessory guard')
    targets = set()
    for a in j['appearance']:
        keys(a, ['objectType', 'slot', 'coordinates', 'material', 'property', 'type', 'value', 'original', 'shader', 'renderers', 'allowHeterogeneous'],
             ['objectType', 'slot', 'coordinates', 'material', 'property', 'type', 'value', 'shader', 'renderers'], 'appearance')
        require(a['objectType'] in ME_TYPES and type(a['slot']) is int and a['slot'] >= 0, 'Unsupported ME object')
        require(a['type'] in ('texture', 'float', 'color'), 'Supported ME values: texture/float/color')
        require(all(isinstance(a[k], str) and a[k] for k in ('material', 'property', 'shader')), 'Missing material identity')
        require(isinstance(a['renderers'], list) and a['renderers'] and len(set(a['renderers'])) == len(a['renderers']), 'Explicit renderer set required')
        if a['objectType'] == 'Character': require(a['slot'] == 0 and a['coordinates'] == [0], 'Character ME uses coordinate/slot 0')
        if a['type'] == 'texture':
            a['value'] = path(a['value'], filename.parent)
            if check_files: require(Path(a['value']).is_file(), 'Texture missing: ' + a['value'])
        elif a['type'] == 'float': a['value'] = number(a['value'])
        else:
            require(isinstance(a['value'], list) and len(a['value']) == 4, 'Color must be RGBA')
            a['value'] = list(map(number, a['value']))
        token = (a['objectType'], a['slot'], str(a['coordinates']), a['material'], a['property'])
        require(token not in targets, 'Duplicate ME target'); targets.add(token)
    if 'live' in j:
        keys(j['live'], ['controllerRoot', 'character', 'coordinate'], ['controllerRoot', 'character', 'coordinate'], 'live')
        j['live']['controllerRoot'] = path(j['live']['controllerRoot'], filename.parent)
    if check_files: require(Path(j['templateCard']).is_file(), 'Template card missing')
    return j


def plan(j):
    return dict(status='PLANNED_NOT_EXECUTED', name=j['name'], template=j['templateCard'], parameters=j['parameters'],
                appearanceTargets=len(j['appearance']), card=str(Path(j['outputDirectory']) / j['cardName']),
                cardCover=j.get('cardCover', {'mode': 'student-id'}),
                shoeBinding=j.get('shoeBinding', {'mode': 'preserve'}),
                delivery=card_delivery.plan(j['delivery']) if 'delivery' in j else None,
                liveApplied=False, visualAccepted=False)


def patch_card(card, j):
    from kkchara.abmx import get_abmx_modifiers, set_abmx_modifiers, validate_abmx_preset
    coordinate = card['Coordinate'].data; count = len(coordinate)
    guarded = set()
    for g in j['accessoryGuards']:
        for ci in coordinates(g['coordinates'], count):
            part = coordinate[ci]['accessory']['parts'][g['slot']]
            require((part['type'], part['id'], part['parentKey']) == (g['category'], g['id'], g['parent']), 'Accessory stable identity/parent mismatch')
            guarded.add((ci, g['slot']))
    # Native/ME-only edits must preserve opaque coordinate-specific ABMX data.
    # Decode it only when this job actually requests an ABMX edit.
    modifiers = (get_abmx_modifiers(card['KKEx'].data) or []) if any(
        row['binding']['kind'] == 'abmx' for row in j['parameters']) else []
    touched = set(); abmx_changed = False
    for row in j['parameters']:
        b = row['binding']; kind = b['kind']; value = number(row['value'])
        if kind in ('face', 'body'):
            arr = card['Custom'].data[kind]['shapeValue' + kind.title()]
            key = (kind, b['index']); require(key not in touched, 'Overlapping native edits'); touched.add(key)
            arr[b['index']] = value
        elif kind == 'pupil':
            face = card['Custom'].data['face']; require(b['field'] in face, 'Pupil field missing in card')
            face[b['field']] = value
        elif kind == 'abmx':
            same = [m for m in modifiers if m['bone'] == b['bone']]
            require(len(same) <= 1, 'Ambiguous ABMX bone')
            if not same:
                same = [dict(bone=b['bone'], scale=[1., 1., 1.], length=1., position=[0., 0., 0.], rotation=[0., 0., 0.], bone_location=b['boneLocation'])]
                modifiers.extend(same)
            require(same[0]['bone_location'] == b['boneLocation'], 'ABMX bone location mismatch')
            same[0][b['field']][b['axis']] = value; abmx_changed = True
        else:
            for ci in coordinates(b['coordinates'], count):
                require((ci, b['slot']) in guarded, 'Accessory edit requires matching stable guard')
                index = b['adjustment'] * 3 + ('position', 'rotation', 'scale').index(b['field'])
                key = (ci, b['slot'], index, b['axis']); require(key not in touched, 'Overlapping accessory edits'); touched.add(key)
                move = coordinate[ci]['accessory']['parts'][b['slot']]['addMove']
                require(move[:2] == [2, 3] and len(move[2]) == 6, 'Unsupported addMove layout')
                move[2][index][b['axis']] = value
    if abmx_changed:
        set_abmx_modifiers(card['KKEx'].data, validate_abmx_preset(dict(schema='kkchara.abmx-preset.v1', modifiers=modifiers)))
    if not j['appearance']: return
    require(ME in card['KKEx'].data, 'Template needs an existing compatible ME block')
    me = card['KKEx'].data[ME][1]; seen = set()
    lists = {'texture': 'MaterialTexturePropertyList', 'float': 'MaterialFloatPropertyList', 'color': 'MaterialColorPropertyList'}
    for a in j['appearance']:
        for ci in coordinates(a['coordinates'], count):
            if a['objectType'] == 'Accessory': require((ci, a['slot']) in guarded, 'Accessory ME requires stable card guard')
            identity = dict(ObjectType=ME_TYPES[a['objectType']], CoordinateIndex=ci, Slot=a['slot'], MaterialName=a['material'], Property=a['property'])
            token = tuple(identity.values()); require(token not in seen, 'Overlapping ME coordinates'); seen.add(token)
            rows = me.setdefault(lists[a['type']], [])
            matched = [r for r in rows if all(r.get(k) == v for k, v in identity.items())]
            require(len(matched) <= 1, 'Duplicate existing ME row')
            if matched: row = matched[0]
            else: row = identity.copy(); rows.append(row)
            if a['type'] == 'texture':
                payload = Path(a['value']).read_bytes(); require(payload.startswith(b'\x89PNG\r\n\x1a\n'), 'ME texture must be PNG')
                textures = me.setdefault('TextureDictionary', {})
                ids = [i for i, value in textures.items() if value == payload]
                tid = ids[0] if ids else max(textures, default=-1) + 1
                textures[tid] = payload; row['TexID'] = tid
                for key in ('Offset', 'OffsetOriginal', 'Scale', 'ScaleOriginal'): row.setdefault(key, None)
            elif a['type'] == 'float':
                require('ValueOriginal' in row or 'original' in a, 'New ME float needs captured original value')
                row['Value'] = str(a['value']); row.setdefault('ValueOriginal', str(number(a.get('original', 0))))
            else:
                require('ValueOriginal' in row or ('original' in a and isinstance(a['original'], list) and len(a['original']) == 4), 'New ME color needs captured original RGBA')
                row['Value'] = a['value']; row.setdefault('ValueOriginal', list(map(number, a.get('original', [0., 0., 0., 0.]))))


def equal_serialized(actual, expected):
    """Account for card float32 encoding, while comparing every preserved value."""
    if type(expected) is float:
        return actual == struct.unpack('<f', struct.pack('<f', expected))[0] or actual == expected
    if isinstance(expected, dict):
        return isinstance(actual, dict) and actual.keys() == expected.keys() and all(equal_serialized(actual[k], v) for k, v in expected.items())
    if isinstance(expected, (list, tuple)):
        return isinstance(actual, (list, tuple)) and len(actual) == len(expected) and all(equal_serialized(a, b) for a, b in zip(actual, expected))
    return actual == expected


def build(j):
    from kkchara.card import load_card
    out = Path(j['outputDirectory']); require(not out.exists(), 'Refusing existing output directory')
    source_bytes = Path(j['templateCard']).read_bytes()
    card = load_card(j['templateCard']); original_image = card.image or b''
    patch_card(card, j)  # Validate identity before creating output.
    # Apply after all declared ME edits so the outdoor copy receives the final shoe appearance.
    shoes = shoe_binding.apply(card, j.get('shoeBinding', {'mode': 'preserve'}))
    card.image, cover_report = card_cover.prepare(card, j.get('cardCover', {}))
    out.mkdir(parents=True); dump(out / 'resolved-job.json', j)
    dest = out / j['cardName']
    cover_only = not j['parameters'] and not j['appearance'] and not shoes['changed']
    if cover_only:
        # A cover-only job retains the entire native/plugin payload byte for byte.
        require(source_bytes.startswith(original_image), 'Source PNG prefix mismatch')
        dest.write_bytes((card.image or b'') + source_bytes[len(original_image):])
    else:
        card.save(str(dest))
    reread = load_card(str(dest))
    require(reread.image == card.image and reread.face_image == card.face_image and reread.unknown_blockdata == card.unknown_blockdata, 'Card opaque payload changed')
    for name in card.modules:
        try: expected = card[name].data
        except ValueError: continue
        require(equal_serialized(reread[name].data, expected), 'Card roundtrip mismatch: ' + name)
    result = dict(status='CARD_ROUNDTRIP_PASS_PENDING_RUNTIME_RELOAD', card=str(dest), template=j['templateCard'],
                  appliedParameters=len(j['parameters']), appearanceTargets=len(j['appearance']),
                  cardCover=cover_report, shoeBinding=shoes, cardPayloadByteIdentical=cover_only,
                  runtimeReloadVerified=False, visualAccepted=False, gameWritten=False, zipmodChanged=False)
    if 'delivery' in j:
        try:
            result['delivery'] = card_delivery.publish(dest, j['delivery'])
            result.update(gameWritten=result['delivery']['gameWritten'], zipmodChanged=result['delivery']['zipmodChanged'])
        except Exception as exc:
            result.update(status='CARD_ROUNDTRIP_PASS_DELIVERY_FAILED', deliveryError=str(exc))
            dump(out / 'build-result.json', result)
            raise
    dump(out / 'build-result.json', result)
    return result
