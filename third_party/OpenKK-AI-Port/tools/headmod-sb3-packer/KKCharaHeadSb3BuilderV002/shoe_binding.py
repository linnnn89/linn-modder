"""Copy a resolved mod shoe to the outdoor slot, including its card-level appearance."""
import copy
import msgpack

from head_builder import require, keys

RESOLVER = 'com.bepis.sideloader.universalautoresolver'
ME = 'com.deathweasel.bepinex.materialeditor'


def validate(config):
    keys(config, ['mode', 'coordinates'], ['mode'], 'shoeBinding')
    require(config['mode'] in ('preserve', 'same-as-indoor'), 'Unknown shoeBinding mode')
    value = config.setdefault('coordinates', 'all')
    require(value == 'all' or (isinstance(value, list) and value and
            all(type(i) is int and i >= 0 for i in value) and len(value) == len(set(value))),
            'shoeBinding.coordinates must be all or unique coordinate indices')
    return config


def scoped(row, coordinate, slot):
    return isinstance(row, dict) and (row.get('ObjectType'), row.get('CoordinateIndex'), row.get('Slot')) == (1, coordinate, slot)


def apply(card, config):
    mode = config.get('mode', 'preserve')
    if mode == 'preserve':
        return dict(mode=mode, changed=False, coordinates=[])
    require(mode == 'same-as-indoor', 'Unknown shoeBinding mode')
    coords = card['Coordinate'].data
    selection = config.get('coordinates', 'all')
    selected = list(range(len(coords))) if selection == 'all' else selection
    require(all(0 <= i < len(coords) for i in selected), 'Shoe coordinate out of range')
    extra = card['KKEx'].data
    require(RESOLVER in extra and isinstance(extra[RESOLVER][1].get('info'), list),
            'same-as-indoor requires resolved source mod shoes')
    resolver = extra[RESOLVER][1]
    decoded = [msgpack.unpackb(raw, raw=False, strict_map_key=False) for raw in resolver['info']]
    require(all(isinstance(row, dict) and isinstance(row.get('Property'), str) for row in decoded),
            'Invalid Sideloader resolver record')
    me = extra[ME][1] if ME in extra else {}
    report = dict(mode=mode, changed=False, coordinates=[])
    for ci in selected:
        parts = coords[ci]['clothes']['parts']
        require(len(parts) > 8, 'Card lacks indoor/outdoor shoe slots')
        source_prefix = f'outfit{ci}.ChaFileClothes.ClothesShoesInner'
        dest_prefix = f'outfit{ci}.ChaFileClothes.ClothesShoesOuter'
        source_rows = [row for row in decoded if row['Property'].startswith(source_prefix)]
        primary = [row for row in source_rows if row['Property'] == source_prefix]
        require(len(primary) == 1 and primary[0].get('CategoryNo') == 112 and primary[0].get('ModID'),
                f'Coordinate {ci}: expected one category-112 indoor mod shoe reference')
        require(parts[7]['id'] == primary[0].get('Slot'),
                f'Coordinate {ci}: indoor shoe ID differs from its stable Sideloader reference')
        require(len({row['Property'] for row in source_rows}) == len(source_rows), 'Duplicate source shoe references')
        copies = copy.deepcopy(source_rows)
        for row in copies:
            row['Property'] = dest_prefix + row['Property'][len(source_prefix):]
        copied_raw = [msgpack.packb(row, use_bin_type=True) for row in copies]
        previous = [raw for raw, row in zip(resolver['info'], decoded) if row['Property'].startswith(dest_prefix)]
        changed = parts[8] != parts[7] or previous != copied_raw
        # Keep unrelated encoded records byte-identical, including other outfits and accessories.
        if previous != copied_raw:
            kept = [(raw, row) for raw, row in zip(resolver['info'], decoded)
                    if not row['Property'].startswith(dest_prefix)]
            resolver['info'] = [raw for raw, _ in kept] + copied_raw
            decoded = [row for _, row in kept] + copies
        parts[8] = copy.deepcopy(parts[7])
        counts = {}
        for name, rows in list(me.items()):
            if not isinstance(rows, list):
                continue
            source = [row for row in rows if scoped(row, ci, 7)]
            old = [row for row in rows if scoped(row, ci, 8)]
            if not source and not old:
                continue
            for row in source:
                if row.get('TexID') is not None:
                    require(row['TexID'] in me.get('TextureDictionary', {}), 'Source shoe ME texture ID is missing')
            new = copy.deepcopy(source)
            for row in new:
                row['Slot'] = 8
            if old != new:
                # Remove obsolete outdoor settings and copy complete rows, including ST/original values.
                me[name] = [row for row in rows if not scoped(row, ci, 8)] + new
                changed = True
            counts[name] = len(new)
        report['coordinates'].append(dict(coordinate=ci, sourceSlot=7, targetSlot=8,
            category=112, id=parts[7]['id'], guid=primary[0]['ModID'],
            copiedResolverRows=len(copies), copiedMERows=counts, changed=changed))
        report['changed'] |= changed
    return report
