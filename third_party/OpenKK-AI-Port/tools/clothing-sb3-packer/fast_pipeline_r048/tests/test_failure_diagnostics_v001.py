from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fast_pipeline_v001.orchestrator import _retain_failure_diagnostics
from fast_pipeline_v001.util import sha256_file


class FailureDiagnosticRetentionTests(unittest.TestCase):
    def test_retains_textual_runtime_closure_without_copying_bundles(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            temp_root = root / "work"
            (temp_root / "logs").mkdir(parents=True)
            (temp_root / "reports" / "slot").mkdir(parents=True)
            (temp_root / "final-bundles").mkdir(parents=True)
            (temp_root / "logs" / "resident-sb3-v001.log").write_text("specific failure\n", encoding="utf-8")
            (temp_root / "reports" / "slot" / "audit.tsv").write_text("FAIL\n", encoding="utf-8")
            (temp_root / "resident-fast-pipeline-v001.sb3.txt").write_text("bad()\n", encoding="utf-8")
            (temp_root / "final-bundles" / "large.unity3d").write_bytes(b"bundle")
            failure_path = root / "failure.json"

            result = _retain_failure_diagnostics(temp_root, failure_path)

            self.assertIsNotNone(result)
            evidence = failure_path.with_suffix(".evidence")
            manifest_path = evidence / "failure-diagnostics-manifest-v001.json"
            self.assertEqual(result["manifest"]["sha256"], sha256_file(manifest_path))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            paths = {row["path"] for row in manifest["files"]}
            self.assertIn("logs/resident-sb3-v001.log", paths)
            self.assertIn("reports/slot/audit.tsv", paths)
            self.assertIn("sb3/resident-fast-pipeline-v001.sb3.txt", paths)
            self.assertFalse(any(path.endswith(".unity3d") for path in paths))

    def test_no_temp_root_produces_no_public_diagnostic_directory(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            failure_path = Path(raw) / "failure.json"
            self.assertIsNone(_retain_failure_diagnostics(None, failure_path))
            self.assertFalse(failure_path.with_suffix(".evidence").exists())


if __name__ == "__main__":
    unittest.main()
