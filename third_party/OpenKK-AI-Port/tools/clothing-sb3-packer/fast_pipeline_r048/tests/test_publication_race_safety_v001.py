from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from unittest import mock


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import deploy_v001, orchestrator
from fast_pipeline_v001.deploy_v001 import atomic_deploy_new
from fast_pipeline_v001.util import sha256_file


@dataclass(frozen=True)
class _SyncResult:
    mode: str = "incremental"
    scanned: int = 0
    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    next_usn: int | None = None


@dataclass(frozen=True)
class _Reservation:
    token: str = "publication-race-token"


class _FakeIndex:
    def __init__(self) -> None:
        self.committed: list[str] = []
        self.aborted: list[str] = []

    def sync(self, _mods_root: object) -> _SyncResult:
        return _SyncResult()

    def commit(self, token: str) -> None:
        self.committed.append(token)

    def abort(self, token: str) -> None:
        self.aborted.append(token)


class OrchestratorPublicationSafetyTests(unittest.TestCase):
    def test_package_staging_has_no_zipmod_visibility_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output"
            mods = root / "game" / "mods"
            deployment = mods / "Sideloader Modpack"
            mods.mkdir(parents=True)
            fake_index = _FakeIndex()
            reservation = _Reservation()
            document = {
                "_jobPath": str(root / "job.json"),
                "_jobSha256": "A" * 64,
                "execution": {"operation": "BUILD", "maxSeconds": 120.0, "deploy": False},
                "paths": {
                    "indexPath": str(root / "index.sqlite3"),
                    "modsRoot": str(mods),
                    "outputDirectory": str(output),
                    "deploymentDirectory": str(deployment),
                },
                "tools": {
                    "blenderExe": str(root / "blender.exe"),
                    "sb3UtilityScriptExe": str(root / "SB3UtilityScript.exe"),
                },
                "slots": [],
            }
            identity = {
                "assetStem": "race_safe_asset_000001",
                "modName": "Race Safe Asset 1",
                "version": "1.0.0",
                "guid": "local.race-safe-asset",
                "listIds": {},
            }

            def stop_at_package(*, output: Path, **_kwargs: object) -> dict[str, object]:
                self.assertNotEqual(".zipmod", output.suffix.casefold())
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(b"complete-but-not-yet-published-package")
                visible = [
                    path
                    for scan_root in (Path(document["paths"]["outputDirectory"]), mods)
                    if scan_root.exists()
                    for path in scan_root.rglob("*.zipmod")
                ]
                self.assertEqual([], visible)
                self.assertEqual([], fake_index.committed)
                raise RuntimeError("stop before publication")

            resident_plan = {
                "finalBundles": {},
                "p4Reports": [],
                "r006Gates": {},
                "r006Preflights": {},
                "unityLog": root / "unity.log",
            }
            patches = (
                mock.patch.object(orchestrator, "ZipmodIndex", return_value=fake_index),
                mock.patch.object(
                    orchestrator,
                    "validate_dependency_manifest",
                    return_value={"status": "PASS_FAST_PIPELINE_DEPENDENCY_CLOSURE_V001"},
                ),
                mock.patch.object(orchestrator, "reserve_identity", return_value=(reservation, identity)),
                mock.patch.object(orchestrator, "_bundle_asset_collision", return_value=[]),
                mock.patch.object(orchestrator, "_validate_accepted_p3", return_value={}),
                mock.patch.object(orchestrator, "resolve_p3_content_cache", return_value={"misses": []}),
                mock.patch.object(orchestrator, "prepare_batch_jobs", return_value=([], {})),
                mock.patch.object(
                    orchestrator,
                    "run_blender_batch",
                    return_value={"jobs": [], "processCount": 0},
                ),
                mock.patch.object(orchestrator, "publish_p3_content_cache", return_value={}),
                mock.patch.object(
                    orchestrator,
                    "merge_p3_results",
                    return_value={"jobs": [], "processCount": 0},
                ),
                mock.patch.object(orchestrator, "prepare_resident_sb3", return_value=resident_plan),
                mock.patch.object(
                    orchestrator,
                    "run_resident_sb3",
                    return_value={"unityReport": {"durationSeconds": 0.0}},
                ),
                mock.patch.object(orchestrator, "build_zipmod", side_effect=stop_at_package),
            )
            with ExitStack() as stack:
                for patch in patches:
                    stack.enter_context(patch)
                with self.assertRaisesRegex(RuntimeError, "FAIL_FAST_PIPELINE_NO_PUBLISH_NO_DEPLOY"):
                    orchestrator._run_build(document)

            self.assertEqual([], fake_index.committed)
            self.assertEqual([reservation.token], fake_index.aborted)
            self.assertEqual([], list(output.rglob("*.zipmod")))
            self.assertEqual([], list(mods.rglob("*.zipmod")))

    def test_owned_evidence_matches_exact_closure_and_rejects_payload_race(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "published.evidence"
            payload = evidence / "reports" / "result.tsv"
            payload.parent.mkdir(parents=True)
            payload.write_bytes(b"owned-payload")
            manifest = evidence / "evidence-manifest-v001.json"
            manifest.write_text(
                json.dumps(
                    {
                        "files": [
                            {
                                "path": "reports/result.tsv",
                                "sha256": sha256_file(payload),
                                "bytes": payload.stat().st_size,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            manifest_sha256 = sha256_file(manifest)

            self.assertTrue(orchestrator._owned_evidence_matches(evidence, manifest_sha256))

            real_sha256 = orchestrator.sha256_file
            swapped = False

            def replace_payload_before_hash(path: Path) -> str:
                nonlocal swapped
                if path.resolve() == payload.resolve() and not swapped:
                    payload.write_bytes(b"foreign-race")
                    swapped = True
                return real_sha256(path)

            with mock.patch.object(
                orchestrator,
                "sha256_file",
                side_effect=replace_payload_before_hash,
            ):
                self.assertFalse(
                    orchestrator._owned_evidence_matches(evidence, manifest_sha256)
                )

            self.assertEqual(b"foreign-race", payload.read_bytes())

    def test_owned_evidence_rejects_an_extra_file_before_rollback_deletion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            evidence = Path(directory) / "published.evidence"
            evidence.mkdir()
            manifest = evidence / "evidence-manifest-v001.json"
            manifest.write_text(json.dumps({"files": []}), encoding="utf-8")
            manifest_sha256 = sha256_file(manifest)
            self.assertTrue(orchestrator._owned_evidence_matches(evidence, manifest_sha256))

            foreign = evidence / "concurrent-writer.txt"
            foreign.write_bytes(b"must-not-be-recursively-deleted")

            self.assertFalse(orchestrator._owned_evidence_matches(evidence, manifest_sha256))
            self.assertEqual(b"must-not-be-recursively-deleted", foreign.read_bytes())


class AtomicDeployRaceSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game_root = self.root / "game"
        self.target_directory = self.game_root / "mods" / "Sideloader Modpack"
        self.target_directory.mkdir(parents=True)
        self.source = self.root / "staging" / "candidate.package-stage-v001"
        self.source.parent.mkdir()
        self.source.write_bytes(b"complete-zipmod-payload")
        self.target = self.target_directory / "candidate.zipmod"

    def deploy(self, **overrides: object) -> dict[str, object]:
        arguments: dict[str, object] = {
            "source": self.source,
            "target_directory": self.target_directory,
            "game_root": self.game_root,
            "blocked": set(),
            "target_name": self.target.name,
        }
        arguments.update(overrides)
        return atomic_deploy_new(**arguments)

    def assert_no_deploy_staging(self) -> None:
        self.assertEqual([], list(self.target_directory.glob("*.deploying-*")))

    def test_existing_target_is_never_overwritten(self) -> None:
        self.target.write_bytes(b"existing-foreign-package")
        with mock.patch.object(deploy_v001, "process_gate", return_value=[]):
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                self.deploy()

        self.assertEqual(b"existing-foreign-package", self.target.read_bytes())
        self.assertEqual(b"complete-zipmod-payload", self.source.read_bytes())
        self.assert_no_deploy_staging()

    def test_target_appearing_at_second_gate_is_preserved(self) -> None:
        calls = 0

        def process_gate_race(*_args: object, **_kwargs: object) -> list[object]:
            nonlocal calls
            calls += 1
            if calls == 2:
                self.target.write_bytes(b"concurrent-foreign-package")
            return []

        with mock.patch.object(deploy_v001, "process_gate", side_effect=process_gate_race):
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                self.deploy()

        self.assertEqual(2, calls)
        self.assertEqual(b"concurrent-foreign-package", self.target.read_bytes())
        self.assertEqual(b"complete-zipmod-payload", self.source.read_bytes())
        self.assert_no_deploy_staging()

    def test_identical_foreign_target_appearing_at_second_gate_is_preserved(self) -> None:
        calls = 0

        def process_gate_identical_race(*_args: object, **_kwargs: object) -> list[object]:
            nonlocal calls
            calls += 1
            if calls == 2:
                self.target.write_bytes(self.source.read_bytes())
            return []

        with mock.patch.object(
            deploy_v001,
            "process_gate",
            side_effect=process_gate_identical_race,
        ):
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                self.deploy()

        self.assertEqual(2, calls)
        self.assertTrue(self.target.is_file())
        self.assertEqual(self.source.read_bytes(), self.target.read_bytes())
        self.assert_no_deploy_staging()

    def test_target_takeover_after_rename_is_not_deleted_as_owned(self) -> None:
        real_sha256 = deploy_v001.sha256_file
        target_swapped = False

        def swap_target_before_verification(path: Path) -> str:
            nonlocal target_swapped
            if path.resolve() == self.target.resolve() and not target_swapped:
                self.target.write_bytes(b"concurrent-foreign-package")
                target_swapped = True
            return real_sha256(path)

        with (
            mock.patch.object(deploy_v001, "process_gate", return_value=[]),
            mock.patch.object(
                deploy_v001,
                "sha256_file",
                side_effect=swap_target_before_verification,
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "hash differs after atomic rename"):
                self.deploy()

        self.assertTrue(target_swapped)
        self.assertEqual(b"concurrent-foreign-package", self.target.read_bytes())
        self.assertEqual(b"complete-zipmod-payload", self.source.read_bytes())
        self.assert_no_deploy_staging()

    def test_source_removal_failure_rolls_back_owned_target(self) -> None:
        real_unlink = Path.unlink

        def fail_source_unlink(path: Path, *args: object, **kwargs: object) -> None:
            if path.resolve() == self.source.resolve():
                raise PermissionError("source removal denied")
            real_unlink(path, *args, **kwargs)

        with (
            mock.patch.object(deploy_v001, "process_gate", return_value=[]),
            mock.patch.object(Path, "unlink", autospec=True, side_effect=fail_source_unlink),
        ):
            with self.assertRaisesRegex(PermissionError, "source removal denied"):
                self.deploy()

        self.assertTrue(self.source.is_file())
        self.assertFalse(self.target.exists())
        self.assert_no_deploy_staging()

    def test_result_uses_captured_size_without_post_commit_target_stat(self) -> None:
        real_stat = Path.stat
        source = self.source.resolve()
        target = self.target.resolve()

        def fail_post_commit_target_stat(
            path: Path,
            *args: object,
            **kwargs: object,
        ) -> os.stat_result:
            if path == target and not source.exists():
                raise OSError("post-commit target stat unavailable")
            return real_stat(path, *args, **kwargs)

        with (
            mock.patch.object(deploy_v001, "process_gate", return_value=[]),
            mock.patch.object(
                Path,
                "stat",
                autospec=True,
                side_effect=fail_post_commit_target_stat,
            ),
        ):
            result = self.deploy()

        self.assertEqual(len(b"complete-zipmod-payload"), result["bytes"])
        self.assertFalse(self.source.exists())
        self.assertEqual(b"complete-zipmod-payload", self.target.read_bytes())
        self.assert_no_deploy_staging()

    def test_rename_completion_followed_by_error_rolls_back_owned_target(self) -> None:
        real_rename = os.rename

        def rename_then_report_failure(source: Path, target: Path) -> None:
            real_rename(source, target)
            raise OSError("rename completion acknowledgement lost")

        with (
            mock.patch.object(deploy_v001, "process_gate", return_value=[]),
            mock.patch.object(deploy_v001.os, "rename", side_effect=rename_then_report_failure),
        ):
            with self.assertRaisesRegex(OSError, "acknowledgement lost"):
                self.deploy()

        self.assertTrue(self.source.is_file())
        self.assertFalse(self.target.exists())
        self.assert_no_deploy_staging()


if __name__ == "__main__":
    unittest.main()
