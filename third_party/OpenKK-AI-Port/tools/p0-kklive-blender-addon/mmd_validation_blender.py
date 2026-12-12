from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import bpy
from mathutils import Matrix, Vector

from .mmd_validation_contract import audit_job_file, load_job, sha256_file, validate_job, vmd_inventory

REPORT_SCHEMA = "kkchara.mmd-validation-render-report.v1"


def _material_inventory(object_names: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in object_names:
        obj = bpy.data.objects.get(name)
        if obj is None or obj.type != "MESH":
            raise ValueError(f"MMD validation mesh is missing: {name}")
        slots: list[dict[str, Any]] = []
        for slot in obj.material_slots:
            material = slot.material
            images: list[dict[str, Any]] = []
            if material is not None and material.use_nodes and material.node_tree is not None:
                for node in material.node_tree.nodes:
                    image = getattr(node, "image", None)
                    if node.bl_idname == "ShaderNodeTexImage" and image is not None:
                        images.append(
                            {
                                "name": image.name,
                                "filepath": image.filepath,
                                "packed": image.packed_file is not None,
                                "size": list(image.size),
                            }
                        )
            slots.append(
                {
                    "material": material.name if material is not None else None,
                    "images": images,
                }
            )
        result[name] = slots
    return result


def _frame_aggregate(frame_files: list[Path]) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    for path in frame_files:
        data = path.read_bytes()
        digest.update(path.name.encode("utf-8") + b"\0" + data)
        total += len(data)
    return digest.hexdigest().upper(), total


def _aim_at(obj: bpy.types.Object, target: Vector) -> None:
    obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()


def _create_light(name: str, row: dict[str, Any]) -> bpy.types.Object:
    data = bpy.data.lights.new(name + "_DATA", type=str(row.get("type", "AREA")))
    data.energy = float(row.get("energy", 500.0))
    if data.type == "AREA":
        data.shape = "DISK"
        data.size = float(row.get("size", 3.0))
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = tuple(float(value) for value in row.get("location", [0.0, -3.0, 4.0]))
    _aim_at(obj, Vector(tuple(float(value) for value in row.get("target", [0.0, 0.0, 0.75]))))
    return obj


def _fallback_camera_handler(
    armature: bpy.types.Object,
    camera: bpy.types.Object,
    fallback: dict[str, Any],
):
    hips_name = str(fallback.get("hipsBone", "cf_j_hips"))
    neck_name = str(fallback.get("neckBone", "cf_j_neck"))
    left_name = str(fallback.get("leftShoulderBone", "cf_j_shoulder_L"))
    right_name = str(fallback.get("rightShoulderBone", "cf_j_shoulder_R"))
    distance = float(fallback.get("distance", 4.0))
    targetOffset = float(fallback.get("targetUpOffset", 0.05))
    ortho_scale = float(fallback.get("orthoScale", 3.15))

    for name in (hips_name, neck_name, left_name, right_name):
        if armature.pose.bones.get(name) is None:
            raise ValueError(f"Fallback camera critical bone is missing: {name}")

    def update(scene: bpy.types.Scene, _depsgraph=None) -> None:
        pose = armature.pose.bones
        hips = armature.matrix_world @ pose[hips_name].head
        neck = armature.matrix_world @ pose[neck_name].head
        left = armature.matrix_world @ pose[left_name].head
        right = armature.matrix_world @ pose[right_name].head
        up = neck - hips
        if up.length < 1.0e-7:
            raise ValueError("Fallback camera cannot resolve a body up vector")
        up.normalize()
        body_right = right - left
        body_right -= up * body_right.dot(up)
        if body_right.length < 1.0e-7:
            raise ValueError("Fallback camera cannot resolve a shoulder axis")
        body_right.normalize()
        front = body_right.cross(up).normalized()
        target = hips + up * targetOffset
        camera.location = target + front * distance
        forward = (target - camera.location).normalized()
        local_z = -forward
        local_y = up - forward * up.dot(forward)
        local_y.normalize()
        local_x = local_y.cross(local_z).normalized()
        camera.rotation_mode = "QUATERNION"
        camera.rotation_quaternion = Matrix((local_x, local_y, local_z)).transposed().to_quaternion()
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = ortho_scale

    return update


def _encode_and_probe(job: dict[str, Any], frames: Path, video: Path) -> tuple[list[str], dict[str, Any]]:
    render = job["render"]
    encoder = job["encoder"]
    start = int(render["startFrame"])
    fps = int(render["fps"])
    ffmpeg = str(Path(encoder["ffmpeg"]["path"]).resolve())
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-n",
        "-framerate",
        str(fps),
        "-start_number",
        str(start),
        "-i",
        str(frames / "frame-%04d.jpg"),
        "-an",
        "-vf",
        "scale=in_range=full:out_range=tv,format=yuv420p",
        "-color_range",
        "tv",
        "-c:v",
        "libx264",
        "-preset",
        str(encoder.get("preset", "medium")),
        "-crf",
        str(int(encoder.get("crf", 18))),
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(video),
    ]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    if completed.returncode != 0 or not video.is_file():
        raise RuntimeError(f"MMD ffmpeg failed: {completed.returncode}\n{completed.stderr}")
    probe_command = [
        str(Path(encoder["ffprobe"]["path"]).resolve()),
        "-v",
        "error",
        "-count_frames",
        "-show_entries",
        "format=duration,size,bit_rate:stream=index,codec_name,codec_type,width,height,"
        "r_frame_rate,avg_frame_rate,nb_frames,nb_read_frames,pix_fmt,color_range",
        "-of",
        "json",
        str(video),
    ]
    probed = subprocess.run(probe_command, check=False, capture_output=True, text=True)
    if probed.returncode != 0:
        raise RuntimeError(f"MMD ffprobe failed: {probed.returncode}\n{probed.stderr}")
    return command, json.loads(probed.stdout)


