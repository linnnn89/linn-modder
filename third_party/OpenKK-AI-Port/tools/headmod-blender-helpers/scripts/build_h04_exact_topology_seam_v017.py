"""Rebuild the H04 exact seam from clean v013 after v016 manual symmetry damage."""

import sys
from pathlib import Path

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import build_h04_exact_topology_seam_v016 as implementation

implementation.JOB_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-job.v17"
implementation.BUILD_REPORT_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-build-report.v17"


if __name__ == "__main__":
    implementation.main()
