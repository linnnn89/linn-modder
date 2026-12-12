import unittest
from collections import Counter
from fast_pipeline_v001.sb3_plan_v001 import validate_sb3_log


class NativeBindDiagnosticsTests(unittest.TestCase):
    spill = 'Warning! Unpacked file had to be swapped out to disk'

    def fixture(self):
        rows = ['FAST_EXACT_MONOBEHAVIOUR_GROUP_BEGIN slot=001 expectedUnique=0 expectedMultiplicity=0']
        for phase in ['SOURCE_OPEN', 'BIND', 'FRESH_AUDIT']:
            rows.append(f'FAST_EXACT_MONOBEHAVIOUR_PHASE_BEGIN slot=001 phase={phase} expectedUnique=0 expectedMultiplicity=0')
            if phase == 'SOURCE_OPEN': rows.append(self.spill)
            rows.append(f'FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase={phase} expectedUnique=0 expectedMultiplicity=0')
        rows += ['FAST_EXACT_MONOBEHAVIOUR_GROUP_END slot=001 expectedUnique=0 expectedMultiplicity=0',
                 'PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_SB3_V001']
        return rows

    def validate(self, rows):
        return validate_sb3_log('\n'.join(rows), 0, Counter(), expected_exact_monobehaviour_groups=[dict(slot='001',uniquePathCount=0,occurrencesPerPath=0)])

    def test_disk_storage_notice_requires_closed_source_phase(self):
        self.assertEqual(self.validate(self.fixture())['sourceUnpackDiskStorageNotifications'], 1)

    def test_same_message_outside_source_phase_still_rejected(self):
        rows=self.fixture();rows.append(self.spill)
        with self.assertRaisesRegex(RuntimeError, 'unclassified'):self.validate(rows)

    def test_failed_or_incomplete_source_open_is_not_waived(self):
        rows=self.fixture();rows.remove('FAST_EXACT_MONOBEHAVIOUR_PHASE_END slot=001 phase=SOURCE_OPEN expectedUnique=0 expectedMultiplicity=0')
        with self.assertRaises(RuntimeError):self.validate(rows)
        rows=self.fixture();rows.insert(3,'Error: decompression failed')
        with self.assertRaisesRegex(RuntimeError, 'unclassified'):self.validate(rows)


if __name__=='__main__':unittest.main()
