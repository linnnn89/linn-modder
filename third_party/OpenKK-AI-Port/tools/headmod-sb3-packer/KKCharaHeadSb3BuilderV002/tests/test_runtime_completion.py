import copy
import json
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import calibration_stage as calibration
import runtime_profile as profile
import normals_stage as shading
import head_me


class CalibrationTests(unittest.TestCase):
    def job(self):
        return calibration.load_job(ROOT/'examples/ema-calibration-neck.json')

    def test_real_neck_sample_recovers_measured_value(self):
        result=calibration.solve(self.job())
        self.assertAlmostEqual(result['parameters'][0]['value'],.01981741260737783,places=12)
        self.assertFalse(result['runtimeVerified'])

    def test_legal_bound_reports_unreachable_target(self):
        j=self.job();j['controls'][0]['upper']=.005
        r=calibration.solve(j)
        self.assertAlmostEqual(r['parameters'][0]['value'],.005)
        self.assertFalse(r['allPredictedWithinTolerance'])

    def test_unresponsive_native_slider_rejected(self):
        j=self.job();j['samples'][0]['metrics']=j['baseline'].copy()
        with self.assertRaisesRegex(ValueError,'Unresponsive'):calibration.solve(j)

    def test_coupled_width_height_depth(self):
        j=self.job();matrix=np.array([[.1,.03,0],[.1,0,.01],[.02,.01,.08]])
        j['metrics']=[dict(name=n,target=float(v),tolerance=.00001,unit='m') for n,v in zip(['w','h','d'],np.array([.2,.2,.2])+matrix@np.array([.1,-.2,.3]))]
        j['baseline']=dict(w=.2,h=.2,d=.2);j['controls']=[];j['samples']=[]
        for i in range(3):
            name=str(i);j['controls'].append(dict(name=name,binding=dict(kind='face',index=i),value=.5,lower=0.,upper=1.))
            j['samples'].append(dict(control=name,value=.6,metrics=dict(zip(['w','h','d'],.2+matrix[:,i]*.1))))
        r=calibration.solve(j)
        np.testing.assert_allclose([p['value'] for p in r['parameters']],[.6,.3,.8],atol=1e-9)


class ShadingTests(unittest.TestCase):
    def fixture(self):
        p=np.array([[0,0,0],[1,0,0],[0,1,0],[3,0,0],[4,0,0],[3,1,0]],float)
        n=np.tile([0.,0.,1.],(6,1));t=np.tile([1.,0.,0.,1.],(6,1))
        return p,n,t,p[:,:2].copy(),np.array([[0,1,2],[3,4,5]])

    def test_zero_expression_has_zero_shading_delta(self):
        p,n,t,uv,tri=self.fixture();_,_,delta,_=shading.reconstruct(p,n,t,uv,tri,[p*0])
        self.assertTrue(np.all(delta==0))

    def test_disconnected_static_region_stays_zero(self):
        p,n,t,uv,tri=self.fixture();dp=p*0;dp[2,2]=.5
        _,_,delta,_=shading.reconstruct(p,n,t,uv,tri,[dp])
        self.assertGreater(np.linalg.norm(delta[:3,:3]),0)
        self.assertTrue(np.all(delta[3:]==0));np.testing.assert_array_equal(n,np.tile([0.,0.,1.],(6,1)))

    def test_degenerate_uv_tangent_is_finite_and_orthogonal(self):
        p,n,t,uv,tri=self.fixture();t[0]=np.nan;uv[:]=0
        fixed,bad,delta,_=shading.reconstruct(p,n,t,uv,tri,[p*0])
        self.assertEqual(int(bad.sum()),1);self.assertTrue(np.isfinite(fixed).all())
        self.assertAlmostEqual(float(fixed[0,:3]@n[0]),0)
        self.assertTrue(np.isfinite(delta).all())


