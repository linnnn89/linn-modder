"""Offline integration regressions for the fixed post-material candidate stage."""
from __future__ import annotations

import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import candidate_iteration_v001 as iteration
import run_candidate_iteration_v001 as cli

APPLIED = "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW"
PENDING = "POST_MATERIAL_PENDING_GAME_APPLY"
BUILD_PASS = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"


class PostMaterialIterationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        root_patch = patch.object(iteration, "ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.identity = {"guid": "example.material-test", "increment": 1, "modName": "Test",
                         "listIds": {"top": 123}}
        template = {"slots": [{"id": "top", "maker": {"listId": 123}}], "tools": {},
                    "execution": {}, "paths": {}, "identity": copy.deepcopy(self.identity)}
        template_pin = self.save("template.json", template)
        package = self.root / "test.zipmod"
        package.write_bytes(b"Offline fixture; never opened by the game")
        package_pin = iteration.pin(package)
        receipt = {"schema": "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1", "status": BUILD_PASS,
                   "job": template_pin, "identity": self.identity,
                   "package": {**package_pin, "status": "PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001"}}
        self.built = {"status": BUILD_PASS, "receipt": self.save("build-receipt.json", receipt), "zipmod": package_pin}
        self.profile = {"schema": iteration.SCHEMA, "pipelineTemplate": template_pin,
                        "baseReceipt": self.built["receipt"], "export": {}, "authorization": {},
                        "outputParent": str(self.root / "runs"), "cacheRoot": str(self.root / "cache"),
                        "deployment": {"expectedGuid": self.identity["guid"]}}
        self.old_profile = self.save("old-profile.json", self.profile)
        self.previous = {"profile": self.old_profile, "build": self.built, "selectedSlots": ["top"],
                         "deployed": True, "deployment": {"status": "DISK_DEPLOYED_VISUAL_UNPROVEN",
                         "deployed": True, "diskDeployed": True, "totalSeconds": 5.0}}
        self.previous_path = Path(self.save("old-result.json", self.previous)["path"])
        self.profile["postMaterial"] = {"enabled": True, "applyInGame": True}
        self.profile_path = Path(self.save("material-profile.json", self.profile)["path"])
        self.prepared = {"status": "POST_MATERIAL_PREPARED_NOT_APPLIED", "conversionCacheHit": True,
                         "conversionSeconds": 0.0, "prepareSeconds": .01}
        self.mocks = {}
        values = {"validate_runtime_release": {"status": "OFFLINE_TEST_RELEASE"},
                  "collect_preflight": {"status": "PREFLIGHT_READY", "issues": [], "postMaterial":
                  {"status": "POST_MATERIAL_PREFLIGHT_READY"}}, "install_conflict_preflight": {},
                  "preflight_material_stage": {"status": "POST_MATERIAL_PREFLIGHT_READY"},
                  "obtain_export": {"receipt": {"path": "mock", "sha256": "mock"}, "cacheHit": True},
                  "adapt_candidate_job": template, "run_runtime_test": {"build": self.built},
                  "deploy_candidate": {"status": "DISK_DEPLOYED_VISUAL_UNPROVEN", "deployed": True},
                  "prepare_material_stage": self.prepared,
                  "finish_material_stage": {"status": APPLIED, "applySeconds": .02, "recipe": "recipe.json",
                                             "receipt": "receipt.json", "runtimeApplied": True}, "progress": None}
        for name, value in values.items():
            replacement = patch.object(iteration, name, return_value=copy.deepcopy(value))
            self.mocks[name] = replacement.start()
            self.addCleanup(replacement.stop)

    def save(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")
        return iteration.pin(path)

    def no_build_or_deploy(self):
        for name in ("collect_preflight", "install_conflict_preflight", "obtain_export",
                     "adapt_candidate_job", "run_runtime_test", "deploy_candidate"):
            self.mocks[name].assert_not_called()

    def test_full_run_prepares_before_export_and_finishes_after_deploy(self):
        order = []
        for name in ("prepare_material_stage", "obtain_export", "run_runtime_test", "deploy_candidate", "finish_material_stage"):
            value = self.mocks[name].return_value
            self.mocks[name].side_effect = lambda *a, _name=name, _value=value, **kw: order.append(_name) or _value
        result = iteration.run_iteration(self.profile_path)
        self.assertEqual(["prepare_material_stage", "obtain_export", "run_runtime_test", "deploy_candidate", "finish_material_stage"], order)
        self.assertEqual(APPLIED, result["postMaterial"]["status"])
        self.assertTrue(result["deployed"])
        self.assertFalse(result["gameVisibleProven"])
        self.assertEqual({"explicit_runtime": False, "defer": False}, self.mocks["finish_material_stage"].call_args.kwargs)

    def test_preflight_does_not_convert_or_apply(self):
        result = iteration.run_iteration(self.profile_path, preflight_only=True)
        self.assertEqual("PREFLIGHT_READY", result["status"])
        for name in ("prepare_material_stage", "finish_material_stage", "obtain_export", "run_runtime_test", "deploy_candidate"):
            self.mocks[name].assert_not_called()

    def test_defer_materials_is_forwarded_without_skipping_build(self):
        self.mocks["finish_material_stage"].return_value = {"status": PENDING, "reason": "deferred"}
        result = iteration.run_iteration(self.profile_path, defer_materials=True)
        self.assertTrue(self.mocks["finish_material_stage"].call_args.kwargs["defer"])
        self.mocks["run_runtime_test"].assert_called_once()
        self.assertEqual(PENDING, result["postMaterial"]["status"])

    def test_no_deploy_also_defers_runtime_materials(self):
        self.mocks["finish_material_stage"].return_value = {"status": PENDING}
        result = iteration.run_iteration(self.profile_path, deploy=False)
        self.assertEqual("CANDIDATE_BUILT_NOT_DEPLOYED", result["status"])
        self.assertFalse(result["deployed"])
        self.assertTrue(self.mocks["finish_material_stage"].call_args.kwargs["defer"])
        self.mocks["deploy_candidate"].assert_not_called()

    def test_prepare_failure_short_circuits_expensive_stages(self):
        self.mocks["prepare_material_stage"].side_effect = ValueError("source image mismatch")
        result = iteration.run_iteration(self.profile_path)
        self.assertEqual("FAILED_POST_MATERIAL", result["status"])
        for name in ("obtain_export", "run_runtime_test", "deploy_candidate", "finish_material_stage"):
            self.mocks[name].assert_not_called()

    def test_post_material_failure_preserves_current_deployment_and_receipt(self):
        self.mocks["finish_material_stage"].return_value = {"status": "FAILED_POST_MATERIAL_APPLY",
                "reason": "target no longer exists", "receipt": "failed-apply.json", "applySeconds": .5}
        result = iteration.run_iteration(self.profile_path)
        self.assertEqual("FAILED_POST_MATERIAL", result["status"])
        self.assertTrue(result["deployed"])
        self.assertEqual(self.built, result["build"])
        self.assertEqual("failed-apply.json", result["postMaterial"]["receipt"])
        self.assertEqual(.5, result["postMaterial"]["applySeconds"])

    def test_deployment_failure_retains_disk_state_and_blocks_materials(self):
        def fail(config, package, output):
            self.save(str(output.relative_to(self.root)), {"diskDeployed": True, "status": "POSTCHECK_FAILED"})
            raise RuntimeError("reload failed")
        self.mocks["deploy_candidate"].side_effect = fail
        result = iteration.run_iteration(self.profile_path)
        self.assertEqual("FAILED_CANDIDATE_ITERATION", result["status"])
        self.assertTrue(result["deployed"])
        self.assertEqual(self.built, result["build"])
        self.assertEqual("PENDING_UPSTREAM_FAILURE", result["postMaterial"]["status"])
        self.mocks["finish_material_stage"].assert_not_called()

    def test_materials_only_can_add_config_and_change_output_roots(self):
        profile = copy.deepcopy(self.profile)
        profile.update(outputParent=str(self.root / "new-runs"), cacheRoot=str(self.root / "new-cache"))
        path = Path(self.save("derivative.json", profile)["path"])
        result = iteration.run_iteration(path, materials_only=self.previous_path)
        self.no_build_or_deploy()
        self.assertEqual("CANDIDATE_MATERIALS_ONLY_COMPLETE", result["status"])
        self.assertTrue(result["buildReused"])
        self.assertFalse(result["deployed"])
        self.assertNotIn("deployment", result)
        self.assertTrue(result["packagePreviouslyDeployed"])
        self.assertEqual(self.previous["deployment"], result["sourceDeployment"])
        self.assertEqual(self.built, result["build"])
        self.assertEqual({"explicit_runtime": True, "defer": False}, self.mocks["finish_material_stage"].call_args.kwargs)

    def test_materials_only_checks_release_before_preparation(self):
        self.mocks["validate_runtime_release"].side_effect = ValueError("release drift")
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        self.assertIn("release drift", str(result["issues"]))
        self.mocks["prepare_material_stage"].assert_not_called()
        self.mocks["finish_material_stage"].assert_not_called()

    def test_materials_only_pending_status_never_becomes_complete(self):
        self.mocks["finish_material_stage"].return_value = {"status": PENDING, "reason": "offline"}
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path, defer_materials=True)
        self.assertEqual("CANDIDATE_MATERIALS_PENDING", result["status"])
        self.assertEqual("offline", result["postMaterial"]["reason"])
        self.no_build_or_deploy()

    def test_materials_only_disabled_is_not_complete(self):
        self.mocks["finish_material_stage"].return_value = {"status": "DISABLED_BY_PROFILE", "reason": "KK source"}
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        self.assertEqual("CANDIDATE_MATERIALS_DISABLED", result["status"])

    def test_materials_only_missing_config_fails_before_preparation(self):
        result = iteration.run_iteration(Path(self.old_profile["path"]), materials_only=self.previous_path)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        self.assertIn("requires a configured", result["issues"][0]["message"])
        self.mocks["prepare_material_stage"].assert_not_called()
        self.mocks["finish_material_stage"].assert_not_called()
        self.no_build_or_deploy()

    def test_materials_only_unknown_final_status_is_failure(self):
        self.mocks["finish_material_stage"].return_value = {"status": "NOT_CONFIGURED"}
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        self.assertEqual("FAILED_POST_MATERIAL", result["status"])
        self.assertFalse(result["deployed"])
        self.assertTrue(result["packagePreviouslyDeployed"])
        self.assertEqual(self.built, result["build"])

    def test_materials_only_rejects_each_structural_profile_change(self):
        for name in ("export", "pipelineTemplate", "baseReceipt", "deployment", "authorization", "schema"):
            with self.subTest(field=name):
                profile = copy.deepcopy(self.profile)
                profile[name] = {"changed": True}
                with self.assertRaisesRegex(ValueError, "structural/P3/deployment"):
                    iteration._material_source(profile, self.previous_path)

    def test_materials_only_rejects_mutated_historical_profile(self):
        Path(self.old_profile["path"]).write_text("{}", encoding="utf-8")
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        self.mocks["prepare_material_stage"].assert_not_called()

    def test_materials_only_rejects_failed_builder_receipt(self):
        receipt = iteration.read_json(Path(self.built["receipt"]["path"]))
        receipt["status"] = "FAIL_FAST_PIPELINE_NO_PUBLISH_NO_DEPLOY"
        previous = copy.deepcopy(self.previous)
        previous["build"]["receipt"] = self.save("failed-build.json", receipt)
        path = Path(self.save("failed-result.json", previous)["path"])
        result = iteration.run_iteration(self.profile_path, materials_only=path)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        self.mocks["prepare_material_stage"].assert_not_called()

    def test_materials_only_rejects_modified_package(self):
        Path(self.built["zipmod"]["path"]).write_bytes(b"changed")
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        self.mocks["prepare_material_stage"].assert_not_called()

    def test_materials_only_can_continue_an_earlier_material_only_run(self):
        first = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        second = iteration.run_iteration(self.profile_path, materials_only=Path(first["resultPath"]))
        self.assertTrue(second["packagePreviouslyDeployed"])
        self.assertFalse(second["deployed"])
        self.assertEqual(first["sourceDeployment"], second["sourceDeployment"])
        self.no_build_or_deploy()

    def test_materials_only_rejects_build_and_deploy_options(self):
        for kwargs in ({"selected": ["top"]}, {"fresh_export": True}, {"preflight_only": True},
                       {"deploy": False}, {"base_result": self.previous_path}, {"resume": self.previous_path}):
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError, "cannot combine"):
                iteration.run_iteration(self.profile_path, materials_only=self.previous_path, **kwargs)

    def test_resume_preparation_failure_retains_existing_successful_build(self):
        previous = copy.deepcopy(self.previous)
        previous["profile"] = iteration.pin(self.profile_path)
        resume = Path(self.save("resume.json", previous)["path"])
        self.mocks["prepare_material_stage"].side_effect = ValueError("material failure")
        result = iteration.run_iteration(self.profile_path, resume=resume)
        self.assertEqual("FAILED_POST_MATERIAL", result["status"])
        self.assertEqual(self.built, result["build"])
        self.assertFalse(result["deployed"])
        self.mocks["deploy_candidate"].assert_not_called()

    def test_compact_output_keeps_material_times_cache_and_history_labels(self):
        result = iteration.run_iteration(self.profile_path, materials_only=self.previous_path)
        compact = iteration.compact_result(result)
        self.assertEqual(True, compact["postMaterial"]["conversionCacheHit"])
        self.assertEqual(0.0, compact["postMaterial"]["conversionSeconds"])
        self.assertEqual(.02, compact["postMaterial"]["applySeconds"])
        self.assertEqual("recipe.json", compact["postMaterial"]["recipe"])
        self.assertEqual("receipt.json", compact["postMaterial"]["receipt"])
        self.assertFalse(compact["deployed"])
        self.assertTrue(compact["packagePreviouslyDeployed"])
        self.assertNotIn("totalSeconds", compact["sourceDeployment"])


