"""Optional read-only KKLive renderer-binding audit after a confirmed reload."""
from __future__ import annotations

import json
import math
from pathlib import Path
import time
import uuid

from .runtime_skin_audit_v001 import audit_capture
from .util import atomic_json_new


CONFIG_KEYS = {"enabled", "character", "coordinateType", "rendererPrefix", "targets", "includeGeometry", "timeoutSeconds"}
PASS = "PASS_RUNTIME_SKIN_BINDING_V001"
FAILED = "FAILED_RUNTIME_SKIN_BINDING"
INCOMPLETE = "INCOMPLETE_RUNTIME_SKIN_CAPTURE"
PENDING = "POST_SKIN_PENDING_RUNTIME_AUDIT"


def _config(profile):
    config = profile.get("postSkinAudit")
    if config is None:
        return None
    if not isinstance(config, dict) or set(config) - CONFIG_KEYS or type(config.get("enabled")) is not bool:
        raise ValueError("Invalid or unknown postSkinAudit configuration")
    if not config["enabled"]:
        return config
    for name in ("character", "rendererPrefix"):
        if not isinstance(config.get(name), str) or not config[name].strip():
            raise ValueError("postSkinAudit requires nonempty " + name)
    if type(config.get("coordinateType")) is not int or config["coordinateType"] < 0:
        raise ValueError("postSkinAudit.coordinateType must be an explicit nonnegative integer")
    if type(config.get("includeGeometry", False)) is not bool:
        raise ValueError("postSkinAudit.includeGeometry must be boolean")
    timeout = config.get("timeoutSeconds", 15)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 0 < timeout <= 30:
        raise ValueError("postSkinAudit.timeoutSeconds must be >0 and <=30")
    targets = config.get("targets")
    if not isinstance(targets, list) or not targets:
        raise ValueError("postSkinAudit requires explicit nonempty targets")
    names = set()
    for row in targets:
        if not isinstance(row, dict) or set(row) - {"name", "vertexCount"}:
            raise ValueError("Unknown postSkinAudit target fields")
        name = row.get("name")
        if not isinstance(name, str) or not name.strip() or not name.startswith(config["rendererPrefix"]):
            raise ValueError("Each exact target name must belong to rendererPrefix")
        if name in names:
            raise ValueError("Duplicate postSkinAudit target name")
        names.add(name)
        if "vertexCount" in row and (type(row["vertexCount"]) is not int or row["vertexCount"] <= 0):
            raise ValueError("Target vertexCount must be a positive integer")
    raw_game = profile.get("deployment", {}).get("gameRoot")
    if not isinstance(raw_game, str) or not Path(raw_game).is_absolute():
        raise ValueError("postSkinAudit requires an absolute deployment.gameRoot")
    return config


def preflight_skin_stage(profile):
    """Configuration-only; no filesystem discovery or runtime request."""
    config = _config(profile)
    if config is None:
        return {"status": "NOT_CONFIGURED", "runtimeRequestsSent": False}
    if not config["enabled"]:
        return {"status": "DISABLED_BY_PROFILE", "runtimeRequestsSent": False}
    return {"status": "POST_SKIN_PREFLIGHT_READY", "targetCount": len(config["targets"]),
            "includeGeometry": config.get("includeGeometry", False), "runtimeRequestsSent": False}


def _pending_reason(deployment, explicit_runtime, defer):
    if defer:
        return "Runtime skin audit explicitly deferred; no request sent"
    if explicit_runtime:
        return None
    if not isinstance(deployment, dict) or deployment.get("deployed", deployment.get("diskDeployed", False)) is not True:
        return "Deployment is not confirmed; use an explicit read-only audit after loading the clothing"
    # Same refresh boundary as KKCharaMainTextureReplayV001/pipeline_stage_v001.py.
    if deployment.get("reloadReported") is not True:
        return "Hot reload has not been confirmed"
    reload = deployment.get("reload") or {}
    if not isinstance(reload, dict) or reload.get("failed") or reload.get("refreshFailures") or reload.get("restoreWarnings"):
        return "Hot reload reported loading, refresh or restoration errors"
    if (reload.get("status") != "REGISTRY_AND_CHARACTER_REFRESH_REPORTED_AWAIT_VISUAL_CONFIRMATION"
            or type(reload.get("refreshedCharacters")) is not int or reload["refreshedCharacters"] < 1):
        return "Hot reload does not confirm a character refresh"
    return None


