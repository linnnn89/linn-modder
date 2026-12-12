import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('transport_v002', Path(__file__).resolve().parents[1] / 'transport_v002.py')
transport = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(transport)


class Core:
    COMMAND_SCHEMA = 'command'
    RESPONSE_SCHEMA = 'response'
    _safe_name = staticmethod(lambda value: value)
    def __init__(self, result):
        self.result = result
        self.submissions = 0
    def _atomic_json(self, path, command):
        self.submissions += 1
        self.path = path.parent / 'responses' / (command['commandId'] + '.json')
        self.path.parent.mkdir(exist_ok=True)
        self.doc = {'schema': 'response', 'commandId': command['commandId'], 'success': True}
        self.doc.update(self.result or {})
        self.path.write_text('{"unfinished":', encoding='utf-8')
    def finish(self, _):
        self.path.write_text(json.dumps(self.doc), encoding='utf-8')


class TransportTests(unittest.TestCase):
    def run_case(self, core, timeout=1):
        return transport.CompleteResponseTransport(self.directory, core, timeout=timeout).call('set-texture')
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
    def test_partial_json_waits_for_same_response_once(self):
        core = Core({})
        with patch.object(transport.time, 'sleep', core.finish):
            command, response, path = self.run_case(core)
        self.assertEqual(core.submissions, 1)
        self.assertEqual(command['commandId'], response['commandId'])
        self.assertEqual(path, core.path)
    def test_complete_failure_is_not_retried(self):
        core = Core({'success': False, 'error': 'rejected'})
        with patch.object(transport.time, 'sleep', core.finish):
            with self.assertRaisesRegex(RuntimeError, 'rejected'):
                self.run_case(core)
        self.assertEqual(core.submissions, 1)
    def test_wrong_identity_is_rejected(self):
        core = Core({'commandId': 'different'})
        with patch.object(transport.time, 'sleep', core.finish):
            with self.assertRaises(ValueError):
                self.run_case(core)
        self.assertEqual(core.submissions, 1)
    def test_persistent_truncation_times_out_without_resubmit(self):
        core = Core({})
        with self.assertRaisesRegex(TimeoutError, 'not resubmitted'):
            self.run_case(core, timeout=0.03)
        self.assertEqual(core.submissions, 1)
    def test_pending_command_rejected_without_write(self):
        core = Core({})
        (self.directory / 'command.json').write_text('{}')
        with self.assertRaises(FileExistsError):
            self.run_case(core)
        self.assertEqual(core.submissions, 0)


if __name__ == '__main__':
    unittest.main()
