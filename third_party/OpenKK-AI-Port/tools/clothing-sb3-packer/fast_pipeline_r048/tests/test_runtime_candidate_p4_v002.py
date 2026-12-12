from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path


TOOL_ROOT = Path(__file__).resolve().parents[1]
if str(TOOL_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOL_ROOT))

from fast_pipeline_v001 import runtime_candidate_p4_v002 as candidate
from fast_pipeline_v001.sb3_plan_v001 import TERMINAL_MARKER, validate_sb3_log


class CandidateP4NormalCompatibilityTests(unittest.TestCase):
    def test_candidate_compatibility_plugin_is_builder_owned(self) -> None:
        self.assertEqual(
            TOOL_ROOT / "sb3_plugin" / "KKCharaCandidateMeshCompatibilityV001.dll",
            candidate.CANDIDATE_COMPAT_PLUGIN,
        )

    def test_adapter_injects_repair_between_normals_and_tangents(self) -> None:
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        calculate = source.index('if ".CalculateNormals(" in line:')
        repair = source.index("RepairZeroLengthNormalsV001", calculate)
        publish = source.index('scripts["06_fresh_reopen_normals.sb3.txt"]', repair)
        self.assertLess(calculate, repair)
        self.assertLess(repair, publish)

    def test_exact_clothing_axis_warning_is_allowed_but_unclosed_warning_fails(self) -> None:
        warning = (
            "Warning! Mesh M_Body has a non-Identity transformation! "
            "s=(X:1 Y:1 Z:1) r=(X:-90.00001 Y:0 Z:0) t=(X:0 Y:0 Z:0)"
        )
        result = validate_sb3_log(
            warning + "\n" + TERMINAL_MARKER + "\n", 0, Counter({warning: 1})
        )
        self.assertEqual({warning: 1}, result["classifiedWarningCounts"])
        self.assertEqual(1, result["nonIdentityWarningCount"])
        with self.assertRaisesRegex(RuntimeError, "not closed by an exact P4 clothing warning contract"):
            validate_sb3_log(warning + "\n" + TERMINAL_MARKER + "\n", 0, Counter())


if __name__ == "__main__":
    unittest.main()
