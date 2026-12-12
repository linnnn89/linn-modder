from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

BLENDER_REQUEST_SCHEMA = "kkchara.blender-command.v1"
BLENDER_RESPONSE_SCHEMA = "kkchara.blender-response.v1"
SUPPORTED_BLENDER_ACTIONS = (
    "ping",
    "get_state",
    "configure_fit",
    "prepare_workspace",
    "save_blend",
    "set_parameters",
    "pull_maker",
    "request_capture",
    "request_tpose_capture",
    "request_head_hair_capture",
    "import_capture",
    "import_head_hair_capture",
    "import_hair_capture",
    "prepare_hair_calibration",
    "send_hair_calibration",
    "audit_face_assets",
    "load_face_uv_contracts",
    "prepare_face_material_workspace",
    "prepare_afu_headmod_material_workspace",
    "bake_face_assets",
    "build_face_material_residuals",
    "import_tpose_target",
    "import_face_target",
    "geometry_summary",
    "compare_geometry",
    "response_influence",
    "fit_native_body",
    "fit_native_face",
    "fit_headmod_residual",
    "fit_abmx_body",
    "complete_anatomy_target",
    "fit_clothing_to_body",
    "apply_clothing_region_fit",
    "build_body_conforming_hosiery",
    "fit_shoe_envelopes",
    "build_surface_leg_ring",
    "fit_loose_clothing_collision",
    "fit_layered_clothing_accessories",
    "audit_clothing_rig",
    "transfer_clothing_weights",
    "fit_hair_attachment",
    "fit_head_body_hair_relationships",
    "fit_frozen_head_body_relationship",
    "fit_hair_to_head_top",
    "fit_hair_runtime_to_source",
    "audit_afu_head_hair_runtime_contract",
    "audit_afu_neutral_runtime_scale",
    "render_views",
)


def blender_control_root(game_root: str | Path) -> Path:
    return Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / "blender-control"


def submit_blender_request(
    game_root: str | Path,
    action: str,
    payload: dict[str, Any] | None = None,
    *,
    request_id: str | None = None,
) -> tuple[str, Path]:
    identifier = request_id or f"cli-{time.time_ns()}-{uuid.uuid4().hex[:8]}"
    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._"
    if not identifier or any(character not in allowed for character in identifier):
        raise ValueError("request_id may contain only letters, digits, dash, dot, and underscore")
    if action not in SUPPORTED_BLENDER_ACTIONS:
        raise ValueError(f"unsupported Blender action: {action}")
    document = {
        "schema": BLENDER_REQUEST_SCHEMA,
        "requestId": identifier,
        "action": str(action),
        "payload": dict(payload or {}),
        "createdUnixNs": time.time_ns(),
    }
    inbox = blender_control_root(game_root) / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    destination = inbox / f"{identifier}.json"
    temporary = inbox / f".{identifier}.{uuid.uuid4().hex}.tmp"
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, destination)
    return identifier, destination


def wait_for_blender_response(
    game_root: str | Path,
    request_id: str,
    *,
    timeout: float = 30.0,
    poll_interval: float = 0.05,
) -> dict[str, Any]:
    response_path = blender_control_root(game_root) / "responses" / f"{request_id}.json"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if response_path.is_file():
            document = json.loads(response_path.read_text(encoding="utf-8"))
            if document.get("schema") != BLENDER_RESPONSE_SCHEMA:
                raise ValueError(f"Blender response schema must be {BLENDER_RESPONSE_SCHEMA}")
            if document.get("requestId") != request_id:
                raise ValueError("Blender response requestId does not match")
            return document
        time.sleep(poll_interval)
    raise RuntimeError(
        f"timed out waiting for Blender request {request_id}; "
        "open the blend with KKChara Live Tracing enabled"
    )


def request_blender(
    game_root: str | Path,
    action: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = 30.0,
) -> dict[str, Any]:
    request_id, _path = submit_blender_request(game_root, action, payload)
    return wait_for_blender_response(game_root, request_id, timeout=timeout)
