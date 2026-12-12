"""One candidate profile: preflight, export checkpoint, recipe, build, deployment.

Model-specific choices are JSON data. Only successful independently validated
P3.5 exports are cached; a failed build is never promoted by diagnostic replay.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .candidate_recipe_v001 import adapt_candidate_job, collect_recipe_issues
from .candidate_deploy_v001 import preflight_deployment, deploy_candidate, _built_package
from .contracts import load_job
from .hot_deploy_v001 import sync_index
from .post_skin_stage_v001 import preflight_skin_stage, finish_skin_stage
from .runtime_candidate_p35_v002 import load_candidate, candidate_row
from .runtime_test_v002 import run_runtime_test, validate_runtime_release
from .util import atomic_json_new, read_json, require_file, sha256_file
from zipmod_index import ZipmodIndex

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "kkchara.candidate-iteration-profile.v1"
P35_PRODUCER_ROOTS = (
    Path("tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV001"),
    Path("tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV002"),
)
MATERIAL_STAGE_PATH = Path(__file__).resolve().parents[2] / "KKCharaMainTextureReplayV001" / "pipeline_stage_v002.py"
_material_stage_module = None


def _material_stage():
    """Load only the fixed companion stage; profiles never select executable code."""
    global _material_stage_module
    if _material_stage_module is None:
        spec = importlib.util.spec_from_file_location("kkchara_fixed_material_pipeline_stage_v002", MATERIAL_STAGE_PATH)
        if spec is None or spec.loader is None:
            raise ImportError("Fixed main-texture pipeline stage is unavailable")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(spec.name, None)
            raise
        _material_stage_module = module
    return _material_stage_module


def _unconfigured_material() -> dict:
    return {"status": "NOT_CONFIGURED", "seconds": 0.0}


def preflight_material_stage(profile: dict) -> dict:
    return (_unconfigured_material() if "postMaterial" not in profile else
            _material_stage().preflight_material_stage(profile))


def prepare_material_stage(profile: dict, run_root: Path) -> dict:
    return (_unconfigured_material() if "postMaterial" not in profile else
            _material_stage().prepare_material_stage(profile, run_root))


def finish_material_stage(profile: dict, prepared: dict, deployment: dict | None,
                          run_root: Path, *, explicit_runtime: bool = False, defer: bool = False) -> dict:
    return (_unconfigured_material() if "postMaterial" not in profile else
            _material_stage().finish_material_stage(profile, prepared, deployment, run_root,
                                                     explicit_runtime=explicit_runtime, defer=defer))


def pin(path: Path) -> dict:
    path = path.resolve()
    return {"path": str(path), "sha256": sha256_file(path)}


def pinned(row: dict) -> Path:
    return require_file(Path(row["path"]), sha256=row["sha256"])


def _producer_root(profile: dict) -> Path:
    """Select one of two fixed producers, never executable code supplied by a profile."""
    tool = profile.get("export", {}).get("tool", {})
    if not isinstance(tool, dict):
        raise ValueError("Export tool pins must be an object")
    if "runner" not in tool:
        return P35_PRODUCER_ROOTS[0]
    runner = tool["runner"]
    raw = runner.get("path") if isinstance(runner, dict) else None
    if not isinstance(raw, str) or not raw or not Path(raw).is_absolute():
        raise ValueError("P3.5 runner must identify a fixed absolute V001/V002 producer")
    for root in P35_PRODUCER_ROOTS:
        if Path(raw).resolve() == (root / "run_candidate.py").resolve():
            return root
    raise ValueError("Unsupported P3.5 producer; only fixed V001/V002 run_candidate.py paths are allowed")


def preflight_intake(profile: dict, intake: dict) -> bool:
    """Validate offline with the selected producer's isolated, fixed contract module."""
    root = _producer_root(profile)
    tool = profile.get("export", {}).get("tool", {})
    for descriptor in tool.values():
        pinned(descriptor)
    contract_path = require_file(root / "candidate_contract.py")
    if "contract" in tool and pinned(tool["contract"]).resolve() != contract_path.resolve():
        raise ValueError("Pinned P3.5 contract does not belong to the selected producer")
    version = P35_PRODUCER_ROOTS.index(root) + 1
    spec = importlib.util.spec_from_file_location(
        f"kkchara_fixed_p35_candidate_contract_v{version:03d}", contract_path)
    if spec is None or spec.loader is None:
        raise ImportError("Selected fixed P3.5 contract is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return bool(module.validate_intake(intake, verify_files=False))


def issue(stage: str, code: str, error) -> dict:
    return {"stage": stage, "code": code, "message": str(error)}


def contained(raw: str) -> Path:
    path = Path(raw)
    if not path.is_absolute() or not path.resolve().is_relative_to(ROOT):
        raise ValueError("Candidate working/cache output must be inside the tool root")
    return path.resolve()


def progress(stage: str, **data) -> None:
    print(json.dumps({"event": stage, **data}, ensure_ascii=False), flush=True)


def register_profile(result_path: Path, target: Path, deployment: dict, *, post_material: dict | None = None) -> dict:
    """Register a proven model recipe once; never derive acceptance from filenames."""
    target = target.resolve()
    result = read_json(result_path)
    built = result.get("build", result)
    if built.get("status") != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001":
        raise ValueError("Profile registration requires a successful builder result")
    base_pin = built["receipt"]
    base = read_json(pinned(base_pin))
    job = read_json(pinned(base["job"]))
    if job.get("schema") != "kkchara.fast-runtime-candidate-job.v2":
        raise ValueError("This profile entry requires a runtime-candidate job")
    receipts = {json.dumps(s["p3Authority"]["receipt"], sort_keys=True) for s in job["slots"]}
    if len(receipts) != 1:
        raise ValueError("Register the initial full candidate; later partial runs use --base-result")
    candidate_pin = json.loads(next(iter(receipts)))
    candidate = load_candidate(candidate_pin)
    deployed = copy.deepcopy(deployment)
    if deployed.get("expectedGuid") not in (None, base["identity"]["guid"]):
        raise ValueError("Deployment GUID differs from base receipt")
    deployed["expectedGuid"] = base["identity"]["guid"]
    profile = {
        "schema": SCHEMA,
        "pipelineTemplate": base["job"],
        "baseReceipt": base_pin,
        "export": {"intake": candidate["intake"], "rootClosure": candidate.get("outputRootClosure"),
                   "cachedReceipt": candidate_pin, "tool": candidate["tool"]},
        "outputParent": str(target.parent / "runs"),
        "cacheRoot": str(target.parent / "export-cache"),
        "authorization": result.get("runtimeTestAuthority", base["runtimeTestAuthority"])["authorization"],
        "deployment": deployed,
        "defaults": {"exactMaterialMode": "FULL_EXACT_V003_R006_R007",
                     "materialPolicy": "PRESERVE_VERIFIED_SOURCE_APPEARANCE",
                     "runtimePolicy": "PRESERVE_DECLARED_IMPLANTS_AND_DYNAMICS"},
    }
    if post_material is not None:
        if not isinstance(post_material, dict):
            raise ValueError("post-material-config must contain a JSON object")
        profile["postMaterial"] = copy.deepcopy(post_material)
        preflight_material_stage(profile)
    contained(str(target.parent))
    atomic_json_new(target, profile)
    return profile


def collect_preflight(profile: dict, selected: list[str], *, deployment: bool = True) -> dict:
    started = time.perf_counter()
    issues = []
    checks = {}
    def check(name, fn):
        try:
            checks[name] = fn()
        except Exception as exc:
            issues.append(issue("PREFLIGHT", name, exc))

    check("profileSchema", lambda: _require(profile.get("schema") == SCHEMA, "Unsupported profile schema"))
    check("release", validate_runtime_release)
    check("outputParent", lambda: str(contained(profile["outputParent"])))
    check("cacheRoot", lambda: str(contained(profile["cacheRoot"])))
    check("postMaterial", lambda: _material_result(preflight_material_stage(profile)))
    check("postSkinAudit", lambda: preflight_skin_stage(profile))
    check("pipelineTemplate", lambda: str(pinned(profile["pipelineTemplate"])))
    check("baseReceipt", lambda: str(pinned(profile["baseReceipt"])))
    for name, descriptor in profile.get("export", {}).get("tool", {}).items():
        check("exportTool." + name, lambda d=descriptor: str(pinned(d)))
    check("exportProducer", lambda: str(_producer_root(profile)))
    export = profile.get("export", {})
    check("intake", lambda: str(pinned(export["intake"])))
    if export.get("rootClosure"):
        check("rootClosure", lambda: str(pinned(export["rootClosure"])))
    template = None
    if "pipelineTemplate" in checks:
        template = read_json(Path(checks["pipelineTemplate"]))
        names = [s["id"] for s in template["slots"]]
        check("selection", lambda: _require(bool(selected) and len(set(selected)) == len(selected)
                                           and set(selected) <= set(names), "Unknown/empty/duplicate selected slots"))
        for key in ("blenderExe", "sb3UtilityScriptExe", "unityExe"):
            check(key, lambda k=key: str(require_file(Path(template["tools"][k]))))
        for slot in template["slots"]:
            if slot["id"] not in selected:
                continue
            for key in ("p4JobSeed", "p5JobSeed"):
                check(slot["id"] + "." + key, lambda d=slot[key]: str(pinned(d)))
    if "intake" in checks:
        intake = read_json(Path(checks["intake"]))
        # Report every missing source field, not just the first source hash.
        for state, source in intake.get("sources", {}).items():
            for key in ("blend", "inventory", "evidence"):
                check(state + "." + key, lambda d=source.get(key, {}): str(pinned(d)))
        check("intakeShape", lambda: preflight_intake(profile, intake))
    if template and export.get("cachedReceipt"):
        try:
            issues.extend(collect_recipe_issues(template, export["cachedReceipt"], selected))
        except Exception as exc:
            issues.append(issue("RECIPE", "candidateInputs", exc))
    if deployment:
        check("deployment", lambda: preflight_deployment(profile["deployment"]))
    material = checks.get("postMaterial", {"status": "FAILED_POST_MATERIAL_PREFLIGHT",
                                           "reason": "Material stage preflight failed"})
    return {"status": "PREFLIGHT_FAILED" if issues else "PREFLIGHT_READY",
            "issues": issues, "checks": checks, "postMaterial": material,
            "postSkinAudit": checks.get("postSkinAudit", {"status": "FAILED_POST_SKIN_PREFLIGHT"}),
            "seconds": time.perf_counter() - started}


def _require(condition, message):
    if not condition:
        raise ValueError(message)
    return True


def export_key(profile: dict, selected: list[str]) -> str:
    export = profile["export"]
    payload = {"intake": export["intake"], "rootClosure": export.get("rootClosure"),
               "tools": export["tool"], "slots": sorted(selected)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def validate_export_match(profile: dict, receipt_pin: dict, selected: list[str]) -> dict:
    receipt = load_candidate(receipt_pin)
    if receipt["intake"] != profile["export"]["intake"]:
        raise ValueError("Cached export belongs to a different source intake")
    if receipt.get("outputRootClosure") != profile["export"].get("rootClosure"):
        raise ValueError("Cached export root closure changed")
    if receipt["tool"] != profile["export"]["tool"]:
        raise ValueError("Cached exporter implementation changed")
    for slot in selected:
        candidate_row(receipt, slot)
    return receipt


def obtain_export(profile: dict, selected: list[str], run_root: Path, *, fresh: bool) -> dict:
    started = time.perf_counter()
    producer_root = _producer_root(profile)
    for descriptor in profile["export"]["tool"].values():
        pinned(descriptor)
    key = export_key(profile, selected)
    cache = contained(profile["cacheRoot"]) / (key + ".json")
    candidates = []
    if not fresh:
        if cache.is_file():
            candidates.append(read_json(cache)["receipt"])
        if profile["export"].get("cachedReceipt"):
            candidates.append(profile["export"]["cachedReceipt"])
        for descriptor in candidates:
            try:
                validate_export_match(profile, descriptor, selected)
            except (ValueError, FileNotFoundError) as exc:
                progress("P35_CACHE_MISS", reason=str(exc))
                continue
            progress("P35_CACHE_HIT", slots=selected)
            return {"receipt": descriptor, "cacheHit": True, "seconds": time.perf_counter() - started}
    progress("P35_EXPORT_BEGIN", slots=selected)
    template = read_json(pinned(profile["pipelineTemplate"]))
    output = run_root / "p35"
    argv = [sys.executable, str(producer_root / "run_candidate.py"), "--intake",
            str(pinned(profile["export"]["intake"])), "--output", str(output),
            "--blender", template["tools"]["blenderExe"], "--authorize-runtime-test", "--slots", *selected]
    if profile["export"].get("rootClosure"):
        argv.extend(["--root-closure", str(pinned(profile["export"]["rootClosure"]))])
    with (run_root / "p35-runner.log").open("x", encoding="utf-8") as log:
        finished = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=1800,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if finished.returncode:
        raise RuntimeError("P3.5 export failed; " + str(run_root / "p35-runner.log"))
    descriptor = pin(output / "candidate-receipt.json")
    validate_export_match(profile, descriptor, selected)
    if not cache.exists():
        atomic_json_new(cache, {"schema": "kkchara.candidate-export-checkpoint.v1", "key": key, "receipt": descriptor})
    result = {"receipt": descriptor, "cacheHit": False, "seconds": time.perf_counter() - started}
    progress("P35_EXPORT_END", seconds=round(result["seconds"], 3))
    return result


def install_conflict_preflight(profile: dict, template: dict, base: dict) -> dict:
    """Check the actual install index before using an isolated construction index."""
    deploy = profile["deployment"]
    index = ZipmodIndex(Path(deploy["indexPath"]))
    synced = sync_index(index, Path(deploy["gameRoot"]) / "mods")
    guid = base["identity"]["guid"]
    rows = index.query(guid=guid)
    authorized = {str(Path(row["path"]).resolve()).casefold() for row in rows}
    if rows and deploy.get("allowSameGuidReplacement") is not True:
        raise ValueError("Existing same-GUID package requires explicit replacement authorization")
    candidate = {"guid": guid, "mod_name": None,
                 "maker_entries": [{"category": str(s["maker"]["category"]),
                                     "list_id": s['maker'].get('listId', base["identity"]["listIds"].get(s["id"]))} for s in template["slots"]
                                    if s['maker'].get('listId', base['identity']['listIds'].get(s['id'])) is not None],
                 "bundle_assets": [{"bundle_name": s["maker"]["mainAB"], "asset_name": s["maker"]["mainData"]}
                                   for s in template["slots"]]}
    conflicts = index.conflict(candidate)
    foreign = [row for row in conflicts if row["source"] != "archive"
               or str(Path(row["path"]).resolve()).casefold() not in authorized]
    if foreign:
        raise ValueError("Foreign installed identity conflicts: " + json.dumps(foreign[:10]))
    return {"index": synced, "replacementPaths": sorted(authorized), "foreignConflicts": []}


def _material_source(profile: dict, previous_path: Path) -> dict:
    """Reuse a proven build while allowing a new material-only profile derivative."""
    previous = read_json(previous_path)
    source_profile = read_json(pinned(previous["profile"]))
    mutable = {"postMaterial", "postSkinAudit", "outputParent", "cacheRoot"}
    structure = lambda value: {key: item for key, item in value.items() if key not in mutable}
    _require(structure(source_profile) == structure(profile),
             "materials-only profile changed structural/P3/deployment fields")
    built = previous["build"]
    _built_package({**built["zipmod"], "buildReceipt": built["receipt"]}, profile["deployment"]["expectedGuid"])
    return previous


def _material_result(value: dict) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("status"), str):
        raise ValueError("Material stage must return a JSON object with status")
    if value["status"].startswith("FAILED"):
        raise RuntimeError(value.get("reason", value["status"]))
    return value


def run_iteration(profile_path: Path, *, selected: list[str] | None = None, fresh_export: bool = False,
                  preflight_only: bool = False, deploy: bool = True, base_result: Path | None = None,
                  requested_at: str | None = None, resume: Path | None = None,
                  defer_materials: bool = False, materials_only: Path | None = None) -> dict:
    if materials_only and (selected is not None or fresh_export or preflight_only or not deploy or base_result or resume):
        raise ValueError("materials-only cannot combine with slots, fresh-export, preflight, no-deploy, base-result or resume")
    started = time.perf_counter()
    now = dt.datetime.now(dt.timezone.utc)
    request_time = None
    if requested_at:
        request_time = dt.datetime.fromisoformat(requested_at.replace("Z", "+00:00"))
        if request_time.tzinfo is None or request_time > now:
            raise ValueError("requested-at must be a past request timestamp with a UTC offset")
    profile = read_json(profile_path)
    previous_material = None
    if materials_only:
        phase = time.perf_counter()
        checks = {}
        material = _unconfigured_material() if "postMaterial" not in profile else {"status": "NOT_STARTED"}
        try:
            _require(profile.get("schema") == SCHEMA, "Unsupported profile schema")
            checks["release"] = validate_runtime_release()
            checks["outputParent"] = str(contained(profile["outputParent"]))
            checks["cacheRoot"] = str(contained(profile["cacheRoot"]))
            _require("postMaterial" in profile, "materials-only requires a configured postMaterial stage")
            previous_material = _material_source(profile, materials_only)
            checks["sourceResult"] = pin(materials_only)
            material = _material_result(preflight_material_stage(profile))
        except Exception as exc:
            return {"status": "PREFLIGHT_FAILED", "issues": [issue("PREFLIGHT", "materialsOnly", exc)],
                    "postMaterial": {**material, "reason": str(exc)}, "checks": checks,
                    "seconds": time.perf_counter() - phase, "deployed": False,
                    "gameVisibleProven": False, "productionAuthority": False}
        preflight = {"status": "PREFLIGHT_READY", "issues": [], "checks": checks,
                     "postMaterial": material, "seconds": time.perf_counter() - phase}
        selected = previous_material.get("selectedSlots", [])
    if base_result:
        try:
            prior = read_json(base_result)
            built = prior["build"]
            base = read_json(pinned(built["receipt"]))
            _require(base["status"] == "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001",
                     "base-result must carry a successful build receipt")
            profile["baseReceipt"] = built["receipt"]
            profile["pipelineTemplate"] = base["job"]
        except Exception as exc:
            return {"status": "PREFLIGHT_FAILED", "issues": [issue("PREFLIGHT", "baseResult", exc)],
                    "postMaterial": _unconfigured_material() if "postMaterial" not in profile else
                                    {"status": "NOT_STARTED", "reason": "Invalid base result"}}
    if not materials_only:
        try:
            template = read_json(pinned(profile["pipelineTemplate"]))
        except Exception:
            return collect_preflight(profile, selected or [], deployment=deploy)
        selected = selected or [s["id"] for s in template["slots"]]
        preflight = collect_preflight(profile, selected, deployment=deploy)
        preflight.setdefault("postMaterial", _unconfigured_material() if "postMaterial" not in profile else
                            {"status": "NOT_STARTED"})
        if preflight_only or preflight["issues"]:
            return preflight
    root = contained(profile["outputParent"]) / now.strftime("run-%Y%m%d-%H%M%S-%f")
    root.mkdir(parents=True, exist_ok=False)
    result = {"schema": "kkchara.candidate-iteration-result.v1", "status": "RUNNING",
              "profile": pin(profile_path), "startedUtc": now.isoformat(), "requestedAt": requested_at,
              "selectedSlots": selected, "preflight": preflight, "deployed": False,
              "gameVisibleProven": False, "productionAuthority": False, "issues": [],
              "postMaterial": copy.deepcopy(preflight["postMaterial"]),
              "postSkinAudit": copy.deepcopy(preflight.get("postSkinAudit", {"status": "NOT_CONFIGURED"}))}
    stage = "PREFLIGHT"
    try:
        if materials_only:
            built = previous_material["build"]
            result.update(mode="MATERIALS_ONLY", materialsOnlyFrom=pin(materials_only),
                          sourceProfile=previous_material["profile"], materialProfile=pin(profile_path),
                          status="CANDIDATE_MATERIALS_PENDING", buildReused=True,
                          packagePreviouslyDeployed=previous_material.get("deployed", False) or
                              previous_material.get("packagePreviouslyDeployed", False))
            source_deployment = previous_material.get("deployment") or previous_material.get("sourceDeployment")
            if source_deployment:
                result["sourceDeployment"] = copy.deepcopy(source_deployment)
            # This run does not deploy anything; historical deployment is separate.
            result["build"] = copy.deepcopy(built)
        else:
            base = read_json(pinned(profile["baseReceipt"]))
            if deploy:
                result["installPreflight"] = install_conflict_preflight(profile, template, base)
        progress("PREFLIGHT_END", seconds=round(time.perf_counter() - started, 3))
        if resume:
            # A successful build may resume deployment; failed build outputs never qualify.
            previous = read_json(resume)
            if previous.get("profile") != pin(profile_path):
                raise ValueError("Resume profile changed")
            built = previous["build"]
            receipt = read_json(pinned(built["receipt"]))
            if receipt["status"] != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001":
                raise ValueError("Resume requires an independently successful build")
            pinned(built["zipmod"])
            result["resumedBuild"] = pin(resume)
            result["build"] = copy.deepcopy(built)
        stage = "POST_MATERIAL_PREPARE"
        phase = time.perf_counter()
        prepared = prepare_material_stage(profile, root)
        if isinstance(prepared, dict):
            result["postMaterial"] = copy.deepcopy(prepared)
        _material_result(prepared)
        prepared.setdefault("prepareSeconds", time.perf_counter() - phase)
        result["postMaterial"] = copy.deepcopy(prepared)
        progress("POST_MATERIAL_PREPARED", status=prepared["status"], seconds=prepared["prepareSeconds"])
        if not resume and not materials_only:
            stage = "P35"
            clothing_selected = [s['id'] for s in template['slots'] if s['id'] in selected and s['route'] == 'CLOTHING']
            if clothing_selected:
                result["export"] = obtain_export(profile, clothing_selected, root, fresh=fresh_export)
            else:
                descriptor = profile['export']['cachedReceipt']
                load_candidate(descriptor)
                result['export'] = {'receipt':descriptor, 'cacheHit':True, 'seconds':0.0}
            stage = "RECIPE"
            phase = time.perf_counter()
            document = adapt_candidate_job(template, result["export"]["receipt"], root, selected)
            all_ids = {s["id"] for s in template["slots"]}
            if set(selected) == all_ids:
                document["execution"]["slotSelection"] = {"mode": "ALL_SLOTS_FRESH"}
                for slot in document["slots"]:
                    # An explicit replacement ID has already passed install
                    # preflight; only inherit the base ID when none was given.
                    if slot['maker'].get('listId') is None and slot['id'] in base['identity']['listIds']:
                        slot["maker"]["listId"] = base["identity"]["listIds"][slot["id"]]
            else:
                document["execution"]["slotSelection"] = {
                    "mode": "CHANGED_ONLY_REUSE_RECEIPT_V001", "changedSlots": selected,
                    "baseReceipt": profile["baseReceipt"]}
                removed = template.get("execution", {}).get("slotSelection", {}).get("removedSlots")
                if removed is not None:
                    document["execution"]["slotSelection"]["removedSlots"] = copy.deepcopy(removed)
                if any(s["maker"].get("listId") is None for s in document["slots"]):
                    raise ValueError("The registered legacy base needs one full run to freeze Maker IDs before partial reuse")
            for key in ("guid", "increment", "modName"):
                document["identity"][key] = base["identity"][key]
            document["identity"]["version"] = "1.0.1-iteration-" + now.strftime("%Y%m%d%H%M%S")
            # Stable IDs are built in isolation. Actual mods are checked before
            # export above and again by the transactional deployer after build.
            build_mods = root / "construction-mods"
            build_mods.mkdir()
            document["paths"].update(modsRoot=str(build_mods), indexPath=str(root / "construction-index.sqlite3"),
                                     outputDirectory=str(root / "package"))
            job_path = root / "pipeline-job.json"
            atomic_json_new(job_path, document)
            request = {"schema": "kkchara.fast-pipeline.runtime-test-request.v1", "mode": "RUNTIME_TEST_CANDIDATE_ONLY",
                       "pipelineJob": pin(job_path), "authorization": profile["authorization"]}
            request_path = root / "runtime-test-request.json"
            atomic_json_new(request_path, request)
            result["recipeSeconds"] = time.perf_counter() - phase
            result["pipelineJob"] = pin(job_path)
            stage = "BUILD"
            progress("BUILD_BEGIN", changedSlots=selected, reusedSlots=sorted(all_ids - set(selected)))
            phase = time.perf_counter()
            runtime = run_runtime_test(request_path)
            result["buildSeconds"] = time.perf_counter() - phase
            built = runtime["build"]
            progress("BUILD_END", seconds=round(result["buildSeconds"], 3))
        result["build"] = built
        if deploy and not materials_only:
            stage = "DEPLOY"
            package = {**built["zipmod"], "buildReceipt": built["receipt"]}
            result["deployment"] = deploy_candidate(profile["deployment"], package, root / "deployment.json")
            result["deployed"] = result["deployment"].get("deployed", True)
            result["status"] = result["deployment"]["status"]
            progress("DEPLOY_END", status=result["deployment"]["status"])
        elif not materials_only:
            result["status"] = "CANDIDATE_BUILT_NOT_DEPLOYED"
        stage = "POST_SKIN_AUDIT"
        if materials_only:
            # Texture/property replay cannot change the skin. Do not pretend an
            # old binding check proves a new runtime frame; use the readonly CLI.
            result["postSkinAudit"] = {"status": "NOT_RUN_MATERIALS_ONLY", "visualProven": False}
        else:
            phase = time.perf_counter()
            result["postSkinAudit"] = finish_skin_stage(
                profile, result.get("deployment"), root, defer=not deploy)
            result["postSkinAudit"].setdefault("seconds", time.perf_counter() - phase)
            skin_status = result["postSkinAudit"].get("status")
            if skin_status not in {"NOT_CONFIGURED", "DISABLED_BY_PROFILE", "POST_SKIN_PENDING_RUNTIME_AUDIT",
                                   "PASS_RUNTIME_SKIN_BINDING_V001"}:
                raise ValueError("Runtime skin binding not verified: " + str(skin_status))
            progress("POST_SKIN_AUDIT_END", status=skin_status, seconds=result["postSkinAudit"]["seconds"])
        stage = "POST_MATERIAL"
        phase = time.perf_counter()
        finished_material = finish_material_stage(
            profile, prepared, result.get("deployment"), root,
            explicit_runtime=bool(materials_only), defer=defer_materials or not deploy)
        if isinstance(finished_material, dict):
            result["postMaterial"].update(finished_material)
        _material_result(finished_material)
        result["postMaterial"] = {**prepared, **finished_material,
                                  "prepareSeconds": prepared["prepareSeconds"],
                                  "finishSeconds": time.perf_counter() - phase}
        result["postMaterial"].setdefault("seconds", result["postMaterial"]["prepareSeconds"] +
                                         result["postMaterial"]["finishSeconds"])
        if materials_only:
            material_status = finished_material["status"]
            if material_status == "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW":
                result["status"] = "CANDIDATE_MATERIALS_ONLY_COMPLETE"
            elif material_status == "DISABLED_BY_PROFILE":
                result["status"] = "CANDIDATE_MATERIALS_DISABLED"
            elif material_status == "POST_MATERIAL_PENDING_GAME_APPLY" or material_status.startswith("PENDING"):
                result["status"] = "CANDIDATE_MATERIALS_PENDING"
            else:
                raise ValueError("Unrecognized final materials-only status: " + material_status)
        progress("POST_MATERIAL_END", status=finished_material["status"])
    except Exception as exc:
        material_failed = stage.startswith("POST_MATERIAL")
        skin_failed = stage == "POST_SKIN_AUDIT"
        result["status"] = ("FAILED_POST_MATERIAL" if material_failed else
                            "FAILED_POST_SKIN_AUDIT" if skin_failed else "FAILED_CANDIDATE_ITERATION")
        result["issues"] = getattr(exc, "issues", [issue(stage, type(exc).__name__, exc)])
        if skin_failed:
            result["postSkinAudit"].setdefault("reason", str(exc))
            result["postSkinAudit"]["failedStage"] = stage
            if result["postSkinAudit"].get("status") not in {"FAILED_RUNTIME_SKIN_BINDING", "INCOMPLETE_RUNTIME_SKIN_CAPTURE"}:
                result["postSkinAudit"]["status"] = "FAILED_POST_SKIN_AUDIT"
        if material_failed:
            result["postMaterial"].update(status="FAILED_POST_MATERIAL", failedStage=stage, reason=str(exc))
        elif result["postMaterial"].get("status") != "NOT_CONFIGURED":
            result["postMaterial"].update(status="PENDING_UPSTREAM_FAILURE", reason="Blocked by " + stage)
        if stage == "DEPLOY" and (root / "deployment.json").is_file():
            result["deployment"] = read_json(root / "deployment.json")
            result["deployed"] = result["deployment"].get("diskDeployed", False)
        if stage == "BUILD":
            from .candidate_diagnostics_v001 import replay_candidate_evidence
            diagnostics = []
            for path in (root / "package").glob("*.evidence"):
                try:
                    diagnostics.append(replay_candidate_evidence(path, document=load_job(root / "pipeline-job.json", candidate_mode=True)))
                except Exception as diagnostic_error:
                    diagnostics.append({"issues": [issue("DIAGNOSTICS", "replay", diagnostic_error)]})
            result["diagnostics"] = diagnostics
    finally:
        result["totalSeconds"] = time.perf_counter() - started
        finished = dt.datetime.now(dt.timezone.utc)
        result["finishedUtc"] = finished.isoformat()
        if request_time is not None:
            result["requestToExecutionSeconds"] = (now - request_time).total_seconds()
            result["requestToFinishSeconds"] = (finished - request_time).total_seconds()
        result["resultPath"] = str(root / "iteration-result.json")
        atomic_json_new(root / "iteration-result.json", result)
    return result


def compact_result(result: dict) -> dict:
    keys = ("status", "resultPath", "selectedSlots", "totalSeconds", "buildSeconds", "deployed", "gameVisibleProven",
            "mode", "buildReused", "materialsOnlyFrom", "packagePreviouslyDeployed",
            "requestToExecutionSeconds", "requestToFinishSeconds", "issues")
    output = {k: result[k] for k in keys if k in result}
    if result.get("postSkinAudit"):
        output["postSkinAudit"] = {key: result["postSkinAudit"][key] for key in
            ("status", "seconds", "requestsSent", "receipt", "auditedTargetCount", "targetCount", "reason", "failedStage",
             "visualProven", "packageIdentityProven") if key in result["postSkinAudit"]}
    if result.get("build"):
        output.update(zipmod=result["build"]["zipmod"], receipt=result["build"]["receipt"])
    if result.get("export"):
        output["export"] = result["export"]
    if result.get("deployment"):
        output["deployment"] = {k: result["deployment"][k] for k in
            ("status", "totalSeconds", "stageSeconds", "reloadReported", "diskDeployment", "reloadError")
            if k in result["deployment"]}
    if result.get("sourceDeployment"):
        output["sourceDeployment"] = {k: result["sourceDeployment"][k] for k in
            ("status", "deployed", "diskDeployed", "reloadReported") if k in result["sourceDeployment"]}
    if result.get("diagnostics"):
        output["diagnostics"] = [{"status": d.get("status"), "issues": d.get("issues", [])} for d in result["diagnostics"]]
    if result.get("postMaterial"):
        output["postMaterial"] = {key: result["postMaterial"][key] for key in
            ("status", "seconds", "prepareSeconds", "finishSeconds", "conversionCacheHit", "conversionSeconds",
             "applySeconds", "recipe", "recipePath", "receipt", "receiptPath", "preparedPath", "conversionManifest",
            "runtimeApplied", "materialTargets", "bindings", "gameVisibleProven", "cardSaved",
             "textureReplay", "appearanceProfile", "appearanceTargets", "appearanceParameters",
             "appearanceMutations", "appearanceSkipped", "runtimeNoop", "phases",
             "reason", "reasons", "waitingReason", "failedStage") if key in result["postMaterial"]}
    return output
