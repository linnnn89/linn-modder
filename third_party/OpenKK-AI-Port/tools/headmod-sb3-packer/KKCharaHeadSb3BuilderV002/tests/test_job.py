import copy
import json
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import head_builder as builder


class JobTests(unittest.TestCase):
    def setUp(self):
        self.job = json.loads((ROOT / "examples" / "exusiai.json").read_text(encoding="utf-8"))
        self.temp = tempfile.TemporaryDirectory(prefix="kk-head-job-tests-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)

    def load(self, job=None, **kwargs):
        filename = self.base / "job.json"
        filename.write_text(json.dumps(job or self.job), encoding="utf-8")
        return builder.load_job(filename, check_files=False, **kwargs)

    def test_relative_paths_and_plan_no_output(self):
        self.job["inputs"]["fbx"] = "input.fbx"
        self.job["output"]["directory"] = "output"
        job = self.load()
        self.assertEqual(job["inputs"]["fbx"], str(self.base / "input.fbx"))
        self.assertEqual(builder.plan(job)["status"], "PLANNED_NOT_EXECUTED")
        self.assertFalse((self.base / "output").exists())

    def test_declared_character_fields_are_configurable(self):
        face = self.job["backend"]["meshes"][0]
        face.update(source="AnotherFace", expectedChannels=81, morphGroups=["eyes", "mouth"], zeroChannels=[])
        self.job["backend"]["hit"]["source"] = "AnotherFace"
        self.job["backend"]["materialDefinitions"][0]["textures"]["_MainTex"] = "another_skin.png"
        self.assertEqual(self.load()["backend"]["meshes"][0]["expectedChannels"], 81)

    def test_reject_protected_node_deletion(self):
        for name in ["N_tonn_face", "cf_O_face", "p_cf_head_00"]:
            job = copy.deepcopy(self.job)
            job["backend"]["removeNodes"].append(name)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "protected"):
                self.load(job)

    def test_reject_unknown_material(self):
        self.job["backend"]["meshes"][0]["materials"][0]["target"] = "typo"
        with self.assertRaisesRegex(ValueError, "Unknown target material"):
            self.load()

    def test_reject_duplicate_material_id(self):
        self.job["backend"]["materialDefinitions"][1]["id"] = "skin"
        with self.assertRaisesRegex(ValueError, "duplicates"):
            self.load()

    def test_accept_eye_groups_on_distinct_companion_meshes(self):
        for mesh in self.job["backend"]["meshes"][2:]:
            mesh.update(morphGroups=["eye_face"], expectedChannels=24)
        result = self.load()
        self.assertEqual([m["expectedChannels"] for m in result["backend"]["meshes"]], [75, 17, 24, 24])

    def test_reject_duplicate_group_within_one_mesh(self):
        self.job["backend"]["meshes"][0]["morphGroups"] = ["eye_face", "eye_face"]
        with self.assertRaisesRegex(ValueError, "duplicates"):
            self.load()

    def test_reject_bundle_path_escape(self):
        self.job["output"]["bundleName"] = "../source.unity3d"
        with self.assertRaisesRegex(ValueError, "plain"):
            self.load()

    def test_reject_unimplemented_stage_flag(self):
        self.job["backend"]["deploy"] = True
        with self.assertRaisesRegex(ValueError, "unknown"):
            self.load()

    def test_existing_output_refused_before_any_process(self):
        job = self.load(output_override=str(self.base))
        with patch.object(builder, "run") as runner:
            with self.assertRaisesRegex(ValueError, "existing output"):
                builder.build(job)
            runner.assert_not_called()

    def test_missing_input_rejected_before_output(self):
        filename = self.base / "missing.json"
        filename.write_text(json.dumps(self.job), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Input missing"):
            builder.load_job(filename)


if __name__ == "__main__":
    unittest.main()
