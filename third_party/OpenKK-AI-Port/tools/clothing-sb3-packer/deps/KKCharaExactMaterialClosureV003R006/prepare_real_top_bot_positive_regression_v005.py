from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "prepare_real_top_bot_positive_regression_v001.py"
SPEC = importlib.util.spec_from_file_location("kkchara_r006_positive_preparer_v001", SOURCE)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load positive regression preparer: {SOURCE}")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
MODULE.REGRESSION = ROOT / "real-sb3-positive-regression-v005"
MODULE.ATTEMPT_TAG = "v005"


if __name__ == "__main__":
    raise SystemExit(MODULE.main())
