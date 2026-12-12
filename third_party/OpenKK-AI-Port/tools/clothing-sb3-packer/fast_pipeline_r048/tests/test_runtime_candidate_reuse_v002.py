"""Source preflight follows the same validated construction slice as the build."""
import copy
import unittest
from unittest.mock import patch

from fast_pipeline_v001 import runtime_test_v002 as runtime


class RuntimeCandidateReuseTests(unittest.TestCase):
    def setUp(self):
        self.document = {
            'execution': {'operation': 'BUILD', 'deploy': False},
            'slots': [{'id': name, 'p3Authority': {'status': 'RUNTIME_TEST_P3_5_CANDIDATE'}}
                      for name in ('top', 'socks')],
            '_slotSelection': {'mode': 'CHANGED_ONLY_REUSE_RECEIPT_V001',
                               'changedSlots': ['top'], 'reusedSlots': ['socks']},
        }

    def validate_sources(self, document, **kwargs):
        self.assertIs(True, kwargs['allow_runtime_candidate'])
        ids = [s['id'] for s in document['slots']]
        if 'socks' in ids:
            raise FileNotFoundError('retired socks source blend')
        return {name: {'sourceValidated': True} for name in ids}

    def test_reused_retired_source_is_not_read_and_job_stays_unchanged(self):
        before = copy.deepcopy(self.document)
        with patch.object(runtime, '_validate_accepted_p3', side_effect=self.validate_sources):
            self.assertEqual({'top': {'sourceValidated': True}}, runtime.validate_candidate_job(self.document))
        self.assertEqual(before, self.document)

    def test_all_fresh_still_requires_every_source(self):
        self.document['_slotSelection'] = {'mode': 'ALL_SLOTS_FRESH', 'changedSlots': ['top', 'socks'], 'reusedSlots': []}
        with patch.object(runtime, '_validate_accepted_p3', side_effect=self.validate_sources):
            with self.assertRaisesRegex(FileNotFoundError, 'retired socks'):
                runtime.validate_candidate_job(self.document)

    def test_public_selection_alone_cannot_skip_source_validation(self):
        self.document['execution']['slotSelection'] = self.document.pop('_slotSelection')
        with patch.object(runtime, '_validate_accepted_p3', side_effect=self.validate_sources):
            with self.assertRaisesRegex(FileNotFoundError, 'retired socks'):
                runtime.validate_candidate_job(self.document)

    def test_changed_source_failure_remains_fatal(self):
        with patch.object(runtime, '_validate_accepted_p3', side_effect=FileNotFoundError('changed top source')):
            with self.assertRaisesRegex(FileNotFoundError, 'changed top'):
                runtime.validate_candidate_job(self.document)

    def test_empty_construction_slice_is_rejected(self):
        self.document['_slotSelection']['changedSlots'] = []
        with patch.object(runtime, '_validate_accepted_p3') as validate:
            with self.assertRaisesRegex(ValueError, 'no changed slots'):
                runtime.validate_candidate_job(self.document)
            validate.assert_not_called()


if __name__ == '__main__':
    unittest.main()
