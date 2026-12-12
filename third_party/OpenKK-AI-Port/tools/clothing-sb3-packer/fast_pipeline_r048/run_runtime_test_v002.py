"""Supported experimental multi-project entry; never publishes formal READY or deploys."""
import argparse
import json
from pathlib import Path

from fast_pipeline_v001.runtime_test_v002 import run_runtime_test


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--preflight", action="store_true", help="Validate inputs without starting Blender/Unity/SB3 or building")
    args = parser.parse_args()
    print(json.dumps(run_runtime_test(args.request.resolve(), preflight_only=args.preflight), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
