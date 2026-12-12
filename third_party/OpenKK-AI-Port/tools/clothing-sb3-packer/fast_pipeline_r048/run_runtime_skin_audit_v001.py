"""Audit explicitly selected current clothing bindings using read-only KKLive captures."""
import argparse
import json
from pathlib import Path

from fast_pipeline_v001.post_skin_stage_v001 import preflight_skin_stage, finish_skin_stage, PASS
from fast_pipeline_v001.runtime_test_v002 import validate_runtime_release
from fast_pipeline_v001.util import atomic_json_new, read_json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="A fresh audit output directory")
    parser.add_argument("--preflight", action="store_true", help="Validate configuration offline; send no runtime request")
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("--output already exists; select a new directory")
    release = validate_runtime_release()
    profile = read_json(args.profile)
    ready = preflight_skin_stage(profile)
    args.output.mkdir(parents=True, exist_ok=False)
    result = ready if args.preflight else finish_skin_stage(profile, None, args.output, explicit_runtime=True)
    result["release"] = release
    atomic_json_new(args.output / "result.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] in {PASS, "POST_SKIN_PREFLIGHT_READY", "NOT_CONFIGURED", "DISABLED_BY_PROFILE"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
