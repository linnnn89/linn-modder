import copy,json,tempfile,unittest
from pathlib import Path
from test_native_aux_affine_v005 import NativeAuxAffineTests
from fast_pipeline_v001.native_aux_affine_v005 import prepare_implant_override,apply_implant_override
from fast_pipeline_v001.p3_dynamics_v047 import validate_p3_dynamics
from fast_pipeline_v001.util import sha256_file

class AffineDynamicsTests(unittest.TestCase):
 def test_physical_root_and_all_reference_paths_preserve_parameters(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);fixture=NativeAuxAffineTests();fixture.setUp();seed,p4=fixture.setup_seed(root,dynamics=1)
   row=dict(ownerPath='.',rootPath='rig/parent/aux',damping=.234,colliderPaths=['rig/parent/aux/collider'],exclusionPaths=['rig/parent/aux/excluded'],notRollPaths=['rig/parent/aux/child'],referenceObjectPath='rig/parent')
   plan=dict(schema='kkchara.p5-dynamic-plan.v2',dynamicBones=[row]);path=root/'dyn.json';path.write_text(json.dumps(plan));seed.update(dynamicPlanJson=str(path),dynamicPlanSha256=sha256_file(path));before=copy.deepcopy(seed)
   override=prepare_implant_override(p4,seed,root/'out');p4['candidateAuthority']['skinV002']['p5ImplantMappingOverride']=override
   result=apply_implant_override(seed,p4);actual=json.loads(Path(result['dynamicPlanJson']).read_text())['dynamicBones'][0]
   self.assertEqual(seed,before);self.assertEqual(json.loads(path.read_text()),plan)
   self.assertEqual(actual['rootPath'],'rig/parent/__kk_aux_affine__aux/aux');self.assertEqual(actual['implantRootPath'],'rig/parent/__kk_aux_affine__aux')
   self.assertEqual(actual['damping'],.234);self.assertEqual(actual['referenceObjectPath'],'rig/parent')
   for key in ['colliderPaths','exclusionPaths','notRollPaths']:self.assertIn('/__kk_aux_affine__aux/aux/',actual[key][0])
   changed=Path(result['dynamicPlanJson']);data=json.loads(changed.read_text());data['dynamicBones'][0]['damping']=.99;changed.write_text(json.dumps(data));override['derivedDynamics']['sha256']=sha256_file(changed)
   with self.assertRaisesRegex(ValueError,'exact path derivation'):apply_implant_override(seed,p4)
 def test_required_clothing_cannot_omit_p3(self):
  with self.assertRaisesRegex(ValueError,'P3_DYNAMIC_HANDOFF_REQUIRED'):
   validate_p3_dynamics(dict(route='CLOTHING',runtime=dict(dynamicBoneRequired=True)),{})
 def test_p3_cannot_silently_drop_a_chain(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);p=root/'p3.json';d=root/'p5.json'
   p.write_text(json.dumps(dict(schema='kkchara.p3-dynamics-handoff.v1',slotId='skirt',mode='DYNAMIC_REQUIRED',chains=[dict(rootPath='rig/aux')])));d.write_text(json.dumps(dict(schema='kkchara.p5-dynamic-plan.v2',dynamicBones=[])))
   with self.assertRaisesRegex(ValueError,'COVERAGE_MISMATCH'):
    validate_p3_dynamics(dict(id='skirt',p3Dynamics=dict(path=str(p),sha256=sha256_file(p)),runtime=dict(dynamicBoneRequired=True)),dict(dynamicPlanJson=str(d),dynamicPlanSha256=sha256_file(d),expectedDynamicBoneCount=0))

if __name__=='__main__':unittest.main()
