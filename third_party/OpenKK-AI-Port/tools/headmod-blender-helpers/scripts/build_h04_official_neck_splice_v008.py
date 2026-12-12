"""Build H04 v008 with frontal target-occlusion cleanup of the official donor."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_h04_official_neck_splice_v005 as implementation


if __name__ == "__main__":
    implementation.SCHEMA = "kkchara.headmod.h04-official-neck-splice-job.v8"
    implementation.main()
