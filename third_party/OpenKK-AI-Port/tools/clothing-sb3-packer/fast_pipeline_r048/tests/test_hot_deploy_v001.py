from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001.hot_deploy_v001 import parse_reload, replace_archives, replacement_paths, sync_index
from fast_pipeline_v001.util import sha256_file
from fast_pipeline_v001.windows_hot_reload_v001 import validate_session
from run_hot_iteration_v001 import iteration_lock
from zipmod_index import FullReindexRequired, ScanResult


class HotDeployTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mods = self.root / "game/mods"
        self.mods.mkdir(parents=True)
        self.old = self.mods / "_quarantine/old.zipmod"
        self.old.parent.mkdir()
        self.old.write_bytes(b"old archive")
        self.source = self.root / "new.zipmod"
        self.source.write_bytes(b"complete new archive")
        self.target = self.mods / "local/new.zipmod"
        self.backup = self.root / "backups/run1"

    def replace(self, **kwargs):
        args = dict(source=self.source, target=self.target, old_paths=[self.old], backup=self.backup,
                    mods=self.mods, expected_sha=sha256_file(self.source), regate=lambda: None)
        args.update(kwargs)
        return replace_archives(**args)

    def test_replacement_preserves_old_outside_mods_and_source(self):
        result = self.replace()
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.assertFalse(self.old.exists())
        self.assertEqual(Path(result["backups"][0]["backup"]).read_bytes(), b"old archive")
        self.assertTrue((self.backup / "transaction.json").exists())

    def test_backup_inside_mods_is_rejected_before_mutation(self):
        with self.assertRaises(ValueError):
            self.replace(backup=self.mods / "_quarantine/new-backup")
        self.assertTrue(self.old.exists())

    def test_target_outside_mods_rejected(self):
        with self.assertRaises(ValueError):
            self.replace(target=self.root / "escaped.zipmod")

    def test_existing_target_is_never_overwritten(self):
        self.target.parent.mkdir()
        self.target.write_bytes(b"foreign")
        with self.assertRaises(FileExistsError):
            self.replace()
        self.assertEqual(self.target.read_bytes(), b"foreign")
        self.assertTrue(self.old.exists())

    def test_game_session_change_stops_before_old_moves(self):
        with self.assertRaisesRegex(RuntimeError, "session"):
            self.replace(regate=mock.Mock(side_effect=RuntimeError("session changed")))
        self.assertTrue(self.old.exists())
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.target.parent.glob("*.staging-*")))

    def test_publish_failure_rolls_back_old_archive(self):
        original = Path.rename
        def rename(path, target):
            if ".staging-" in path.name:
                raise OSError("publish failed")
            return original(path, target)
        with mock.patch.object(Path, "rename", rename):
            with self.assertRaisesRegex(OSError, "publish failed"):
                self.replace()
        self.assertEqual(self.old.read_bytes(), b"old archive")
        self.assertFalse(self.target.exists())

    def test_foreign_conflict_is_not_authorized_by_same_guid(self):
        candidate = SimpleNamespace(guid="authorized", maker_entries=(), bundle_assets=())
        index = mock.Mock()
        index.query.return_value = [{"path": str(self.old)}]
        index.conflicts.return_value = [{"source": "archive", "path": str(self.mods / "foreign.zipmod")}]
        with self.assertRaisesRegex(ValueError, "Foreign"):
            replacement_paths(index, candidate, self.mods, "authorized")

    def test_same_guid_and_unchanged_identities_allowed(self):
        candidate = SimpleNamespace(guid="authorized", maker_entries=(), bundle_assets=())
        index = mock.Mock()
        index.query.return_value = [{"path": str(self.old)}]
        index.conflicts.return_value = [{"source": "archive", "path": str(self.old)}]
        index.inspect_archive.return_value = candidate
        self.assertEqual(replacement_paths(index, candidate, self.mods, "authorized"), [self.old.resolve()])

    def test_stale_index_rebuilt_once(self):
        index = mock.Mock()
        index.sync.side_effect = FullReindexRequired("expired")
        index.full_reindex.return_value = ScanResult("full", 1, 1, 0, 0, 10)
        self.assertEqual(sync_index(index, self.mods)["mode"], "FULL_REINDEX_STALE_OR_MISSING_CHECKPOINT")
        index.full_reindex.assert_called_once_with(self.mods)

    def test_no_visual_claim_from_registry_or_character_log(self):
        prefix = "[Info :Sideloader] Zipmod hot reload: added 0, updated 1, removed 0, failed 0 in 345ms."
        result = parse_reload(prefix)
        self.assertEqual(result["status"], "REGISTRY_RELOADED_SELECT_TARGET_IN_MAKER")
        result = parse_reload(prefix + " Selective live asset refresh: 1 characters, 0 Studio items, 0 refresh failures.")
        self.assertEqual(result["refreshedCharacters"], 1)
        self.assertFalse(result["gameVisibleProven"])
        self.assertFalse(result["asyncMaterialRestoreProven"])

    def test_reload_failure_and_unchanged_are_not_success(self):
        self.assertIsNone(parse_reload("nothing happened"))
        self.assertEqual(parse_reload("Zipmod hot reload: added 0, updated 0, removed 0, failed 0 in 10ms.")["status"],
                         "RELOAD_DID_NOT_LOAD_NEW_OR_UPDATED_ARCHIVE")
        self.assertEqual(parse_reload("Zipmod hot reload: added 0, updated 1, removed 0, failed 1 in 10ms.")["status"],
                         "RELOAD_REPORTED_FAILURE")

    def test_native_gate_exact_session_only(self):
        row = dict(Name="Koikatu.exe", ExecutablePath=str(self.mods.parent / "Koikatu.exe"), ProcessId=123, CreationDate="now")
        self.assertEqual(validate_session([row], self.mods.parent), row)
        for rows in ([], [row, row], [{**row, "ExecutablePath": str(self.root / "Koikatu.exe")}], [{**row, "CreationDate": None}]):
            with self.assertRaises(RuntimeError):
                validate_session(rows, self.mods.parent)

    def test_restore_warning_after_zero_failure_summary_is_not_success(self):
        result = parse_reload("[White :Sideloader] Zipmod hot reload: added 0, updated 1, removed 0, failed 0 in 5ms. "
            "Selective live asset refresh: 1 characters, 0 Studio items, 0 refresh failures.\n"
            "[Warning:Sideloader] Could not start MaterialEditor state reapply after asset refresh: Method not found")
        self.assertEqual(result["status"], "RELOADED_WITH_MATERIAL_OR_DYNAMICS_RESTORE_FAILURE")
        self.assertEqual(len(result["restoreWarnings"]), 1)

    def test_lock_does_not_remove_another_owners_file(self):
        path = self.root / "run.lock"
        with iteration_lock(path):
            with self.assertRaises(FileExistsError):
                with iteration_lock(path):
                    pass
            self.assertTrue(path.exists())
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