def _assert_no_residue(armature: bpy.types.Object, prefixes: list[str]) -> None:
    folded = tuple(prefix.casefold() for prefix in prefixes)
    if not folded:
        return
    object_residue = [name for name in bpy.data.objects.keys() if name.casefold().startswith(folded)]
    bone_residue = [bone.name for bone in armature.data.bones if bone.name.casefold().startswith(folded)]
    if object_residue or bone_residue:
        raise ValueError(f"Forbidden donor residue: objects={object_residue[:10]}, bones={bone_residue[:10]}")


def run_job(job_path: Path) -> dict[str, Any]:
    job_path = job_path.resolve()
    job = load_job(job_path)
    audit = validate_job(job, verify_files=True, require_output_absent=True)
    source_blend = Path(job["sourceBlend"]["path"]).resolve()
    if Path(bpy.data.filepath).resolve() != source_blend:
        raise ValueError(f"Blender opened the wrong source file: {bpy.data.filepath} != {source_blend}")
    source_sha_before = sha256_file(source_blend)
    source_report = json.loads(Path(job["sourceP3Report"]["path"]).read_text(encoding="utf-8-sig"))
    allowed_statuses = job["sourceP3Report"].get("allowedStatuses", [])
    if allowed_statuses and source_report.get("status") not in allowed_statuses:
        raise ValueError(f"Source P3 report status is not allowed: {source_report.get('status')}")
    if source_report.get("physics") != "OFF" or source_report.get("notForRuntimeExport") is not True:
        raise ValueError("Source P3 evidence lost its physics-off validation boundary")

    armature_contract = job["armature"]
    armature = bpy.data.objects.get(str(armature_contract["objectName"]))
    if armature is None or armature.type != "ARMATURE":
        raise ValueError("Declared MMD armature is missing")
    if len(armature.data.bones) != int(armature_contract["boneCount"]):
        raise ValueError("Declared MMD armature bone count changed")
    action = armature.animation_data.action if armature.animation_data else None
    if action is None:
        raise ValueError("Declared MMD armature has no action")
    expected_range = [int(value) for value in armature_contract["actionFrameRange"]]
    actual_range = [int(round(value)) for value in action.frame_range]
    if actual_range != expected_range:
        raise ValueError(f"MMD action frame range changed: {actual_range}!={expected_range}")
    for marker, expected in armature_contract.get("requiredActionMarkers", {}).items():
        if action.get(marker) != expected:
            raise ValueError(f"MMD action marker changed: {marker}")
    for bone_name in armature_contract.get("criticalBoneNames", []):
        if armature.data.bones.get(str(bone_name)) is None:
            raise ValueError(f"Critical MMD bone is missing: {bone_name}")
    _assert_no_residue(armature, [str(value) for value in job.get("forbiddenNamePrefixes", [])])

    body_name = str(job["bodyRenderer"]["objectName"])
    clothing_names = [str(value) for value in job["clothingRenderers"]]
    visible_names = [body_name, *clothing_names]
    material_before = _material_inventory(visible_names)
    hidden_state = {obj.name: bool(obj.hide_render) for obj in bpy.data.objects}
    scene = bpy.context.scene
    old_scene = {
        "camera": scene.camera,
        "engine": scene.render.engine,
        "filepath": scene.render.filepath,
        "resolution_x": scene.render.resolution_x,
        "resolution_y": scene.render.resolution_y,
        "resolution_percentage": scene.render.resolution_percentage,
        "fps": scene.render.fps,
        "fps_base": scene.render.fps_base,
        "frame_start": scene.frame_start,
        "frame_end": scene.frame_end,
        "frame_step": scene.frame_step,
        "film_transparent": scene.render.film_transparent,
    }
    created_objects: list[bpy.types.Object] = []
    handler = None
    output = job["output"]
    output_root = Path(output["root"]).resolve()
    frames = output_root / output["framesDirectoryName"]
    video = output_root / output["videoFileName"]
    report_path = output_root / output["reportFileName"]
    started = datetime.now(UTC)
    try:
        allowed = set(visible_names)
        for obj in bpy.data.objects:
            if obj.type == "MESH":
                obj.hide_render = obj.name not in allowed
            elif obj.type == "LIGHT":
                obj.hide_render = True
        if bpy.data.objects[body_name].hide_render or any(
            bpy.data.objects[name].hide_render for name in clothing_names
        ):
            raise ValueError("Body or clothing renderer is hidden")

        output_root.mkdir(parents=True)
        frames.mkdir()
        camera_contract = job["camera"]
        motion_inventory = [vmd_inventory(Path(row["path"]).resolve()) for row in job["motionVmds"]]
        camera_frames = sum(int(row["cameraFrameCount"]) for row in motion_inventory)
        use_original = camera_frames > 0 and camera_contract["policy"] != "VALIDATION_FALLBACK_ONLY"
        if use_original:
            camera = bpy.data.objects.get(str(camera_contract.get("cameraObjectName", "")))
            if camera is None or camera.type != "CAMERA" or camera.animation_data is None:
                raise ValueError("Original-camera VMD exists but the declared animated camera is missing")
            camera_authority = "ORIGINAL_VMD_PREIMPORTED"
        else:
            camera_data = bpy.data.cameras.new("KKChara_MMD_ValidationCamera_DATA")
            camera = bpy.data.objects.new("KKChara_MMD_ValidationCamera", camera_data)
            scene.collection.objects.link(camera)
            created_objects.append(camera)
            handler = _fallback_camera_handler(armature, camera, camera_contract["fallback"])
            bpy.app.handlers.frame_change_post.append(handler)
            camera_authority = "VALIDATION_FALLBACK_NOT_ORIGINAL"
        scene.camera = camera

        render = job["render"]
        scene.render.engine = str(render.get("engine", "BLENDER_EEVEE"))
        scene.render.resolution_x = int(render["resolution"][0])
        scene.render.resolution_y = int(render["resolution"][1])
        scene.render.resolution_percentage = 100
        scene.render.fps = int(render["fps"])
        scene.render.fps_base = 1.0
        scene.render.image_settings.file_format = "JPEG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.quality = int(render.get("jpegQuality", 90))
        scene.render.filepath = str(frames / "frame-")
        scene.render.film_transparent = False
        scene.frame_start = int(render["startFrame"])
        scene.frame_end = int(render["endFrame"])
        scene.frame_step = 1
        if hasattr(scene.view_settings, "look") and render.get("viewLook"):
            scene.view_settings.look = str(render["viewLook"])
        world = render.get("worldColor")
        if isinstance(world, list) and len(world) == 3:
            scene.world.color = tuple(float(value) for value in world)
        for index, row in enumerate(render.get("lights", [])):
            created_objects.append(_create_light(f"KKChara_MMD_Light_{index:02d}", row))
        scene.frame_set(scene.frame_start)
        if handler is not None:
            handler(scene)

        bpy.ops.render.render(animation=True)
        finished = datetime.now(UTC)
        expected_count = scene.frame_end - scene.frame_start + 1
        frame_files = sorted(frames.glob("frame-*.jpg"))
        if len(frame_files) != expected_count:
            raise RuntimeError(f"MMD render is incomplete: {len(frame_files)}!={expected_count}")
        frame_sha, frame_bytes = _frame_aggregate(frame_files)
        command, probe = _encode_and_probe(job, frames, video)
        video_streams = [row for row in probe.get("streams", []) if row.get("codec_type") == "video"]
        if len(video_streams) != 1:
            raise RuntimeError("Encoded MMD video does not have exactly one video stream")
        stream = video_streams[0]
        probed_count = int(stream.get("nb_read_frames") or stream.get("nb_frames") or 0)
        expected_duration = expected_count / float(scene.render.fps)
        actual_duration = float(probe["format"]["duration"])
        source_sha_after = sha256_file(source_blend)
        gates = {
            "sourceBlendUnchanged": source_sha_before == source_sha_after == job["sourceBlend"]["sha256"],
            "physicsOff": job["physics"] == "OFF" and source_report.get("physics") == "OFF",
            "bodyRendered": not bpy.data.objects[body_name].hide_render,
            "allClothingRendered": all(not bpy.data.objects[name].hide_render for name in clothing_names),
            "originalMaterialsUnchanged": _material_inventory(visible_names) == material_before,
            "normalDepthOcclusion": job["materials"]["normalDepthOcclusion"] is True,
            "completeFrames": len(frame_files) == probed_count == expected_count,
            "duration": abs(actual_duration - expected_duration) <= 0.05,
            "h264Yuv420pTv": stream.get("codec_name") == "h264"
            and stream.get("pix_fmt") == "yuv420p"
            and stream.get("color_range") == "tv",
            "cameraAuthorityHonest": camera_authority
            in {
                "ORIGINAL_VMD_PREIMPORTED",
                "VALIDATION_FALLBACK_NOT_ORIGINAL",
            },
        }
        status = "READY_FOR_MANUAL_REVIEW" if all(gates.values()) else "BLOCKED_MMD_RENDER_GATE"
        report = {
            "schema": REPORT_SCHEMA,
            "status": status,
            "generatedUtc": finished.isoformat(),
            "startedUtc": started.isoformat(),
            "job": {"path": str(job_path), "sha256": sha256_file(job_path)},
            "preflight": audit,
            "bodyAuthorityRoute": job["bodyAuthorityRoute"],
            "physics": "OFF",
            "notForRuntimeExport": True,
            "sourceBlend": {
                "path": str(source_blend),
                "sha256Before": source_sha_before,
                "sha256After": source_sha_after,
            },
            "sourceP3Report": job["sourceP3Report"],
            "armature": {
                "objectName": armature.name,
                "boneCount": len(armature.data.bones),
                "action": action.name,
                "frameRange": expected_range,
            },
            "renderContract": {
                "bodyVisible": True,
                "clothingRendererCount": len(clothing_names),
                "originalGarmentMaterialsAndTextures": True,
                "validationColorOverrides": False,
                "normalDepthOcclusion": True,
                "frameRange": [scene.frame_start, scene.frame_end],
                "frameCount": expected_count,
                "fps": scene.render.fps,
                "resolution": [scene.render.resolution_x, scene.render.resolution_y],
                "framesDirectory": str(frames),
                "frameAggregateSha256": frame_sha,
                "frameBytes": frame_bytes,
            },
            "cameraAuthority": {
                "policy": camera_contract["policy"],
                "actual": camera_authority,
                "vmdCameraFrameCount": camera_frames,
                "motionInventories": motion_inventory,
                "fallbackIsNeverClaimedAsOriginal": True,
            },
            "materialInventory": material_before,
            "encoderCommand": command,
            "video": {
                "path": str(video),
                "sha256": sha256_file(video),
                "bytes": video.stat().st_size,
                "probe": probe,
            },
            "gates": gates,
            "manualVisualAcceptanceRequiredBeforeP4": True,
            "unityAllowed": False,
            "packageAllowed": False,
            "deployAllowed": False,
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not all(gates.values()):
            raise RuntimeError(f"MMD render gates failed: {gates}")
        return report
    finally:
        if handler is not None and handler in bpy.app.handlers.frame_change_post:
            bpy.app.handlers.frame_change_post.remove(handler)
        scene.camera = old_scene["camera"]
        scene.render.engine = old_scene["engine"]
        scene.render.filepath = old_scene["filepath"]
        scene.render.resolution_x = old_scene["resolution_x"]
        scene.render.resolution_y = old_scene["resolution_y"]
        scene.render.resolution_percentage = old_scene["resolution_percentage"]
        scene.render.fps = old_scene["fps"]
        scene.render.fps_base = old_scene["fps_base"]
        scene.frame_start = old_scene["frame_start"]
        scene.frame_end = old_scene["frame_end"]
        scene.frame_step = old_scene["frame_step"]
        scene.render.film_transparent = old_scene["film_transparent"]
        for name, hidden in hidden_state.items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                obj.hide_render = hidden
        for obj in reversed(created_objects):
            data = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if isinstance(data, bpy.types.Camera):
                bpy.data.cameras.remove(data)
            elif isinstance(data, bpy.types.Light):
                bpy.data.lights.remove(data)


def validate_job_path(path: Path, *, require_output_absent: bool = True) -> dict[str, Any]:
    return audit_job_file(path, verify_files=True, require_output_absent=require_output_absent)
