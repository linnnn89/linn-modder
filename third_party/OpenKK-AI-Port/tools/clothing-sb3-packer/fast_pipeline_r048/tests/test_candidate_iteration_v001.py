"""Candidate entry regressions; all expensive/external operations are mocked."""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import candidate_iteration_v001 as iteration
from fast_pipeline_v001 import contracts

PASS_BUILD = "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001"


class CandidateIterationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.root_patch = patch.object(iteration, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        producer_patch = patch.object(iteration, "P35_PRODUCER_ROOTS", (
            self.root / "producer-v001", self.root / "producer-v002"))
        producer_patch.start()
        self.addCleanup(producer_patch.stop)
        # A real pin checks real bytes; no actual Blender/Unity/deployment runs.
        self.template = {"slots": [{"id": "top"}], "tools": {"blenderExe": "unused-blender"}}
        template_pin = self.write_json("template.json", self.template)
        base_pin = self.write_json("base.json", {"identity": {"guid": "example.test"}})
        intake_pin = self.write_json("intake.json", {"sources": {}})
        tool_pin = self.write_json("producer-v001/run_candidate.py", {"version": "1"})
        self.profile = {"schema": iteration.SCHEMA, "pipelineTemplate": template_pin,
                        "baseReceipt": base_pin, "outputParent": str(self.root / "runs"),
                        "cacheRoot": str(self.root / "cache"), "deployment": {"example": True},
                        "authorization": {}, "export": {"intake": intake_pin, "rootClosure": None,
                                                          "tool": {"runner": tool_pin}}}
        self.receipt = {"intake": intake_pin, "outputRootClosure": None,
                        "tool": self.profile["export"]["tool"], "slots": [{"id": "top"}]}
        self.export_pin = self.write_json("candidate-receipt.json", self.receipt)
        self.profile["export"]["cachedReceipt"] = self.export_pin
        self.profile_path = Path(self.write_json("profile.json", self.profile)["path"])

    def write_json(self, name, data):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data), encoding="utf-8")
        return iteration.pin(target)

    def write_package(self):
        target = self.root / "candidate.zipmod"
        target.write_bytes(b"mock package; not loaded by a game")
        return iteration.pin(target)

    def test_export_checkpoint_hit_skips_export_process(self):
        key = iteration.export_key(self.profile, ["top"])
        self.write_json("cache/" + key + ".json", {"key": key, "receipt": self.export_pin})
        run_root = self.root / "run"
        run_root.mkdir()
        with patch.object(iteration, "validate_export_match", return_value=self.receipt) as validate, \
                patch.object(iteration.subprocess, "run") as process, patch.object(iteration, "progress"):
            result = iteration.obtain_export(self.profile, ["top"], run_root, fresh=False)
        self.assertTrue(result["cacheHit"])
        self.assertEqual(self.export_pin, result["receipt"])
        validate.assert_called_once_with(self.profile, self.export_pin, ["top"])
        process.assert_not_called()
        self.assertFalse((run_root / "p35-runner.log").exists())

    def test_changed_source_or_tool_changes_cache_key(self):
        key = iteration.export_key(self.profile, ["top"])
        for section, field in (("intake", "sha256"), ("rootClosure", "sha256")):
            with self.subTest(section=section):
                changed = copy.deepcopy(self.profile)
                changed["export"][section] = {"path": "different", field: "B" * 64}
                self.assertNotEqual(key, iteration.export_key(changed, ["top"]))
        changed = copy.deepcopy(self.profile)
        changed["export"]["tool"]["runner"]["sha256"] = "C" * 64
        self.assertNotEqual(key, iteration.export_key(changed, ["top"]))
        self.assertNotEqual(key, iteration.export_key(self.profile, ["top", "bottom"]))

    def test_changed_source_receipt_is_never_accepted_as_cache_hit(self):
        changed = copy.deepcopy(self.profile)
        changed["export"]["intake"]["sha256"] = "D" * 64
        with patch.object(iteration, "load_candidate", return_value=self.receipt), \
                patch.object(iteration, "candidate_row") as check_slot:
            with self.assertRaisesRegex(ValueError, "different source intake"):
                iteration.validate_export_match(changed, self.export_pin, ["top"])
        check_slot.assert_not_called()

    def test_fresh_export_ignores_existing_checkpoint_and_publishes_only_valid_receipt(self):
        run_root = self.root / "run"
        run_root.mkdir()
        descriptor = self.export_pin
        def export_process(argv, **kwargs):
            self.assertIn("--slots", argv)
            self.assertEqual("top", argv[-1])
            self.write_json("run/p35/candidate-receipt.json", self.receipt)
            return Mock(returncode=0)
        with patch.object(iteration.subprocess, "run", side_effect=export_process) as process, \
                patch.object(iteration, "validate_export_match", return_value=self.receipt) as validate, \
                patch.object(iteration, "progress"):
            result = iteration.obtain_export(self.profile, ["top"], run_root, fresh=True)
        self.assertFalse(result["cacheHit"])
        self.assertNotEqual(descriptor["path"], result["receipt"]["path"])
        process.assert_called_once()
        validate.assert_called_once_with(self.profile, result["receipt"], ["top"])
        cache = self.root / "cache" / (iteration.export_key(self.profile, ["top"]) + ".json")
        self.assertEqual(result["receipt"], iteration.read_json(cache)["receipt"])

    def test_failed_export_cannot_publish_checkpoint(self):
        run_root = self.root / "run"
        run_root.mkdir()
        with patch.object(iteration.subprocess, "run", return_value=Mock(returncode=3)), \
                patch.object(iteration, "validate_export_match") as validate, \
                patch.object(iteration, "progress"):
            with self.assertRaisesRegex(RuntimeError, "P3.5 export failed"):
                iteration.obtain_export(self.profile, ["top"], run_root, fresh=True)
        validate.assert_not_called()
        self.assertFalse((self.root / "cache").exists())

    def test_stale_cached_receipt_is_a_miss_and_new_export_is_validated(self):
        run_root = self.root / "run"
        run_root.mkdir()
        def export_process(argv, **kwargs):
            self.write_json("run/p35/candidate-receipt.json", self.receipt)
            return Mock(returncode=0)
        with patch.object(iteration, "validate_export_match", side_effect=[ValueError("different source intake"), self.receipt]) as validate, \
                patch.object(iteration.subprocess, "run", side_effect=export_process) as process, \
                patch.object(iteration, "progress"):
            result = iteration.obtain_export(self.profile, ["top"], run_root, fresh=False)
        self.assertFalse(result["cacheHit"])
        self.assertEqual(2, validate.call_count)
        process.assert_called_once()

    def test_preflight_collects_independent_errors_without_running_build(self):
        profile = copy.deepcopy(self.profile)
        profile["schema"] = "wrong"
        profile["outputParent"] = str(self.root.parent / "outside")
        profile["pipelineTemplate"]["sha256"] = "0" * 64
        profile["baseReceipt"]["sha256"] = "0" * 64
        profile["export"]["intake"]["sha256"] = "0" * 64
        with patch.object(iteration, "validate_runtime_release", side_effect=ValueError("release mismatch")), \
                patch.object(iteration, "preflight_deployment", side_effect=ValueError("missing runtime")), \
                patch.object(iteration, "run_runtime_test") as build:
            result = iteration.collect_preflight(profile, ["top"])
        codes = {row["code"] for row in result["issues"]}
        self.assertTrue({"profileSchema", "outputParent", "pipelineTemplate", "baseReceipt", "intake", "release", "deployment"} <= codes)
        self.assertEqual("PREFLIGHT_FAILED", result["status"])
        build.assert_not_called()

    def test_preflight_failure_short_circuits_export_build_and_deployment(self):
        preflight = {"status": "PREFLIGHT_FAILED", "issues": [{"code": "one"}, {"code": "two"}]}
        with patch.object(iteration, "collect_preflight", return_value=preflight), \
                patch.object(iteration, "obtain_export") as export, \
                patch.object(iteration, "run_runtime_test") as build, \
                patch.object(iteration, "deploy_candidate") as deploy:
            result = iteration.run_iteration(self.profile_path, selected=["top"])
        self.assertEqual(preflight, result)
        export.assert_not_called()
        build.assert_not_called()
        deploy.assert_not_called()
        self.assertFalse((self.root / "runs").exists())

    def test_resume_failed_build_is_rejected_without_deployment(self):
        receipt_pin = self.write_json("failed-receipt.json", {"status": "FAIL_FAST_PIPELINE_NO_PUBLISH_NO_DEPLOY"})
        previous = {"profile": iteration.pin(self.profile_path), "build": {"receipt": receipt_pin, "zipmod": self.write_package()}}
        resume = Path(self.write_json("failed-result.json", previous)["path"])
        with patch.object(iteration, "collect_preflight", return_value={"issues": []}), \
                patch.object(iteration, "install_conflict_preflight", return_value={}), \
                patch.object(iteration, "obtain_export") as export, \
                patch.object(iteration, "run_runtime_test") as build, \
                patch.object(iteration, "deploy_candidate") as deploy, \
                patch.object(iteration, "progress"):
            result = iteration.run_iteration(self.profile_path, selected=["top"], resume=resume)
        self.assertEqual("FAILED_CANDIDATE_ITERATION", result["status"])
        self.assertIn("independently successful build", result["issues"][0]["message"])
        export.assert_not_called()
        build.assert_not_called()
        deploy.assert_not_called()

    def test_resume_successful_build_retries_only_deployment(self):
        receipt_pin = self.write_json("success-receipt.json", {"status": PASS_BUILD})
        built = {"receipt": receipt_pin, "zipmod": self.write_package()}
        previous = {"profile": iteration.pin(self.profile_path), "build": built}
        resume = Path(self.write_json("success-result.json", previous)["path"])
        with patch.object(iteration, "collect_preflight", return_value={"issues": []}), \
                patch.object(iteration, "install_conflict_preflight", return_value={}), \
                patch.object(iteration, "obtain_export") as export, \
                patch.object(iteration, "run_runtime_test") as build, \
                patch.object(iteration, "deploy_candidate", return_value={"status": "DISK_DEPLOYED_VISUAL_UNPROVEN", "deployed": True}) as deploy, \
                patch.object(iteration, "progress"):
            result = iteration.run_iteration(self.profile_path, selected=["top"], resume=resume)
        self.assertEqual("DISK_DEPLOYED_VISUAL_UNPROVEN", result["status"])
        self.assertTrue(result["deployed"])
        self.assertFalse(result["gameVisibleProven"])
        self.assertEqual(built, result["build"])
        export.assert_not_called()
        build.assert_not_called()
        deploy.assert_called_once()
        self.assertEqual(receipt_pin, deploy.call_args.args[1]["buildReceipt"])

    def test_full_build_keeps_explicit_ids_and_inherits_only_missing_ids(self):
        slots = [
            {"id": "top", "route": "CLOTHING", "maker": {"listId": 90202601}},
            {"id": "bot", "route": "CLOTHING", "maker": {}},
            {"id": "shoes", "route": "CLOTHING", "maker": {"listId": None}},
            {"id": "new_accessory", "route": "LOCAL_ROOT_ACCESSORY", "maker": {}},
        ]
        template = {"slots": slots, "execution": {}, "identity": {}, "paths": {}}
        self.profile["pipelineTemplate"] = self.write_json("id-template.json", template)
        self.profile["baseReceipt"] = self.write_json("id-base.json", {"identity": {
            "guid": "example.test", "increment": 1, "modName": "Example",
            "listIds": {"top": 1234567892, "bot": 1421770004, "shoes": 1234567893}}})
        self.profile_path = Path(self.write_json("id-profile.json", self.profile)["path"])
        built = {"receipt": self.write_json("id-build.json", {"status": PASS_BUILD}),
                 "zipmod": self.write_package()}
        with patch.object(iteration, "collect_preflight", return_value={"issues": []}), \
                patch.object(iteration, "obtain_export", return_value={"receipt": self.export_pin}), \
                patch.object(iteration, "adapt_candidate_job", return_value=copy.deepcopy(template)), \
                patch.object(iteration, "run_runtime_test", return_value={"build": built}), \
                patch.object(iteration, "progress"):
            result = iteration.run_iteration(self.profile_path, deploy=False)
        self.assertEqual("CANDIDATE_BUILT_NOT_DEPLOYED", result["status"], result.get("issues"))
        document = iteration.read_json(Path(result["pipelineJob"]["path"]))
        ids = {s["id"]: s["maker"].get("listId") for s in document["slots"]}
        self.assertEqual({"top": 90202601, "bot": 1421770004,
                          "shoes": 1234567893, "new_accessory": None}, ids)

    def _resume_with_skin_audit(self, audit_result, *, deploy=True):
        receipt_pin = self.write_json("skin-success-receipt.json", {"status": PASS_BUILD})
        built = {"receipt": receipt_pin, "zipmod": self.write_package()}
        previous = {"profile": iteration.pin(self.profile_path), "build": built}
        resume = Path(self.write_json("skin-success-result.json", previous)["path"])
        with patch.object(iteration, "collect_preflight", return_value={"issues": []}), \
                patch.object(iteration, "install_conflict_preflight", return_value={}), \
                patch.object(iteration, "deploy_candidate", return_value={"status": "DISK_DEPLOYED_VISUAL_UNPROVEN", "deployed": True}), \
                patch.object(iteration, "finish_skin_stage", return_value=audit_result) as audit, \
                patch.object(iteration, "finish_material_stage", return_value={"status": "NOT_CONFIGURED"}) as materials, \
                patch.object(iteration, "obtain_export") as export, \
                patch.object(iteration, "progress"):
            result = iteration.run_iteration(self.profile_path, selected=["top"], resume=resume, deploy=deploy)
        export.assert_not_called()
        return result, audit, materials

    def test_positive_null_skin_failure_blocks_materials_preserves_deployment_fact(self):
        result, audit, materials = self._resume_with_skin_audit({
            "status": "FAILED_RUNTIME_SKIN_BINDING", "positiveNullBoneIndices": [7]})
        self.assertEqual("FAILED_POST_SKIN_AUDIT", result["status"])
        self.assertTrue(result["deployed"])
        self.assertFalse(result["gameVisibleProven"])
        self.assertEqual([7], result["postSkinAudit"]["positiveNullBoneIndices"])
        materials.assert_not_called()
        audit.assert_called_once()

    def test_incomplete_skin_capture_is_not_success(self):
        result, _, materials = self._resume_with_skin_audit({"status": "INCOMPLETE_RUNTIME_SKIN_CAPTURE"})
        self.assertEqual("FAILED_POST_SKIN_AUDIT", result["status"])
        materials.assert_not_called()

    def test_passing_skin_does_not_promote_visual_acceptance(self):
        result, _, materials = self._resume_with_skin_audit({"status": "PASS_RUNTIME_SKIN_BINDING_V001"})
        self.assertEqual("DISK_DEPLOYED_VISUAL_UNPROVEN", result["status"])
        self.assertFalse(result["gameVisibleProven"])
        materials.assert_called_once()

    def test_no_deploy_defers_runtime_skin_check(self):
        result, audit, _ = self._resume_with_skin_audit({"status": "POST_SKIN_PENDING_RUNTIME_AUDIT"}, deploy=False)
        self.assertEqual("CANDIDATE_BUILT_NOT_DEPLOYED", result["status"])
        self.assertFalse(result["deployed"])
        self.assertTrue(audit.call_args.kwargs["defer"])

    def test_unknown_skin_result_is_not_silently_accepted(self):
        result, _, materials = self._resume_with_skin_audit({"status": "UNKNOWN"})
        self.assertEqual("FAILED_POST_SKIN_AUDIT", result["status"])
        materials.assert_not_called()


