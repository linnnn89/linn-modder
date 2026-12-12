from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


MODULE_PATH = Path(__file__).resolve().parents[1] / "tutorial_clothing.py"
SPEC = importlib.util.spec_from_file_location("tutorial_clothing_under_test", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load {MODULE_PATH}")
tutorial_clothing = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tutorial_clothing)


class StageOutputValidationTests(unittest.TestCase):
    MARKER = "PASS_P4_TUTORIAL_TEMPLATE_CLONE"

    def test_exact_marker_once_is_accepted(self) -> None:
        tutorial_clothing._validate_sb3_stage_output(f'"{self.MARKER}"\r\n', 0, self.MARKER)

    def test_old_false_pass_reproduction_is_rejected(self) -> None:
        output = "Wrong path\r\nPASS_FAKE_MARKER\r\n"
        with self.assertRaisesRegex(RuntimeError, "Wrong path"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_correct_marker_cannot_mask_fatal_output(self) -> None:
        output = f"Transform for bone[7] not found\r\n{self.MARKER}\r\n"
        with self.assertRaisesRegex(RuntimeError, "Transform for bone"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_unclassified_warning_is_rejected(self) -> None:
        output = f"Warning! unexpected template state\r\n{self.MARKER}\r\n"
        with self.assertRaisesRegex(RuntimeError, "Warning"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_nonzero_return_code_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "non-zero"):
            tutorial_clothing._validate_sb3_stage_output(self.MARKER, 1, self.MARKER)

    def test_duplicate_expected_marker_is_rejected(self) -> None:
        output = f"{self.MARKER}\r\n{self.MARKER}\r\n"
        with self.assertRaisesRegex(RuntimeError, "found 2"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_unexpected_pass_marker_is_rejected(self) -> None:
        output = f"{self.MARKER}\r\nPASS_FAKE_MARKER\r\n"
        with self.assertRaisesRegex(RuntimeError, "Unexpected PASS"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_zero_unresolved_count_is_accepted(self) -> None:
        output = f"unresolved=0\r\n{self.MARKER}\r\n"
        tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_nonzero_unresolved_count_is_rejected(self) -> None:
        output = f"unresolved=2\r\n{self.MARKER}\r\n"
        with self.assertRaisesRegex(RuntimeError, "unresolved=2"):
            tutorial_clothing._validate_sb3_stage_output(output, 0, self.MARKER)

    def test_run_script_rejects_fake_pass_and_preserves_log(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            executable = root / "SB3UtilityScript.exe"
            script = root / "01_clone_template.sb3.txt"
            log_dir = root / "logs"
            executable.write_bytes(b"")
            script.write_text("", encoding="utf-8")
            log_dir.mkdir()
            result = SimpleNamespace(returncode=0, stdout=b"Wrong path\r\nPASS_FAKE_MARKER\r\n")
            with patch.object(tutorial_clothing.subprocess, "run", return_value=result):
                with self.assertRaisesRegex(RuntimeError, "Wrong path"):
                    tutorial_clothing._run_script(executable, script, log_dir, self.MARKER)
            self.assertIn("PASS_FAKE_MARKER", (log_dir / "01_clone_template.sb3.log").read_text())


class StageInventoryTests(unittest.TestCase):
    def test_p4_marker_inventory_is_exact(self) -> None:
        self.assertEqual(
            set(tutorial_clothing.P4_STAGE_MARKERS),
            {
                "01_clone_template.sb3.txt",
                "02_structure_mesh_textures.sb3.txt",
                "03_fresh_reopen_texture_probe.sb3.txt",
                "04_fresh_reopen_materials.sb3.txt",
                "05_fresh_reopen_bind_submeshes.sb3.txt",
                "06_fresh_reopen_normals.sb3.txt",
                "07_fresh_reopen_p42_lifecycle.sb3.txt",
                "08_one_fresh_reopen_audit.sb3.txt",
            },
        )

    def test_p5_marker_inventory_is_exact(self) -> None:
        self.assertEqual(
            set(tutorial_clothing.P5_STAGE_MARKERS),
            {
                "01_build_implant_only.sb3.txt",
                "02_fresh_reopen_implant_audit.sb3.txt",
                "03_build_dynamic.sb3.txt",
                "04_one_fresh_reopen_final_audit.sb3.txt",
            },
        )

    def test_batch_runner_rejects_unknown_or_missing_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script_dir = root / "scripts"
            log_dir = root / "logs"
            script_dir.mkdir()
            log_dir.mkdir()
            (script_dir / "PASS_FAKE.sb3.txt").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "Unknown"):
                tutorial_clothing._run_scripts(
                    root / "SB3UtilityScript.exe",
                    script_dir,
                    log_dir,
                    {"01_expected.sb3.txt": "PASS_EXPECTED"},
                )


if __name__ == "__main__":
    unittest.main()