class CandidateMaterialCliTests(unittest.TestCase):
    def invoke(self, *arguments):
        with patch.object(sys, "argv", ["run_candidate_iteration_v001.py", "--profile", "profile.json", *arguments]), \
                patch.object(sys, "stdout", io.StringIO()), patch.object(sys, "stderr", io.StringIO()):
            cli.main()

    def test_registration_forwards_material_json(self):
        with patch.object(cli, "read_json", side_effect=[{"deployment": 1}, {"enabled": True}]), \
                patch.object(cli, "register_profile") as register, patch.object(cli, "run_iteration") as run:
            self.invoke("--register-from-result", "old.json", "--deployment-config", "deploy.json",
                        "--post-material-config", "materials.json")
        self.assertEqual({"enabled": True}, register.call_args.kwargs["post_material"])
        run.assert_not_called()

    def test_legacy_registration_still_accepts_no_material_config(self):
        with patch.object(cli, "read_json", return_value={}), patch.object(cli, "register_profile") as register:
            self.invoke("--register-from-result", "old.json", "--deployment-config", "deploy.json")
        self.assertIsNone(register.call_args.kwargs["post_material"])

    def test_materials_only_and_defer_are_forwarded(self):
        with patch.object(cli, "run_iteration", return_value={"status": "CANDIDATE_MATERIALS_PENDING"}) as run:
            self.invoke("--materials-only", "old.json", "--defer-materials")
        self.assertEqual(Path("old.json"), run.call_args.kwargs["materials_only"])
        self.assertTrue(run.call_args.kwargs["defer_materials"])

    def test_registration_options_rejected_during_execution(self):
        for option in ("--post-material-config", "--deployment-config"):
            with self.subTest(option=option), patch.object(cli, "run_iteration") as run, self.assertRaises(SystemExit) as error:
                self.invoke(option, "config.json")
            self.assertEqual(2, error.exception.code)
            run.assert_not_called()

    def test_material_only_cannot_accidentally_request_geometry_or_deploy(self):
        for flags in (("--slots", "top"), ("--preflight",), ("--fresh-export",), ("--no-deploy",),
                      ("--base-result", "base.json"), ("--resume", "previous.json")):
            with self.subTest(flags=flags), patch.object(cli, "run_iteration") as run, self.assertRaises(SystemExit) as error:
                self.invoke("--materials-only", "old.json", *flags)
            self.assertEqual(2, error.exception.code)
            run.assert_not_called()

    def test_registration_cannot_silently_ignore_execution_options(self):
        with patch.object(cli, "register_profile") as register, self.assertRaises(SystemExit) as error:
            self.invoke("--register-from-result", "old.json", "--deployment-config", "deploy.json", "--defer-materials")
        self.assertEqual(2, error.exception.code)
        register.assert_not_called()

    def test_material_failure_returns_failure_exit(self):
        with patch.object(cli, "run_iteration", return_value={"status": "FAILED_POST_MATERIAL"}), self.assertRaises(SystemExit) as error:
            self.invoke("--materials-only", "old.json")
        self.assertEqual(1, error.exception.code)


if __name__ == "__main__":
    unittest.main()
