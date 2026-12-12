"""Pinned P3 motion intent must survive P5; a static fallback is a failure."""
from pathlib import Path
from .util import read_json, require_file

def validate_p3_dynamics(slot, seed):
    pin = slot.get('p3Dynamics')
    if pin is None:
        if slot.get('runtime', {}).get('dynamicBoneRequired') and slot.get('route') == 'CLOTHING':
            raise ValueError('P3_DYNAMIC_HANDOFF_REQUIRED: dynamic clothing needs its P3 motion intent')
        return
    doc = read_json(require_file(Path(pin['path']), sha256=pin['sha256'], label='P3 dynamics handoff'))
    if doc.get('schema') != 'kkchara.p3-dynamics-handoff.v1' or doc.get('slotId') != slot['id']:
        raise ValueError('P3 dynamics handoff identity mismatch')
    if doc.get('mode') == 'STATIC':
        if not doc.get('reason') or seed['expectedDynamicBoneCount'] or slot['runtime'].get('dynamicBoneRequired'):
            raise ValueError('P3 static decision conflicts with declared dynamics')
        return
    if doc.get('mode') != 'DYNAMIC_REQUIRED' or not slot['runtime'].get('dynamicBoneRequired'):
        raise ValueError('P3 dynamic intent cannot be omitted or downgraded')
    rows = doc.get('chains', [])
    roots = [r['rootPath'] for r in rows]
    if not roots or len(roots) != len(set(roots)):
        raise ValueError('P3 dynamic chains missing or duplicated')
    plan = read_json(require_file(Path(seed['dynamicPlanJson']), sha256=seed['dynamicPlanSha256'], label='P5 dynamic plan'))
    actual = [r['rootPath'] for r in plan.get('dynamicBones', [])]
    if plan.get('schema') != 'kkchara.p5-dynamic-plan.v2' or len(actual) != len(set(actual)) or set(actual) != set(roots) or len(actual) != seed['expectedDynamicBoneCount']:
        raise ValueError('P3_P5_DYNAMIC_COVERAGE_MISMATCH: required motion chains were dropped or added')
    for row in rows:
        if not row.get('anchorPath') or not row.get('weightedObjects') or not row.get('states') or row.get('simulationStartsAt') != row['rootPath']:
            raise ValueError('P3 chain needs anchor, weighted objects, states and actual simulation root')