class CandidateBaseSchemaTests(unittest.TestCase):
    """Candidate slot reuse must preserve its candidate schema/boundary."""
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def save(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return iteration.pin(path)

    def document(self, *, candidate=True, production=False):
        package = self.root / "base.zipmod"
        package.write_bytes(b"mock valid pinned package")
        slots = [{"id": name, "maker": {"mainAB": f"chara/co_{name}/{name}.unity3d"}} for name in ("top", "bot")]
        base_job = {"schema": "kkchara.fast-runtime-candidate-job.v2" if candidate else contracts.JOB_SCHEMA, "slots": slots}
        job_pin = self.save("base-job.json", base_job)
        base = {"schema": "kkchara.p3-to-zipmod-fast-pipeline-receipt.v1", "status": PASS_BUILD,
                "identity": {"author": "author", "character": "character"},
                "runtimeTestCandidate": candidate, "productionAuthority": production,
                "package": iteration.pin(package), "job": job_pin,
                "sb3": {"exactMaterialMode": "FULL_EXACT_V003_R006_R007", "finalBundles": {
                    "bot": {"zipEntry": "abdata/chara/co_bot/bot.unity3d", "sha256": "A" * 64, "bytes": 3, "sidecars": []}}}}
        receipt_pin = self.save("base-receipt.json", base)
        return {"execution": {"operation": "BUILD", "exactMaterialMode": "FULL_EXACT_V003_R006_R007",
                    "slotSelection": {"mode": "CHANGED_ONLY_REUSE_RECEIPT_V001", "changedSlots": ["top"], "baseReceipt": receipt_pin}},
                "identity": {"author": "author", "character": "character"}, "slots": copy.deepcopy(slots)}

    def test_candidate_mode_accepts_candidate_base_and_propagates_mode(self):
        document = self.document()
        with patch.object(contracts, "_validate_slots") as validate:
            contracts._validate_slot_selection(document, candidate_mode=True)
        self.assertTrue(validate.call_args.kwargs["candidate_mode"])
        self.assertEqual(["bot"], document["_slotSelection"]["reusedSlots"])

    def test_production_mode_does_not_accept_candidate_base_schema(self):
        document = self.document()
        with patch.object(contracts, "_validate_slots") as validate:
            with self.assertRaisesRegex(ValueError, "wrong schema"):
                contracts._validate_slot_selection(document, candidate_mode=False)
        validate.assert_not_called()

    def test_candidate_mode_rejects_promoted_base(self):
        document = self.document(production=True)
        with patch.object(contracts, "_validate_slots") as validate:
            with self.assertRaisesRegex(ValueError, "non-production candidate base"):
                contracts._validate_slot_selection(document, candidate_mode=True)
        validate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
