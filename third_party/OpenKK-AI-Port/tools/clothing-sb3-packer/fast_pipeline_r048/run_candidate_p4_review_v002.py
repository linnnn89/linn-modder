"""Build one source-pinned clothing unity3d for inspection without deployment."""
import argparse
import json
import sys
from pathlib import Path
from fast_pipeline_v001.candidate_p4_review_v002 import build_review


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pipeline-job", type=Path, required=True)
    parser.add_argument("--slot", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--half-weight-policy", choices=["REUSE_NORMAL_VERTEX_MAP", "EXPLICIT_INDEPENDENT_HALF"])
    args = parser.parse_args()
    result = build_review(args.pipeline_job, args.slot, args.output, half_weight_policy=args.half_weight_policy)
    print(json.dumps({k: result[k] for k in ("status", "bundle", "halfWeightPolicy", "stageSeconds", "totalSeconds", "resultPath", "error") if k in result}, ensure_ascii=False, indent=2))
    if result["status"].startswith("FAILED"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
