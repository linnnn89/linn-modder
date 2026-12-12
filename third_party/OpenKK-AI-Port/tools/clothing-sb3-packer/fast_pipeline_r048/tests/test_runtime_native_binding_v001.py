import hashlib, json
from unittest.mock import patch
import pytest
from fast_pipeline_v001 import runtime_native_binding_v001 as binding
from tests.test_auxiliary_runtime_coverage_v001 import ROOT, NATIVE, AUX, TIP, check, mapping

def fixture(tmp_path, *, same_frame=True, null=True, positive=1, bone_name='hips', count=1):
    cap={'schema':'kkchara.live-rig-capture.v1','sameFrame':same_frame,'frameStart':2,'frameEnd':2,
         'renderer':{'name':'pants'},'mesh':{'vertexCount':count},'bones':[
         {'index':0,'isNull':False,'name':bone_name},
         {'index':1,'isNull':null,'name':'tail','positiveVertexCount':positive}]}
    def pin(path, text):
        path.write_text(text,encoding='utf-8')
        return {'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest().upper()}
    capture=pin(tmp_path/'capture.json',json.dumps(cap))
    witness=pin(tmp_path/'skin.tsv',f'BONE\t0\t{ROOT}/hips\nBONE\t1\t{TIP}\n#renderer\tpants\n#vertexCount\t1\n#boneCount\t2\n#status\tPASS_CANDIDATE_RENDERER_SKIN_WORLD_CLOSURE_V002\n')
    return {'runtimeUnavailableNativeBranches':[{'rootPath':AUX,'witnesses':[{'capture':capture,'skinReport':witness}]}]}

def resolve(authority):
    with patch.object(binding,'resolve_native_paths',return_value=NATIVE|{AUX,TIP}):
        return binding.resolve_runtime_native_paths(authority,ROOT)

def test_captured_branch_with_actual_null_weights_requires_implant(tmp_path):
    authority=fixture(tmp_path)
    native=resolve(authority)
    assert native==NATIVE
    assert check(native=native)['status']=='FAIL'
    assert check(native=native,mapping=mapping())['status']=='PASS'

@pytest.mark.parametrize('change',[{'same_frame':False},{'null':False},{'positive':0},{'bone_name':'another'},{'count':2}])
def test_reject_invalid_failure_evidence(tmp_path,change):
    with pytest.raises(ValueError): resolve(fixture(tmp_path,**change))

def test_evidence_tampering_rejected(tmp_path):
    authority=fixture(tmp_path)
    (tmp_path/'capture.json').write_text('{}')
    with pytest.raises(ValueError): resolve(authority)

def test_duplicate_branch_and_no_witness_rejected(tmp_path):
    authority=fixture(tmp_path)
    authority['runtimeUnavailableNativeBranches']*=2
    with pytest.raises(ValueError): resolve(authority)
    authority['runtimeUnavailableNativeBranches'][0]['witnesses']=[]
    with pytest.raises(ValueError): resolve(authority)

def test_unchanged_inputs_do_not_reclassify_bones():
    assert resolve({})==NATIVE|{AUX,TIP}