def _request_rig(game, action, payload, *, timeout):
    # Existing local client, imported only once an actual runtime read is allowed.
    from kkchara.rig_debug import request_rig
    return request_rig(game, action, payload, timeout=timeout)


def _read_response(game, response, action):
    if (not isinstance(response, dict) or response.get("schema") != "kkchara.live-rig-response.v1"
            or response.get("action") != action or response.get("status") != "ok"):
        raise ValueError("KKLive response schema/action/status differs from current request")
    identifier = response.get("requestId")
    if not isinstance(identifier, str) or str(uuid.UUID(identifier)) != identifier:
        raise ValueError("KKLive response requestId is not a canonical UUID")
    if response.get("previewActive") is True:
        raise ValueError("An active temporary bone preview cannot establish the accepted binding state")
    capture_root = (game / "UserData/KKChara/live/rig/captures").resolve()
    path = Path(response.get("capturePath", ""))
    if not path.is_absolute():
        raise ValueError("KKLive capturePath must be absolute")
    path = path.resolve()
    if path.parent != capture_root or path.name != identifier + ".json":
        raise ValueError("KKLive capturePath does not match this response inside its captures directory")
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    schema = "kkchara.live-rig-inventory.v1" if action == "inventory" else "kkchara.live-rig-capture.v1"
    if not isinstance(document, dict) or document.get("schema") != schema:
        raise ValueError("KKLive capture document schema differs")
    # InventoryJson intentionally records a null requestId; file identity is its guard.
    if action == "capture" and document.get("requestId") != identifier:
        raise ValueError("KKLive capture document requestId differs")
    if action == "inventory" and document.get("requestId") not in (None, identifier):
        raise ValueError("KKLive inventory document requestId differs")
    return document, path


def _resolve_all(inventory, config):
    character = inventory.get("character") or {}
    if (character.get("name") != config["character"] or character.get("coordinateType") != config["coordinateType"]
            or type(character.get("instanceId")) is not int or character["instanceId"] == 0):
        raise ValueError("KKLive inventory character/coordinate identity differs")
    if (inventory.get("captureMode") != "READ_ONLY" or type(inventory.get("frameStart")) is not int
            or inventory["frameStart"] < 0 or type(inventory.get("frameEnd")) is not int
            or inventory.get("frameStart") != inventory.get("frameEnd")):
        raise ValueError("KKLive inventory is not a same-frame read-only snapshot")
    rows = inventory.get("renderers")
    if not isinstance(rows, list):
        raise ValueError("KKLive inventory has no renderer list")
    selected = []
    for target in config["targets"]:
        matches = [r for r in rows if isinstance(r, dict) and r.get("name") == target["name"]]
        if len(matches) != 1:
            raise ValueError("Exact renderer name must match once: " + target["name"])
        row = matches[0]
        mesh = row.get("mesh") or {}
        if (not isinstance(row.get("path"), str) or not row["path"]
                or type(row.get("instanceId")) is not int or row["instanceId"] == 0
                or type(mesh.get("instanceId")) is not int or mesh["instanceId"] == 0
                or type(mesh.get("vertexCount")) is not int or mesh["vertexCount"] <= 0):
            raise ValueError("Runtime renderer/mesh identity is incomplete: " + target["name"])
        if "vertexCount" in target and mesh["vertexCount"] != target["vertexCount"]:
            raise ValueError("Runtime vertexCount differs from target: " + target["name"])
        selected.append(row)
    if len({r["instanceId"] for r in selected}) != len(selected) or len({r["path"] for r in selected}) != len(selected):
        raise ValueError("Configured names resolve to duplicated renderer identities")
    return character, selected


