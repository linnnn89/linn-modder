import unittest
from collections import Counter
from fast_pipeline_v001.sb3_plan_v001 import validate_sb3_log, TERMINAL_MARKER


class DiskUnpackBoundaryTests(unittest.TestCase):
    warning = 'Warning! Unpacked file had to be swapped out to disk'
    begin = 'FAST_P4_BUNDLE_OPEN_BEGIN slot=001 open=001'
    end = 'FAST_P4_BUNDLE_OPEN_END slot=001 open=001'

    def validate(self, lines, expected=None):
        return validate_sb3_log('\n'.join(lines + [TERMINAL_MARKER]), 0, Counter(),
                                expected_p4_open_groups=expected)

    def test_large_bundle_storage_in_closed_declared_open(self):
        report = self.validate([self.begin, self.warning, self.end], ['slot=001 open=001'])
        self.assertEqual(1, report['p4UnpackDiskStorageNotifications'])

    def test_same_warning_outside_open_is_rejected(self):
        for lines in ([self.warning], [self.begin, self.end, self.warning]):
            with self.assertRaisesRegex(RuntimeError, 'unclassified|boundaries differ'):
                self.validate(lines, ['slot=001 open=001'] if len(lines) > 1 else [])

    def test_unclosed_mismatched_and_undeclared_opens_are_rejected(self):
        for lines, expected in [([self.begin, self.warning], ['slot=001 open=001']),
                                ([self.begin, self.end.replace('open=001', 'open=002')], ['slot=001 open=001']),
                                ([self.begin, self.warning, self.end], [])]:
            with self.assertRaises(RuntimeError):
                self.validate(lines, expected)

    def test_other_errors_inside_open_are_rejected(self):
        with self.assertRaisesRegex(RuntimeError, 'unclassified'):
            self.validate([self.begin, 'Error decompressing corrupt bundle', self.end], ['slot=001 open=001'])