class ProfileTests(unittest.TestCase):
    def job(self):return profile.load_job(ROOT/'examples/ema-runtime-profile.json')

    def test_native_pupil_edit_preserves_coordinate_specific_abmx(self):
        import msgpack, lz4.block, struct
        from types import SimpleNamespace
        from kkchara.abmx import ABMX_PLUGIN_GUID, ABMX_PLUGIN_VERSION, ABMX_BONE_DATA_KEY, ABMX_LZ4_EXTENSION_CODE
        raw=msgpack.packb([['ExistingBone', [[[1.,1.,1.],1.,[0.,0.,0.],[0.,0.,0.]], [[1.1,1.,1.],1.,[0.,0.,0.],[0.,0.,0.]]],1]],use_bin_type=True,use_single_float=True)
        data={ABMX_PLUGIN_GUID:[ABMX_PLUGIN_VERSION,{ABMX_BONE_DATA_KEY:msgpack.ExtType(ABMX_LZ4_EXTENSION_CODE,b'\xd2'+struct.pack('>I',len(raw))+lz4.block.compress(raw,store_size=False))}]}
        card={'Coordinate':SimpleNamespace(data=[{}]),'Custom':SimpleNamespace(data={'face':{'pupilWidth':.5}}),'KKEx':SimpleNamespace(data=data)}
        before=copy.deepcopy(data)
        profile.patch_card(card,{'accessoryGuards':[],'appearance':[],'parameters':[{'binding':{'kind':'pupil','field':'pupilWidth'},'value':1.1}]})
        self.assertEqual(card['Custom'].data['face']['pupilWidth'],1.1)
        self.assertEqual(card['KKEx'].data,before)

    def test_plan_does_not_create_output(self):
        j=self.job()
        with tempfile.TemporaryDirectory() as d:
            j['outputDirectory']=str(Path(d)/'missing');profile.plan(j)
            self.assertFalse(Path(j['outputDirectory']).exists())

    def test_actual_card_patches_preserve_unrelated_fields(self):
        from kkchara.card import load_card
        j=self.job();card=load_card(j['templateCard']);body=copy.deepcopy(card['Custom'].data['body'])
        unknown=copy.deepcopy(card.unknown_blockdata);coordinate=copy.deepcopy(card['Coordinate'].data)
        profile.patch_card(card,j)
        original_head=body['shapeValueBody'][1];body_after=copy.deepcopy(card['Custom'].data['body']);body_after['shapeValueBody'][1]=original_head
        self.assertEqual(body_after,body);self.assertEqual(card.unknown_blockdata,unknown)
        for ci,co in enumerate(card['Coordinate'].data):
            self.assertEqual(co['clothes'],coordinate[ci]['clothes'])
            for slot in [0,1]: self.assertEqual(co['accessory']['parts'][slot]['addMove'][2][2],[1.0399999618530273]*3)

    def test_wrong_accessory_id_is_rejected_before_output(self):
        from kkchara.card import load_card
        j=self.job();j['accessoryGuards'][0]['id']+=1
        with self.assertRaisesRegex(ValueError,'stable identity'):profile.patch_card(load_card(j['templateCard']),j)

    def test_existing_me_st_is_preserved(self):
        from kkchara.card import load_card
        j=self.job();j['parameters']=[];j['appearance']=j['appearance'][:1]
        card=load_card(j['templateCard']);a=j['appearance'][0]
        row=next(r for r in card['KKEx'].data[profile.ME][1]['MaterialTexturePropertyList'] if r['MaterialName']==a['material'] and r['Property']==a['property'])
        row['Offset']=[.1,.2];row['Scale']=[.8,.9]
        profile.patch_card(card,j);self.assertEqual(row['Offset'],[.1,.2]);self.assertEqual(row['Scale'],[.8,.9])

    def test_abmx_merge_keeps_existing_neck_and_unknown_me(self):
        from kkchara.card import load_card
        from kkchara.abmx import get_abmx_modifiers
        j=self.job();j['templateCard']=str(Path(j['templateCard']).with_name('[openkk] Sakuraba Ema Headmod v1.0.5 NeckFit Test.png'))
        card=load_card(j['templateCard']);before=copy.deepcopy(card['KKEx'].data[profile.ME]);old=get_abmx_modifiers(card['KKEx'].data)
        j['appearance']=[];j['parameters']=[dict(binding=dict(kind='abmx',bone='cf_J_FaceBase',field='scale',axis=2,boneLocation=1),value=1.22)]
        profile.patch_card(card,j);after=get_abmx_modifiers(card['KKEx'].data)
        self.assertEqual(next(m for m in old if m['bone']=='cf_j_neck'),next(m for m in after if m['bone']=='cf_j_neck'))
        self.assertEqual(card['KKEx'].data[profile.ME],before)


