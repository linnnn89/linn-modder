"""Post-skin orchestration uses only a fake file-channel responder in tmp_path."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import uuid

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fast_pipeline_v001 import post_skin_stage_v001 as stage

SPEC = importlib.util.spec_from_file_location("skin_audit_cli", ROOT / "run_runtime_skin_audit_v001.py")
cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cli)
HOT = {"deployed": True, "reloadReported": True, "reload": {
    "status": "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION",
    "refreshedCharacters": 1, "failed": 0, "refreshFailures": 0, "restoreWarnings": []}}


@pytest.fixture(autouse=True)
def no_real_requests(monkeypatch):
    monkeypatch.setattr(stage, "_request_rig", lambda *a, **k: pytest.fail("Unexpected real runtime request"))


@pytest.fixture
def profile(tmp_path):
    return {"deployment": {"gameRoot": str(tmp_path / "fake-game")}, "postSkinAudit": {
        "enabled": True, "character": "chaF_001", "coordinateType": 0, "rendererPrefix": "ema_",
        "targets": [{"name": "ema_pants_normal", "vertexCount": 2}, {"name": "ema_pants_half"}]}}


@pytest.fixture
def responder(profile, monkeypatch):
    character = {"name": "chaF_001", "coordinateType": 0, "instanceId": -11, "path": "chaF_001[0]"}
    rows = [{"name": t["name"], "path": "chaF_001[0]/" + t["name"] + "[0]", "instanceId": -20-index,
             "mesh": {"name": "M_Body", "instanceId": -30-index, "vertexCount": 2}}
            for index, t in enumerate(profile["postSkinAudit"]["targets"])]
    inventory = {"schema": "kkchara.live-rig-inventory.v1", "character": character, "frameStart": 1, "frameEnd": 1,
                 "captureMode": "READ_ONLY", "renderers": rows}
    control = {"calls": [], "inventory": inventory, "mutate": None, "responseMutate": None, "failCapture": None}
    matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]

    def request(game, action, payload, *, timeout):
        assert str(game) == profile["deployment"]["gameRoot"]
        assert action in {"inventory", "capture"}
        assert 0 < timeout <= 30
        control["calls"].append((action, copy.deepcopy(payload)))
        identifier = str(uuid.uuid4())
        directory = game / "UserData/KKChara/live/rig/captures"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (identifier + ".json")
        if action == "inventory":
            doc = copy.deepcopy(inventory)
        else:
            number = sum(a == "capture" for a, _ in control["calls"])
            if control["failCapture"] == number:
                raise TimeoutError("Mock capture timeout")
            row = next(r for r in rows if r["path"] == payload["rendererPath"])
            assert payload["expectedRendererInstanceId"] == row["instanceId"]
            assert payload["expectedMeshInstanceId"] == row["mesh"]["instanceId"]
            bone = {"isNull": False, "path": "chaF_001[0]/hips[0]", "instanceId": -50,
                    "index": 0, "insideCharacter": True, "positiveVertexCount": 2, "weightSum": 2.0}
            renderer = copy.deepcopy(row)
            renderer["rootBone"] = copy.deepcopy(bone)
            doc = {"schema": "kkchara.live-rig-capture.v1", "requestId": identifier, "character": copy.deepcopy(character),
                "frameStart": 2, "frameEnd": 2, "captureMode": "READ_ONLY", "geometryIncluded": payload["includeGeometry"],
                "renderer": renderer, "mesh": row["mesh"], "bones": [bone], "bindposes": [matrix],
                "weightStats": {"vertexWeightCount": 2, "invalidPositiveIndexCount": 0, "negativeWeightEntryCount": 0,
                                "zeroWeightVertexCount": 0, "maxAbsoluteWeightSumError": 0},
                "vertices": None, "boneIndices": None, "boneWeights": None}
            if payload["includeGeometry"]:
                doc.update(vertices=[[0, 0, 0], [0, 1, 0]], boneIndices=[[0, 0, 0, 0]] * 2,
                           boneWeights=[[1, 0, 0, 0]] * 2)
        if control["mutate"]:
            control["mutate"](action, doc)
        path.write_text(json.dumps(doc), encoding="utf-8")
        response = {"schema": "kkchara.live-rig-response.v1", "requestId": identifier, "action": action,
                    "status": "ok", "previewActive": False, "capturePath": str(path)}
        if control["responseMutate"]:
            control["responseMutate"](action, response)
        return response
    monkeypatch.setattr(stage, "_request_rig", request)
    return control


def test_legacy_and_disabled_never_create_output(tmp_path):
    for profile, status in [({}, "NOT_CONFIGURED"), ({"postSkinAudit": {"enabled": False}}, "DISABLED_BY_PROFILE")]:
        assert stage.preflight_skin_stage(profile)["status"] == status
        assert stage.finish_skin_stage(profile, HOT, tmp_path / "never")["status"] == status
    assert not (tmp_path / "never").exists()


def test_preflight_only_validates_config_and_does_not_discover_game(profile, tmp_path):
    result = stage.preflight_skin_stage(profile)
    assert result == {"status": "POST_SKIN_PREFLIGHT_READY", "targetCount": 2,
                      "includeGeometry": False, "runtimeRequestsSent": False}
    assert not Path(profile["deployment"]["gameRoot"]).exists()


@pytest.mark.parametrize("changes", [{"targets": []}, {"targets": [{"name": "ema_x"}, {"name": "ema_x"}]},
    {"targets": [{"name": "other"}]}, {"targets": [{"name": "ema_x", "pathContains": "x"}]},
    {"targets": [{"name": "ema_x", "vertexCount": 0}]}, {"coordinateType": True}, {"character": " "},
    {"rendererPrefix": ""}, {"includeGeometry": 1}, {"timeoutSeconds": 31}, {"timeoutSeconds": 0},
    {"timeoutSeconds": float("nan")}, {"fuzzy": True}])
def test_invalid_scope_and_timeout_configuration_rejected(profile, changes):
    profile["postSkinAudit"].update(changes)
    with pytest.raises(ValueError):
        stage.preflight_skin_stage(profile)


@pytest.mark.parametrize("deployment,explicit,defer", [(None, False, False), ({"deployed": False}, False, False),
    ({"deployed": True}, False, False), (HOT, True, True),
    ({**HOT, "reload": {**HOT["reload"], "failed": 1}}, False, False),
    ({**HOT, "reload": {**HOT["reload"], "restoreWarnings": ["stale"]}}, False, False),
    ({**HOT, "reload": {**HOT["reload"], "refreshedCharacters": 0}}, False, False),
    ({**HOT, "reload": {**HOT["reload"], "status": "REGISTRY_ONLY"}}, False, False)])
def test_pending_never_sends_request(profile, tmp_path, deployment, explicit, defer):
    result = stage.finish_skin_stage(profile, deployment, tmp_path / "run", explicit, defer)
    assert result["status"] == stage.PENDING and result["requestsSent"] == 0
    assert not result["runtimeRequestsSent"]
    assert Path(result["receipt"]).is_file()


@pytest.mark.parametrize("explicit,geometry", [(False, False), (True, False), (True, True)])
def test_authorized_readonly_audit_resolves_then_captures_every_target(profile, tmp_path, responder, explicit, geometry):
    profile["postSkinAudit"]["includeGeometry"] = geometry
    result = stage.finish_skin_stage(profile, None if explicit else HOT, tmp_path / "run", explicit)
    assert result["status"] == stage.PASS, result
    assert result["requestsSent"] == 3 and result["auditedTargetCount"] == 2
    assert [a for a, _ in responder["calls"]] == ["inventory", "capture", "capture"]
    assert all(p["includeGeometry"] is geometry for a, p in responder["calls"] if a == "capture")
    assert not result["packageIdentityProven"] and not result["cpuSkinningChecked"] and not result["visualProven"]
    assert result["readOnly"] and not result["runtimeApplied"] and not result["cardSaved"]
    assert (tmp_path / "run/post-skin/audit-1.json").is_file()


@pytest.mark.parametrize("defect", ["missing", "duplicate", "vertexCount", "character", "coordinate", "frame"])
def test_entire_scope_is_resolved_before_any_capture(profile, tmp_path, responder, defect):
    inv = responder["inventory"]
    if defect == "missing":
        inv["renderers"].pop()
    elif defect == "duplicate":
        inv["renderers"].append(copy.deepcopy(inv["renderers"][1]))
    elif defect == "vertexCount":
        inv["renderers"][0]["mesh"]["vertexCount"] = 3
    elif defect == "character":
        inv["character"]["name"] = "other"
    elif defect == "coordinate":
        inv["character"]["coordinateType"] = 1
    else:
        inv["frameEnd"] = 3
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.FAILED and result["failedStage"] == "resolve-all-targets"
    assert [a for a, _ in responder["calls"]] == ["inventory"]


@pytest.mark.parametrize("defect", ["response-schema", "response-id", "response-action", "preview", "path-escape", "wrong-filename",
    "capture-schema", "capture-id", "character-instance", "renderer-instance", "mesh-instance", "geometry-mode"])
def test_untrusted_response_or_stale_capture_is_rejected(profile, tmp_path, responder, defect):
    def response_mutate(action, response):
        if action != "capture":
            return
        if defect == "response-schema": response["schema"] = "bad"
        if defect == "response-id": response["requestId"] = "bad"
        if defect == "response-action": response["action"] = "inventory"
        if defect == "preview": response["previewActive"] = True
        if defect == "path-escape": response["capturePath"] = str(tmp_path / (response["requestId"] + ".json"))
        if defect == "wrong-filename": response["capturePath"] = str(Path(response["capturePath"]).with_name(str(uuid.uuid4()) + ".json"))
    def mutate(action, doc):
        if action != "capture":
            return
        if defect == "capture-schema": doc["schema"] = "wrong"
        if defect == "capture-id": doc["requestId"] = str(uuid.uuid4())
        if defect == "character-instance": doc["character"]["instanceId"] = -111
        if defect == "renderer-instance": doc["renderer"]["instanceId"] = -111
        if defect == "mesh-instance": doc["mesh"]["instanceId"] = -111
        if defect == "geometry-mode": doc["geometryIncluded"] = True
    responder.update(mutate=mutate, responseMutate=response_mutate)
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.FAILED, result
    assert Path(result["receipt"]).is_file()


def test_missing_weight_evidence_stays_incomplete(profile, tmp_path, responder):
    responder["mutate"] = lambda action, doc: doc.pop("weightStats", None) if action == "capture" else None
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.INCOMPLETE


def test_real_binding_defect_is_failed_not_visual_pass(profile, tmp_path, responder):
    def mutate(action, doc):
        if action == "capture":
            doc["bones"][0].update(isNull=True, insideCharacter=False, path=None, instanceId=0)
    responder["mutate"] = mutate
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.FAILED
    assert result["targetAudits"][0]["audit"]["positiveNullBoneIndices"] == [0]


def test_timeout_keeps_prior_capture_audit_and_incomplete_receipt(profile, tmp_path, responder):
    responder["failCapture"] = 2
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.INCOMPLETE and result["auditedTargetCount"] == 1
    assert result["failedStage"] == "capture:ema_pants_half"
    assert result["targetAudits"][0]["audit"]["status"] == stage.PASS


def test_later_timeout_cannot_downgrade_a_confirmed_binding_failure(profile, tmp_path, responder):
    def mutate(action, doc):
        if action == "capture":
            doc["bones"][0].update(isNull=True, insideCharacter=False)
    responder.update(mutate=mutate, failCapture=2)
    result = stage.finish_skin_stage(profile, None, tmp_path / "run", True)
    assert result["status"] == stage.FAILED
    assert result["targetAudits"][0]["audit"]["positiveNullBoneIndices"] == [0]


def test_existing_output_is_never_overwritten_or_replayed(profile, tmp_path, responder):
    run = tmp_path / "run"
    stage.finish_skin_stage(profile, None, run, True)
    calls = len(responder["calls"])
    with pytest.raises(FileExistsError):
        stage.finish_skin_stage(profile, None, run, True)
    assert len(responder["calls"]) == calls


def test_cli_preflight_checks_release_without_runtime(profile, tmp_path, monkeypatch):
    checks = []
    monkeypatch.setattr(cli, "validate_runtime_release", lambda: checks.append("release") or {"status": "EXPERIMENTAL"})
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    output = tmp_path / "cli"
    assert cli.main(["--profile", str(path), "--output", str(output), "--preflight"]) == 0
    assert checks == ["release"] and (output / "result.json").is_file()
    assert not Path(profile["deployment"]["gameRoot"]).exists()


def test_cli_release_failure_precedes_runtime_and_output_creation(profile, tmp_path, monkeypatch):
    def fail(): raise ValueError("release drift")
    monkeypatch.setattr(cli, "validate_runtime_release", fail)
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="release drift"):
        cli.main(["--profile", str(path), "--output", str(tmp_path / "never")])
    assert not (tmp_path / "never").exists()


def test_cli_explicit_readonly_runs_without_base_iteration(profile, tmp_path, monkeypatch, responder):
    monkeypatch.setattr(cli, "validate_runtime_release", lambda: {"status": "EXPERIMENTAL"})
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    assert cli.main(["--profile", str(path), "--output", str(tmp_path / "cli")]) == 0
    assert len(responder["calls"]) == 3
