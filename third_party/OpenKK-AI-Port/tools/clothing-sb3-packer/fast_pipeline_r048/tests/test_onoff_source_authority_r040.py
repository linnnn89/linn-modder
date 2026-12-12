import unittest
from unittest.mock import patch
from fast_pipeline_v001 import runtime_candidate_p4_v003 as p4

class SourcePolicyTests(unittest.TestCase):
    def test_forged_onoff_on_normal_half_receipt_rejected(self):
        document={'candidateAuthority':{'p3FinalVisualAccepted':False,'receipt':{},'slotId':'bra','statePolicy':'ON_OFF_ONLY'}}
        with patch.object(p4,'load_candidate',return_value={}),patch.object(p4,'candidate_row',return_value={'statePolicy':'NORMAL_HALF'}):
            with self.assertRaisesRegex(ValueError,'must match the pinned P3.5'):
                p4._candidate_inputs(document)

if __name__=='__main__':unittest.main()
