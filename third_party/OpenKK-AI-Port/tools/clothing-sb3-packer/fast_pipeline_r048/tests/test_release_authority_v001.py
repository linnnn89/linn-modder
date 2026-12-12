from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import orchestrator
from fast_pipeline_v001.dependency_v001 import SCHEMA as DEPENDENCY_SCHEMA
from fast_pipeline_v001.dependency_v001 import STATUS as DEPENDENCY_STATUS
from fast_pipeline_v001.dependency_v001 import REQUIRED_IDS as REQUIRED_DEPENDENCY_IDS
from fast_pipeline_v001.release_v001 import (
    QUALIFICATION_TERMINAL,
    RELEASE_STATUS,
    build_ready_manifest,
    collect_release_files,
    validate_ready_release,
    validate_release_manifest_shape,
)
from fast_pipeline_v001.util import json_bytes, read_json, sha256_file


class ReleaseAuthorityRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def write(self, relative: str, payload: bytes = b"fixture\n") -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    @staticmethod
    def pin(path: Path) -> dict[str, object]:
        return {
            "path": str(path.resolve()),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
        }

    def make_tool_root(self) -> tuple[list[dict[str, object]], dict[str, object]]:
        self.write("README.md")
        self.write("kkchara_p3_to_zipmod_fast_v001.py")
        self.write("blender_batch_entry_v001.py")
        self.write("build_sb3_process_plugin_v001.ps1")
        self.write("generate_exusiai_qualification_jobs_v001.py")
        self.write("release-manifest-v001.template.json", b"{}\n")
        self.write("fast_pipeline_v001/core.py")
        self.write("zipmod_index/index.py")
        self.write("tests/test_fixture.py")
        self.write("examples/build.json", b"{}\n")
        self.write("qualification/jobs/profile.json", b"{}\n")
        self.write("sb3_plugin/KKCharaFastPipelineProcessV001.dll")
        self.write("unity-project/Assets/FastPipeline/Editor/KKCharaFastUnityBatchV001.cs")
        self.write("unity-project/Assets/FastPipeline/Editor/KKCharaFastUnityBatchV001.cs.meta")
        self.write("unity-project/Assets/FastPipeline/Editor/KKCharaSb3P4UnityPrefabBridgeV008.cs")
        self.write("unity-project/Assets/FastPipeline/Editor/KKCharaUnityP5ComponentsBuilderV002.cs")
        self.write("unity-project/ProjectSettings/ProjectVersion.txt", b"m_EditorVersion: 5.6.2f1\n")
        self.write("unity-project/ProjectSettings/AudioManager.asset")
        for name in (
            "kkchara-p3-to-zipmod-fast-pipeline-job.v1.schema.json",
            "kkchara-p3-to-zipmod-fast-pipeline-release-manifest.v1.schema.json",
        ):
            self.write("schema/" + name, (TOOL_ROOT / "schema" / name).read_bytes())
        dependency = {
            "schema": DEPENDENCY_SCHEMA,
            "status": DEPENDENCY_STATUS,
            "dependencies": [{"id": identifier} for identifier in sorted(REQUIRED_DEPENDENCY_IDS)],
        }
        self.write("dependency-manifest-v001.json", json_bytes(dependency))

        qualification_receipt = self.write(
            "qualification/runtime/release-qualification-v001.json",
            json_bytes({"status": QUALIFICATION_TERMINAL}),
        )
        benchmark_receipt = self.write(
            "qualification/runtime/release-benchmark-v001.json",
            json_bytes({"status": "PASS_FAST_PIPELINE_TWO_REAL_BUILDS_WITHIN_120_SECONDS_V001"}),
        )
        test_log = self.write("qualification/runtime/release-tests-v001.log")
        fixture_receipt = self.write("qualification/runtime/fixture.receipt.json", b"{}\n")
        real_receipts = [
            self.write(f"qualification/runtime/real-{index}.receipt.json", b"{}\n")
            for index in range(2)
        ]
        release_files = collect_release_files(self.root)
        release = build_ready_manifest(
            tool_root=self.root,
            release_files=release_files,
            tests={"log": self.pin(test_log)},
            fixture_result={"receipt": self.pin(fixture_receipt)},
            real_builds=[{"receipt": self.pin(path)} for path in real_receipts],
            qualification_pin=self.pin(qualification_receipt),
            benchmark_pin=self.pin(benchmark_receipt),
        )
        return release_files, release

    def test_template_and_ready_emitter_share_the_release_schema_shape(self) -> None:
        _release_files, release = self.make_tool_root()
        template = read_json(TOOL_ROOT / "release-manifest-v001.template.json")
        validate_release_manifest_shape(template)
        validate_release_manifest_shape(release, tool_root=self.root)
        self.assertEqual(set(template), set(release))
        self.assertEqual(set(template["qualification"]), set(release["qualification"]))
        self.assertEqual(set(template["permissions"]), set(release["permissions"]))
        self.assertEqual(template["fixedContracts"], release["fixedContracts"])
        self.assertEqual(
            {
                "policy": "FIXED_ABSOLUTE_PER_COMPONENT_LE_1E-3",
                "absoluteTolerance": 0.001,
                "canonicalSnapshotBeforeMeshRead": True,
                "allGatesRequired": True,
            },
            release["fixedContracts"]["p5DerivedRendererBounds"],
        )
        self.assertEqual(template["processBudget"], release["processBudget"])
        self.assertEqual(template["terminalMarkers"], release["terminalMarkers"])
        self.assertEqual(
            template["dependencyManifest"]["status"],
            release["dependencyManifest"]["status"],
        )

    def test_ready_verifier_recursively_pins_project_settings_and_core_authority(self) -> None:
        release_files, release = self.make_tool_root()
        release_path = self.root / "release-manifest-v001.json"
        release_path.write_bytes(json_bytes(release))
        authority = validate_ready_release(tool_root=self.root)
        self.assertEqual(RELEASE_STATUS, authority["status"])
        self.assertEqual(sha256_file(release_path), authority["manifest"]["sha256"])
        self.assertIn(
            "unity-project/ProjectSettings/AudioManager.asset",
            {row["path"] for row in release_files},
        )
        self.assertIn(
            "unity-project/Assets/FastPipeline/Editor/KKCharaFastUnityBatchV001.cs.meta",
            {row["path"] for row in release_files},
        )

        self.write("unity-project/ProjectSettings/AudioManager.asset", b"changed\n")
        with self.assertRaisesRegex(RuntimeError, "recursive release-file closure changed"):
            validate_ready_release(tool_root=self.root)

    def test_public_build_fails_before_dispatch_without_ready(self) -> None:
        document = {"execution": {"operation": "BUILD"}}
        with (
            patch.object(orchestrator, "load_job", return_value=document),
            patch.object(
                orchestrator,
                "validate_ready_release",
                side_effect=FileNotFoundError("READY release manifest is missing"),
            ),
            patch.object(orchestrator, "_run_build") as build,
        ):
            with self.assertRaisesRegex(FileNotFoundError, "READY release manifest is missing"):
                orchestrator.run_job(Path("missing-ready-job.json"))
        build.assert_not_called()

    def test_public_build_passes_verified_ready_authority_to_build_runner(self) -> None:
        document = {"execution": {"operation": "BUILD"}}
        authority = {"manifest": {"sha256": "A" * 64}}
        with (
            patch.object(orchestrator, "load_job", return_value=document),
            patch.object(orchestrator, "validate_ready_release", return_value=authority),
            patch.object(orchestrator, "_run_build", return_value={"status": "PASS"}) as build,
        ):
            result = orchestrator.run_job(Path("ready-job.json"))
        self.assertEqual({"status": "PASS"}, result)
        build.assert_called_once_with(document, release_authority=authority)

    def test_qualify_dispatch_does_not_require_a_preexisting_ready_manifest(self) -> None:
        document = {"execution": {"operation": "QUALIFY"}}
        with (
            patch.object(orchestrator, "load_job", return_value=document),
            patch.object(orchestrator, "validate_ready_release") as ready,
            patch(
                "fast_pipeline_v001.qualification_v001.run_qualification",
                return_value={"status": QUALIFICATION_TERMINAL},
            ) as qualify,
        ):
            result = orchestrator.run_job(Path("qualification-job.json"))
        self.assertEqual(QUALIFICATION_TERMINAL, result["status"])
        ready.assert_not_called()
        self.assertIs(qualify.call_args.kwargs["build_runner"], orchestrator._run_build)

    def test_release_collection_includes_every_unity_project_setting(self) -> None:
        rows = collect_release_files(TOOL_ROOT)
        included = {row["path"] for row in rows}
        expected = {
            path.relative_to(TOOL_ROOT).as_posix()
            for path in (TOOL_ROOT / "unity-project" / "ProjectSettings").rglob("*")
            if path.is_file()
        }
        self.assertTrue(expected)
        self.assertTrue(expected.issubset(included))
        static_meta = {
            path.relative_to(TOOL_ROOT).as_posix()
            for root_name in ("FastPipeline", "Runtime", "Scripts")
            for path in (TOOL_ROOT / "unity-project" / "Assets" / root_name).rglob("*.meta")
            if path.is_file()
        }
        self.assertTrue(static_meta)
        self.assertTrue(static_meta.issubset(included))
        self.assertFalse(
            any(path.startswith("unity-project/Assets/FastPipelineGenerated") for path in included)
        )


if __name__ == "__main__":
    unittest.main()
