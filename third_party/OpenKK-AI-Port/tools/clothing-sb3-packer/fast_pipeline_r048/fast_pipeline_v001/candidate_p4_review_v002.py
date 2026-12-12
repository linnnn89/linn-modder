"""Produce one new P4/ExactMaterial unity3d for user inspection, never deploy."""
from __future__ import annotations

import copy
import json
import shutil
import time
import uuid
from pathlib import Path

from .runtime_candidate_p4_v003 import prepare_document, make_scripts, fresh_audit_lines, descriptor, SKIN_PLUGIN
from .runtime_test_v002 import validate_runtime_release
from . import sb3_plan_v001 as sb3
from .util import atomic_json_new, read_json, require_file, run_process_bounded, sha256_file

ROOT = Path(__file__).resolve().parents[1]
TERMINAL = "PASS_CANDIDATE_P4_EXACT_SKIN_REVIEW_V002"


def build_review(pipeline_job: Path, slot_id: str, output: Path, *, half_weight_policy: str | None = None) -> dict:
    started = time.perf_counter()
    release = validate_runtime_release()
    job = read_json(pipeline_job)
    selected = [s for s in job["slots"] if s["id"] == slot_id]
    if len(selected) != 1:
        raise ValueError("Exactly one declared slot must be selected")
    slot = copy.deepcopy(selected[0])
    seed = slot["p4JobSeed"]
    p4 = read_json(require_file(Path(seed["path"]), sha256=seed["sha256"]))
    if p4.get("schema") != "kkchara.p4-runtime-candidate-job.v1":
        raise ValueError("The review entry consumes a P3.5 runtime candidate")
    output = output.resolve()
    if not output.is_relative_to(ROOT / "qualification"):
        raise ValueError("New review output must remain under tool qualification")
    output.mkdir(parents=True, exist_ok=False)
    work = ROOT / ".w" / ("rv-" + uuid.uuid4().hex[:8])
    work.mkdir(parents=True, exist_ok=False)
    result = {"schema": "kkchara.candidate-p4-review-result.v2", "status": "RUNNING",
              "slot": slot_id, "pipelineJob": descriptor(pipeline_job), "sourceSeed": seed,
              "release": release, "workRoot": str(work), "productionAuthority": False,
              "p4VisualAccepted": False, "deployed": False, "zipmodCreated": False, "stageSeconds": {}}
    try:
        phase = time.perf_counter()
        for item in p4["fbxInputs"]:
            source = require_file(Path(item["path"]), sha256=item["sha256"])
            target = work / "inputs" / item["id"] / "fbx" / source.name
            target.parent.mkdir(parents=True)
            shutil.copy2(source, target)
            texture_source = source.parent.parent / "textures"
            if texture_source.is_dir():
                shutil.copytree(texture_source, target.parent.parent / "textures")
            item["path"] = str(target)
        p4["outputRoot"] = str(work / "p4")
        p4["outputStem"] = f"candidate_{slot_id}_skin_fix_v002"
        if half_weight_policy is not None:
            p4["candidateAuthority"]["halfWeightPolicy"] = half_weight_policy
        for sub in ("automation", "reports", "logs", "abdata"):
            (Path(p4["outputRoot"]) / sub).mkdir(parents=True, exist_ok=True)
        p4 = prepare_document(p4, blender_exe=job["tools"]["blenderExe"])
        p4_job = output / "p4-review-job.json"
        atomic_json_new(p4_job, p4)
        result["p4Job"] = descriptor(p4_job)
        result["halfWeightPolicy"] = p4["candidateAuthority"]["halfWeightPolicy"]
        scripts = make_scripts(p4)
        for name, value in scripts.items():
            (Path(p4["outputRoot"]) / "automation" / name).write_text(value, encoding="utf-8")
        lines, raw_bundle, p4_reports = sb3._consolidate_p4(scripts=scripts, output_root=Path(p4["outputRoot"]), slot_ordinal=1)
        lines = sb3._inject_texture_indices(lines, p4, 1)
        exact = sb3._normalize_exact(slot, p4)
        # Native state inspection requires one root ChaClothesComponent. P4
        # has that component, but none of the future P5 Implant/DynamicBones.
        exact["monoBehaviourLoadWarningContract"] = sb3._exact_monobehaviour_warning_contract(
            {"copy": 0, "stage": 0, "bind": 1, "audit": 1}, slot_id=slot_id)
        final = output / "abdata" / "chara" / p4["slot"]["gameCategory"] / f"{slot_id}_SkinFix_v002.unity3d"
        final.parent.mkdir(parents=True, exist_ok=False)
        exact_lines, exact_reports = sb3._exact_lines(slot=slot, exact=exact, raw_bundle=raw_bundle,
            final_bundle=final, evidence=output / "exact-material", slot_ordinal=1, p4=p4)
        sb3.validate_stage_report_registrations(exact_reports, "ExactMaterial")
        source_plugins = (sb3.COPY_PLUGIN, sb3.APPEARANCE_PLUGIN, sb3.PROCESS_PLUGIN, sb3.TIMING_PLUGIN, sb3.EXACT_COMMIT_PLUGIN, SKIN_PLUGIN)
        prefix = ['LoadPlugin(PluginDirectory+"UnityPlugin.dll")'] + [f"LoadPlugin({sb3._q(p)})" for p in source_plugins]
        final_audit, final_reports = fresh_audit_lines(p4, "reviewFreshParser", output)
        lifecycle_report = output / "p42_lifecycle_fresh_final.tsv"
        final_reports.append(lifecycle_report)
        sb3.validate_stage_report_registrations(final_reports, "P4/P4.2")
        combined = sb3._dedupe_plugin_loads(prefix + lines + exact_lines +
            [f"reviewFreshParser=OpenUnity3d(path={sb3._q(final)})",
             "reviewFreshEditor=Unity3dEditor(parser=reviewFreshParser)",
             f"PreloadTutorialGameObjectClosureV002(sourceEditor=reviewFreshEditor, sourceComponentIndex={p4['slot']['targetRootComponentIndex']}, expectedRootName={sb3._q(p4['slot']['templateRootName'])})",
             f"AuditTutorialP42LifecycleByRootNameV002(parser=reviewFreshParser, rootName={sb3._q(p4['slot']['templateRootName'])}, planTsv={sb3._q(p4['lifecyclePlanTsv'])}, reportTsv={sb3._q(lifecycle_report)})", *final_audit,
             'DisposeSb3StreamOwnerV001(value=reviewFreshParser)', f"Log({sb3._q(TERMINAL)})"])
        script = work / "review.sb3.txt"
        script.write_text("\n".join(combined) + "\n", encoding="utf-8")
        result["script"] = descriptor(script)
        result["stageSeconds"]["prepare"] = time.perf_counter() - phase
        print(json.dumps({"event": "REVIEW_BUILD_BEGIN", "prepareSeconds": result["stageSeconds"]["prepare"]}), flush=True)
        phase = time.perf_counter()
        code, data = run_process_bounded([p4["sb3UtilityScriptExe"], str(script)], cwd=Path(p4["sb3UtilityScriptExe"]).parent, timeout_seconds=300)
        log_path = output / "review-sb3.log"
        log_path.write_bytes(data)
        log = data.decode("utf-8", errors="replace")
        result["stageSeconds"]["p4AndExact"] = time.perf_counter() - phase
        result["log"] = descriptor(log_path)
        allowed_warnings = sb3._expected_allowed_warnings({slot_id: p4})
        # Each additional final-file audit opens the selected virtual animator.
        allowed_warnings[f'Warning! Avatar computed for Transform "{p4["slot"]["templateRootName"]}".'] += len(final_audit) + 1
        result["logValidation"] = sb3.validate_sb3_log(log, code, allowed_warnings,
            expected_exact_monobehaviour_groups=[{"slot": "001", "uniquePathCount": 1, "occurrencesPerPath": 3}], terminal_marker=TERMINAL)
        phase = time.perf_counter()
        result["reports"] = [sb3._validate_stage_report(path, "P4/P4.2") for path in p4_reports + final_reports]
        result["exactReports"] = [sb3._validate_stage_report(path, "ExactMaterial") for path in exact_reports]
        result["bundle"] = descriptor(require_file(final))
        result["stateSemantics"] = p4["candidateAuthority"]["stateSemantics"]
        result["stageSeconds"]["validation"] = time.perf_counter() - phase
        result["status"] = "READY_FOR_USER_SB3_REVIEW_CORRECTED_STATE_AND_SKIN_V002"
    except Exception as exc:
        result.update(status="FAILED_CANDIDATE_P4_REVIEW_V002", error=str(exc))
    finally:
        result["totalSeconds"] = time.perf_counter() - started
        result["resultPath"] = str(output / "review-result.json")
        atomic_json_new(output / "review-result.json", result)
    return result
