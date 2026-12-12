import unittest,copy
from pathlib import Path
from fast_pipeline_v001.clothing_state_semantics_v002 import native_state_policy,_inspect_native_template,normalize_state_semantics,ClothingStateSemanticsError
from fast_pipeline_v001.native_rig_authority_v001 import MAKER_CLOTHING_CATEGORIES
from fast_pipeline_v001.util import sha256_file

class PantyhoseCandidateTests(unittest.TestCase):
 def test_native_category_on_off_only(self):
  self.assertEqual(MAKER_CLOTHING_CATEGORIES['co_panst'],110)
  self.assertEqual(native_state_policy('co_panst'),{'runtimeStateType':1,'supportedStateKinds':['normal'],'supportedGameStates':[0,3]})
 def test_real_native_template_uses_existing_renderer(self):
  bundle=Path('<OPENKK_ROOT>/projects/koikatu-native-template-library/templates/clothing/clothes_legwear/p_o_panst_spats01/v001/abdata/chara/kk_native_clothes_legwear_p_o_panst_spats01_v001.unity3d')
  if not bundle.is_file():self.skipTest('local real native template absent')
  native=_inspect_native_template(bundle,'p_o_panst_spats01')
  self.assertEqual(len(native['renderers']),1)
  path=native['renderers'][0]['path']
  doc={'donorBundle':str(bundle),'sha256':{'donorBundle':sha256_file(bundle)},'candidateAuthority':{},'slot':{'gameCategory':'co_panst','templateRootName':'p_o_panst_spats01','rigFbxInput':'normal','rendererMappings':[{'stateKind':'normal','fbxInput':'normal','stateField':'rendNormal01','targetRendererName':'test_hosiery_normal','targetFramePath':path}]}}
  result=normalize_state_semantics(doc)
  self.assertEqual(result['candidateAuthority']['stateSemantics']['supportedGameStates'],[0,3])
  self.assertEqual(result['candidateAuthority']['stateSemantics']['createdStateContainers'],[])
  self.assertEqual(len(result['slot']['rendererMappings']),1)
  doc['slot']['rendererMappings'].append(dict(doc['slot']['rendererMappings'][0],stateKind='half',fbxInput='half'))
  omitted=normalize_state_semantics(doc)
  self.assertEqual(len(omitted['slot']['rendererMappings']),1)
  self.assertEqual(omitted['candidateAuthority']['stateSemantics']['omittedStates'][0]['reason'],'QUALIFIED_PANTYHOSE_NORMAL_BRANCH_ONLY')
