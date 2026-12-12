"""Thin stage adapters for the validated H16/H17 native runners."""
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_SB3 = ROOT.parent / "source" / "KoikatsuModdingTools" / "Tools" / "SB3UGS"
STAGES = {
    "materials": {
        "schema": "kkchara.head.material-patch.v1",
        "runner": ROOT.parent / "KKCharaHeadSb3TexturesV001" / "run_material_patch.ps1",
        "reports": {"patch-report.json": "PATCHED_HEAD_TEXTURES_V001", "reopened-audit.json": "PASS_HEAD_TEXTURES_V001",
                    "result.json": "READY_FOR_SB3_MATERIAL_REVIEW"},
    },
    "bindings": {
        "schema": "kkchara.head-bindings-patch.v1",
        "runner": ROOT.parent / "KKCharaHeadSb3BindingsV001" / "run_binding_patch.ps1",
        "reports": {"patch-report.json": "PATCHED_HEAD_BINDINGS_V001", "reopened-audit.json": "PASS_HEAD_BINDINGS_V001",
                    "reopened-inspection.json": "INSPECTED_HEAD_BINDINGS_V001", "result.json": "READY_FOR_SB3_BINDING_REVIEW"},
    },
}
TEXTURE_FIELDS = ("faceTexture", "specialTexture", "detailMaskTexture")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def absolute(value, base):
    require(isinstance(value, str) and value.strip(), "Path must be a nonempty string")
    require(not any(c in value for c in '\"\r\n'), "Unsupported character in path")
    p = Path(value)
    return str((p if p.is_absolute() else base / p).resolve())


def name(value, label):
    require(isinstance(value, str) and value.strip(), label + " must be a nonempty name")


def load_extension_job(stage, job_path, output_override=None, check_files=True):
    require(stage in STAGES, "Unsupported extension stage: " + str(stage))
    job_path = Path(job_path).resolve()
    job = json.loads(job_path.read_text(encoding="utf-8-sig"))
    require(isinstance(job, dict) and job.get("schema") == STAGES[stage]["schema"], "Wrong schema for " + stage)
    base = job_path.parent
    job["sourceBundle"] = absolute(job.get("sourceBundle"), base)
    job["outputDirectory"] = absolute(output_override, Path.cwd()) if output_override else absolute(job.get("outputDirectory"), base)
    job["sb3Root"] = absolute(job.get("sb3Root", str(DEFAULT_SB3)), base)
    bundle_name = job.get("outputBundleName")
    require(isinstance(bundle_name, str) and bundle_name.lower().endswith(".unity3d")
            and not any(c in bundle_name for c in '/\\:\"\r\n'), "outputBundleName must be a plain .unity3d filename")
    require(Path(job["sourceBundle"]) != bundle_path(job), "Cannot overwrite source bundle")
    inputs = [job["sourceBundle"], str(Path(job["sb3Root"]) / "SB3UtilityScript.exe"), str(STAGES[stage]["runner"])]
    if stage == "materials":
        for field in TEXTURE_FIELDS:
            job[field] = absolute(job.get(field), base)
            require(Path(job[field]).suffix.lower() == ".png", field + " requires PNG")
            inputs.append(job[field])
    else:
        name(job.get("mainRoot"), "mainRoot")
        foreground = job.get("foregroundEyes")
        require(isinstance(foreground, list) and foreground, "foregroundEyes must be a nonempty list")
        for value in foreground:
            name(value, "foregroundEyes entry")
        controllers = job.get("controllers")
        require(isinstance(controllers, list) and controllers, "controllers must be a nonempty list")
        controller_names = []
        for controller in controllers:
            require(isinstance(controller, dict), "controller must be an object")
            name(controller.get("name"), "controller name")
            controller_names.append(controller["name"])
            n = controller.get("patternCount")
            require(type(n) is int and n > 0, "patternCount must be a positive integer")
            targets = controller.get("targets")
            require(isinstance(targets, list) and targets, "targets must be a nonempty list")
            for target in targets:
                require(isinstance(target, dict), "target must be an object")
                name(target.get("gameObject"), "target gameObject")
                require(target.get("mode") in ("mapped", "preserve", "disabled"), "Unknown binding target mode")
                if target["mode"] == "mapped":
                    patterns = target.get("patterns")
                    require(isinstance(patterns, list) and len(patterns) == n, "Mapped patterns must match patternCount")
                    for row in patterns:
                        require(isinstance(row, dict), "pattern must be an object")
                        for side in ("close", "open"):
                            require(side in row, "Missing " + side + " channel; use explicit null for -1")
                            if row[side] is not None:
                                name(row[side], side + " channel")
                else:
                    require("patterns" not in target, "Preserve/disabled targets must not supply mapped patterns")
        require(len(set(controller_names)) == len(controller_names), "Duplicate controller name")
        require(set(controller_names) == {"EyebrowCtrl", "EyesCtrl", "MouthCtrl"}, "Expected eyebrow, eyes and mouth controllers")
    if check_files:
        for filename in inputs:
            require(Path(filename).is_file(), "Input missing: " + filename)
    return job


