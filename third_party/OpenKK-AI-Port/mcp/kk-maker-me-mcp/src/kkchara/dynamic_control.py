"""Legacy DynamicBoneEditor-compatible KKLive controls; the game must be running.

Preview writes never silently become card or zipmod persistence. Use export for
production handoff, or explicit accessory-only commit_card then native save-card.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import uuid

PARAMETERS = {"damping", "elasticity", "stiffness", "inertia", "radius", "weight", "freezeAxis"}


def validate_request(d):
    action = d["action"]
    if not d.get("expectedCharacterFullname"):
        raise ValueError("Dynamics requires exact card fullname")
    if type(d.get("coordinate")) is not int or not 0 <= d["coordinate"] <= 6:
        raise ValueError("Dynamics coordinate must be 0..6")
    if action not in ("dynamic-inventory", "dynamic-status", "dynamic-begin"):
        if str(uuid.UUID(d.get("dynamicSessionId", ""))) != d.get("dynamicSessionId"):
            raise ValueError("Canonical dynamic session UUID required")
        if type(d.get("expectedDynamicRevision")) is not int or d["expectedDynamicRevision"] < 0:
            raise ValueError("Nonnegative dynamic revision required")
    for name, default, minimum, maximum in (
        ("dynamicLeaseSeconds", 600, 30, 3600), ("dynamicSampleHz", 10, 1, 30),
        ("dynamicDurationSeconds", 10, .1, 60),
    ):
        value = d.get(name, default)
        if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError("Invalid " + name)
    if action in ("dynamic-export", "dynamic-monitor-start") and not d.get("path"):
        raise ValueError("New output path required")
    if d.get("rendererPath") and any(type(d.get(k)) is not int or d[k] == 0
                                    for k in ("expectedRendererInstanceId", "expectedMeshInstanceId")):
        raise ValueError("Exact renderer and mesh identities required")
    if action in ("dynamic-begin", "dynamic-apply"):
        path = Path(d.get("jobPath", ""))
        if not path.is_absolute() or not path.is_file() or path.stat().st_size > 1048576:
            raise ValueError("Absolute dynamics job <=1 MiB required")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest().lower() != d.get("jobSha256", "").lower():
            raise ValueError("Dynamics job checksum differs")
        job = json.loads(content.decode("utf-8-sig"))
        validate_job(job, selection=action == "dynamic-begin")


def validate_job(job, *, selection=False):
    schema = "kkchara.dynamic-selection.v1" if selection else "kkchara.dynamic-patch.v1"
    if not isinstance(job, dict) or job.get("schema") != schema or set(job) != {"schema", "edits"}:
        raise ValueError("Invalid dynamics job schema/fields")
    edits = job["edits"]
    if not isinstance(edits, list) or not 1 <= len(edits) <= 256:
        raise ValueError("Select 1..256 components")
    seen = set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) - {"componentInstanceId", "componentPath", "changes"}:
            raise ValueError("Unknown dynamic edit field")
        identity = edit.get("componentInstanceId")
        if type(identity) is not int or identity == 0 or identity in seen or not isinstance(edit.get("componentPath"), str) or not edit["componentPath"]:
            raise ValueError("Exact unique component identity/path required")
        seen.add(identity)
        changes = edit.get("changes", [])
        if selection:
            if changes:
                raise ValueError("Selection cannot apply changes")
            continue
        if not isinstance(changes, list) or not 1 <= len(changes) <= 7:
            raise ValueError("Supply 1..7 parameter changes")
        names = set()
        for c in changes:
            if not isinstance(c, dict) or set(c) != {"name", "value"} or c["name"] not in PARAMETERS or c["name"] in names:
                raise ValueError("Unsupported or duplicate parameter")
            names.add(c["name"])
            maximum = 3 if c["name"] == "freezeAxis" else 10 if c["name"] == "radius" else 1
            v = c["value"]
            if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= maximum:
                raise ValueError("Parameter outside supported range")
            if c["name"] == "freezeAxis" and v != int(v):
                raise ValueError("Freeze axis must be integer 0..3")


def _call(game, action, payload=None, **kwargs):
    from .maker_control import call
    return call(game, action, payload, **kwargs)


def inventory(game):
    return _call(game, "dynamic-inventory")


def _identity(response):
    return dict(character=response["character"], expectedCharacterInstanceId=response["characterInstanceId"],
                expectedCharacterFullname=response["characterFullname"], coordinate=response["coordinate"])


def _session(response):
    state = response["dynamics"]
    if not state["active"]:
        raise ValueError("Active dynamics session required")
    return dict(_identity(response), dynamicSessionId=state["sessionId"], expectedDynamicRevision=state["revision"])


def _job(game, document):
    from .maker_control import control_root
    validate_job(document, selection=document["schema"] == "kkchara.dynamic-selection.v1")
    directory = control_root(game) / "dynamics" / "jobs"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (str(uuid.uuid4()) + ".json")
    content = json.dumps(document, ensure_ascii=False, allow_nan=False).encode("utf8")
    with path.open("xb") as f:
        f.write(content)
    return dict(jobPath=str(path), jobSha256=hashlib.sha256(content).hexdigest())


def begin(game, inventory_response, component_ids, *, lease_seconds=600):
    rows = {r["componentInstanceId"]: r for r in inventory_response["dynamics"]["components"]}
    edits = [dict(componentInstanceId=i, componentPath=rows[i]["componentPath"]) for i in component_ids]
    job = _job(game, dict(schema="kkchara.dynamic-selection.v1", edits=edits))
    return _call(game, "dynamic-begin", dict(_identity(inventory_response), **job, dynamicLeaseSeconds=lease_seconds))


def apply(game, session_response, changes):
    """changes: {component_instance_id: {'damping': .3, 'stiffness': .8}}.

    Pass the returned response to the next write; stale revisions are rejected.
    """
    rows = {r["componentInstanceId"]: r for r in session_response["dynamics"]["components"]}
    edits = [dict(componentInstanceId=i, componentPath=rows[i]["componentPath"],
                  changes=[dict(name=k, value=v) for k, v in values.items()]) for i, values in changes.items()]
    job = _job(game, dict(schema="kkchara.dynamic-patch.v1", edits=edits))
    return _call(game, "dynamic-apply", dict(_session(session_response), **job))


def export(game, session_response, path, *, require_g4=False):
    payload=dict(_session(session_response),path=str(Path(path).resolve()))
    if require_g4: payload["requireG4"]=True
    return _call(game,"dynamic-export",payload)


def monitor(game, session_response, path, *, seconds=10, hz=10, renderer=None, physics_pose=None):
    payload = dict(_session(session_response), path=str(Path(path).resolve()), dynamicDurationSeconds=seconds, dynamicSampleHz=hz)
    if physics_pose: payload["physicsPose"]=physics_pose
    if renderer:
        payload.update(rendererPath=renderer["path"], expectedRendererInstanceId=renderer["rendererInstanceId"], expectedMeshInstanceId=renderer["meshInstanceId"])
    return _call(game, "dynamic-monitor-start", payload)


def stop_monitor(game, session_response):
    return _call(game, "dynamic-monitor-stop", _session(session_response))


def restore(game, session_response):
    return _call(game, "dynamic-restore", _session(session_response))


def commit_card(game, session_response):
    return _call(game, "dynamic-commit-card", _session(session_response))
