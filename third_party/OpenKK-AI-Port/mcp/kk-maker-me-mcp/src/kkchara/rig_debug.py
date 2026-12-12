"""Local, file-based commands for KKLive's bounded rig diagnostics.

This client never loads game assemblies or modifies Unity objects itself.
Only the runtime may capture, create temporary previews, or restore them.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np

REQUEST_SCHEMA = "kkchara.live-rig-command.v1"
RESPONSE_SCHEMA = "kkchara.live-rig-response.v1"
CAPTURE_SCHEMA = "kkchara.live-rig-capture.v1"
ACTIONS = ("inventory", "capture", "preview-bone", "preview-bindpose", "restore", "status")
_GUARDED = {"capture", "preview-bone", "preview-bindpose"}
_COMMON = {"schema", "requestId", "action", "character", "createdAtUtc", "ttlSeconds"}
_GUARDS = {"rendererPath", "expectedRendererInstanceId", "expectedMeshInstanceId"}
_FIELDS = {
    "inventory": set(), "status": set(), "restore": set(),
    "capture": _GUARDS | {"includeGeometry"},
    "preview-bone": _GUARDS | {"boneIndex", "expectedBoneInstanceId", "position", "rotation", "scale"},
    "preview-bindpose": _GUARDS | {"boneIndex", "expectedBoneInstanceId", "bindpose"},
}


class RigDebugError(RuntimeError):
    def __init__(self, message: str, response: dict | None = None):
        super().__init__(message)
        self.response = response


def _uuid(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("requestId must be a canonical UUID string")
    try:
        identifier = str(uuid.UUID(value))
    except (ValueError, AttributeError) as exc:
        raise ValueError("requestId must be a canonical UUID string") from exc
    if value != identifier:
        raise ValueError("requestId must be lowercase, hyphenated canonical UUID")
    return identifier


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be finite numeric data")
    return float(value)


def _vector(value: Any, count: int, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != count:
        raise ValueError(f"{name} requires {count} components")
    return [_finite(component, name) for component in value]


def _integer(value: Any, name: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or (minimum is not None and value < minimum):
        raise ValueError(f"{name} must be an integer" + (f" >= {minimum}" if minimum is not None else ""))
    return value


def _utc(value: Any) -> dt.datetime:
    if not isinstance(value, str):
        raise ValueError("createdAtUtc must be UTC ISO8601")
    try:
        stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("createdAtUtc must be UTC ISO8601") from exc
    if stamp.tzinfo is None or stamp.utcoffset() != dt.timedelta(0):
        raise ValueError("createdAtUtc must explicitly use UTC")
    return stamp


def validate_request(document: dict, *, now: dt.datetime | None = None) -> dict:
    """Validate and normalize without touching files or the caller's object."""
    if not isinstance(document, dict) or document.get("schema") != REQUEST_SCHEMA:
        raise ValueError(f"request schema must be {REQUEST_SCHEMA}")
    result = copy.deepcopy(document)
    _uuid(result.get("requestId"))
    action = result.get("action")
    if action not in ACTIONS:
        raise ValueError("unsupported rig action")
    unknown = set(result) - _COMMON - _FIELDS[action]
    if unknown:
        raise ValueError("unsupported request fields: " + ", ".join(sorted(unknown)))
    character = result.get("character")
    if action not in ("restore", "status") or character is not None:
        if (not isinstance(character, str) or not character or character != character.strip()
                or any(c in character for c in "\r\n\t/*?\\")):
            raise ValueError("character must be one exact nonempty character name")
    age = ((now or dt.datetime.now(dt.timezone.utc)) - _utc(result.get("createdAtUtc"))).total_seconds()
    if age > 60 or age < -5:
        raise ValueError("request is stale (>60 seconds) or from the future (>5 seconds)")
    ttl = _integer(result.setdefault("ttlSeconds", 15), "ttlSeconds", minimum=1)
    if ttl > 60:
        raise ValueError("ttlSeconds must be between 1 and 60")
    if action in _GUARDED:
        path = result.get("rendererPath")
        if (not isinstance(path, str)
                or not re.fullmatch(r"[^/\[\]\r\n\t\\]+\[\d+\](?:/[^/\[\]\r\n\t\\]+\[\d+\])*", path)
                or any(part.rsplit("[", 1)[0] in (".", "..") for part in path.split("/"))):
            raise ValueError("rendererPath must be the exact canonical name[siblingIndex]/... path from inventory")
        guard_fields = ["expectedRendererInstanceId", "expectedMeshInstanceId"]
        if action.startswith("preview-"):
            guard_fields.append("expectedBoneInstanceId")
        for field in guard_fields:
            instance = _integer(result.get(field), field)
            if instance == 0 or not -(2**31) <= instance < 2**31:
                raise ValueError(field + " must be a nonzero Unity Int32 instance ID")
    if action == "capture":
        if not isinstance(result.setdefault("includeGeometry", True), bool):
            raise ValueError("includeGeometry must be boolean")
    if action.startswith("preview-"):
        _integer(result.get("boneIndex"), "boneIndex", minimum=0)
    if action == "preview-bone":
        for name, default, lower, upper in (
            ("position", [0, 0, 0], -.05, .05),
            ("rotation", [0, 0, 0], -30, 30),
            ("scale", [1, 1, 1], .5, 2),
        ):
            values = _vector(result.get(name, default), 3, name)
            if any(v < lower or v > upper for v in values):
                raise ValueError(f"{name} components must be between {lower} and {upper}")
            result[name] = values
    if action == "preview-bindpose":
        matrix = _vector(result.get("bindpose"), 16, "bindpose")
        if any(abs(value) > 1000 for value in matrix):
            raise ValueError("bindpose element magnitude must not exceed 1000")
        if any(abs(value - expected) > 1e-6 for value, expected in zip(matrix[12:], (0, 0, 0, 1))):
            raise ValueError("bindpose must be affine row-major with last row 0,0,0,1 within 1e-6")
        linear = np.array(matrix).reshape(4, 4)[:3, :3]
        sign, logdet = np.linalg.slogdet(linear)
        if sign == 0 or not np.isfinite(logdet):
            raise ValueError("bindpose upper 3x3 must be nonsingular")
        result["bindpose"] = matrix
    return result


