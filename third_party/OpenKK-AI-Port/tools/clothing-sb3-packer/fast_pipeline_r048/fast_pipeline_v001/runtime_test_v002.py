"""Explicitly authorized, non-production runtime candidates using the same build core.

This is a separate experimental release boundary, never a substitute READY file.
P3.5 technical receipts and every normal build assertion remain mandatory.
"""
from __future__ import annotations

import copy
import time
from pathlib import Path

from .contracts import load_job
from .hot_deploy_v001 import sync_index
from .orchestrator import _run_build, _validate_accepted_p3
from .release_v001 import collect_release_files
from .util import atomic_json_new, read_json, require_file, sha256_file
from zipmod_index import ZipmodIndex


ROOT = Path(__file__).resolve().parents[1]
# Preserve the previous issuance and its byte identity. This revision keeps the
# V002 candidate ABI; R007 scopes source validation to the verified rebuild slice.
MANIFEST = ROOT / "runtime-test-release-v002-texture-payload-r048b.json"
RELEASE_STATUS = "EXPERIMENTAL_FAST_PIPELINE_RUNTIME_TEST_ONLY_V002"
MODE = "RUNTIME_TEST_CANDIDATE_ONLY"
TERMINAL = "PASS_FAST_PIPELINE_RUNTIME_TEST_CANDIDATE_NOT_ACCEPTED_V002"
POST_MATERIAL_FILES = (
    "../../deps/KKCharaP35RuntimeCandidateV003/run_candidate.py",
    "../../deps/KKCharaP35RuntimeCandidateV003/candidate_contract.py",
    "../../deps/KKCharaP35RuntimeCandidateV003/blender_candidate.py",
    "../../deps/KKCharaP35RuntimeCandidateV003/README.md",
    "qualification/affine-dynamics-r047/run_fixture.py",
    "qualification/affine-dynamics-r047/AffineDynamicP5FixtureR047.cs",
    "../../deps/KKCharaMainTextureReplayV001/tests/test_shader_source_pipeline_v003.py",
    "../../deps/KKCharaMainTextureReplayV001/tests/test_appearance_v001.py",
    "../../deps/KKCharaMainTextureReplayV001/transport_v002.py",
    "../../deps/KKCharaMainTextureReplayV001/tests/test_transport_v002.py",
    "../../deps/KKCharaP35RuntimeCandidateV002/test_candidate_contract.py",
    "unity-project/Assets/Qualification/Editor/KKCharaAccessoryBoundsProbeV001.cs",
    "../../deps/KKCharaP35LocalAccessoryCandidateV001/contract.py",
    "../../deps/KKCharaP35LocalAccessoryCandidateV001/blender_export.py",
    "../../deps/KKCharaP35RuntimeCandidateV002/run_candidate.py",
    "../../deps/KKCharaP35RuntimeCandidateV002/candidate_contract.py",
    "../../deps/KKCharaP35RuntimeCandidateV002/blender_candidate.py",
    "../../deps/KKCharaP35RuntimeCandidateV002/README.md",
    "../../deps/KKCharaMainTextureReplayV001/pipeline_stage_v001.py",
    "../../deps/KKCharaMainTextureReplayV001/pipeline_stage_v002.py",
    "../../deps/KKCharaMainTextureReplayV001/appearance_v001.py",
    "../../deps/KKCharaMainTextureReplayV001/conversion_v001.py",
    "../../deps/KKCharaMainTextureReplayV001/replay_v001.py",
    "../../deps/KKCharaheadmod/PS_to_KK_Color.cmd",
    "../../deps/KKCharaheadmod/PS_to_KK_Color.ps1",
    "../../deps/KKCharaheadmod/PS_to_KK_Color.cube",
    "../../../../mcp/kk-maker-me-mcp/src/kkchara/rig_debug.py",
    "../../deps/KKCharaP3NullWeightRepairV001/repair_null_weights_v001.py",
    "../../deps/KKCharaP3NullWeightRepairV001/tests/test_repair_null_weights_v001.py",
    "../../deps/KKCharaP3NullWeightRepairV001/qualification/make_synthetic_fixture.py",
    "../../deps/KKCharaP3NullWeightRepairV001/qualification/check_synthetic_failure.py",
    "../../deps/KKCharaP3NullWeightRepairV001/README.md",
    "../../../p0-kklive-blender-addon/accepted_me_restore.py",
)
DYNAMIC_ACCESSORY_QUALIFICATION_FILES = (
    "qualification/dynamic-accessory-p5-v001/run_fixture.py",
    "qualification/dynamic-accessory-p5-v001/DynamicAccessoryP5FixtureV001.cs",
)