def finish_skin_stage(profile, deployment, run_root, explicit_runtime=False, defer=False):
    """Read current character skin bindings; never deploy, mutate, or save cards."""
    ready = preflight_skin_stage(profile)
    if ready["status"] in {"NOT_CONFIGURED", "DISABLED_BY_PROFILE"}:
        return ready
    config = _config(profile)
    output = Path(run_root).resolve() / "post-skin"
    output.mkdir(parents=True, exist_ok=False)
    result = {"schema": "kkchara.post-runtime-skin-audit.v1", "status": PENDING,
              "receipt": str(output / "receipt.json"), "requestsSent": 0, "runtimeRequestsSent": False,
              "readOnly": True, "runtimeApplied": False, "cardSaved": False, "packageIdentityProven": False,
              "cpuSkinningChecked": False, "visualProven": False, "gameVisibleProven": False,
              "explicitRuntime": bool(explicit_runtime), "targetAudits": [], "targetCount": len(config["targets"])}
    reason = _pending_reason(deployment, explicit_runtime, defer)
    if reason:
        result["reason"] = reason
        atomic_json_new(output / "receipt.json", result)
        return result
    started, phase = time.perf_counter(), "inventory"
    game = Path(profile["deployment"]["gameRoot"]).resolve()
    try:
        def request(action, payload):
            result["requestsSent"] += 1
            result["runtimeRequestsSent"] = True
            response = _request_rig(game, action, payload, timeout=config.get("timeoutSeconds", 15))
            document, path = _read_response(game, response, action)
            return document, path
        inventory, path = request("inventory", {"character": config["character"]})
        atomic_json_new(output / "inventory.json", inventory)
        result["inventoryCapturePath"] = str(path)
        phase = "resolve-all-targets"
        character, selected = _resolve_all(inventory, config)
        for index, renderer in enumerate(selected):
            phase = "capture:" + renderer["name"]
            payload = {"character": config["character"], "rendererPath": renderer["path"],
                       "expectedRendererInstanceId": renderer["instanceId"],
                       "expectedMeshInstanceId": renderer["mesh"]["instanceId"],
                       "includeGeometry": config.get("includeGeometry", False)}
            capture, path = request("capture", payload)
            atomic_json_new(output / ("capture-" + str(index) + ".json"), capture)
            if (capture.get("character") or {}).get("instanceId") != character["instanceId"]:
                raise ValueError("Character instance changed after inventory")
            expected = {"characterName": config["character"], "coordinateType": config["coordinateType"],
                        "rendererName": renderer["name"], "rendererPath": renderer["path"],
                        "rendererInstanceId": renderer["instanceId"], "meshInstanceId": renderer["mesh"]["instanceId"],
                        "vertexCount": renderer["mesh"]["vertexCount"]}
            audited = audit_capture(capture, expected)
            if capture.get("geometryIncluded") is not config.get("includeGeometry", False):
                audited.update(status=FAILED)
                audited["issues"].append({"code": "REQUEST_GEOMETRY_MODE_MISMATCH", "severity": "error",
                                           "message": "Capture geometry mode differs from the request"})
            result["targetAudits"].append({"name": renderer["name"], "capturePath": str(path), "audit": audited})
            atomic_json_new(output / ("audit-" + str(index) + ".json"), audited)
        statuses = {row["audit"]["status"] for row in result["targetAudits"]}
        result["status"] = FAILED if FAILED in statuses else INCOMPLETE if statuses != {PASS} else PASS
    except Exception as exc:
        known_failure = any(row["audit"]["status"] == FAILED for row in result["targetAudits"])
        result.update(status=INCOMPLETE if isinstance(exc, (TimeoutError, FileNotFoundError)) and not known_failure else FAILED,
                      failedStage=phase, reason=str(exc))
    result["seconds"] = round(time.perf_counter() - started, 3)
    result["auditedTargetCount"] = len(result["targetAudits"])
    atomic_json_new(output / "receipt.json", result)
    return result
