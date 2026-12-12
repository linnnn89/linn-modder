import copy,json,unittest
from pathlib import Path
from fast_pipeline_v001 import multi_renderer_v001 as multi
from fast_pipeline_v001.clothing_state_semantics_v002 import normalize_state_semantics
from fast_pipeline_v001.runtime_candidate_p4_v003 import _candidate_inputs

class PartitionRealIntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed=Path(__file__).resolve().parents[1]/'outputs/afu2-half-v001-build-v001/seeds/top/p4.json'
        if not cls.seed.is_file():raise unittest.SkipTest('Real fixture is an explicit qualification input')
        cls.document=json.loads(cls.seed.read_text(encoding='utf-8'))
    def test_three_chunks_under_existing_two_states(self):
        d=normalize_state_semantics(self.document);r=_candidate_inputs(d)
        self.assertEqual(r['id'],'top');self.assertEqual(len(d['slot']['rendererMappings']),6)
        self.assertEqual(len({m['targetFramePath'] for m in d['slot']['rendererMappings']}),6)
        self.assertEqual(len([m for m in d['slot']['rendererMappings'] if m.get('partitionCloneFrom')]),4)
        self.assertEqual(d['candidateAuthority']['stateSemantics']['createdStateContainers'],[])
    def test_omitted_chunk_rejected(self):
        d=normalize_state_semantics(self.document);d['candidateAuthority']['rendererPartition']['slotIds'].pop()
        with self.assertRaisesRegex(ValueError,'loses or duplicates'): _candidate_inputs(d)
    def test_wrong_chunk_fbx_rejected(self):
        d=normalize_state_semantics(self.document);d['slot']['rendererMappings'][0]['fbxInput']='normal'
        with self.assertRaisesRegex(ValueError,'FBX pin changed'): _candidate_inputs(d)
    def test_half_cannot_supply_union_rig(self):
        d=normalize_state_semantics(self.document);d['slot']['rigFbxInput']='top_r01_half'
        with self.assertRaisesRegex(ValueError,'sole runtime rig'): _candidate_inputs(d)
    def test_duplicate_state_renderer_rejected(self):
        d=normalize_state_semantics(self.document);d['slot']['rendererMappings'].append(copy.deepcopy(d['slot']['rendererMappings'][0]))
        with self.assertRaisesRegex(ValueError,'exactly one renderer'): _candidate_inputs(d)

if __name__=='__main__':unittest.main()
