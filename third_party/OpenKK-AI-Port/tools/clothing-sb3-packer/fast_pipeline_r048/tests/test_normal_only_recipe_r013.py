import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001.candidate_recipe_v001 import _source_rig_tolerance


def test_no_half_comparison_is_required_only_for_explicit_normal_only_receipt():
    receipt = {'schema': 'kkchara.p35-runtime-candidate-receipt.v2',
               'sourceRigCheck': {'status': 'NORMAL_ONLY_NO_HALF_SOURCE_EVALUATION',
                                  'halfSourceRead': False, 'runtimeRig': 'normal'},
               'slots': [{'statePolicy': 'ON_OFF_ONLY'}]}
    assert _source_rig_tolerance(receipt) == 0.001
    receipt['slots'][0]['statePolicy'] = 'NORMAL_AND_HALF'
    with pytest.raises(KeyError):
        _source_rig_tolerance(receipt)
    receipt['sourceRigCheck']['tolerance'] = 0.00001
    assert _source_rig_tolerance(receipt) == 0.00001
