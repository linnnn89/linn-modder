from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from fast_pipeline_v001.candidate_diagnostics_v001 import replay_candidate_evidence
from fast_pipeline_v001.sb3_plan_v001 import TERMINAL_MARKER, _consolidate_p4, validate_sb3_log


class CandidateDiagnosticsTests(unittest.TestCase):
    def _scripts(self, root: Path, report: str) -> dict[str, str]:
        bundle = json.dumps(str(root / "final.unity3d"))
        report_path = json.dumps(str(root / "reports" / report))
        return {
            "01_build.sb3.txt": f"DoAudit(reportTsv={report_path})\neditor.SaveUnity3d(path={bundle})",
            "08_audit.sb3.txt": f"parser=OpenUnity3d(path={bundle})",
        }

    def test_unknown_report_fails_during_script_generation_before_process_launch(self) -> None:
        with tempfile.TemporaryDirectory() as raw, patch("fast_pipeline_v001.sb3_plan_v001.run_process_bounded") as process:
            root = Path(raw)
            with self.assertRaisesRegex(RuntimeError, "registration failed before execution"):
                _consolidate_p4(scripts=self._scripts(root, "p4_new_unregistered.tsv"), output_root=root, slot_ordinal=1)
            process.assert_not_called()

    def test_candidate_normal_repair_report_is_registered_without_needing_output(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            _, _, reports = _consolidate_p4(
                scripts=self._scripts(root, "p4_candidate_zero_normal_repair_00.tsv"), output_root=root, slot_ordinal=1,
            )
            self.assertEqual([root / "reports" / "p4_candidate_zero_normal_repair_00.tsv"], reports)
            self.assertFalse(reports[0].exists())

    def _evidence(self, root: Path) -> None:
        (root / "sb3").mkdir()
        (root / "logs").mkdir()
        (root / "sb3" / "resident-fast-pipeline-v001.sb3.txt").write_text("", encoding="utf-8")
        (root / "logs" / "resident-sb3-v001.log").write_text(TERMINAL_MARKER + "\n", encoding="utf-8")
        (root / "logs" / "unity-batch-v001.log").write_text("PASS_FAST_PIPELINE_UNITY_BATCH_V001\n", encoding="utf-8")

    def test_replay_collects_multiple_log_errors_and_report_failures_in_one_pass(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._evidence(root)
            sb3 = root / "logs" / "resident-sb3-v001.log"
            sb3.write_text("Warning! bad first\nError: bad second\n" + TERMINAL_MARKER + "\n", encoding="utf-8")
            unity = root / "logs" / "unity-batch-v001.log"
            unity.write_text("warning: bad third\nAssertion failed: bad fourth\nPASS_FAST_PIPELINE_UNITY_BATCH_V001\n", encoding="utf-8")
            report = root / "p4" / "top" / "reports" / "p4_candidate_zero_normal_repair_00.tsv"
            report.parent.mkdir(parents=True)
            report.write_text("status=FAIL_NORMAL_REPAIR\n", encoding="utf-8")
            original = sb3.read_bytes()
            result = replay_candidate_evidence(root, sb3_returncode=0)
            messages = [row["message"] for row in result["issues"]]
            for expected in ("Warning! bad first", "Error: bad second", "warning: bad third", "Assertion failed: bad fourth"):
                self.assertIn(expected, messages)
            self.assertEqual(5, result["compactSummary"]["issueCount"])
            self.assertEqual(original, sb3.read_bytes())
            self.assertFalse(result["packageReusable"])
            self.assertFalse(result["published"])

    def test_replay_finds_missing_registered_reports_using_retained_script_paths(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._evidence(root)
            source = r"E:\removed-scratch\p4\top\reports\p4_candidate_zero_normal_repair_00.tsv"
            (root / "sb3" / "resident-fast-pipeline-v001.sb3.txt").write_text(
                "Audit(reportTsv=" + json.dumps(source) + ")", encoding="utf-8",
            )
            result = replay_candidate_evidence(root)
            self.assertEqual(["REPORT_MISSING"], [row["code"] for row in result["issues"]])
            self.assertEqual(str(root / "p4" / "top" / "reports" / "p4_candidate_zero_normal_repair_00.tsv"), result["issues"][0]["path"])

    def test_clothing_axis_warning_stays_count_bounded(self) -> None:
        warning = "Warning! Mesh M_Body has a non-Identity transformation!"
        self.assertEqual(1, validate_sb3_log(warning + "\n" + TERMINAL_MARKER, 0, Counter({warning: 1}))["nonIdentityWarningCount"])
        with self.assertRaisesRegex(RuntimeError, "not closed"):
            validate_sb3_log(warning + "\n" + TERMINAL_MARKER, 0, Counter())
        with self.assertRaisesRegex(RuntimeError, "not closed"):
            validate_sb3_log(warning + "\n" + warning + "\n" + TERMINAL_MARKER, 0, Counter({warning: 1}))

    def test_finalized_copy_is_checked_by_its_terminal_report(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._evidence(root)
            copy_path = r"E:\scratch\reports\exact\top\000-000-copy.tsv"
            final_path = r"E:\scratch\reports\exact\top\000-000-copy-finalize.tsv"
            script = "CopyExactMaterialPathIdsLikeTutorialPasteV002(reportPath=" + json.dumps(copy_path) + ")\n"
            script += "FinalizeExactMaterialCopyEvidenceV003(primitiveReportPath=" + json.dumps(copy_path) + ", reportPath=" + json.dumps(final_path) + ")\n"
            (root / "sb3" / "resident-fast-pipeline-v001.sb3.txt").write_text(script, encoding="utf-8")
            final = root / "reports" / "exact" / "top" / "000-000-copy-finalize.tsv"
            final.parent.mkdir(parents=True)
            final.write_text("status=PASS_KKLIVE_EXACT_MATERIAL_COPY_V003\n", encoding="utf-8")
            result = replay_candidate_evidence(root)
            self.assertEqual([], result["issues"])
            self.assertEqual(1, result["compactSummary"]["reportCount"])

    def test_legacy_failure_capture_reports_evidence_gap_once(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self._evidence(root)
            (root / "failure-diagnostics-manifest-v001.json").write_text("{}", encoding="utf-8")
            source = r"E:\removed-scratch\p4\top\reports\p4_candidate_zero_normal_repair_00.tsv"
            (root / "sb3" / "resident-fast-pipeline-v001.sb3.txt").write_text(
                "Audit(reportTsv=" + json.dumps(source) + ")", encoding="utf-8",
            )
            result = replay_candidate_evidence(root)
            self.assertEqual(["P4_REPORTS_NOT_RETAINED"], [row["code"] for row in result["issues"]])
            self.assertEqual("UNAVAILABLE", result["checks"][0]["status"])


if __name__ == "__main__":
    unittest.main()
