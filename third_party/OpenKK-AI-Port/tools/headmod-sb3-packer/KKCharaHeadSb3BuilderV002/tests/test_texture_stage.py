import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import head_builder
import texture_stage


class TextureStageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kk-head-texture-stage-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.job = {
            "character": "AnotherHead", "source": "atlas.png", "geometry": "geometry.json",
            "output_directory": "result", "lut_cmd": "color.cmd", "color_transform": "ps_to_kk",
            "uv_padding_pixels": 2, "accessory_rectangles_xy": [], "unused_fill_rgb": [220, 200, 180],
            "detail_blue_base": 180, "detail_blue_features": 254, "features": [],
            "special_cleanup_enabled": False,
        }

    def load(self, job=None, **kwargs):
        source = self.base / "recipe.json"
        source.write_text(json.dumps(self.job if job is None else job), encoding="utf-8")
        return texture_stage.load_job(source, **kwargs)

    def geometry_source(self):
        job = copy.deepcopy(self.job)
        del job["geometry"]
        job["geometrySource"] = {"blend": "head.blend", "blender": "tools/blender.exe",
                                 "objects": [{"name": "Face", "uvLayer": "map0"}, {"name": "mayuge", "uvLayer": "UVMap"}]}
        return job

    def test_paths_resolve_from_recipe_parent(self):
        job = self.load(check_files=False)
        for key in ["source", "geometry", "lut_cmd", "output_directory"]:
            self.assertEqual(job[key], str(self.base / self.job[key]))

    def test_geometry_source_paths_and_explicit_uv_are_preserved(self):
        raw = self.geometry_source()
        job = self.load(raw, check_files=False)
        self.assertEqual(job["geometrySource"]["blend"], str(self.base / "head.blend"))
        self.assertEqual(job["geometrySource"]["blender"], str(self.base / "tools" / "blender.exe"))
        self.assertEqual(job["geometrySource"]["objects"], raw["geometrySource"]["objects"])

    def test_output_override_resolves_from_cwd(self):
        job = self.load(check_files=False, output_override="texture-stage-output")
        self.assertEqual(job["output_directory"], str(Path.cwd() / "texture-stage-output"))

    def test_plan_does_not_create_output_or_start_process(self):
        job = self.load(check_files=False)
        with patch.object(texture_stage, "run") as runner:
            plan = texture_stage.plan(job)
            runner.assert_not_called()
        self.assertEqual(plan["status"], "PLANNED_NOT_EXECUTED")
        self.assertEqual(plan["stage"], "textures")
        self.assertFalse(plan["writesBlend"])
        self.assertFalse(Path(job["output_directory"]).exists())
        self.assertEqual([Path(p).name for p in plan["textures"]], ["AnotherHead_face.png", "AnotherHead_special.png", "AnotherHead_dm.png"])

    def test_existing_output_rejected_before_any_process(self):
        job = self.load(check_files=False, output_override=str(self.base))
        with patch.object(texture_stage, "run") as runner:
            with self.assertRaisesRegex(ValueError, "existing output"):
                texture_stage.build(job)
            runner.assert_not_called()

    def test_geometry_sources_are_mutually_exclusive_and_one_is_required(self):
        both = self.geometry_source()
        both["geometry"] = "geometry.json"
        neither = copy.deepcopy(self.job)
        del neither["geometry"]
        for raw in [both, neither]:
            with self.subTest(keys=list(raw)), self.assertRaisesRegex(ValueError, "exactly one"):
                self.load(raw, check_files=False)

    def test_geometry_source_requires_explicit_uv(self):
        for uv in [None, ""]:
            raw = self.geometry_source()
            if uv is None:
                del raw["geometrySource"]["objects"][0]["uvLayer"]
            else:
                raw["geometrySource"]["objects"][0]["uvLayer"] = uv
            with self.subTest(uv=uv), self.assertRaisesRegex(ValueError, "UV layers"):
                self.load(raw, check_files=False)

    def test_geometry_source_rejects_duplicate_or_missing_skin_object(self):
        duplicate = self.geometry_source()
        duplicate["geometrySource"]["objects"].append({"name": "Face", "uvLayer": "another_uv"})
        missing = self.geometry_source()
        missing["skin_objects"] = ["AbsentFace"]
        for raw in [duplicate, missing]:
            with self.subTest(objects=raw["geometrySource"]["objects"]), self.assertRaises(ValueError):
                self.load(raw, check_files=False)

    def test_color_none_requires_no_lut(self):
        raw = copy.deepcopy(self.job)
        raw["color_transform"] = "none"
        del raw["lut_cmd"]
        (self.base / "atlas.png").write_bytes(b"load only: no pixel processing")
        (self.base / "geometry.json").write_text("{}", encoding="utf-8")
        job = self.load(raw)
        self.assertNotIn("lut_cmd", job)
        self.assertEqual(texture_stage.plan(job)["colorTransform"], "none")
        self.assertFalse(Path(job["output_directory"]).exists())

    def test_character_cannot_escape_output_directory(self):
        for prefix in ["..", ".", "../outside", "..\\outside", "C:outside", "/absolute", "bad\nname"]:
            raw = copy.deepcopy(self.job)
            raw["character"] = prefix
            with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "prefix"):
                self.load(raw, check_files=False)

    def test_cli_textures_dispatches_expected_api(self):
        loaded = {"test": "sentinel"}
        with patch.object(sys, "argv", ["head_builder.py", "plan", "--stage", "textures", "--job", "recipe.json"]), \
                patch.object(texture_stage, "load_job", return_value=loaded) as loader, \
                patch.object(texture_stage, "plan", return_value={"status": "PLANNED_NOT_EXECUTED"}) as planner, \
                patch.object(texture_stage, "build") as builder, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(head_builder.main(), 0)
            loader.assert_called_once_with(Path("recipe.json"), None)
            planner.assert_called_once_with(loaded)
            builder.assert_not_called()

    def test_inpaint_empty_mask_returns_unchanged_independent_copy(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("Texture processor NumPy dependency is not installed")
        spec = importlib.util.spec_from_file_location("head_texture_processor_test", texture_stage.PREPARE)
        processor = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(processor)
        image = np.arange(4 * 4 * 4, dtype=np.uint8).reshape(4, 4, 4)
        original = image.copy()
        result, info = processor.inpaint(image, np.zeros((4, 4), dtype=bool))
        np.testing.assert_array_equal(result, original)
        np.testing.assert_array_equal(image, original)
        self.assertFalse(np.shares_memory(result, image))
        self.assertEqual(info, {"iterations": 0, "last_residual_8bit": 0.0, "bbox": None})


if __name__ == "__main__":
    unittest.main()
