"""Build H04 v011 with pre-snap marking, post-snap exclusion, and static Basis bake."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_h04_official_neck_splice_v005 as implementation


if __name__ == "__main__":
    implementation.SCHEMA = "kkchara.headmod.h04-official-neck-splice-job.v11"
    implementation.main()
