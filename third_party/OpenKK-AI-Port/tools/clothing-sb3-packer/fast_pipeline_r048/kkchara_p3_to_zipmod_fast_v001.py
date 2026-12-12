from __future__ import annotations

import argparse
import json
from pathlib import Path

from fast_pipeline_v001 import run_job


def main() -> int:
    parser = argparse.ArgumentParser(
        description="One public command: accepted P3/P3.5 to P4/P5/ExactMaterial/Sideloader zipmod."
    )
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args()
    result = run_job(args.job.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

