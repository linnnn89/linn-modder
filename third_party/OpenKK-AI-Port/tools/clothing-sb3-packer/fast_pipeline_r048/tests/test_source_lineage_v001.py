import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001 import source_lineage_v001 as lineage
from fast_pipeline_v001.half_weight_reuse_v001 import vertex_map_tsv


def surface(points):
    return {'positions': [[i, 0., 0.] for i in range(8)], 'materialSlots': ['cloth'],
            'submeshPolygonMembership': [{'polygon': i, 'vertices': p, 'materialSlot': 0} for i,p in enumerate(points)],
            'uvLayers': [{'name': 'UVMap', 'coordinates': [[0.,0.] for p in points for v in p]}]}


def fixture():
    normal = surface([[0,1,2,3], [4,7,6,5]])
    half = surface([[3,2,1,0], [4,7,6,5], [0,1,5,4]])
    value = {'schema': 'kkchara.p3.source-half-normal-lineage.v1', 'normalVertexCount':8, 'halfVertexCount':8,
             'mappingComplete':True, 'injective':True, 'halfToNormal':list(range(8)), 'object':'cloth',
             'newHalfBoundaryRimFaces':[2], 'historicallyReversedFaces':[0], 'vertices':[], 'faces':[]}
    for v in range(8):
        value['vertices'].append({'halfVertex':v, 'normalVertex':v, 'sourceObject':'cloth',
            'halfExteriorVertex':v%4, 'normalExteriorVertex':v%4,
            'constructionLayer':'MAIN_CLOTH_EXTERIOR' if v<4 else 'V005_GENERATED_MAIN_CLOTH_LINING'})
    for i,p in enumerate(half['submeshPolygonMembership']):
        value['faces'].append({'halfFace':i, 'halfVertices':p['vertices'], 'mappedNormalVertices':p['vertices'],
            'faceRole':i, 'materialSlot':0, 'materialName':'cloth', 'uv':{'UVMap':[[0.,0.]]*4},
            'normalSameVertexSetFace':i if i<2 else None, 'normalSameOrientedFace':1 if i==1 else None,
            'orientationRelativeToNormal':['REVERSED_BY_HISTORICAL_HALF_FACE_NORMAL_RECALC','SAME','NEW_HALF_BOUNDARY_RIM'][i],
            'construction':'V005_NEW_HALF_CUT_BOUNDARY_RIM' if i==2 else 'RETAINED_OR_DERIVED_CORRESPONDING_FACE',
            'normalParentExteriorFace':0})
    return value, normal, half


def raw_positions(points):
    transform = {name:[0,0,0] for name in ('Lcl Translation','Lcl Rotation','GeometricTranslation','GeometricRotation',
                 'PreRotation','PostRotation','RotationOffset','RotationPivot','ScalingOffset','ScalingPivot')}
    transform.update({'Lcl Scaling':[1,1,1], 'GeometricScaling':[1,1,1], 'RotationOrder':[0], 'InheritType':[1]})
    return {'positions':points, 'modelTransform':transform}


class SourceLineageTests(unittest.TestCase):
    def test_proved_new_rim_and_historical_reverse(self):
        self.assertEqual((1,1), lineage.validate_source_faces(*fixture()))

    def test_bad_rim_layer_parent_uv_orientation_and_map_rejected(self):
        for variant in ('parent','uv','orientation','map','layer','count','unproved_face'):
            with self.subTest(variant=variant):
                v,n,h=fixture()
                if variant=='parent': v['vertices'][5]['halfExteriorVertex']=2
                if variant=='uv': v['faces'][2]['uv']['UVMap']=[[1.,0.]]*4
                if variant=='orientation': v['faces'][0]['orientationRelativeToNormal']='SAME'
                if variant=='map': v['halfToNormal'][4]=0
                if variant=='layer': v['vertices'][5]['constructionLayer']='RETAINED_ORIGINAL_COMPONENT'
                if variant=='count': v['halfVertexCount']=7
                if variant=='unproved_face': v['faces'][2]['construction']='UNKNOWN'
                with self.assertRaises(ValueError): lineage.validate_source_faces(v,n,h)

    def test_labelled_permutation_proves_real_export_order(self):
        source = surface([[0,1,2,3], [4,7,6,5]])
        order=[1,0,2,3,4,5,6,7]
        stage=copy.deepcopy(source)
        stage['positions']=[source['positions'][v] for v in order]
        for p in stage['submeshPolygonMembership']: p['vertices']=[order.index(v) for v in p['vertices']]
        witness={'source':source,'staging':stage,'stagingToSource':order,'stagingFacesToSource':[0,1]}
        prepared={**stage,'vertexCount':8}
        result=lineage.prove_domain(witness,prepared,raw_positions(stage['positions']))
        self.assertEqual(1,result[0])
        witness['stagingToSource']=list(range(8))
        with self.assertRaises(ValueError): lineage.prove_domain(witness,prepared,raw_positions(stage['positions']))

    def test_same_state_imports_do_not_require_half_normal_position_equality(self):
        skin={'vertexCount':3, 'materialSlots':['cloth'],
              'submeshPolygonMembership':[{'polygon':0,'vertices':[0,1,2],'materialSlot':0}],
              'uvLayers':[{'name':'UVMap','coordinates':[[0.,0.]]*3}]}
        proof={'status':lineage.STATUS,'halfToNormalControlPoints':[2,0,1],'uvLayers':['UVMap']}
        normal=[[0.,0.,0.],[1.,0.,0.],[2.,0.,0.]]
        half=[[2.,0.,3.],[0.,0.,3.],[1.,0.,3.]]
        def rows(points):
            return [{'submesh':0,'vertex':i,'position':p,'uv':[[0.,0.]],'material':'cloth'} for i,p in enumerate(points)]
        result=lineage.expand_proved_imports(skin,skin,rows(normal),rows(half),proof,raw_positions(normal),raw_positions(half),'IDENTITY')
        self.assertEqual([2,0,1],[r['normalVertex'] for r in result['rows']])
        self.assertFalse(result['normalHalfPositionEqualityRequired'])
        self.assertEqual('0\t0\t0\t2',vertex_map_tsv(result).splitlines()[0])
        bad=rows(half); bad[0]['position']=[7.,8.,9.]
        with self.assertRaises(ValueError):
            lineage.expand_proved_imports(skin,skin,rows(normal),bad,proof,raw_positions(normal),raw_positions(half),'IDENTITY')
        ambiguous=copy.deepcopy(normal); ambiguous[1]=ambiguous[0]
        with self.assertRaises(ValueError):
            lineage.expand_proved_imports(skin,skin,rows(ambiguous),rows(half),proof,raw_positions(ambiguous),raw_positions(half),'IDENTITY')

    def test_unknown_pivot_is_not_fitted_away(self):
        raw=raw_positions([[0,0,0]])
        raw['modelTransform']['RotationPivot']=[1,0,0]
        with self.assertRaises(ValueError): lineage.imported_positions(raw)


if __name__=='__main__': unittest.main()
