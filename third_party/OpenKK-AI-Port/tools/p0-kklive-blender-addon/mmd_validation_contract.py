from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

JOB_SCHEMA = "kkchara.mmd-validation-job.v1"
AUDIT_SCHEMA = "kkchara.mmd-validation-job-audit.v1"
CAMERA_POLICIES = {
    "ORIGINAL_REQUIRED",
    "ORIGINAL_OR_VALIDATION_FALLBACK",
    "VALIDATION_FALLBACK_ONLY",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _u32(data: bytes, offset: int, label: str) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"VMD is truncated before {label}")
    return int(struct.unpack_from("<I", data, offset)[0])


def vmd_inventory(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    if len(data) < 54 or not data.startswith(b"Vocaloid Motion Data"):
        raise ValueError(f"Not a supported VMD file: {path}")
    offset = 50
    bone_frames = _u32(data, offset, "bone frame count")
    offset += 4 + bone_frames * 111
    morph_frames = _u32(data, offset, "morph frame count")
    offset += 4 + morph_frames * 23
    camera_frames = _u32(data, offset, "camera frame count")
    offset += 4 + camera_frames * 61
    light_frames = _u32(data, offset, "light frame count")
    return {
        "path": str(path),
        "sha256": sha256_file(path),
        "bytes": len(data),
        "boneFrameCount": bone_frames,
        "morphFrameCount": morph_frames,
        "cameraFrameCount": camera_frames,
        "lightFrameCount": light_frames,
    }


def load_job(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(document, dict):
        raise ValueError("MMD validation job must be one JSON object")
    return document


def _require_object(document: dict[str, Any], key: str) -> dict[str, Any]:
    value = document.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return value


def _require_list(document: dict[str, Any], key: str) -> list[Any]:
    value = document.get(key)
    if not isinstance(value, list) or not value:
        raise ValueError(f"{key} must be a non-empty array")
    return value


def _pinned_file(record: dict[str, Any], label: str, *, verify_files: bool) -> Path:
    path = Path(str(record.get("path", ""))).resolve()
    expected = str(record.get("sha256", "")).upper()
    if len(expected) != 64:
        raise ValueError(f"{label}.sha256 must be a 64-character SHA-256")
    if verify_files:
        if not path.is_file():
            raise FileNotFoundError(f"Pinned {label} is missing: {path}")
        actual = sha256_file(path)
        if actual != expected:
            raise ValueError(f"Pinned {label} changed: {actual}!={expected}: {path}")
    return path


def validate_job(
    document: dict[str, Any],
    *,
    verify_files: bool = True,
    require_output_absent: bool = True,
) -> dict[str, Any]:
    if document.get("schema") != JOB_SCHEMA:
        raise ValueError(f"MMD validation job schema must be {JOB_SCHEMA}")
    if document.get("projectStage") != "P3":
        raise ValueError("MMD validation job projectStage must be P3")
    if document.get("physics") != "OFF" or document.get("notForRuntimeExport") is not True:
        raise ValueError("P3 MMD validation must be physics OFF and notForRuntimeExport=true")
    route = str(document.get("bodyAuthorityRoute", ""))
    if route not in {"OPTIMAL_BODY_EXCLUSIVE", "STANDARD_KK_BODY"}:
        raise ValueError("bodyAuthorityRoute is not supported")

    source_blend = _pinned_file(_require_object(document, "sourceBlend"), "sourceBlend", verify_files=verify_files)
    source_report = _pinned_file(
        _require_object(document, "sourceP3Report"), "sourceP3Report", verify_files=verify_files
    )
    armature = _require_object(document, "armature")
    if not str(armature.get("objectName", "")) or int(armature.get("boneCount", 0)) <= 0:
        raise ValueError("armature requires objectName and a positive boneCount")
    frame_range = armature.get("actionFrameRange")
    if not isinstance(frame_range, list) or len(frame_range) != 2:
        raise ValueError("armature.actionFrameRange must contain start and end")
    start, end = (int(frame_range[0]), int(frame_range[1]))
    if start < 0 or end < start:
        raise ValueError("armature.actionFrameRange is invalid")

    body = _require_object(document, "bodyRenderer")
    if body.get("visible") is not True or not str(body.get("objectName", "")):
        raise ValueError("bodyRenderer must be named and visible")
    renderers = _require_list(document, "clothingRenderers")
    renderer_names = [str(row) for row in renderers]
    if any(not name for name in renderer_names) or len(set(renderer_names)) != len(renderer_names):
        raise ValueError("clothingRenderers contains an empty or duplicate name")

    materials = _require_object(document, "materials")
    if materials.get("mode") != "SOURCE_ORIGINAL" or materials.get("allowValidationColorOverride") is not False:
        raise ValueError("P3 acceptance rendering requires source original materials and no color override")
    if materials.get("normalDepthOcclusion") is not True:
        raise ValueError("P3 clipping review requires normal depth occlusion")

    motion_rows = _require_list(document, "motionVmds")
    inventories: list[dict[str, Any]] = []
    for index, row in enumerate(motion_rows):
        if not isinstance(row, dict):
            raise ValueError(f"motionVmds[{index}] must be an object")
        path = _pinned_file(row, f"motionVmds[{index}]", verify_files=verify_files)
        if verify_files:
            inventories.append(vmd_inventory(path))

    camera = _require_object(document, "camera")
    policy = str(camera.get("policy", ""))
    if policy not in CAMERA_POLICIES:
        raise ValueError(f"Unsupported camera policy: {policy}")
    camera_frames = sum(int(row.get("cameraFrameCount", 0)) for row in inventories)
    if verify_files and policy == "ORIGINAL_REQUIRED" and camera_frames <= 0:
        raise ValueError("ORIGINAL_REQUIRED camera policy has no VMD camera frames")
    if policy != "ORIGINAL_REQUIRED":
        fallback = camera.get("fallback")
        if not isinstance(fallback, dict) or not str(fallback.get("type", "")):
            raise ValueError("Fallback camera policy requires a declared fallback object")

    render = _require_object(document, "render")
    if int(render.get("startFrame", -1)) != start or int(render.get("endFrame", -1)) != end:
        raise ValueError("render frame range must equal the armature action range")
    if int(render.get("fps", 0)) <= 0:
        raise ValueError("render.fps must be positive")
    resolution = render.get("resolution")
    if not isinstance(resolution, list) or len(resolution) != 2 or min(int(v) for v in resolution) <= 0:
        raise ValueError("render.resolution must contain two positive integers")
    if render.get("completeFrameRangeRequired") is not True:
        raise ValueError("completeFrameRangeRequired must be true")

    encoder = _require_object(document, "encoder")
    ffmpeg = _pinned_file(_require_object(encoder, "ffmpeg"), "encoder.ffmpeg", verify_files=verify_files)
    ffprobe = _pinned_file(_require_object(encoder, "ffprobe"), "encoder.ffprobe", verify_files=verify_files)
    output = _require_object(document, "output")
    output_root = Path(str(output.get("root", ""))).resolve()
    names = [str(output.get(key, "")) for key in ("framesDirectoryName", "videoFileName", "reportFileName")]
    if any(not name or Path(name).name != name for name in names):
        raise ValueError("output names must be non-empty basenames")
    targets = [output_root, output_root / names[0], output_root / names[1], output_root / names[2]]
    if require_output_absent and any(path.exists() for path in targets):
        existing = [str(path) for path in targets if path.exists()]
        raise FileExistsError(f"MMD validation outputs already exist: {existing}")

    return {
        "schema": AUDIT_SCHEMA,
        "status": "PASS",
        "jobSchema": JOB_SCHEMA,
        "bodyAuthorityRoute": route,
        "sourceBlend": str(source_blend),
        "sourceP3Report": str(source_report),
        "armature": str(armature["objectName"]),
        "boneCount": int(armature["boneCount"]),
        "frameRange": [start, end],
        "frameCount": end - start + 1,
        "bodyRenderer": str(body["objectName"]),
        "clothingRendererCount": len(renderer_names),
        "cameraPolicy": policy,
        "vmdCameraFrameCount": camera_frames,
        "cameraAuthority": "ORIGINAL"
        if camera_frames > 0 and policy != "VALIDATION_FALLBACK_ONLY"
        else "VALIDATION_FALLBACK",
        "outputRoot": str(output_root),
        "ffmpeg": str(ffmpeg),
        "ffprobe": str(ffprobe),
    }


def audit_job_file(
    path: Path,
    *,
    verify_files: bool = True,
    require_output_absent: bool = True,
) -> dict[str, Any]:
    result = validate_job(
        load_job(path),
        verify_files=verify_files,
        require_output_absent=require_output_absent,
    )
    result["jobPath"] = str(path.resolve())
    result["jobSha256"] = sha256_file(path)
    return result
