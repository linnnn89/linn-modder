from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from release_identity_v010 import MANIFEST_PATH, verify_release_manifest


def _verify_release() -> dict:
    return verify_release_manifest(MANIFEST_PATH)


def _read_object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise RuntimeError(f"JSON root must be an object: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="Run immutable KKChara P4 clothing V010")
    parser.add_argument("action", choices=("validate", "prepare", "run", "validate-receipt"))
    parser.add_argument("--job", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--allow-existing-output-for-validation", action="store_true")
    args = parser.parse_args()

    _verify_release()
    tool_root = Path(__file__).resolve().parent
    if str(tool_root) not in sys.path:
        sys.path.insert(0, str(tool_root))
    from tutorial_clothing_v010 import (
        prepare_p4_job,
        run_p4_job,
        validate_p4_job_path,
        validate_p4_structure_authority_result,
    )

    if args.action == "validate-receipt":
        if args.receipt is None or args.job is not None:
            raise ValueError("validate-receipt requires --receipt and forbids --job")
        result = validate_p4_structure_authority_result(
            _read_object(args.receipt.resolve()),
            verify_files=True,
        )
    else:
        if args.job is None or args.receipt is not None:
            raise ValueError(f"{args.action} requires --job and forbids --receipt")
        job = args.job.resolve()
        if args.action == "validate":
            result = validate_p4_job_path(
                job,
                verify_files=True,
                require_output_absent=not args.allow_existing_output_for_validation,
            )
        elif args.action == "prepare":
            result = prepare_p4_job(job)
        else:
            result = run_p4_job(job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(str(result["status"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
