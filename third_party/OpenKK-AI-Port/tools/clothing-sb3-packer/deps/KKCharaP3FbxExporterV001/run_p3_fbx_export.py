from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


TOOL_ROOT = Path(__file__).resolve().parent
EXPORTER = TOOL_ROOT / "export_p3_fbx.py"
CANONICAL_TOOLKIT_ROOT = Path(r"<OPENKK_ROOT>")
DEFAULT_BLENDER = Path(os.environ.get("BLENDER_EXE", "blender"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def append_transcript(path: Path, command: list[str], return_code: int, output: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("command=" + subprocess.list2cmdline(command) + "\n")
        handle.write(f"returnCode={return_code}\nrawOutputBegin\n{output}")
        if output and not output.endswith("\n"):
            handle.write("\n")
        handle.write("rawOutputEnd\n\n")


def run_checked(command: list[str], marker: str, transcript: Path | None) -> str:
    result = subprocess.run(
        command,
        cwd=str(CANONICAL_TOOLKIT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    output = result.stdout.decode("utf-8", errors="replace")
    if transcript is not None:
        append_transcript(transcript, command, result.returncode, output)
    require(result.returncode == 0, f"Blender command failed ({result.returncode}): {subprocess.list2cmdline(command)}\n{output}")
    require("Traceback (most recent call last)" not in output, f"Blender traceback: {output}")
    warnings = [line for line in output.splitlines() if re.search(r"\bwarning\b", line, re.IGNORECASE)]
    require(not warnings, "unclassified warning(s): " + " | ".join(warnings))
    markers = [line.strip() for line in output.splitlines() if line.strip().startswith("PASS_")]
    require(markers == [marker], f"exact marker mismatch: expected={[marker]} actual={markers}")
    return output


def blender_command(blender: Path, source: Path | None, job: Path, *args: str) -> list[str]:
    command = [str(blender), "--background"]
    command.append(str(source) if source is not None else "--factory-startup")
    command.extend(["--python", str(EXPORTER), "--", "--job", str(job), *args])
    return command


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the canonical P3-to-P4 FBX export and twice-fresh-import gate")
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--blender", type=Path, default=DEFAULT_BLENDER)
    args = parser.parse_args()

    require(EXPORTER.is_file(), f"exporter missing: {EXPORTER}")
    require(args.blender.is_file(), f"Blender missing: {args.blender}")
    require(args.job.is_file(), f"job missing: {args.job}")
    require(os.path.samefile(TOOL_ROOT.parents[1], CANONICAL_TOOLKIT_ROOT), "tool is not running from the canonical E-drive toolkit root")

    job_path = args.job.resolve()
    job = json.loads(job_path.read_text(encoding="utf-8-sig"))
    require(job.get("schema") == "kkchara.p3-fbx-export-job.v1", "unsupported job schema")
    source = Path(job["sourceBlend"]).resolve()
    output_root = Path(job["outputRoot"]).resolve()
    require(source.is_file(), f"source missing: {source}")
    require(not output_root.exists(), f"fail-if-exists: {output_root}")

    completed = []
    for slot in job["slots"]:
        slot_id = slot["id"]
        preflight = run_checked(
            blender_command(args.blender, source, job_path, "preflight", slot_id),
            "PASS_P3_EXPORT_READONLY_PREFLIGHT",
            None,
        )
        transcript = output_root / slot_id / "evidence" / "command-transcript.txt"
        run_checked(
            blender_command(args.blender, source, job_path, "export", slot_id),
            "PASS_P3_EXPORT_CREATED",
            transcript,
        )
        with transcript.open("a", encoding="utf-8") as handle:
            handle.write("readonlyPreflightRawOutputBegin\n" + preflight)
            if preflight and not preflight.endswith("\n"):
                handle.write("\n")
            handle.write("readonlyPreflightRawOutputEnd\n\n")
        for ordinal in (1, 2):
            run_checked(
                blender_command(args.blender, None, job_path, "audit", slot_id, str(ordinal)),
                "PASS_P3_EXPORT_FRESH_IMPORT",
                transcript,
            )
        run_checked(
            blender_command(args.blender, None, job_path, "verdict", slot_id),
            "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003",
            transcript,
        )
        verdict_path = output_root / slot_id / "evidence" / "stage-verdict.json"
        verdict = json.loads(verdict_path.read_text(encoding="utf-8-sig"))
        require(verdict.get("status") == "PASS_P3_TO_P4_DEPLOYMENT_FBX_HANDOFF_V003", f"slot verdict failed: {slot_id}")
        completed.append(
            {
                "slot": slot_id,
                "fbx": verdict["fbx"],
                "fbxSha256": verdict["fbxSha256"],
                "verdict": str(verdict_path),
            }
        )

    evidence = output_root / "batch-evidence"
    evidence.mkdir(exist_ok=False)
    report = {
        "schema": "kkchara.p3-p4-fbx-export-batch.v1",
        "status": "PASS_P3_TO_P4_DEPLOYMENT_FBX_BATCH_V003",
        "tool": {
            "root": str(TOOL_ROOT),
            "runner": str(Path(__file__).resolve()),
            "runnerSha256": sha256_file(Path(__file__).resolve()),
            "exporter": str(EXPORTER),
            "exporterSha256": sha256_file(EXPORTER),
        },
        "job": str(job_path),
        "jobSha256": sha256_file(job_path),
        "sourceBlend": str(source),
        "sourceSha256": sha256_file(source),
        "slotCount": len(completed),
        "slots": completed,
        "p4Allowed": True,
        "p5Allowed": False,
        "packageAllowed": False,
        "deployAllowed": False,
    }
    report_path = evidence / "batch-stage-verdict.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(report["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
