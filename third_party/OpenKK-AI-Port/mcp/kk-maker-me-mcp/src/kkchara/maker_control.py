"""KKLive Maker camera, render, pose, clothing-state, dynamic-bone and native card I/O over the local file queue (KK Legacy V1)."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path
import time
import uuid

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "kkchara"

from .queue_io import publish_json, sha256, wait_json

SCHEMA = "kkchara.live-maker-command.v1"
RESPONSE = "kkchara.live-maker-response.v1"
GAME_ROOTS = {"kk": Path(os.environ.get("KK_GAME_ROOT", "."))}
ACTIONS = (
    "status", "camera-get", "camera-set", "capture", "save-card", "load-card", "coordinate",
    "pose-list", "pose-get", "pose-set", "zipmod-reload",
    "body-state", "body-apply", "body-capture", "body-final-state", "clothes-state",
    "head-inventory", "head-export", "head-fit",
    "dynamic-inventory", "dynamic-status", "dynamic-begin", "dynamic-apply", "dynamic-restore",
    "dynamic-export", "dynamic-monitor-start", "dynamic-monitor-stop", "dynamic-commit-card",
)
READ_ONLY = {"status", "camera-get", "pose-list", "pose-get"}
COMMON = {
    "schema", "requestId", "createdAtUtc", "action", "character",
    "expectedCharacterInstanceId", "expectedCameraInstanceId", "expectedCharacterFullname",
}
FIELDS = {
    "status": set(),
    "camera-get": set(),
    "camera-set": {"target", "rotation", "direction", "fieldOfView", "framing", "width", "height"},
    "capture": {"path", "width", "height", "framing", "background", "useBackground"},
    "save-card": {"path", "portrait", "background", "useBackground", "pureWhiteBackground"},
    "load-card": {"path", "expectedSha256"},
    "coordinate": {"coordinate"},
    "pose-list": set(),
    "pose-get": set(),
    "zipmod-reload": set(),
    "pose-set": {"poseId", "expectedPoseCatalogSha256", "normalizedTime"},
    "body-final-state": {"coordinate", "path", "rendererPath", "expectedRendererInstanceId", "expectedMeshInstanceId"},
    "body-state": {"coordinate", "path"},
    "body-capture": {"coordinate", "path"},
    "body-apply": {"coordinate", "path", "jobPath", "jobSha256", "nativeBust"},
    "clothes-state": {"coordinate", "clothesKind", "clothesState", "shoesType"},
    "head-inventory": {"path"},
    "head-export": {"path"},
    "head-fit": {"path", "jobPath", "jobSha256"},
}
_DYNAMIC_SESSION = {"coordinate", "dynamicSessionId", "expectedDynamicRevision"}
FIELDS.update({
    "dynamic-inventory": {"coordinate"},
    "dynamic-status": {"coordinate"},
    "dynamic-begin": {"coordinate", "jobPath", "jobSha256", "dynamicLeaseSeconds"},
    "dynamic-apply": _DYNAMIC_SESSION | {"jobPath", "jobSha256"},
    "dynamic-restore": _DYNAMIC_SESSION,
    "dynamic-export": _DYNAMIC_SESSION | {"path", "requireG4"},
    "dynamic-monitor-start": _DYNAMIC_SESSION | {
        "path", "physicsPose", "dynamicSampleHz", "dynamicDurationSeconds",
        "rendererPath", "expectedRendererInstanceId", "expectedMeshInstanceId",
    },
    "dynamic-monitor-stop": _DYNAMIC_SESSION,
    "dynamic-commit-card": _DYNAMIC_SESSION,
})


class MakerResponseError(RuntimeError):
    def __init__(self, response, receipt_path):
        self.response = dict(response, receiptPath=str(receipt_path))
        super().__init__(response.get("message") or "Maker command failed: " + str(receipt_path))


def default_game_root() -> Path:
    return Path(os.environ.get("KK_GAME_ROOT", str(GAME_ROOTS["kk"])))


def validate(document):
    d = dict(document)
    if d.get("schema") != SCHEMA or d.get("action") not in ACTIONS:
        raise ValueError("Unsupported Maker schema/action")
    if str(uuid.UUID(d["requestId"])) != d["requestId"]:
        raise ValueError("Canonical request UUID required")
    unknown = set(d) - COMMON - FIELDS.get(d["action"], set())
    if unknown:
        raise ValueError("Unknown fields: " + ", ".join(sorted(unknown)))
    stamp = dt.datetime.fromisoformat(d["createdAtUtc"].replace("Z", "+00:00"))
    if stamp.utcoffset() != dt.timedelta(0):
        raise ValueError("Explicit UTC timestamp required")
    age = (dt.datetime.now(dt.timezone.utc) - stamp).total_seconds()
    if not -5 <= age <= 60:
        raise ValueError("Expired/future request")
    if not isinstance(d.get("character"), str) or not d["character"].strip():
        raise ValueError("Exact Maker character required")
    for key in ("expectedCharacterInstanceId", "expectedCameraInstanceId"):
        if key in d and (type(d[key]) is not int or d[key] == 0):
            raise ValueError("Nonzero integer instance ID required")
    if d["action"] not in READ_ONLY and "expectedCharacterInstanceId" not in d:
        raise ValueError("Character identity guard required")
    if "expectedCharacterFullname" in d and (not isinstance(d["expectedCharacterFullname"], str) or not d["expectedCharacterFullname"]):
        raise ValueError("Expected character fullname must be nonempty")
    if "physicsPose" in d and d["physicsPose"] not in ("stand", "turn", "bend", "sit"):
        raise ValueError("Unknown physicsPose")
    if "requireG4" in d and type(d["requireG4"]) is not bool:
        raise ValueError("requireG4 must be boolean")
    if d["action"].startswith("dynamic-"):
        from .dynamic_control import validate_request
        validate_request(d)
    if d["action"] == "pose-set":
        if not isinstance(d.get("poseId"), str) or not d["poseId"]:
            raise ValueError("Exact catalog poseId required")
        checksum = d.get("expectedPoseCatalogSha256", "")
        if len(checksum) != 64 or any(c not in "0123456789abcdefABCDEF" for c in checksum):
            raise ValueError("Pose catalog checksum required")
        value = d.get("normalizedTime", -1)
        if type(value) not in (int, float) or not math.isfinite(value) or not -1 <= value <= 1:
            raise ValueError("normalizedTime must be finite within -1..1")
    for key in ("target", "rotation", "direction", "background"):
        if key in d:
            n = 4 if key == "background" else 3
            if not isinstance(d[key], (list, tuple)) or len(d[key]) != n:
                raise ValueError(key + " has wrong component count")
            if any(type(v) not in (float, int) or not math.isfinite(v) for v in d[key]):
                raise ValueError(key + " must be finite")
            limit = 360 if key == "rotation" else 100
            if any(v < (0 if key == "background" else -limit) or v > (1 if key == "background" else limit) for v in d[key]):
                raise ValueError(key + " outside supported range")
    for key in ("width", "height"):
        if key in d and (type(d[key]) is not int or not 64 <= d[key] <= 4096):
            raise ValueError("Dimensions must be integers 64..4096")
    if d.get("framing", "current") not in ("current", "head", "body"):
        raise ValueError("Unknown framing mode")
    if d.get("portrait", "preserve") not in ("preserve", "head"):
        raise ValueError("Unknown portrait mode")
    if "useBackground" in d and type(d["useBackground"]) is not bool:
        raise ValueError("useBackground must be boolean")
    if d.get("useBackground") and "background" not in d:
        raise ValueError("background is required")
    if "pureWhiteBackground" in d and type(d["pureWhiteBackground"]) is not bool:
        raise ValueError("pureWhiteBackground must be boolean")
    if d.get("pureWhiteBackground") and (
        d.get("portrait") != "head"
        or not d.get("useBackground")
        or d.get("background") != [1.0, 1.0, 1.0, 1.0]
    ):
        raise ValueError("Pure white requires a fresh head portrait and white background")
    if d["action"] == "camera-set" and d.get("framing", "current") == "current":
        if not all(k in d for k in ("target", "rotation", "direction", "fieldOfView")):
            raise ValueError("Explicit camera vectors and fieldOfView required")
        if d["direction"][2] >= -0.01:
            raise ValueError("Camera direction Z must be negative")
        fov = d["fieldOfView"]
        if type(fov) not in (int, float) or not math.isfinite(fov) or not 5 <= fov <= 100:
            raise ValueError("FOV must be finite within 5..100")
    if d["action"] in ("head-inventory", "head-export", "head-fit") and "path" not in d:
        raise ValueError("Head output path required")
    if d["action"] in ("head-fit", "body-apply"):
        job = Path(d.get("jobPath", ""))
        if (
            not job.is_absolute()
            or not job.is_file()
            or hashlib.sha256(job.read_bytes()).hexdigest() != d.get("jobSha256", "").lower()
        ):
            raise ValueError("Maker job checksum differs or file missing")
    if "nativeBust" in d and type(d["nativeBust"]) is not bool:
        raise ValueError("nativeBust must be boolean")
    if d["action"] == "load-card" or "path" in d:
        path = Path(d.get("path", ""))
        suffix = (
            ".jsonl"
            if d["action"] == "dynamic-monitor-start"
            else ".json"
            if d["action"].startswith("body-") or d["action"] in ("head-inventory", "head-export", "head-fit", "dynamic-export")
            else ".png"
        )
        if not path.is_absolute() or path.suffix.lower() != suffix:
            raise ValueError("Absolute " + suffix + " path required")
        if d["action"] == "load-card":
            expected = d.get("expectedSha256", "")
            if not path.is_file() or len(expected) != 64 or hashlib.sha256(path.read_bytes()).hexdigest().lower() != expected.lower():
                raise ValueError("Card checksum differs or file missing")
        elif not path.parent.is_dir() or path.exists():
            raise FileExistsError("Output must be new and parent must exist")
    if (d["action"].startswith("body-") or d["action"] in ("coordinate", "clothes-state")) and (
        type(d.get("coordinate")) is not int or not 0 <= d["coordinate"] < 7
    ):
        raise ValueError("Coordinate must be 0..6")
    if d["action"] == "clothes-state":
        if "clothesKind" not in d and "shoesType" not in d:
            raise ValueError("A clothing slot or indoor/outdoor selection is required")
        for key, maximum in (("clothesKind", 8), ("clothesState", 3), ("shoesType", 1)):
            if key in d and (type(d[key]) is not int or not 0 <= d[key] <= maximum):
                raise ValueError("Invalid " + key)
        if ("clothesKind" in d) != ("clothesState" in d):
            raise ValueError("Clothing slot and state must be supplied together")
    if d["action"] in ("body-final-state", "body-capture"):
        if "path" not in d:
            raise ValueError("Final-frame output path required")
        if d.get("rendererPath") and any(
            type(d.get(k)) is not int or d[k] == 0
            for k in ("expectedRendererInstanceId", "expectedMeshInstanceId")
        ):
            raise ValueError("Renderer and mesh identity guards required")
    return d


def control_root(game_root):
    return Path(game_root).resolve() / "UserData/KKChara/live/maker"


def _save_portrait_camera(game_root, data, camera_choice, *, timeout, auto_guard):
    """Apply the standard three-quarter portrait angle; native head framing sets distance."""
    if camera_choice == "current":
        return _call(game_root, "save-card", data, timeout=timeout, auto_guard=auto_guard)
    identity = {
        k: data[k]
        for k in ("character", "expectedCharacterInstanceId", "expectedCameraInstanceId", "expectedCharacterFullname")
        if k in data
    }
    old = _call(game_root, "camera-get", identity, timeout=timeout)
    identity.update(
        expectedCharacterInstanceId=old["characterInstanceId"],
        expectedCameraInstanceId=old["cameraInstanceId"],
        expectedCharacterFullname=old["characterFullname"],
    )
    original = {k: old[k] for k in ("target", "rotation", "direction", "fieldOfView")}
    selected = dict(original, rotation=[-20.0, 155.0, 0.0], fieldOfView=23.0)
    try:
        _call(game_root, "camera-set", dict(identity, **selected), timeout=timeout)
        result = _call(game_root, "save-card", dict(data, **identity), timeout=timeout, auto_guard=auto_guard)
        result["portraitCameraPolicy"] = dict(
            preset="standard-three-quarter",
            rotation=selected["rotation"],
            fieldOfView=23.0,
            framing="native-skinned-face",
        )
    finally:
        _call(game_root, "camera-set", dict(identity, **original), timeout=timeout)
    result["portraitCameraPolicy"]["previousCameraRestored"] = True
    return result


def call(game_root, action, payload=None, *, timeout=30, auto_guard=True, game="kk"):
    """Invoke a Koikatsu (KK) Maker queue action.

    New card photographs default to Standing 1, white background, and the standard portrait angle.
    Explicit portrait=preserve keeps backup/archival photographs intact.
    """
    data = dict(payload or {})
    if game != "kk":
        raise ValueError("OpenKK-AI-Port Legacy V1 supports game='kk' only")
    if action != "save-card" or data.get("portrait") == "preserve":
        return _call(game_root, action, data, timeout=timeout, auto_guard=auto_guard)
    data.setdefault("character", "chaF_001")
    return _save_portrait(game_root, data, timeout=timeout, auto_guard=auto_guard)


def _save_portrait(game_root, data, *, timeout, auto_guard):
    data.setdefault("portrait", "head")
    pose_choice = data.pop("portraitPose", "standing1")
    camera_choice = data.pop("portraitCamera", "standard-three-quarter")
    if camera_choice not in ("standard-three-quarter", "karenina-v7", "current"):
        raise ValueError("Unknown portrait camera preset")
    data.setdefault("useBackground", True)
    if data["useBackground"]:
        data.setdefault("background", [1.0, 1.0, 1.0, 1.0])
    data.setdefault("pureWhiteBackground", data["useBackground"] and data.get("background") == [1.0, 1.0, 1.0, 1.0])
    if pose_choice == "current":
        return _save_portrait_camera(game_root, data, camera_choice, timeout=timeout, auto_guard=auto_guard)
    identity = {
        k: data[k]
        for k in ("character", "expectedCharacterInstanceId", "expectedCameraInstanceId", "expectedCharacterFullname")
        if k in data
    }
    old = _call(game_root, "pose-get", identity, timeout=timeout)
    identity.update(
        expectedCharacterInstanceId=old["characterInstanceId"],
        expectedCameraInstanceId=old["cameraInstanceId"],
        expectedCharacterFullname=old["characterFullname"],
    )
    catalog = _call(game_root, "pose-list", identity, timeout=timeout)
    if pose_choice == "standing1":
        matches = [
            p
            for p in catalog["poses"]
            if p["state"] == "Stand_00_00"
            and p["asset"] == "custom_pose"
            and p["bundle"] == "custom/custompose.unity3d"
        ]
    else:
        matches = [p for p in catalog["poses"] if p["id"] == pose_choice]
    if len(matches) != 1 or not (old.get("pose") or {}).get("id"):
        raise ValueError("Unique portrait pose and restorable current pose required")
    data.update(identity)
    guard = dict(identity, expectedPoseCatalogSha256=catalog["poseCatalogSha256"])
    validate(
        dict(
            data,
            schema=SCHEMA,
            requestId=str(uuid.uuid4()),
            action="save-card",
            createdAtUtc=dt.datetime.now(dt.timezone.utc).isoformat(),
        )
    )
    _call(game_root, "pose-set", dict(guard, poseId=matches[0]["id"], normalizedTime=0.0), timeout=timeout)
    try:
        result = _save_portrait_camera(game_root, data, camera_choice, timeout=timeout, auto_guard=auto_guard)
        result["portraitPolicy"] = dict(
            pose=matches[0],
            normalizedTime=0.0,
            background=data.get("background"),
            useBackground=data["useBackground"],
            pureWhiteBackground=data["pureWhiteBackground"],
        )
    finally:
        _call(
            game_root,
            "pose-set",
            dict(guard, poseId=old["pose"]["id"], normalizedTime=old.get("normalizedTime", 0.0) % 1.0),
            timeout=timeout,
        )
    result["portraitPolicy"]["previousPoseRestored"] = True
    return result


def _call(game_root, action, payload=None, *, timeout=30, auto_guard=True):
    """A timeout is an unknown outcome; keep the request ID and do not blindly retry writes."""
    data = dict(payload or {})
    if set(data) & {"schema", "requestId", "createdAtUtc", "action"}:
        raise ValueError("Payload cannot replace protocol identity")
    data.setdefault("character", "chaF_001")
    if auto_guard and action not in READ_ONLY:
        current = _call(
            game_root,
            "pose-list" if action == "pose-set" else "status",
            {"character": data["character"]},
            timeout=timeout,
            auto_guard=False,
        )
        if data.get("pureWhiteBackground") and tuple(map(int, current["serviceVersion"].split("."))) < (0, 18, 1):
            raise RuntimeError("Pure-white portraits require Maker service 0.18.1 or newer")
        data.setdefault("expectedCharacterInstanceId", current["characterInstanceId"])
        data.setdefault("expectedCameraInstanceId", current["cameraInstanceId"])
        if action.startswith("dynamic-"):
            if action not in current.get("capabilities", []):
                raise RuntimeError("Loaded Maker service does not support dynamics; install/load Maker 0.19.0+")
            data.setdefault("coordinate", current["coordinate"])
        if action.startswith("body-"):
            data.setdefault("coordinate", current["coordinate"])
        if action == "clothes-state":
            data.setdefault("coordinate", current["coordinate"])
        if current.get("characterFullname"):
            data.setdefault("expectedCharacterFullname", current["characterFullname"])
        if action == "pose-set":
            data.setdefault("expectedPoseCatalogSha256", current["poseCatalogSha256"])
    if action == "load-card" and "expectedSha256" not in data:
        data["expectedSha256"] = hashlib.sha256(Path(data["path"]).read_bytes()).hexdigest()
    return _submit(game_root, action, data, timeout=timeout, validator=validate)


def _submit(game_root, action, data, *, timeout, validator=None):
    identifier = str(uuid.uuid4())
    document = dict(
        data,
        schema=SCHEMA,
        requestId=identifier,
        action=action,
        createdAtUtc=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )
    if validator:
        document = validator(document)
    root = control_root(game_root)
    if not (root / "requests").is_dir():
        raise RuntimeError("Maker service queue is unavailable at " + str(root))
    publish_json(root / "requests" / (identifier + ".json"), document, max_bytes=65536)
    output = root / "responses" / (identifier + ".json")
    response = wait_json(output, time.monotonic() + timeout)
    if (
        not isinstance(response, dict)
        or response.get("schema") != RESPONSE
        or response.get("requestId") != identifier
        or response.get("action") != action
    ):
        raise RuntimeError("Maker response identity differs: " + str(output))
    if response.get("status") != "ok":
        raise MakerResponseError(response, output)
    if response.get("outputPath") and response.get("sha256"):
        if sha256(response["outputPath"]) != response["sha256"].lower():
            raise RuntimeError("Runtime output checksum differs")
    response["receiptPath"] = str(output)
    return response


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=sorted(ACTIONS))
    p.add_argument("--game", choices=("kk",), default="kk")
    p.add_argument("--game-root", type=Path)
    p.add_argument("--job", type=Path, help="Action payload JSON; no shell or UI automation")
    p.add_argument("--output", type=Path, help="Save returned receipt as a new JSON file")
    p.add_argument("--timeout", type=float, default=90, help="Response wait; a timeout is an unknown outcome")
    args = p.parse_args(argv)
    payload = json.loads(args.job.read_text(encoding="utf-8-sig")) if args.job else {}
    try:
        result = call(args.game_root or default_game_root(), args.action, payload, timeout=args.timeout, game=args.game)
    except MakerResponseError as exc:
        print(json.dumps(exc.response, ensure_ascii=False, indent=2))
        return 1
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
