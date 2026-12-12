"""Post-material / runtime-skin V002 issuance remains immutable and non-production."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import runtime_test_v002 as runtime
from fast_pipeline_v001.util import read_json, sha256_file


class PostMaterialReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.manifest = self.root / "runtime-test-release-v002-post-material-r002.json"
        self.rows = [{"path": "implementation.py", "sha256": "A" * 64, "bytes": 7}]

    def publish_fixture(self):
        with patch.object(runtime, "MANIFEST", self.manifest), \
                patch.object(runtime, "runtime_release_files", return_value=self.rows):
            runtime.publish_experimental_manifest()
        return read_json(self.manifest)

    def test_new_issuance_path_retains_v002_abi(self):
        self.assertNotEqual("runtime-test-release-v002.json", runtime.MANIFEST.name)
        self.assertEqual("EXPERIMENTAL_FAST_PIPELINE_RUNTIME_TEST_ONLY_V002", runtime.RELEASE_STATUS)
        self.assertEqual("RUNTIME_TEST_CANDIDATE_ONLY", runtime.MODE)
        self.assertEqual("PASS_FAST_PIPELINE_RUNTIME_TEST_CANDIDATE_NOT_ACCEPTED_V002", runtime.TERMINAL)

    def test_issuance_preserves_old_file_and_never_grants_ready_or_deploy(self):
        old = self.root / "runtime-test-release-v002.json"
        old.write_bytes(b"immutable historical issuance")
        before = old.read_bytes()
        value = self.publish_fixture()
        self.assertEqual(before, old.read_bytes())
        for name in ("productionAuthority", "formalReadyQualified", "deployAllowed"):
            self.assertIs(False, value[name])
        for name in ("requiresP35TechnicalReceipt", "requiresExplicitRuntimeTestAuthorization"):
            self.assertIs(True, value[name])
        self.assertFalse((self.root / "release-manifest-v001.json").exists())
        with patch.object(runtime, "MANIFEST", self.manifest), \
                patch.object(runtime, "runtime_release_files", return_value=self.rows):
            self.assertEqual(runtime.RELEASE_STATUS, runtime.validate_runtime_release()["status"])

    def test_publish_is_fail_if_exists_without_rewriting_manifest(self):
        self.publish_fixture()
        before = self.manifest.read_bytes()
        with patch.object(runtime, "MANIFEST", self.manifest), \
                patch.object(runtime, "runtime_release_files", return_value=self.rows), \
                self.assertRaises(FileExistsError):
            runtime.publish_experimental_manifest()
        self.assertEqual(before, self.manifest.read_bytes())

    def test_permissions_mode_and_boolean_types_cannot_be_upgraded(self):
        baseline = self.publish_fixture()
        changes = [(key, True) for key in ("productionAuthority", "formalReadyQualified", "deployAllowed")]
        changes += [(key, False) for key in ("requiresP35TechnicalReceipt", "requiresExplicitRuntimeTestAuthorization")]
        changes += [("productionAuthority", 0), ("requiresP35TechnicalReceipt", 1),
                    ("mode", "STRICT_PRODUCTION"), ("status", "READY_FOR_PRODUCTION")]
        for key, value in changes:
            with self.subTest(field=key, value=value):
                document = {**baseline, key: value}
                self.manifest.write_text(json.dumps(document), encoding="utf-8")
                with patch.object(runtime, "MANIFEST", self.manifest), \
                        patch.object(runtime, "runtime_release_files", return_value=self.rows), \
                        self.assertRaisesRegex(ValueError, "mode/permissions changed"):
                    runtime.validate_runtime_release()

    def test_changed_added_or_removed_release_files_require_reissue(self):
        self.publish_fixture()
        changed = copy.deepcopy(self.rows)
        changed[0]["sha256"] = "B" * 64
        variants = (changed, [], self.rows + [{"path": "new.py", "sha256": "C" * 64, "bytes": 1}])
        for rows in variants:
            with self.subTest(files=rows), patch.object(runtime, "MANIFEST", self.manifest), \
                    patch.object(runtime, "runtime_release_files", return_value=rows), \
                    self.assertRaisesRegex(ValueError, "implementation changed"):
                runtime.validate_runtime_release()

    def test_expected_manifest_hash_is_enforced(self):
        self.publish_fixture()
        with patch.object(runtime, "MANIFEST", self.manifest), \
                patch.object(runtime, "runtime_release_files", return_value=self.rows):
            runtime.validate_runtime_release(sha256_file(self.manifest))
            with self.assertRaises(ValueError):
                runtime.validate_runtime_release("0" * 64)

    def test_fixed_material_companions_are_inside_the_release_file_closure(self):
        toolkit = TOOL_ROOT.parents[1]
        companion = TOOL_ROOT.parent / "KKCharaMainTextureReplayV001"
        required = [companion / name for name in ("pipeline_stage_v001.py", "pipeline_stage_v002.py",
                                                 "appearance_v001.py", "conversion_v001.py", "replay_v001.py")]
        required += [TOOL_ROOT.parent / "KKCharaheadmod" / ("PS_to_KK_Color" + suffix)
                     for suffix in (".cmd", ".ps1", ".cube")]
        required.append(toolkit / "projects/sakuraba-ema-koikatu-port/50-integration/"
                        "tools/p0-kklive-blender-addon/accepted_me_restore.py")
        required.append(TOOL_ROOT / "run_candidate_iteration_v001.py")
        required.append(TOOL_ROOT / "run_runtime_skin_audit_v001.py")
        required.append(TOOL_ROOT / "blender_lineage_witness_v001.py")
        required += [TOOL_ROOT / name for name in runtime.DYNAMIC_ACCESSORY_QUALIFICATION_FILES]
        required.append(toolkit / "src/kkchara/rig_debug.py")
        required += [TOOL_ROOT.parent / "KKCharaP3NullWeightRepairV001" / name for name in
                     ("repair_null_weights_v001.py", "tests/test_repair_null_weights_v001.py", "README.md")]
        # Only bypass the unrelated old builder tree enumeration. Exercise the
        # real newly added fixed dependencies and real content pins.
        with patch.object(runtime, "collect_release_files", return_value=[]):
            rows = runtime.runtime_release_files()
        by_path = {(TOOL_ROOT / row["path"]).resolve(): row for row in rows}
        self.assertEqual(len(rows), len(by_path), "Each implementation file must have one unambiguous pin")
        for path in required:
            with self.subTest(path=str(path)):
                self.assertIn(path.resolve(), by_path)
                row = by_path[path.resolve()]
                self.assertEqual(sha256_file(path), row["sha256"])
                self.assertEqual(path.stat().st_size, row["bytes"])

    def test_missing_fixed_companion_cannot_be_silently_omitted(self):
        def hash_or_fail(path):
            if Path(path).name == "pipeline_stage_v001.py":
                raise FileNotFoundError("fixed material stage missing")
            return "A" * 64
        with patch.object(runtime, "collect_release_files", return_value=[]), \
                patch.object(runtime, "sha256_file", side_effect=hash_or_fail), \
                self.assertRaisesRegex(FileNotFoundError, "fixed material stage missing"):
            runtime.runtime_release_files()


if __name__ == "__main__":
    unittest.main()
