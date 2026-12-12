import copy,json,sys,tempfile,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fast_pipeline_v001.local_accessory_candidate_v001 import anchor_rows,validate_native,pin_path,validate_slot,validate_staged_fbx
class NativeAnchorTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
  self.capture={'schema':'kkchara.native-body-snapshot.v1','bones':[{'path':'character/Body/cf_j_root/parent','currentRootMatrix':[2,0,0,1,0,3,0,2,0,0,4,3,0,0,0,1]}]}
  self.catalog={'schema':'kkchara.koikatu-native-template-structure-catalog.v1','roots':[{'nodes':[{'path':'native/cf_j_root/parent/anchor','localPosition':[.1,.2,.3],'localRotation':[0,0,0,1],'localScale':[1,1,1]}]}]}
 def save(self,name,value):
  p=self.root/name;p.write_text(json.dumps(value));return pin_path(p)
 def facts(self):
  a=self.save('capture.json',self.capture);b=self.save('catalog.json',self.catalog)
  return {'schema':'kkchara.candidate-native-maker-anchor.v1','capture':a,'catalog':b,'anchors':anchor_rows(a,b,['anchor'])}
 def test_anchor_uses_captured_parent_full_matrix_and_inverse(self):
  d=self.facts();r=d['anchors'][0];w=np.array(r['runtimeAnchorWorldMatrix']).reshape(4,4)
  self.assertTrue(np.allclose(w[3,:3],[1.2,2.6,4.2]));self.assertTrue(np.allclose(w@np.array(r['payloadRootLocalMatrix']).reshape(4,4),np.eye(4)))
  validate_native(self.save('facts.json',d))
 def test_identity_placeholder_rejected(self):
  d=self.facts();d['anchors'][0]['payloadRootLocalMatrix']=np.eye(4).reshape(-1).tolist()
  with self.assertRaisesRegex(ValueError,'differ'):validate_native(self.save('bad.json',d))
 def test_ambiguous_capture_parent_rejected(self):
  self.capture['bones'].append(copy.deepcopy(self.capture['bones'][0]))
  with self.assertRaisesRegex(ValueError,'ambiguous'):self.facts()
 def test_captured_parent_change_invalidates_existing_anchor(self):
  d=self.facts();self.capture['bones'][0]['currentRootMatrix'][3]+=1
  d['capture']=self.save('capture-updated.json',self.capture)
  with self.assertRaisesRegex(ValueError,'differ'):validate_native(self.save('stale.json',d))
 def test_candidate_cannot_reuse_old_p4_payload(self):
  with self.assertRaisesRegex(ValueError,'old accepted P4'):validate_slot({'acceptedP4':{}})
 def test_staged_copy_keeps_source_bytes_and_rejects_mutation(self):
  source=self.root/'source.fbx';source.write_bytes(b'fbx-geometry-and-weights')
  source_pin=pin_path(source);stage=self.root/'stage.fbx';stage.write_bytes(source.read_bytes())
  validate_staged_fbx(stage,source_pin)
  stage.write_bytes(b'changed-geometry')
  with self.assertRaises(Exception):validate_staged_fbx(stage,source_pin)
  stage.write_bytes(b'fbx-geometry-and-weights');source.write_bytes(b'changed-source')
  with self.assertRaises(Exception):validate_staged_fbx(stage,source_pin)
 def test_candidate_schema_admits_declared_local_dynamics(self):
  schema=json.loads((ROOT/'schema/kkchara-fast-runtime-candidate-job.v2.schema.json').read_text(encoding='utf-8'))
  self.assertEqual(schema['$defs']['runtime']['properties']['dynamicBoneRequired']['type'],'boolean')
  clauses=schema['$defs']['slot']['allOf']
  local=next(c for c in clauses if c.get('if',{}).get('properties',{}).get('route',{}).get('const')=='LOCAL_ROOT_ACCESSORY')
  self.assertNotIn('const',local['then']['properties']['runtime']['properties']['dynamicBoneCount'])
 def test_template_reuses_one_completed_prehydrate_group_only(self):
  from collections import Counter
  from fast_pipeline_v001.sb3_plan_v001 import validate_sb3_log,TERMINAL_MARKER
  start='ACCESSORY_MONOBEHAVIOUR_CONTROLLED_HYDRATE_PASS PathID=6 class=ChaAccessoryComponent\nACCESSORY_MONOBEHAVIOUR_PREHYDRATE_V004_PASS count=1\n'
  preload='TEMPLATE_CLONE_V002_PRELOAD_PASS monoBehaviours=1\n'
  validate_sb3_log(start+preload+TERMINAL_MARKER,0,Counter(),1,[])
  validate_sb3_log(start+preload+preload+'TEMPLATE_CLONE_V002_HYDRATED monoBehaviours=1\n'+TERMINAL_MARKER,0,Counter(),1,[])
  for middle in (preload*3,preload.replace('=1','=2'),preload+'PASS_FAST_PIPELINE_SB3_STREAM_OWNER_DISPOSE_V001\n'+preload):
   with self.assertRaises(RuntimeError):validate_sb3_log(start+middle+TERMINAL_MARKER,0,Counter(),1,[])
if __name__=='__main__':unittest.main()