def bundle_path(job):
    return Path(job["outputDirectory"]) / "abdata" / job["outputBundleName"]


def plan_extension(stage, job):
    result = {"status": "PLANNED_NOT_EXECUTED", "stage": stage, "sourceBundle": job["sourceBundle"],
              "outputDirectory": job["outputDirectory"], "bundle": str(bundle_path(job)),
              "runner": str(STAGES[stage]["runner"]), "steps": ["native_patch_and_save", "native_fresh_reopen"],
              "acceptanceStop": STAGES[stage]["reports"]["result.json"]}
    if stage == "materials":
        result["textures"] = {field: job[field] for field in TEXTURE_FIELDS}
    else:
        result["foregroundEyes"] = job["foregroundEyes"]
        result["controllers"] = job["controllers"]
    return result


def run_native(command):
    options = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run([str(v) for v in command], **options)


def build_extension(stage, job):
    output = Path(job["outputDirectory"])
    require(not output.exists(), "Refusing existing output directory: " + str(output))
    runner = STAGES[stage]["runner"]
    # The native material runner owns output creation and refuses precreated directories.
    # It persists this resolved native JSON inside the output before patching.
    with tempfile.TemporaryDirectory(prefix="kk-head-" + stage + "-") as temporary:
        resolved = Path(temporary) / "resolved-input.json"
        resolved.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", runner]
        if stage == "materials":
            command += ["-Manifest", resolved]
        else:
            command += ["-Recipe", resolved, "-Output", bundle_path(job), "-ReportDir", output, "-Sb3Root", job["sb3Root"]]
        process = run_native(command)
        log = process.stdout.decode("mbcs" if os.name == "nt" else "utf-8", errors="replace")
        if output.is_dir():
            (output / "native-runner.log").write_text(log, encoding="utf-8")
        require(process.returncode == 0, "Native " + stage + " runner failed; " + (str(output / "native-runner.log") if output.is_dir() else log[-2000:]))
    reports = {}
    for filename, expected in STAGES[stage]["reports"].items():
        report_path = output / filename
        require(report_path.is_file(), "Native report missing: " + str(report_path))
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
        require(report.get("status") == expected, "Native report did not pass: " + filename + " (" + str(report.get("status")) + ")")
        reports[filename] = report
    bundle = bundle_path(job)
    require(bundle.is_file() and bundle.stat().st_size > 0, "Native runner did not save a nonempty bundle")
    require(Path(reports["result.json"].get("bundle", "")) == bundle, "Native result points to a different bundle")
    result = {"schema": "kkchara.head-sb3-result.v2", "stage": stage, "status": reports["result.json"]["status"],
              "bundle": str(bundle), "baseline": job["sourceBundle"], "audit": str(output / "reopened-audit.json"),
              "nativeResult": str(output / "result.json"), "nextAction": "User review before choosing another stage"}
    (output / "build-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
