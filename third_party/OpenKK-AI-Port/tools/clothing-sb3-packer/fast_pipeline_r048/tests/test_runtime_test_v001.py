from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fast_pipeline_v001 import runtime_test_v001 as runtime
from fast_pipeline_v001.orchestrator import _run_build
from fast_pipeline_v001.util import atomic_json_new, sha256_file


class RuntimeCandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.request = {
            "schema": "kkchara.fast-pipeline.runtime-test-request.v1", "mode": runtime.MODE,
            "pipelineJob": {"path": str(self.root / "job.json"), "sha256": "A" * 64},
            "authorization": {"explicitUserInstruction": True, "sourceThreadId": "sakuraba-task",
                "purpose": "Six-slot game test", "knownVisualIssues": ["MMD intersections pending"],
                "p3FinalVisualAccepted": False},
        }
        self.document = {"execution": {"operation": "BUILD", "deploy": False},
            "identity": {"character": "Sakuraba Ema"},
            "slots": [{"id": str(i), "p3Authority": {"status": "ACCEPTED_P3_5"}} for i in range(6)]}

    def test_explicit_nonproduction_request_accepted(self):
        runtime.validate_request(self.request)

    def test_authorization_cannot_be_inferred_or_final_acceptance_forged(self):
        for field, value in (("explicitUserInstruction", False), ("p3FinalVisualAccepted", True), ("sourceThreadId", "")):
            request = copy.deepcopy(self.request)
            request["authorization"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                runtime.validate_request(request)

    def test_unknown_request_field_and_wrong_mode_refused(self):
        for request in ({**self.request, "deploy": True}, {**self.request, "mode": "STRICT_PRODUCTION"}):
            with self.assertRaises(ValueError):
                runtime.validate_request(request)

    def test_six_slot_new_project_does_not_need_exusiai_or_base_receipt(self):
        with mock.patch.object(runtime, "_validate_accepted_p3", return_value={"six": "real-technical-check"}) as checked:
            self.assertEqual(runtime.validate_candidate_job(self.document), {"six": "real-technical-check"})
            checked.assert_called_once_with(self.document)

    def test_no_deploy_qualify_or_noexact(self):
        for changes in ({"deploy": True}, {"operation": "QUALIFY"}, {"releaseQualification": True},
                        {"exactMaterialMode": "SKIP_USE_RAW_P5_V001"}):
            doc = copy.deepcopy(self.document)
            doc["execution"].update(changes)
            with self.assertRaises(ValueError):
                runtime.validate_candidate_job(doc)

    def test_missing_export_receipt_is_not_replaced_by_source_blend(self):
        self.document["slots"][0]["p3Authority"]["status"] = "REQUIRES_BATCH_EXPORT"
        with self.assertRaisesRegex(ValueError, "Export normal/half"):
            runtime.validate_candidate_job(self.document)

    def test_technical_failures_are_not_suppressed(self):
        with mock.patch.object(runtime, "_validate_accepted_p3", side_effect=ValueError("bad rig receipt")):
            with self.assertRaisesRegex(ValueError, "bad rig"):
                runtime.validate_candidate_job(self.document)

    def test_experimental_release_cannot_replace_formal_ready(self):
        manifest = self.root / "runtime-test-release-v001.json"
        with mock.patch.object(runtime, "MANIFEST", manifest), mock.patch.object(runtime, "runtime_release_files", return_value=[]):
            runtime.publish_experimental_manifest()
            self.assertEqual(runtime.validate_runtime_release()["status"], runtime.RELEASE_STATUS)
            self.assertFalse((self.root / "release-manifest-v001.json").exists())
            with self.assertRaises(FileExistsError):
                runtime.publish_experimental_manifest()
            with mock.patch.object(runtime, "runtime_release_files", return_value=[{"path": "changed"}]):
                with self.assertRaisesRegex(ValueError, "implementation changed"):
                    runtime.validate_runtime_release()

    def test_core_refuses_runtime_deployment_or_dual_release(self):
        authority = {"productionAuthority": False, "p3FinalVisualAccepted": False, "runtimeTestCandidate": True}
        with self.assertRaises(ValueError):
            _run_build({"execution": {"deploy": True}}, runtime_test_authority=authority)
        with self.assertRaises(ValueError):
            _run_build(self.document, release_authority={"formal": True}, runtime_test_authority=authority)

    def test_preflight_does_not_build_or_create_output(self):
        job = self.root / "job.json"
        atomic_json_new(job, self.document)
        self.request["pipelineJob"]["sha256"] = sha256_file(job)
        req = self.root / "request.json"
        atomic_json_new(req, self.request)
        doc = {**self.document, "_jobSha256": sha256_file(job), "paths": {"outputDirectory": str(self.root / "output")}}
        with mock.patch.object(runtime, "validate_runtime_release", return_value={"status": runtime.RELEASE_STATUS}), \
             mock.patch.object(runtime, "load_job", return_value=doc), \
             mock.patch.object(runtime, "_validate_accepted_p3", return_value={}), \
             mock.patch.object(runtime, "_run_build") as build:
            result = runtime.run_runtime_test(req, preflight_only=True)
            self.assertEqual(result["status"], "PASS_RUNTIME_TEST_INPUTS_READY_NOT_BUILT_V001")
            self.assertFalse(result["productionAuthority"])
            self.assertFalse((self.root / "output").exists())
            build.assert_not_called()


if __name__ == "__main__":
    unittest.main()