def runtime_release_files() -> list[dict]:
    rows = collect_release_files(ROOT)
    for name in ("run_runtime_test_v002.py", "run_candidate_iteration_v001.py", "run_candidate_p4_review_v002.py",
                 "run_runtime_skin_audit_v001.py", "build_half_import_plugin_v001.ps1", "build_skin_plugin_r042.ps1", "build_skin_plugin_r047.ps1", "blender_lineage_witness_v001.py"):
        path = ROOT / name
        rows.append({"path": path.name, "sha256": sha256_file(path), "bytes": path.stat().st_size})
    for name in POST_MATERIAL_FILES + DYNAMIC_ACCESSORY_QUALIFICATION_FILES:
        path = require_file((ROOT / name).resolve(), label="fixed post-material dependency")
        rows.append({"path": name, "sha256": sha256_file(path), "bytes": path.stat().st_size})
    return sorted(rows, key=lambda row: row["path"].casefold())


def publish_experimental_manifest() -> None:
    """Builder-owner issuance only; fail-if-exists, never claims qualification."""
    atomic_json_new(MANIFEST, {
        "schema": "kkchara.fast-pipeline.runtime-test-release.v1",
        "status": RELEASE_STATUS,
        "productionAuthority": False,
        "formalReadyQualified": False,
        "mode": MODE,
        "deployAllowed": False,
        "requiresP35TechnicalReceipt": True,
        "requiresExplicitRuntimeTestAuthorization": True,
        "files": runtime_release_files(),
    })


def validate_runtime_release(expected_sha: str | None = None) -> dict:
    require_file(MANIFEST, sha256=expected_sha, label="experimental runtime-test release")
    value = read_json(MANIFEST)
    expected = {
        "schema": "kkchara.fast-pipeline.runtime-test-release.v1",
        "status": RELEASE_STATUS, "productionAuthority": False, "formalReadyQualified": False,
        "mode": MODE, "deployAllowed": False, "requiresP35TechnicalReceipt": True,
        "requiresExplicitRuntimeTestAuthorization": True,
    }
    if any(type(value.get(key)) is not type(wanted) or value.get(key) != wanted for key, wanted in expected.items()):
        raise ValueError("Experimental release mode/permissions changed")
    if value.get("files") != runtime_release_files():
        raise ValueError("Experimental runtime-test implementation changed; builder-owner reissue required")
    return {"path": str(MANIFEST), "sha256": sha256_file(MANIFEST), "status": RELEASE_STATUS}


def validate_request(value: dict) -> None:
    if set(value) != {"schema", "mode", "pipelineJob", "authorization"}:
        raise ValueError("Runtime-test request must contain only schema/mode/pipelineJob/authorization")
    if value["schema"] != "kkchara.fast-pipeline.runtime-test-request.v1" or value["mode"] != MODE:
        raise ValueError("Explicit runtime-test candidate mode required")
    auth = value["authorization"]
    if not isinstance(auth, dict) or set(auth) != {"explicitUserInstruction", "sourceThreadId", "purpose", "knownVisualIssues", "p3FinalVisualAccepted"}:
        raise ValueError("Runtime-test authorization fields missing or unknown")
    if auth["explicitUserInstruction"] is not True or auth["p3FinalVisualAccepted"] is not False:
        raise ValueError("Requires explicit test authorization; this route cannot declare final P3 acceptance")
    if any(not isinstance(auth[key], str) or not auth[key].strip() for key in ("sourceThreadId", "purpose")):
        raise ValueError("Authorization must identify the user task and test purpose")
    if not isinstance(auth["knownVisualIssues"], list) or any(not isinstance(x, str) or not x.strip() for x in auth["knownVisualIssues"]):
        raise ValueError("Known visual issues must be an explicit string array (empty is allowed)")
    pin = value["pipelineJob"]
    if not isinstance(pin, dict) or set(pin) != {"path", "sha256"} or not Path(pin["path"]).is_absolute():
        raise ValueError("pipelineJob must be an absolute path/SHA pin")


