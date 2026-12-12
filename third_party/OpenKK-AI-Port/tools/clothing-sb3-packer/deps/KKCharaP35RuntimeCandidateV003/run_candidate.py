from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from candidate_contract import read, require, sha256, validate_intake, validate_receipt, write_new

ROOT = Path(__file__).resolve().parent


def blender_command(executable, job_path):
    return [str(executable), "--background", "--factory-startup", "--disable-autoexec",
            "--python-exit-code", "1", "--python", str(ROOT / "blender_candidate.py"), "--", str(job_path)]


def main():
    parser = argparse.ArgumentParser(description="Export frozen P3 normal/half runtime candidates, without visual-acceptance promotion")
    parser.add_argument("--intake", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--authorize-runtime-test", action="store_true", required=True)
    parser.add_argument("--slots", nargs="+")
    parser.add_argument("--root-closure", type=Path, help="Explicit output-only ancestor completion; does not alter authored bones")
    args = parser.parse_args()
    start = time.perf_counter()
    intake = validate_intake(read(args.intake))
    output = args.output.resolve()
    require(args.output.is_absolute() and not output.exists(), f"new absolute output required: {output}")
    require(args.blender.is_file(), "Blender executable missing")
    if args.slots:
        require(set(args.slots) <= {s["id"] for s in intake["slots"]}, "unknown selected slot")
    output.mkdir(parents=True, exist_ok=False)
    job = {"schema": "kkchara.p35-runtime-candidate-job.v2",
           "intake": {"path": str(args.intake.resolve()), "sha256": sha256(args.intake)},
           "outputRoot": str(output), "selectedSlots": args.slots,
           "explicitRuntimeTestAuthorization": True,
           "p3FinalVisualAccepted": False, "productionAuthority": False,
           "pinnedSources": intake["sources"]}
    if args.root_closure:
        job["outputRootClosure"] = {"path": str(args.root_closure.resolve()), "sha256": sha256(args.root_closure)}
    job_path = output / "candidate-job.json"
    write_new(job_path, job)
    try:
        with (output / "blender.log").open("x", encoding="utf-8") as log:
            result = subprocess.run(blender_command(args.blender, job_path),
                                    stdout=log, stderr=subprocess.STDOUT, timeout=1800)
        require(result.returncode == 0, f"Blender candidate export failed ({result.returncode}); see {output / 'blender.log'}")
        receipt_path = output / "candidate-receipt.json"
        receipt = validate_receipt(receipt_path)
        result = {"status": receipt["status"], "receipt": str(receipt_path), "receiptSha256": sha256(receipt_path),
                  "wallSeconds": time.perf_counter() - start, "timings": receipt["timings"],
                  "p3FinalVisualAccepted": False, "deployed": False}
        write_new(output / "result.json", result)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as exc:
        write_new(output / "failure.json", {"status": "FAILED_P35_RUNTIME_CANDIDATE_V002", "error": str(exc),
                                           "wallSeconds": time.perf_counter() - start, "deployed": False})
        raise


if __name__ == "__main__":
    main()
