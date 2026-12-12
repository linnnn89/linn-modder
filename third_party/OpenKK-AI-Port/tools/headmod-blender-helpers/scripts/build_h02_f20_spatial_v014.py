"""Versioned V014 entry point for the accepted-internally f20 parameter sweep result."""

from __future__ import annotations

import importlib.util
from pathlib import Path


path = Path(__file__).with_name("build_h02_f20_spatial_v013.py")
spec = importlib.util.spec_from_file_location("h02_f20_v014_base", path)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Unable to load V013 implementation: {path}")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

base.JOB_SCHEMA = "kkchara.headmod.h02-f20-spatial-job.v14"
base.REVISION = "F20_SABISI_ROOT_ANCHORED_LEVEL_TIP_V014"
base.STATUS = "CANDIDATE_H02_V014_F20_TRUE_RECIPE_LEVEL_TIP_READY_FOR_FORMAL_RENDER_NOT_USER_ACCEPTED_NOT_SB3_ACCEPTED"


if __name__ == "__main__":
    base.main()