def validate_candidate_job(document: dict) -> dict:
    execution = document["execution"]
    if (execution["operation"] != "BUILD" or execution.get("deploy") is not False
            or execution.get("releaseQualification", False)
            or execution.get("exactMaterialMode", "FULL_EXACT_V003_R006_R007") != "FULL_EXACT_V003_R006_R007"):
        raise ValueError("Runtime candidate requires BUILD, explicit deploy=false, full ExactMaterial, no QUALIFY")
    if any(slot["p3Authority"]["status"] not in {"ACCEPTED_P3_5", "RUNTIME_TEST_P3_5_CANDIDATE"} for slot in document["slots"]):
        raise ValueError("Export normal/half with the supported P3.5 exporter first; real V004 delivery receipts required")
    # load_job has already verified base receipt/job/package pins and identical
    # reused-slot parameters. Only rebuild inputs require a live P3 source tree;
    # _run_build independently extracts and hashes every reused bundle/sidecar.
    # Never trust the public execution.slotSelection without that validation.
    selection = document.get("_slotSelection", {})
    if selection.get("mode") == "CHANGED_ONLY_REUSE_RECEIPT_V001":
        changed = set(selection["changedSlots"])
        construction_document = copy.deepcopy(document)
        construction_document["slots"] = [slot for slot in construction_document["slots"]
                                          if slot["id"] in changed]
        if not construction_document["slots"]:
            raise ValueError("The construction slice contains no changed slots")
        return _validate_accepted_p3(construction_document, allow_runtime_candidate=True)
    return _validate_accepted_p3(document, allow_runtime_candidate=True)


def run_runtime_test(request_path: Path, *, preflight_only: bool = False) -> dict:
    started = time.perf_counter()
    release = validate_runtime_release()
    request_path = require_file(request_path)
    request = read_json(request_path)
    validate_request(request)
    pin = request["pipelineJob"]
    require_file(Path(pin["path"]), sha256=pin["sha256"], label="runtime-test pipeline job")
    document = load_job(Path(pin["path"]), candidate_mode=True)
    if document["_jobSha256"] != pin["sha256"].upper():
        raise ValueError("Pipeline job changed while loading")
    technical = validate_candidate_job(document)
    output = Path(document["paths"]["outputDirectory"])
    if output.exists():
        raise FileExistsError("Runtime-test outputDirectory must be fresh and absent")
    authority = {"release": release,
        "request": {"path": str(request_path), "sha256": sha256_file(request_path)},
        "authorization": request["authorization"], "productionAuthority": False,
        "runtimeTestCandidate": True, "p3FinalVisualAccepted": False, "gameVisibleProven": False}
    result = {"schema": "kkchara.fast-pipeline.runtime-test-result.v1", "runtimeTestAuthority": authority,
        "status": "PASS_RUNTIME_TEST_INPUTS_READY_NOT_BUILT_V001", "slotCount": len(document["slots"]),
        "p35TechnicalReceipts": technical, "deployed": False, "productionAuthority": False,
        "p3FinalVisualAccepted": False, "runtimeTestCandidate": True, "gameVisibleProven": False}
    if preflight_only:
        result["totalSeconds"] = time.perf_counter() - started
        return result
    output.mkdir(parents=True, exist_ok=False)
    try:
        result["index"] = sync_index(ZipmodIndex(Path(document["paths"]["indexPath"])), Path(document["paths"]["modsRoot"]))
        result["build"] = _run_build(document, runtime_test_authority=authority)
        if result["build"]["status"] != "PASS_KKCHARA_P3_TO_ZIPMOD_FAST_PIPELINE_V001":
            raise RuntimeError("Builder did not emit the exact successful terminal")
        result["status"] = TERMINAL
        return result
    except Exception as exc:
        result.update(status="FAILED_FAST_PIPELINE_RUNTIME_TEST_CANDIDATE_V001", error=str(exc))
        raise
    finally:
        result["totalSeconds"] = time.perf_counter() - started
        atomic_json_new(output / "runtime-test-result.json", result)