def rig_control_root(game_root: str | Path) -> Path:
    return Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "live" / "rig"


def submit_rig_request(game_root: str | Path, action: str, payload: dict | None = None,
                       *, request_id: str | None = None) -> tuple[str, Path]:
    """Publish a complete request atomically without replacing any prior file."""
    supplied = dict(payload or {})
    if set(supplied) & {"schema", "requestId", "action"}:
        raise ValueError("payload cannot override schema, requestId or action")
    identifier = _uuid(request_id or str(uuid.uuid4()))
    supplied.setdefault("createdAtUtc", dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"))
    document = validate_request({**supplied, "schema": REQUEST_SCHEMA, "requestId": identifier, "action": action})
    if not Path(game_root).expanduser().is_dir():
        raise FileNotFoundError("game root directory does not exist")
    root = rig_control_root(game_root)
    destination = root / "requests" / f"{identifier}.json"
    if destination.exists() or (root / "responses" / f"{identifier}.json").exists():
        raise FileExistsError("request UUID was already used")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.parent / f".{identifier}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(document, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # link() is an atomic publish-if-absent on NTFS and POSIX. replace()
        # would overwrite another request; POSIX rename() can do so as well.
        os.link(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return identifier, destination


def wait_for_rig_response(game_root: str | Path, request_id: str, *, timeout: float = 30,
                          poll_interval: float = .05, expected_action: str | None = None) -> dict:
    identifier = _uuid(request_id)
    timeout = _finite(timeout, "timeout")
    interval = _finite(poll_interval, "poll_interval")
    if not 0 <= timeout <= 120 or not 0 < interval <= 1:
        raise ValueError("timeout must be 0..120 seconds and poll_interval >0..1 seconds")
    path = rig_control_root(game_root) / "responses" / f"{identifier}.json"
    deadline = time.monotonic() + timeout
    while True:
        if path.is_file():
            document = json.loads(path.read_text(encoding="utf-8-sig"))
            if document.get("schema") != RESPONSE_SCHEMA or document.get("requestId") != identifier:
                raise RigDebugError("response schema or requestId differs", document)
            if document.get("action") not in ACTIONS or (
                    expected_action is not None and document.get("action") != expected_action):
                raise RigDebugError("response action differs", document)
            if document.get("status") != "ok":
                raise RigDebugError(str(document.get("message") or "runtime rig request failed"), document)
            return document
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"no rig response for {identifier} within {timeout:g} seconds")
        time.sleep(min(interval, remaining))


def request_rig(game_root: str | Path, action: str, payload: dict | None = None,
                *, timeout: float = 30) -> dict:
    if not 0 <= _finite(timeout, "timeout") <= 120:
        raise ValueError("timeout must be 0..120 seconds")
    identifier, _ = submit_rig_request(game_root, action, payload)
    return wait_for_rig_response(game_root, identifier, timeout=timeout, expected_action=action)


def _snapshot(value: str | Path | dict) -> dict:
    document = value if isinstance(value, dict) else json.loads(Path(value).read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict) or document.get("schema") != CAPTURE_SCHEMA:
        raise ValueError(f"snapshot schema must be {CAPTURE_SCHEMA}")
    for key in ("character", "renderer", "mesh", "bones", "bindposes"):
        if key not in document:
            raise ValueError("snapshot missing " + key)
    _array(document["bindposes"], (len(document["bones"]), 16), "bindposes")
    return document


def _array(value: Any, shape: tuple[int, ...], name: str) -> np.ndarray:
    array = np.asarray(value, dtype=float)
    if array.shape != shape or not np.isfinite(array).all():
        raise ValueError(f"{name} must be finite with shape {shape}, got {array.shape}")
    return array


def _skin_check(snapshot: dict, tolerance: float) -> dict:
    fields = ("vertices", "boneIndices", "boneWeights", "bakedVerticesLocal", "bakedVerticesRoot")
    available = [snapshot.get(key) is not None for key in fields]
    if not any(available):
        return {"status": "NOT_AVAILABLE", "reason": "capture omitted geometry"}
    if not all(available):
        raise ValueError("capture contains only part of the required geometry arrays")
    renderer = snapshot["renderer"]
    shape_weights = renderer.get("blendShapeWeights", [])
    if not isinstance(shape_weights, (list, tuple)):
        raise ValueError("renderer.blendShapeWeights must be an array")
    active_shapes = [index for index, value in enumerate(shape_weights)
                     if _finite(value, "blendShapeWeight") != 0]
    if active_shapes:
        return {"status": "UNSUPPORTED_ACTIVE_BLENDSHAPES", "activeBlendShapeIndices": active_shapes,
                "reason": "CPU checker does not apply blend-shape deltas"}
    quality = _integer(renderer.get("quality", 4), "renderer.quality")
    global_quality = _integer(renderer.get("qualityBlendWeights", 4), "renderer.qualityBlendWeights")
    effective_quality = global_quality if quality == 0 else quality
    if effective_quality != 4:
        return {"status": "UNSUPPORTED_SKIN_QUALITY", "rendererQuality": quality,
                "qualityBlendWeights": global_quality, "effectiveQuality": effective_quality,
                "reason": "CPU checker implements four-influence skinning only"}
    n = _integer(snapshot["mesh"]["vertexCount"], "vertexCount", minimum=1)
    bone_count = len(snapshot["bones"])
    positions = _array(snapshot["vertices"], (n, 3), "vertices")
    weights = _array(snapshot["boneWeights"], (n, 4), "boneWeights")
    raw_indices = _array(snapshot["boneIndices"], (n, 4), "boneIndices")
    if not np.equal(raw_indices, np.floor(raw_indices)).all() or (raw_indices < 0).any():
        raise ValueError("boneIndices must be nonnegative integers")
    indices = raw_indices.astype(np.int64)
    if (indices >= bone_count).any() or (weights < 0).any():
        raise ValueError("bone index out of range or negative bone weight")
    if float(np.abs(weights.sum(axis=1) - 1).max()) > .001:
        raise ValueError("vertex bone weights do not sum to one")
    worlds = []
    for index, bone in enumerate(snapshot["bones"]):
        if bone.get("index") != index:
            raise ValueError("bone inventory indices are not ordered")
        if bone.get("isNull"):
            if np.any((indices == index) & (weights > 0)):
                return {"status": "UNRESOLVED_POSITIVE_BONES", "boneIndex": index}
            worlds.append(np.eye(4))
        else:
            worlds.append(_array(bone["currentRootMatrix"], (16,), "bone currentRootMatrix").reshape(4, 4))
    binds = _array(snapshot["bindposes"], (bone_count, 16), "bindposes").reshape(-1, 4, 4)
    skin = np.array(worlds) @ binds
    homogeneous = np.column_stack((positions, np.ones(n)))
    predicted = np.zeros((n, 4))
    for column in range(4):
        predicted += weights[:, column, None] * np.einsum("vij,vj->vi", skin[indices[:, column]], homogeneous)
    baked = _array(snapshot["bakedVerticesRoot"], (n, 3), "bakedVerticesRoot")
    local = _array(snapshot["bakedVerticesLocal"], (n, 3), "bakedVerticesLocal")
    host = _array(snapshot["renderer"]["host"]["currentRootMatrix"], (16,), "renderer host").reshape(4, 4)
    root_from_local = (host @ np.column_stack((local, np.ones(n))).T).T[:, :3]
    error = np.linalg.norm(predicted[:, :3] - baked, axis=1)
    root_delta = np.linalg.norm(root_from_local - baked, axis=1)
    maximum = float(error.max())
    return {"status": "MATCH" if max(maximum, float(root_delta.max())) <= tolerance else "MISMATCH",
            "vertexCount": n, "maxErrorMeters": maximum, "meanErrorMeters": float(error.mean()),
            "bakedLocalToRootMaxErrorMeters": float(root_delta.max())}


def compare_snapshots(left: str | Path | dict, right: str | Path | dict,
                      *, tolerance: float = .001) -> dict:
    """Compare supplied capture data offline; never infer missing geometry PASS."""
    tolerance = _finite(tolerance, "tolerance")
    if tolerance < 0:
        raise ValueError("tolerance cannot be negative")
    a, b = _snapshot(left), _snapshot(right)
    changes: dict[str, Any] = {}
    for label, av, bv in (
        ("character", a["character"]["name"], b["character"]["name"]),
        ("rendererPath", a["renderer"]["path"], b["renderer"]["path"]),
        ("vertexCount", a["mesh"]["vertexCount"], b["mesh"]["vertexCount"]),
    ):
        if av != bv:
            changes[label] = {"left": av, "right": bv}
    ap = [None if row.get("isNull") else row["path"] for row in a["bones"]]
    bp = [None if row.get("isNull") else row["path"] for row in b["bones"]]
    if ap != bp:
        changes["orderedBonePaths"] = {"left": ap, "right": bp}
    bone_deltas = []
    for index, (ab, bb) in enumerate(zip(a["bones"], b["bones"])):
        if ab.get("isNull") or bb.get("isNull"):
            continue
        aa = _array(ab["currentRootMatrix"], (16,), "bone currentRootMatrix")
        ba = _array(bb["currentRootMatrix"], (16,), "bone currentRootMatrix")
        maximum = float(np.abs(aa - ba).max())
        bone_deltas.append({"index": index, "leftPath": ab["path"], "rightPath": bb["path"],
                            "currentRootMatrixMaxAbsDelta": maximum})
        if maximum > tolerance:
            changes.setdefault("boneTransforms", []).append(index)
    deltas = {}
    for name in ("bindposes", "boneIndices", "boneWeights", "vertices", "bakedVerticesRoot"):
        av, bv = a.get(name), b.get(name)
        if av is None or bv is None:
            deltas[name] = {"status": "NOT_AVAILABLE"}
            if (av is None) != (bv is None):
                changes[name] = "availability differs"
            continue
        aa, bb = np.asarray(av, dtype=float), np.asarray(bv, dtype=float)
        if not np.isfinite(aa).all() or not np.isfinite(bb).all():
            raise ValueError(name + " contains nonfinite data")
        if aa.shape != bb.shape:
            changes[name] = {"leftShape": list(aa.shape), "rightShape": list(bb.shape)}
            deltas[name] = {"status": "SHAPE_DIFFERS"}
            continue
        delta = np.abs(aa - bb)
        maximum = float(delta.max()) if delta.size else 0.0
        exact = name in ("boneIndices", "boneWeights")
        differs = bool(np.any(delta > (0 if exact else tolerance)))
        deltas[name] = {"status": "DIFFERENT" if differs else "MATCH", "maxAbsDelta": maximum,
                        "changedElementsExact": int(np.count_nonzero(delta))}
        if differs:
            changes[name] = deltas[name]
    checks = {"left": _skin_check(a, tolerance), "right": _skin_check(b, tolerance)}
    statuses = {row["status"] for row in checks.values()}
    status = "DIFFERENT" if changes else "MATCH"
    if any(value.startswith("UNSUPPORTED_") for value in statuses):
        status = "SKIN_CHECK_UNSUPPORTED"
    elif statuses - {"MATCH", "NOT_AVAILABLE"}:
        status = "SKIN_MISMATCH"
    elif "NOT_AVAILABLE" in statuses and status == "MATCH":
        status = "PARTIAL_NO_GEOMETRY"
    return {"schema": "kkchara.live-rig-compare.v1", "status": status, "tolerance": tolerance,
            "differences": changes, "arrayComparisons": deltas, "boneComparisons": bone_deltas,
            "cpuSkinVsBaked": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-root", type=Path)
    parser.add_argument("--timeout", type=float, default=30)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ACTIONS:
        command = commands.add_parser(action)
        command.add_argument("--character", required=action not in ("restore", "status"))
        command.add_argument("--ttl-seconds", type=int, default=15)
        if action in _GUARDED:
            command.add_argument("--renderer-path", required=True)
            command.add_argument("--expected-renderer-instance-id", type=int, required=True)
            command.add_argument("--expected-mesh-instance-id", type=int, required=True)
        if action == "capture":
            command.add_argument("--include-geometry", action=argparse.BooleanOptionalAction, default=True)
        if action.startswith("preview-"):
            command.add_argument("--bone-index", type=int, required=True)
            command.add_argument("--expected-bone-instance-id", type=int, required=True)
        if action == "preview-bone":
            command.add_argument("--position", nargs=3, type=float, default=[0, 0, 0], metavar=("X", "Y", "Z"))
            command.add_argument("--rotation", nargs=3, type=float, default=[0, 0, 0], metavar=("X", "Y", "Z"))
            command.add_argument("--scale", nargs=3, type=float, default=[1, 1, 1], metavar=("X", "Y", "Z"))
        if action == "preview-bindpose":
            command.add_argument("--bindpose", nargs=16, type=float, required=True)
    compare = commands.add_parser("compare")
    compare.add_argument("left", type=Path)
    compare.add_argument("right", type=Path)
    compare.add_argument("--tolerance", type=float, default=.001)
    args = parser.parse_args(argv)
    try:
        if args.action == "compare":
            result = compare_snapshots(args.left, args.right, tolerance=args.tolerance)
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            return 0 if result["status"] == "MATCH" else 1
        if args.game_root is None:
            parser.error("--game-root is required for runtime commands")
        names = {"character": "character", "ttl_seconds": "ttlSeconds", "renderer_path": "rendererPath",
                 "expected_renderer_instance_id": "expectedRendererInstanceId",
                 "expected_mesh_instance_id": "expectedMeshInstanceId", "include_geometry": "includeGeometry",
                 "expected_bone_instance_id": "expectedBoneInstanceId",
                 "bone_index": "boneIndex", "position": "position", "rotation": "rotation", "scale": "scale",
                 "bindpose": "bindpose"}
        payload = {target: getattr(args, source) for source, target in names.items()
                   if hasattr(args, source) and getattr(args, source) is not None}
        result = request_rig(args.game_root, args.action, payload, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, RigDebugError, TimeoutError) as exc:
        print(json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
