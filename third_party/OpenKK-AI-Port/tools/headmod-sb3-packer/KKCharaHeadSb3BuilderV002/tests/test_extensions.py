import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import head_extensions as extensions

ARTIFACTS = ROOT.parents[1] / "artifacts" / "exusiai-new-covenant-koikatu-port" / "30-headmod-video-standard-v001"


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kk-head-extensions-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.job = {"schema": "kkchara.head.material-patch.v1", "sourceBundle": "source.unity3d",
                    "outputDirectory": "result", "outputBundleName": "head.unity3d", "sb3Root": "sb3",
                    "faceTexture": "face.png", "specialTexture": "special.png", "detailMaskTexture": "dm.png"}

    def load(self, stage="materials", job=None, **kwargs):
        source = self.base / "config.json"
        source.write_text(json.dumps(self.job if job is None else job), encoding="utf-8")
        return extensions.load_extension_job(stage, source, check_files=False, **kwargs)

    def binding_job(self):
        return {"schema": "kkchara.head-bindings-patch.v1", "sourceBundle": "source.unity3d",
                "outputDirectory": "bindings", "outputBundleName": "head.unity3d", "mainRoot": "AnotherHead",
                "foregroundEyes": ["AnotherEye"], "controllers": [
                    {"name": ctrl, "patternCount": 1, "targets": [
                        {"gameObject": "AnotherTarget", "mode": "mapped", "patterns": [{"close": "group.closed", "open": "group.open"}]}]}
                    for ctrl in ["EyebrowCtrl", "EyesCtrl", "MouthCtrl"]]}

    def test_relative_paths_and_plan_no_process_or_output(self):
        job = self.load()
        self.assertEqual(job["faceTexture"], str(self.base / "face.png"))
        self.assertEqual(job["sb3Root"], str(self.base / "sb3"))
        with patch.object(extensions, "run_native") as runner:
            self.assertEqual(extensions.plan_extension("materials", job)["status"], "PLANNED_NOT_EXECUTED")
            runner.assert_not_called()
        self.assertFalse((self.base / "result").exists())

    def test_output_override_is_relative_to_cwd(self):
        job = self.load(output_override="head-stage-output")
        self.assertEqual(job["outputDirectory"], str(Path.cwd() / "head-stage-output"))

    def test_real_material_manifest_loads_without_writing(self):
        path = ARTIFACTS / "H16-sb3-texture-detailmask-v001" / "material-manifest-v003.json"
        if not path.is_file():
            self.skipTest("Accepted H16 case is not installed")
        job = extensions.load_extension_job("materials", path, str(self.base / "real-materials"))
        self.assertEqual(extensions.plan_extension("materials", job)["textures"]["faceTexture"], job["faceTexture"])
        self.assertFalse(Path(job["outputDirectory"]).exists())

    def test_real_binding_recipe_uses_named_channels_and_noop_modes(self):
        path = ARTIFACTS / "H17-sb3-bindings-v001" / "bindings-recipe-v001.json"
        if not path.is_file():
            self.skipTest("Accepted H17 case is not installed")
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        raw.update(outputDirectory="bindings", outputBundleName="head.unity3d")
        job = self.load("bindings", raw)
        self.assertEqual([c["patternCount"] for c in job["controllers"]], [17, 28, 43])
        self.assertEqual(sum(t["mode"] == "disabled" for c in job["controllers"] for t in c["targets"]), 7)
        self.assertFalse(Path(job["outputDirectory"]).exists())

    def test_schema_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "schema"):
            self.load("bindings")

    def test_binding_counts_names_and_foreground_are_configurable(self):
        job = self.load("bindings", self.binding_job())
        self.assertEqual(job["foregroundEyes"], ["AnotherEye"])
        self.assertEqual([c["patternCount"] for c in job["controllers"]], [1, 1, 1])

    def test_binding_short_table_and_conflicting_disabled_table_rejected(self):
        for mode in ["mapped", "disabled"]:
            job = self.binding_job()
            target = job["controllers"][0]["targets"][0]
            target["mode"] = mode
            if mode == "mapped":
                target["patterns"] = []
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "patterns"):
                self.load("bindings", job)

    def test_explicit_null_disables_one_endpoint_but_missing_endpoint_is_rejected(self):
        job = self.binding_job()
        row = job['controllers'][0]['targets'][0]['patterns'][0]
        row['close'] = None
        self.assertIsNone(self.load('bindings', job)['controllers'][0]['targets'][0]['patterns'][0]['close'])
        del row['close']
        with self.assertRaisesRegex(ValueError, 'Missing close'):
            self.load('bindings', job)

    def test_bundle_escape_and_non_png_rejected(self):
        for field, value in [("outputBundleName", "../bad.unity3d"), ("faceTexture", "face.jpg")]:
            job = copy.deepcopy(self.job)
            job[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load(job=job)

    def test_missing_input_rejected_before_process(self):
        source = self.base / "missing.json"
        source.write_text(json.dumps(self.job), encoding="utf-8")
        with patch.object(extensions, "run_native") as runner, self.assertRaisesRegex(ValueError, "Input missing"):
            extensions.load_extension_job("materials", source)
        runner.assert_not_called()

    def test_existing_output_rejected_before_process(self):
        job = self.load(output_override=str(self.base))
        with patch.object(extensions, "run_native") as runner, self.assertRaisesRegex(ValueError, "existing output"):
            extensions.build_extension("materials", job)
        runner.assert_not_called()

    def fake_native(self, stage, job, *, bad_report=None, missing_report=None, exit_code=0):
        def invoke(command):
            output = Path(job["outputDirectory"])
            output.mkdir()
            bundle = extensions.bundle_path(job)
            bundle.parent.mkdir()
            bundle.write_bytes(b"test bundle")
            for filename, status in extensions.STAGES[stage]["reports"].items():
                if filename == missing_report:
                    continue
                report = {"status": "FAILED" if filename == bad_report else status, "bundle": str(bundle)}
                (output / filename).write_text(json.dumps(report), encoding="utf-8")
            self.assertIn("-Manifest" if stage == "materials" else "-Recipe", command)
            return subprocess.CompletedProcess(command, exit_code, b"native test output")
        return invoke

    def test_success_requires_all_native_status_reports(self):
        job = self.load()
        with patch.object(extensions, "run_native", side_effect=self.fake_native("materials", job)):
            result = extensions.build_extension("materials", job)
        self.assertEqual(result["status"], "READY_FOR_SB3_MATERIAL_REVIEW")
        self.assertTrue((Path(job["outputDirectory"]) / "build-result.json").is_file())

    def test_bindings_success_requires_fresh_inspection(self):
        job = self.load("bindings", self.binding_job())
        with patch.object(extensions, "run_native", side_effect=self.fake_native("bindings", job, missing_report="reopened-inspection.json")):
            with self.assertRaisesRegex(ValueError, "report missing"):
                extensions.build_extension("bindings", job)

    def test_exit_zero_with_failed_audit_is_not_success(self):
        job = self.load()
        with patch.object(extensions, "run_native", side_effect=self.fake_native("materials", job, bad_report="reopened-audit.json")):
            with self.assertRaisesRegex(ValueError, "did not pass"):
                extensions.build_extension("materials", job)
        self.assertFalse((Path(job["outputDirectory"]) / "build-result.json").exists())

    def test_exit_zero_with_missing_report_is_not_success(self):
        job = self.load()
        with patch.object(extensions, "run_native", side_effect=self.fake_native("materials", job, missing_report="patch-report.json")):
            with self.assertRaisesRegex(ValueError, "report missing"):
                extensions.build_extension("materials", job)

    def test_nonzero_exit_is_not_success_even_with_reports(self):
        job = self.load()
        with patch.object(extensions, "run_native", side_effect=self.fake_native("materials", job, exit_code=1)):
            with self.assertRaisesRegex(ValueError, "runner failed"):
                extensions.build_extension("materials", job)


if __name__ == "__main__":
    unittest.main()
