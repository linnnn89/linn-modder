"""Fresh-open audit for the clean H04 v017 repair rebuild."""

import sys
from pathlib import Path

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import audit_h04_exact_topology_seam_v016 as implementation

implementation.AUDIT_SCHEMA = "kkchara.headmod.h04-exact-topology-seam-fresh-open-audit.v17"


if __name__ == "__main__":
    implementation.main()
