"""Read-only, labelled source-to-staging replay using the pinned P3 primitives."""
import json
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'KKCharaP35RuntimeCandidateV002'))
import blender_candidate as producer


def snapshot(mesh):
    return {
        'positions': [list(v.co) for v in mesh.vertices],
        'materialSlots': [m.name for m in mesh.materials],
        'submeshPolygonMembership': [{'polygon': p.index, 'vertices': list(p.vertices), 'materialSlot': p.material_index}
                                     for p in mesh.polygons],
        'uvLayers': [{'name': layer.name, 'coordinates': [list(c.uv) for c in layer.data]} for layer in mesh.uv_layers],
    }


def main():
    job = producer.read(Path(sys.argv[sys.argv.index('--') + 1]))
    receipt = producer.read(producer.pinned(job['receipt']))
    intake = producer.read(producer.pinned(receipt['intake']))
    lineage = producer.read(producer.pinned(job['lineage']))
    producer.ROOT_CLOSURE = producer.read(producer.pinned(receipt['outputRootClosure']))
    slot = next(s for s in intake['slots'] if s['id'] == lineage['slot'])
    output = Path(job['output'])
    result = {'schema': 'kkchara.source-staging-lineage-witness.v1', 'receipt': job['receipt'],
              'lineage': job['lineage'], 'states': {}, 'sourceModified': False}
    for state in ('normal', 'half'):
        source = producer.pinned(lineage['sources'][state])
        producer.require(slot[state + 'Objects'] == [lineage['object']], 'Lineage supports one explicit source object per state')
        producer.require(intake['sources'][state]['blend'] == lineage['sources'][state], 'Lineage source differs from export intake')
        bpy.ops.wm.open_mainfile(filepath=str(source), load_ui=False, use_scripts=False)
        j, s, meshes, rig = producer.projection(intake, state, slot, output.parent)
        producer.evaluation.establish_visible_evaluated_source_state(j, s)
        mesh = meshes[0]
        before = snapshot(mesh.data)
        for name, domain, size in (('__kk_lineage_vertex', 'POINT', len(mesh.data.vertices)),
                                    ('__kk_lineage_face', 'FACE', len(mesh.data.polygons))):
            producer.require(mesh.data.attributes.get(name) is None, 'Source label collision')
            attr = mesh.data.attributes.new(name, 'INT', domain)
            attr.data.foreach_set('value', list(range(size)))
        staged, reports = producer.legacy.prepare_export_meshes(meshes, s, rig)
        staged = staged[0]
        result['states'][state] = {'source': before, 'staging': snapshot(staged.data),
            'stagingToSource': [a.value for a in staged.data.attributes['__kk_lineage_vertex'].data],
            'stagingFacesToSource': [a.value for a in staged.data.attributes['__kk_lineage_face'].data],
            'normalization': reports}
        producer.pinned(lineage['sources'][state])
    producer.write_new(output, result)
    print('PASS_LABELLED_SOURCE_STAGING_LINEAGE_WITNESS_V001')


if __name__ == '__main__':
    main()
