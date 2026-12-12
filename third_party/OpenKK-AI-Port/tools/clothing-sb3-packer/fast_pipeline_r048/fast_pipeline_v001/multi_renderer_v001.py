"""Compact renderer partitions of one clothing item and one normal runtime rig.

The union FBX is skeleton authority only. Each drawn mesh retains a compact byte
palette; all source objects, half omissions and material rows remain accounted for.
"""
from collections import Counter
from .runtime_candidate_p35_v002 import load_candidate, candidate_row, pin, require
from .util import read_json

SCHEMA = 'kkchara.clothing-renderer-partition.v1'

def validate_renderer_palette(count, renderer):
    # SB3's ImportedVertex uses byte palette indices. The shared hierarchy is
    # not such a palette and must never be subjected to this input-format limit.
    require(0 < count < 256,
            f'Renderer {renderer} has {count} palette bones; use compact renderer partitions under the same slot and shared rig. '
            'This is the SB3 FBX import palette limit, not a game or shared skeleton limit; do not prune weights/bones.')

def enabled(document):
    return 'rendererPartition' in document.get('candidateAuthority', {})

def report_key(renderer):
    return renderer['stateKind'] + ('-' + renderer['candidateSlotId'] if renderer.get('candidateSlotId') else '')

def renderer_row(document, renderer, union_row=None):
    authority = document['candidateAuthority']
    if enabled(document):
        part = authority['rendererPartition']
        return candidate_row(load_candidate(part['receipt']), renderer['candidateSlotId'])
    return union_row or candidate_row(load_candidate(authority['receipt']), authority['slotId'])

def validate(document, union_row):
    part = document['candidateAuthority']['rendererPartition']
    require(set(part) == {'schema','receipt','slotIds'} and part['schema'] == SCHEMA, 'Invalid renderer partition contract')
    ids = part['slotIds'];require(len(ids)>1 and len(ids)==len(set(ids)), 'Partition requires distinct renderer chunks')
    receipt = load_candidate(part['receipt']);whole = load_candidate(document['candidateAuthority']['receipt'])
    a = read_json(pin(whole['intake']));b = read_json(pin(receipt['intake']))
    whole_slot = next(s for s in a['slots'] if s['id']==union_row['id'])
    specs = [next(s for s in b['slots'] if s['id']==i) for i in ids]
    for state in ('normal','half'):
        require(a['sources'][state]==b['sources'][state], 'Partition source/options differ from union source')
        objects = [n for s in specs for n in s[state+'Objects']]
        require(len(objects)==len(set(objects)) and set(objects)==set(whole_slot[state+'Objects']), 'Partition loses or duplicates source objects: '+state)
    require(Counter(n for s in specs for n in s.get('normalOnlyObjects',[])) == Counter(whole_slot.get('normalOnlyObjects',[])), 'Partition half omissions differ')
    normal_skin=read_json(pin(union_row['normal']['preparedSkin']))['renderers'][0]
    rests={r['path']:r['matrix'] for r in normal_skin['rigRestRows']}
    states=document['candidateAuthority']['stateSemantics']['supportedStateKinds']
    mappings=document['slot']['rendererMappings']
    require(Counter((m['candidateSlotId'],m['stateKind']) for m in mappings)==Counter((i,s) for i in ids for s in states), 'Each partition needs exactly one renderer per supported state')
    result=[]
    for i in ids:
        row=candidate_row(receipt,i)
        require((row['makerCategory'],row['makerSlot'])==(union_row['makerCategory'],union_row['makerSlot']), 'Partition cannot change Maker slot')
        for state in states:
            require(row[state]['source']==union_row[state]['source'], 'Partition source pin differs')
            skin=read_json(pin(row[state]['preparedSkin']))['renderers'][0]
            validate_renderer_palette(len(skin['orderedPaletteFullPaths']), i + '/' + state)
            for r in skin['rigRestRows']:
                require(r['path'] in rests and max(abs(x-y) for ar,br in zip(r['matrix'],rests[r['path']]) for x,y in zip(ar,br))<=0.00001, 'Partition rest differs from sole normal rig: '+r['path'])
            result.append({'slotId':i,'state':state,'paletteCount':len(skin['orderedPaletteFullPaths']),'preparedSkin':row[state]['preparedSkin']})
    return {'schema':SCHEMA,'oneMakerEntry':True,'oneNormalRuntimeRig':True,'sourceObjectPartitionExact':True,'meshes':result}