class MEAdapterTests(unittest.TestCase):
    def data(self):
        j=profile.load_job(ROOT/'examples/ema-runtime-profile.json');r=head_me.backend()
        p=ROOT.parents[1]/'artifacts/sakuraba-ema-koikatu-port/41-hair-nohat-me-20260907-v001/before-inventory.json'
        return j,json.loads(p.read_text(encoding='utf-8')),r

    def test_real_head_hair_hat_inventory_maps_without_writes(self):
        j,inv,r=self.data();self.assertEqual(len(head_me.targets(j,inv,r.core)),15)

    def test_wrong_renderer_rejected(self):
        j,inv,r=self.data();j['appearance'][0]['renderers']=['foreign_body']
        with self.assertRaisesRegex(ValueError,'Renderer scope'):head_me.targets(j,inv,r.core)

    def test_wrong_shader_rejected(self):
        j,inv,r=self.data();j['appearance'][0]['shader']='other'
        with self.assertRaisesRegex(ValueError,'Shader mismatch'):head_me.targets(j,inv,r.core)

    def test_coordinate_mismatch_rejected(self):
        j,inv,r=self.data();j['live']['coordinate']=6
        with self.assertRaisesRegex(ValueError,'coordinate mismatch'):head_me.targets(j,inv,r.core)

    def simulated_apply(self, fail_readback=False):
        j,inv,r=self.data()
        item=next(a for a in j['appearance'] if a['type']=='float')
        j['appearance']=[item];a,record,prop=head_me.targets(j,inv,r.core)[0]
        old=prop['current'];item['value']=float(old)+.1
        commands=[]
        class Session:
            def call(self,action,fields=None):
                commands.append((action,fields))
                if action=='inventory':return copy.deepcopy(inv)
                if action=='resolve':return {'selection':{'targetCount':1,'selectionDigest':'test-selection'}}
                if action=='set-float':
                    if fields['expectedInventoryId']!=inv['inventoryId'] or fields['expectedSelectionDigest']!='test-selection' or fields['expectedTargetCount']!=1:raise ValueError('Missing guard')
                    prop['current']=old if fail_readback else str(fields['floatValue'])
                    return {'mutation':{'transactionId':'own-test-transaction'}}
                if action=='revert-last':
                    if fields['transactionId']!='own-test-transaction':raise ValueError('Wrong transaction')
                    prop['current']=old;return {}
                raise ValueError(action)
        with tempfile.TemporaryDirectory() as d:
            j['outputDirectory']=str(Path(d)/'apply')
            with patch.object(head_me,'backend',return_value=r),patch.object(r,'Session',return_value=Session()):
                if fail_readback:
                    with self.assertRaisesRegex(ValueError,'readback failed'):head_me.apply(j)
                    result=json.loads((Path(j['outputDirectory'])/'build-result.json').read_text(encoding='utf-8'))
                    self.assertEqual(result['rollback'],'OWN_TRANSACTIONS_REVERTED')
                else:
                    result=head_me.apply(j);self.assertEqual(result['status'],'ME_READBACK_PASS_PENDING_VISUAL_REVIEW')
                self.assertFalse(result['cardSaved'])
        return commands

    def test_apply_uses_inventory_selection_guards(self):
        commands=self.simulated_apply();self.assertEqual(sum(a=='set-float' for a,f in commands),1)

    def test_readback_failure_reverts_own_transaction(self):
        commands=self.simulated_apply(True);self.assertEqual(sum(a=='revert-last' for a,f in commands),1)


if __name__=='__main__':unittest.main()
