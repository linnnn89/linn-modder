from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001 import candidate_deploy_v001 as deploy
from fast_pipeline_v001.util import sha256_file


class CandidateDeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / "game"
        self.mods = self.game / "mods"
        self.mods.mkdir(parents=True)
        (self.game / "Koikatu.exe").write_bytes(b"game")
        self.source = self.root / "new.zipmod"
        self.source.write_bytes(b"complete candidate")
        self.profile = {"gameRoot": str(self.game), "deployDirectory": str(self.mods / "openkk"),
                        "backupRoot": str(self.root / "backups"), "indexPath": str(self.root / "index.sqlite3"),
                        "expectedGuid": "test.guid", "allowSameGuidReplacement": True}
        self.receipt = self.root / "build-receipt.json"
        self.receipt.write_text(json.dumps({"schema": "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1",
            "status": deploy.BUILD_TERMINAL, "identity": {"guid": "test.guid"},
            "package": {"status": deploy.PACKAGE_TERMINAL, "path": str(self.source),
                        "sha256": sha256_file(self.source)}}), encoding="utf-8")
        self.package = {"path": str(self.source), "sha256": sha256_file(self.source),
                        "buildReceipt": {"path": str(self.receipt), "sha256": sha256_file(self.receipt)}}
        self.evidence = self.root / "run/deployment.json"
        self.candidate = SimpleNamespace(guid="test.guid", maker_entries=(SimpleNamespace(category=105, list_id=1),),
            bundle_assets=(SimpleNamespace(bundle_name="chara/top.unity3d", asset_name="top"),))
        self.index = mock.Mock()
        self.index.query.return_value = []
        self.index.conflicts.return_value = []
        self.index.inspect_archive.return_value = self.candidate
        self.processes = mock.patch.object(deploy, "native_process_rows", return_value=[
            {"Name": "blender.exe", "ExecutablePath": str(self.root / "tools/blender.exe"), "ProcessId": 7},
            {"Name": "SB3UtilityGUI.exe", "ExecutablePath": str(self.root / "tools/SB3UtilityGUI.exe"), "ProcessId": 8}])
        self.processes.start()
        self.addCleanup(self.processes.stop)
        for patch in (mock.patch.object(deploy, "ZipmodIndex", return_value=self.index),
                      mock.patch.object(deploy, "sync_index", return_value={"mode": "TEST_SYNC"})):
            patch.start()
            self.addCleanup(patch.stop)

    def install(self, **kwargs):
        return deploy.deploy_candidate(self.profile, self.package, self.evidence, **kwargs)

    def test_preflight_is_read_only_and_does_not_block_editors_or_require_psutil(self):
        before = set(self.root.rglob("*"))
        result = deploy.preflight_deployment(self.profile)
        self.assertEqual(result["mode"], "CLOSED_GAME")
        self.assertFalse(result["fileHandleInspectionPerformed"])
        self.assertEqual(before, set(self.root.rglob("*")))
        self.index.query.assert_not_called()

    def test_missing_game_is_rejected_before_build(self):
        profile = {**self.profile, "gameRoot": str(self.root / "missing-game")}
        profile.pop("deployDirectory")
        with self.assertRaises(FileNotFoundError):
            deploy.preflight_deployment(profile)

    def test_multiple_or_unknown_game_sessions_are_rejected(self):
        row = dict(Name="Koikatu.exe", ExecutablePath=str(self.game / "Koikatu.exe"),
                   ProcessId=9, CreationDate="now")
        for rows in ([row, row], [{**row, "ExecutablePath": None}],
                     [{**row, "ExecutablePath": str(self.root / "another/Koikatu.exe")}],
                     [{**row, "Name": "KKManager.exe"}]):
            with self.subTest(rows=rows), mock.patch.object(deploy, "native_process_rows", return_value=rows):
                with self.assertRaises(RuntimeError):
                    deploy.preflight_deployment(self.profile)

    def test_hot_session_uses_qualified_plugin_preflight(self):
        row = dict(Name="Koikatu.exe", ExecutablePath=str(self.game / "Koikatu.exe"),
                   ProcessId=9, CreationDate="now")
        with mock.patch.object(deploy, "native_process_rows", return_value=[row]), \
                mock.patch.object(deploy, "hot_preflight", return_value=row) as hot:
            self.assertEqual(deploy.preflight_deployment(self.profile)["mode"], "HOT_RELOAD")
            hot.assert_called_once()

    def test_closed_install_preserves_source_and_does_not_claim_visuals(self):
        result = self.install()
        self.assertTrue(result["diskDeployed"])
        self.assertFalse(result["reloadReported"])
        self.assertFalse(result["visualProven"])
        self.assertFalse(result["sourceRemoved"])
        self.assertEqual(self.source.read_bytes(), Path(result["diskDeployment"]["target"]).read_bytes())
        self.assertTrue(self.evidence.is_file())

    def test_changed_receipt_or_package_hash_fails_before_disk_mutation(self):
        self.package["sha256"] = "A" * 64
        with self.assertRaises(ValueError):
            self.install()
        self.index.query.assert_not_called()
        self.assertEqual(list(self.mods.rglob("*.zipmod")), [])

    def test_failed_receipt_even_with_matching_package_is_rejected(self):
        receipt = json.loads(self.receipt.read_text())
        receipt["status"] = "FAILED"
        self.receipt.write_text(json.dumps(receipt))
        self.package["buildReceipt"]["sha256"] = sha256_file(self.receipt)
        with self.assertRaisesRegex(ValueError, "successful complete"):
            self.install()
        self.index.query.assert_not_called()

    def test_changed_preflight_configuration_fails_before_disk_mutation(self):
        previous = deploy.preflight_deployment(self.profile)
        self.profile["targetName"] = "new-name.zipmod"
        with self.assertRaisesRegex(RuntimeError, "changed since preflight"):
            self.install(preflight=previous)
        self.index.query.assert_not_called()

    def test_new_output_and_evidence_are_never_overwritten(self):
        self.evidence.parent.mkdir()
        self.evidence.write_bytes(b"prior evidence")
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertEqual(self.evidence.read_bytes(), b"prior evidence")
        self.evidence = self.root / "new-result.json"
        target = Path(self.profile["deployDirectory"]) / self.source.name
        target.parent.mkdir()
        target.write_bytes(b"prior archive")
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertEqual(target.read_bytes(), b"prior archive")

    def _old_archive(self):
        old = self.mods / "old.zipmod"
        old.write_bytes(b"old candidate")
        self.index.query.return_value = [{"path": str(old)}]
        self.index.conflicts.return_value = [{"source": "archive", "path": str(old)}]
        return old

    def test_same_guid_changed_maker_identity_is_not_hot_replaceable(self):
        old = self._old_archive()
        old_candidate = SimpleNamespace(guid="test.guid", maker_entries=(), bundle_assets=self.candidate.bundle_assets)
        self.index.inspect_archive.side_effect = lambda path: old_candidate if Path(path) == old else self.candidate
        row = dict(Name="Koikatu.exe", ExecutablePath=str(self.game / "Koikatu.exe"),
                   ProcessId=9, CreationDate="now")
        with mock.patch.object(deploy, "native_process_rows", return_value=[row]), \
                mock.patch.object(deploy, "hot_preflight", return_value=row):
            with self.assertRaisesRegex(ValueError, "unchanged GUID"):
                self.install()
        self.assertEqual(old.read_bytes(), b"old candidate")

    def test_closed_game_allows_authorized_identity_migration_with_backup(self):
        old = self._old_archive()
        old_candidate = SimpleNamespace(guid="test.guid", maker_entries=(), bundle_assets=())
        self.index.inspect_archive.side_effect = lambda path: old_candidate if Path(path) == old else self.candidate
        result = self.install()
        self.assertTrue(result["diskDeployed"])
        self.assertEqual("CLOSED_GAME_SAME_GUID_REPLACEMENT", result["identityPolicy"])
        self.assertFalse(result["reloadReported"])
        backup = Path(result["diskDeployment"]["backups"][0]["backup"])
        self.assertEqual(b"old candidate", backup.read_bytes())

    def test_closed_game_identity_migration_still_rejects_foreign_conflicts(self):
        old = self._old_archive()
        foreign = self.mods / "foreign.zipmod"
        foreign.write_bytes(b"foreign archive")
        self.index.conflicts.return_value.append({"source": "archive", "path": str(foreign)})
        with self.assertRaisesRegex(ValueError, "Foreign"):
            self.install()
        self.assertEqual(old.read_bytes(), b"old candidate")
        self.assertEqual(foreign.read_bytes(), b"foreign archive")

    def test_closed_game_identity_migration_still_rejects_changed_old_guid(self):
        old = self._old_archive()
        changed = SimpleNamespace(guid="foreign.guid", maker_entries=(), bundle_assets=())
        self.index.inspect_archive.side_effect = lambda path: changed if Path(path) == old else self.candidate
        with self.assertRaisesRegex(ValueError, "authorized GUID"):
            self.install()
        self.assertEqual(old.read_bytes(), b"old candidate")

    def test_closed_game_identity_migration_aborts_when_game_starts_before_publication(self):
        old = self._old_archive()
        old_candidate = SimpleNamespace(guid="test.guid", maker_entries=(), bundle_assets=())
        self.index.inspect_archive.side_effect = lambda path: old_candidate if Path(path) == old else self.candidate
        with mock.patch.object(deploy, "native_session", side_effect=[None, {"ProcessId": 9}]):
            with self.assertRaisesRegex(RuntimeError, "Game session changed"):
                self.install()
        self.assertEqual(old.read_bytes(), b"old candidate")
        self.assertFalse((Path(self.profile["deployDirectory"]) / self.source.name).exists())

    def test_replacement_backup_is_outside_mods_and_restorable(self):
        old = self._old_archive()
        result = self.install()
        backup = Path(result["diskDeployment"]["backups"][0]["backup"])
        self.assertEqual(backup.read_bytes(), b"old candidate")
        self.assertFalse(backup.is_relative_to(self.mods))
        self.assertFalse(old.exists())
        self.assertTrue(self.source.exists())

    def test_publish_failure_rolls_back_old_archive(self):
        old = self._old_archive()
        rename = Path.rename
        def fail_publish(path, target):
            if ".staging-" in path.name:
                raise OSError("publish failed")
            return rename(path, target)
        with mock.patch.object(Path, "rename", fail_publish):
            with self.assertRaisesRegex(OSError, "publish failed"):
                self.install()
        self.assertEqual(old.read_bytes(), b"old candidate")
        self.assertFalse((Path(self.profile["deployDirectory"]) / self.source.name).exists())
        self.assertFalse(json.loads(self.evidence.read_text())["diskDeployed"])

    def test_hot_reload_timeout_retains_truthful_disk_deployed_state(self):
        row = dict(Name="Koikatu.exe", ExecutablePath=str(self.game / "Koikatu.exe"),
                   ProcessId=9, CreationDate="now")
        log = self.game / "BepInEx/LogOutput.log"
        log.parent.mkdir()
        log.write_text("cache")
        with mock.patch.object(deploy, "native_process_rows", return_value=[row]), \
                mock.patch.object(deploy, "hot_preflight", return_value=row), \
                mock.patch.object(deploy, "send_reload", return_value={"pid": 9}), \
                mock.patch.object(deploy, "wait_reload", side_effect=TimeoutError("No feedback")):
            result = self.install()
        self.assertTrue(result["diskDeployed"])
        self.assertFalse(result["reloadReported"])
        self.assertFalse(result["visualProven"])
        self.assertEqual(result["status"], "DISK_DEPLOYED_RELOAD_PENDING_VISUAL_UNPROVEN")


if __name__ == "__main__":
    unittest.main()
