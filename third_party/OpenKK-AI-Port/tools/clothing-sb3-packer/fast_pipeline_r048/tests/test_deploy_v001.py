from __future__ import annotations

import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001.deploy_v001 import process_gate


class FakeAccessDenied(Exception):
    pass


class FakeNoSuchProcess(Exception):
    pass


class FakeProcess:
    def __init__(self, info: dict[str, object]) -> None:
        self.info = info


class FailingProcess:
    def __init__(self, error: BaseException) -> None:
        self.error = error

    @property
    def info(self) -> dict[str, object]:
        raise self.error


class ProcessGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game_root = self.root / "game"
        self.outside_exe = self.root / "outside" / "safe.exe"

    def fake_psutil(self, processes: list[object]) -> types.ModuleType:
        module = types.ModuleType("psutil")
        module.AccessDenied = FakeAccessDenied
        module.NoSuchProcess = FakeNoSuchProcess
        module.process_iter = mock.Mock(return_value=iter(processes))
        return module

    def test_blocked_process_name_is_reported(self) -> None:
        processes = [
            FakeProcess({"pid": 101, "name": "Blocked.EXE", "exe": str(self.outside_exe)})
        ]
        with mock.patch.dict(sys.modules, {"psutil": self.fake_psutil(processes)}):
            hits = process_gate(self.game_root, {"blocked.exe"})

        self.assertEqual(1, len(hits))
        self.assertEqual(101, hits[0]["pid"])
        self.assertEqual("Blocked.EXE", hits[0]["name"])

    def test_process_executable_inside_game_root_is_reported(self) -> None:
        in_game_exe = self.game_root / "tools" / "helper.exe"
        processes = [
            FakeProcess({"pid": 102, "name": "helper.exe", "exe": str(in_game_exe)})
        ]
        with mock.patch.dict(sys.modules, {"psutil": self.fake_psutil(processes)}):
            hits = process_gate(self.game_root, set())

        self.assertEqual(1, len(hits))
        self.assertEqual(str(in_game_exe.resolve()), hits[0]["exe"])

    def test_access_denied_fails_closed(self) -> None:
        processes = [FailingProcess(FakeAccessDenied("pid 103"))]
        with mock.patch.dict(sys.modules, {"psutil": self.fake_psutil(processes)}):
            with self.assertRaisesRegex(RuntimeError, "inspection is inaccessible; gate is closed"):
                process_gate(self.game_root, set())

    def test_no_such_process_race_is_the_only_ignored_inspection_error(self) -> None:
        processes = [
            FailingProcess(FakeNoSuchProcess("pid 104")),
            FakeProcess({"pid": 105, "name": "safe.exe", "exe": str(self.outside_exe)}),
        ]
        with mock.patch.dict(sys.modules, {"psutil": self.fake_psutil(processes)}):
            self.assertEqual([], process_gate(self.game_root, set()))

    def test_unknown_name_or_executable_fails_closed(self) -> None:
        cases = (
            {"pid": 106, "name": None, "exe": str(self.outside_exe)},
            {"pid": 107, "name": "unknown.exe", "exe": None},
        )
        for info in cases:
            with self.subTest(info=info):
                processes = [FakeProcess(info)]
                with mock.patch.dict(sys.modules, {"psutil": self.fake_psutil(processes)}):
                    with self.assertRaisesRegex(RuntimeError, "unknown; gate is closed"):
                        process_gate(self.game_root, set())


if __name__ == "__main__":
    unittest.main()
