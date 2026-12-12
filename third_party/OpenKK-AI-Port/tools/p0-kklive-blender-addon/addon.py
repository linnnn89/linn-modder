from __future__ import annotations


import hashlib
import itertools
import json
import math
import os
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .core import (
    ResponseModel,
    affine_matrix_from_flat_property,
    audit_afu_neutral_runtime_scale,
    blender_matrix_to_maker_accessory,
    body_candidate_seeds,
    canonical_face_observation_masks,
    capture_renderer_snapshot,
    command_path,
    complete_anatomy_from_partial,
    compose_hair_calibration_matrix,
    face_candidate_seeds,
    find_capture_mesh,
    fit_clothing_surface_to_body,
    fit_headmod_surface_residual,
    fit_similarity_transform,
    latest_capture_snapshot,
    completed_capture_snapshot,
    load_face_uv_contracts,
    load_live_state,
    load_obj_topology,
    make_accessory_live_command,
    make_live_command,
    maker_accessory_to_blender_matrix,
    newest_abmx_fit_resources,
    newest_compatible_response_directory,
    newest_response_directory,
    resolved_accessory_runtime_id,
    response_directory_matches,
    solve_frozen_head_body_relationship,
    solve_hair_to_head_top,
    solve_head_body_hair_relationships,
    state_path,
    transfer_skinning_weights_nearest,
    transform_points,
    unity_to_blender,
    write_live_command,
)
from .mmd_validation_blender import run_job as run_mmd_validation_job
from .mmd_validation_blender import validate_job_path as validate_mmd_validation_job_path
from .p4_sb3 import parse_renderer_report as parse_p4_sb3_renderer_report
from .p4_sb3 import prepare_structure_job as prepare_p4_clothing_structure_job
from .p4_sb3 import run_job as run_p4_sb3_job
from .p4_sb3 import validate_job_path as validate_p4_sb3_job_path
from .tutorial_accessory import prepare_p4_accessory_job
from .tutorial_accessory import prepare_p5_accessory_job
from .tutorial_accessory import run_p4_accessory_job
from .tutorial_accessory import run_p5_accessory_job
from .tutorial_accessory import validate_p4_accessory_job_path
from .tutorial_accessory import validate_p5_accessory_job_path
from .tutorial_clothing import prepare_p4_job as prepare_p4_tutorial_job
from .tutorial_clothing import prepare_p5_job as prepare_p5_tutorial_job
from .tutorial_clothing import run_p4_job as run_p4_tutorial_job
from .tutorial_clothing import run_p5_job as run_p5_tutorial_job
from .tutorial_clothing import validate_p4_job_path as validate_p4_tutorial_job_path
from .tutorial_clothing import validate_p5_job_path as validate_p5_tutorial_job_path
from .workflow_catalog import catalog_document, features_for_domain
from .head_cut_fit import blender_classes as head_cut_fit_classes

FACE_SLIDERS = (
    "face_base_width", "upper_face_depth", "upper_face_height", "upper_face_size",
    "lower_face_depth", "lower_face_width", "lower_chin_height", "lower_chin_depth",
    "chin_height", "chin_width", "chin_depth", "chin_tip_height", "chin_tip_depth",
    "chin_tip_width", "cheekbone_width", "cheekbone_depth", "cheek_width", "cheek_depth",
    "cheek_height", "eyebrow_height", "eyebrow_horizontal", "eyebrow_angle_z",
    "eyebrow_inner_shape", "eyebrow_outer_shape", "upper_eyelid_shape_1",
    "upper_eyelid_shape_2", "upper_eyelid_shape_3", "lower_eyelid_shape_1",
    "lower_eyelid_shape_2", "lower_eyelid_shape_3", "eye_height", "eye_horizontal",
    "eye_depth", "eye_tilt", "eye_vertical_size", "eye_horizontal_size",
    "inner_eye_horizontal", "outer_eye_height", "nose_tip_height", "nose_height",
    "nose_bridge_height", "mouth_height", "mouth_width", "mouth_depth",
    "upper_mouth_shape", "lower_mouth_shape", "mouth_corner_shape", "ear_size",
    "ear_angle_y", "ear_angle_z", "upper_ear_shape", "lower_ear_shape",
)

BODY_SLIDERS = (
    "height", "head_size", "neck_width", "neck_depth", "bust_size", "bust_height",
    "bust_spread", "bust_horizontal", "bust_angle", "bust_pointiness", "bust_shape",
    "areola_bulge", "nipple_width", "nipple_erection", "torso_shoulder_width",
    "torso_shoulder_depth", "upper_torso_width", "upper_torso_depth", "lower_torso_width",
    "lower_torso_depth", "waist_height", "belly", "upper_waist_width", "upper_waist_depth",
    "lower_waist_width", "lower_waist_depth", "hip_size", "hip_angle", "upper_thigh_width",
    "upper_thigh_depth", "lower_thigh_width", "lower_thigh_depth", "below_knee_width",
    "below_knee_depth", "calf", "ankle_width", "ankle_depth", "shoulder_width",
    "shoulder_depth", "upper_arm_width", "upper_arm_depth", "elbow_width", "elbow_depth",
    "forearm",
)

BODY_PRESET_SCHEMA = "kkchara.body-preset.v1"
BODY_PRESET_DIRECTORY = "body-presets"

DEFAULT_HOHETO_TPOSE_TARGET = (
    os.environ.get("OPENKK_TARGET_TPOSE_PLY", "")
)
DEFAULT_HOHETO_FACE_TARGET = (
    os.environ.get("OPENKK_TARGET_FACE_PLY", "")
)
PROJECT_ARTIFACTS_ROOT = Path(os.environ.get("OPENKK_ARTIFACTS_ROOT", "."))
DEFAULT_FACE_UV_CONTRACTS = PROJECT_ARTIFACTS_ROOT / "hoheto-face-assets" / "kk-face-uv-contracts.json"
DEFAULT_FACE_ASSET_AUDIT = PROJECT_ARTIFACTS_ROOT / "hoheto-face-assets" / "source-face-audit.json"
DEFAULT_FACE_BAKE_OUTPUT = PROJECT_ARTIFACTS_ROOT / "hoheto-face-assets" / "bakes"
DEFAULT_AFU_HEADMOD_INTERFACE_MASK = (
    PROJECT_ARTIFACTS_ROOT
    / "afu-headmod-outline-v2"
    / "Afu_headmod_outline_only_masks_v2.json"
)
AFU_HEADMOD_HEAD_ID = 931000
AFU_HEADMOD_VERTEX_COUNT = 2695
AFU_HEADMOD_TRIANGLE_COUNT = 5062
AFU_HEADMOD_EXPRESSION_COUNT = 81
DEFAULT_AFU_SOURCE_BLEND = PROJECT_ARTIFACTS_ROOT / "afu-model" / "Afu_source_import.blend"
DEFAULT_AFU_HEADMOD_BLEND = (
    PROJECT_ARTIFACTS_ROOT / "afu-headmod-residual-v3" / "Afu_HeadMod_Residual_v3.blend"
)
DEFAULT_AFU_EYE_WORKBENCH_BLEND = (
    PROJECT_ARTIFACTS_ROOT
    / "afu-headmod-eye-workbench-v1"
    / "Afu_HeadMod_Eye_Target_Workbench_v1.blend"
)
DEFAULT_AFU_EYE_WORKBENCH_REPORT = (
    PROJECT_ARTIFACTS_ROOT
    / "afu-headmod-eye-workbench-v1"
    / "Afu_eye_blender_workbench_report_v1.json"
)
DEFAULT_AFU_EYE_TARGET_REPORT = (
    PROJECT_ARTIFACTS_ROOT
    / "afu-headmod-eye-workbench-v1"
    / "workbench"
    / "Afu_eye_target_workbench_report_v1.json"
)
DEFAULT_AFU_HEADMOD_MATERIAL_OUTPUT = PROJECT_ARTIFACTS_ROOT / "afu-headmod-material-v1"
PROTECTED_AFU_SOURCE_BLEND_SHA256 = "8B3E61A6FA530A6B65EA8DD21908AE4C4471AF8271E5C9524B0E796041165E37"
PROTECTED_AFU_HEADMOD_BLEND_SHA256 = "BDDAE700D0A1A38C9CAC3A56457BB0669C4E3C024D088E7B2067C39765000D44"
PROTECTED_AFU_EYE_TARGET_REPORT_SHA256 = "C2A0E3DACC0CEC57EC2935BC90EBA35719639E9DBD9022ADA63990CC3686ED90"
AFU_HEADMOD_ACCEPTED_EYE_LAYOUT = {
    "head_size": 0.0,
    "eye_height": 1.0,
    "eye_horizontal": 0.44093841314315796,
    "eye_vertical_size": 1.0,
    "eye_horizontal_size": 1.0,
}
AFU_HEADMOD_MATERIAL_LAYERS = (
    ("iris", "cf_Ohitomi_L02/R02", "independent texture and pupil UV coverage"),
    ("upper_eyeline", "cf_O_eyeline", "narrow alpha; retain native blink carrier"),
    ("lower_eyeline", "cf_O_eyeline_low", "narrow alpha; validate closed eye"),
    ("eyebrow", "cf_O_mayuge", "independent silhouette, placement and tint"),
    ("nose_line", "cf_O_noseline", "narrow shadow or line only"),
    ("lip_line", "Maker lip line", "narrow line and mouth-corner detail"),
    ("skin_residual", "FaceUnder/narrow mask", "optional shading only; never full-face cover"),
)
PROTECTED_SOURCE_BLEND_SHA256 = "601FE84A2E8DFA523A5A54ED2397FAADA94BC7E7FFC5EF459D4EFCDBB1CC7DF9"
FACE_MATERIAL_RENDERERS = (
    "cf_O_face",
    "cf_O_mayuge",
    "cf_O_eyeline",
    "cf_O_eyeline_low",
    "cf_Ohitomi_L",
    "cf_Ohitomi_R",
    "cf_Ohitomi_L02",
    "cf_Ohitomi_R02",
    "cf_O_noseline",
)
HOHETO_TARGET_SCALE = 0.9624878564242035
HOHETO_TARGET_Y_OFFSET = 0.0366923132
HOHETO_TARGET_Z_OFFSET = -0.05918338737

GROUPS = {
    "FACE_BASE": ("Face: jaw / cheeks", "face", range(0, 19)),
    "FACE_BROWS": ("Face: brows", "face", range(19, 24)),
    "FACE_EYES": ("Face: eyes", "face", range(24, 38)),
    "FACE_NOSE": ("Face: nose", "face", range(38, 41)),
    "FACE_MOUTH": ("Face: mouth", "face", range(41, 47)),
    "FACE_EARS": ("Face: ears", "face", range(47, 52)),
    "BODY_BASE": ("Body: general", "body", range(0, 4)),
    "BODY_BUST": ("Body: bust", "body", range(4, 14)),
    "BODY_TORSO": ("Body: torso / hips", "body", range(14, 28)),
    "BODY_LEGS": ("Body: legs", "body", range(28, 37)),
    "BODY_ARMS": ("Body: arms", "body", range(37, 44)),
}

GROUP_LABELS_ZH = {
    "FACE_BASE": "脸部：轮廓 / 脸颊",
    "FACE_BROWS": "脸部：眉毛",
    "FACE_EYES": "脸部：眼睛",
    "FACE_NOSE": "脸部：鼻子",
    "FACE_MOUTH": "脸部：嘴巴",
    "FACE_EARS": "脸部：耳朵",
    "BODY_BASE": "身体：整体",
    "BODY_BUST": "身体：胸部",
    "BODY_TORSO": "身体：躯干 / 臀部",
    "BODY_LEGS": "身体：腿部",
    "BODY_ARMS": "身体：手臂",
}

SLIDER_LABELS_ZH = {
    "face_base_width": "脸部宽度",
    "upper_face_depth": "上半脸前后",
    "upper_face_height": "上半脸上下",
    "upper_face_size": "上半脸尺寸",
    "lower_face_depth": "下半脸前后",
    "lower_face_width": "下半脸宽度",
    "lower_chin_height": "下颚上下",
    "lower_chin_depth": "下颚前后",
    "chin_height": "下巴上下",
    "chin_width": "下巴宽度",
    "chin_depth": "下巴前后",
    "chin_tip_height": "下巴尖上下",
    "chin_tip_depth": "下巴尖前后",
    "chin_tip_width": "下巴尖宽度",
    "cheekbone_width": "颧骨宽度",
    "cheekbone_depth": "颧骨前后",
    "cheek_width": "脸颊宽度",
    "cheek_depth": "脸颊前后",
    "cheek_height": "脸颊上下",
    "eyebrow_height": "眉毛上下",
    "eyebrow_horizontal": "眉毛左右",
    "eyebrow_angle_z": "眉毛角度",
    "eyebrow_inner_shape": "眉头形状",
    "eyebrow_outer_shape": "眉尾形状",
    "upper_eyelid_shape_1": "上眼睑形状 1",
    "upper_eyelid_shape_2": "上眼睑形状 2",
    "upper_eyelid_shape_3": "上眼睑形状 3",
    "lower_eyelid_shape_1": "下眼睑形状 1",
    "lower_eyelid_shape_2": "下眼睑形状 2",
    "lower_eyelid_shape_3": "下眼睑形状 3",
    "eye_height": "眼睛上下",
    "eye_horizontal": "眼睛左右",
    "eye_depth": "眼睛前后",
    "eye_tilt": "眼睛倾斜",
    "eye_vertical_size": "眼睛纵向尺寸",
    "eye_horizontal_size": "眼睛横向尺寸",
    "inner_eye_horizontal": "内眼角左右",
    "outer_eye_height": "外眼角上下",
    "nose_tip_height": "鼻尖上下",
    "nose_height": "鼻子上下",
    "nose_bridge_height": "鼻梁高度",
    "mouth_height": "嘴巴上下",
    "mouth_width": "嘴巴宽度",
    "mouth_depth": "嘴巴前后",
    "upper_mouth_shape": "上唇形状",
    "lower_mouth_shape": "下唇形状",
    "mouth_corner_shape": "嘴角形状",
    "ear_size": "耳朵尺寸",
    "ear_angle_y": "耳朵前后角度",
    "ear_angle_z": "耳朵外翻角度",
    "upper_ear_shape": "耳朵上部形状",
    "lower_ear_shape": "耳朵下部形状",
    "height": "身高",
    "head_size": "头部尺寸",
    "neck_width": "颈部宽度",
    "neck_depth": "颈部厚度",
    "bust_size": "胸部尺寸",
    "bust_height": "胸部上下",
    "bust_spread": "胸部间距",
    "bust_horizontal": "胸部左右位置",
    "bust_angle": "胸部纵向角度",
    "bust_pointiness": "胸部尖锐度",
    "bust_shape": "胸部形状",
    "areola_bulge": "乳晕隆起",
    "nipple_width": "乳头宽度",
    "nipple_erection": "乳头隆起",
    "torso_shoulder_width": "躯干肩部宽度",
    "torso_shoulder_depth": "躯干肩部厚度",
    "upper_torso_width": "上躯干宽度",
    "upper_torso_depth": "上躯干厚度",
    "lower_torso_width": "下躯干宽度",
    "lower_torso_depth": "下躯干厚度",
    "waist_height": "腰部上下",
    "belly": "腹部",
    "upper_waist_width": "上腰宽度",
    "upper_waist_depth": "上腰厚度",
    "lower_waist_width": "下腰宽度",
    "lower_waist_depth": "下腰厚度",
    "hip_size": "臀部尺寸",
    "hip_angle": "臀部角度",
    "upper_thigh_width": "大腿上部宽度",
    "upper_thigh_depth": "大腿上部厚度",
    "lower_thigh_width": "大腿下部宽度",
    "lower_thigh_depth": "大腿下部厚度",
    "below_knee_width": "膝下宽度",
    "below_knee_depth": "膝下厚度",
    "calf": "小腿肚",
    "ankle_width": "脚踝宽度",
    "ankle_depth": "脚踝厚度",
    "shoulder_width": "肩部宽度",
    "shoulder_depth": "肩部厚度",
    "upper_arm_width": "上臂宽度",
    "upper_arm_depth": "上臂厚度",
    "elbow_width": "手肘宽度",
    "elbow_depth": "手肘厚度",
    "forearm": "前臂",
}

STATUS_EXACT_ZH = {
    "Waiting for Maker state": "等待 Maker 状态",
    "Waiting for Maker capture...": "正在等待 Maker 捕获...",
    "Waiting for temporary Maker T-pose capture...": "正在等待 Maker 临时 T 字姿态捕获...",
    "Local Blender preview refreshed": "Blender 本地预览已刷新",
    "Approximate response preview loaded": "近似响应预览已载入",
    "Capture requested; import after Maker finishes": "已请求捕获；Maker 完成后即可导入",
    "Capture timed out; Maker must remain open in character maker": "捕获超时；Maker 必须保持打开",
    "T-pose capture timed out; Maker must remain open": "T 字姿态捕获超时；Maker 必须保持打开",
    "ABMX residual sent; waiting for validation capture...": "ABMX 残差已发送；正在等待验证捕获...",
    "Native solution sent; waiting for exact Maker capture...": "原生参数解已发送；正在等待 Maker 精确捕获...",
}

STATUS_PREFIX_ZH = (
    ("Automation completed: ", "自动化已完成："),
    ("Automation failed: ", "自动化失败："),
    ("Local preview unavailable: ", "本地预览不可用："),
    ("Live timer: ", "实时计时器："),
    ("Response preview unavailable: ", "响应预览不可用："),
    ("Preview paused: ", "预览已暂停："),
    ("Connected - state ", "已连接 - 状态 "),
    ("Sent ", "已发送 "),
    ("Preview refresh failed: ", "预览刷新失败："),
    ("Preview load failed: ", "预览载入失败："),
    ("Imported ", "已导入 "),
    ("Capture import failed: ", "捕获导入失败："),
    ("Capture request failed: ", "捕获请求失败："),
    ("Captured ", "已捕获 "),
    ("T-pose capture request failed: ", "T 字姿态捕获请求失败："),
    ("T-pose capture import failed: ", "T 字姿态捕获导入失败："),
    ("Loaded matched T-pose target: ", "已载入同姿态 T 字目标："),
    ("T-pose target import failed: ", "T 字目标导入失败："),
    ("Loaded face target: ", "已载入脸部目标："),
    ("Face target import failed: ", "脸部目标导入失败："),
    ("Face solver initialization failed: ", "面部求解器初始化失败："),
    ("Face preview solved; ", "面部参数预览已求解；"),
    ("Face solve failed: ", "面部求解失败："),
    ("Face candidate sweep failed: ", "面部候选遍历失败："),
    ("Best face candidate: ", "最佳面部候选："),
    ("Face candidate finalization failed: ", "面部候选收尾失败："),
    ("Capturing face candidate ", "正在捕获面部候选 "),
    ("Face solution sent; waiting for exact Maker capture...", "面部参数解已发送；正在等待 Maker 精确回捕..."),
    ("Face solve applied and recaptured; ", "面部求解已应用并回捕；"),
    ("Face solve rolled back: ", "面部求解已回滚："),
    ("Native solver initialization failed: ", "原生求解器初始化失败："),
    ("Native preview solved; ", "原生参数预览已求解；"),
    ("Native solve failed: ", "原生参数求解失败："),
    ("Native candidate sweep failed: ", "原生候选遍历失败："),
    ("Best native candidate: ", "最佳原生候选："),
    ("Native candidate finalization failed: ", "原生候选收尾失败："),
    ("Capturing base candidate ", "正在捕获基础候选 "),
    ("ABMX preview solved; ", "ABMX 预览已求解；"),
    ("ABMX solve failed: ", "ABMX 求解失败："),
    ("Two-stage solve rolled back: ", "两阶段求解已回滚："),
    ("Two-stage recaptured, but Maker accepted ", "两阶段已回捕，但 Maker 只接受了 "),
    ("Two-stage solve applied and recaptured; ", "两阶段求解已应用并回捕；"),
    ("Prepared ", "已准备 "),
)


def _is_zh(settings) -> bool:
    return getattr(settings, "interface_language", "ZH_CN") == "ZH_CN"


def _tr(settings, english: str, chinese: str) -> str:
    return chinese if _is_zh(settings) else english


def _localized_status(settings) -> str:
    status = str(settings.status)
    if not _is_zh(settings):
        return status
    exact = STATUS_EXACT_ZH.get(status)
    if exact is not None:
        return exact
    for prefix, translated in STATUS_PREFIX_ZH:
        if status.startswith(prefix):
            return translated + status[len(prefix):]
    return status


def _slider_group_items(settings, _context):
    return [
        (
            key,
            GROUP_LABELS_ZH[key] if _is_zh(settings) else label,
            "",
        )
        for key, (label, _domain, _indices) in GROUPS.items()
    ]


def _pose_mode_items(settings, _context):
    if _is_zh(settings):
        return (
            ("POSE_SAFE", "站姿安全模式", "忽略手臂和手部姿态造成的躯干轮廓离群点"),
            ("MATCHED", "同姿态 / 完整表面", "仅在目标和 Maker 明确处于相同姿态时使用"),
        )
    return (
        ("POSE_SAFE", "Pose-safe standing", "Robust against small Maker idle-pose differences"),
        ("MATCHED", "Matched pose / full surface", "Use all silhouette samples"),
    )


def _native_strategy_items(settings, _context):
    if _is_zh(settings):
        return (
            ("profile", "稳健截面", "不依赖拓扑的身体截面拟合"),
            ("surface", "表面 Gauss-Newton", "最近表面拟合；需要相同姿态"),
        )
    return (
        ("profile", "Robust profile", "Topology-independent cross-section fitting"),
        ("surface", "Surface Gauss-Newton", "Nearest-surface fitting; requires matched pose"),
    )


def _abmx_strategy_items(settings, _context):
    if _is_zh(settings):
        return (
            ("profile", "稳健截面", "拟合截面上的剩余误差"),
            ("surface", "点到平面表面", "需要高度一致的姿态"),
        )
    return (
        ("profile", "Robust profile", "Cross-section residual fitting"),
        ("surface", "Point-to-plane surface", "Requires closely matched pose"),
    )


def _face_strategy_items(settings, _context):
    if _is_zh(settings):
        return (
            ("hybrid", "半脸语义轮廓 + 稳健表面", "在 +X 半脸先拟合五官层级，再做稠密表面精修"),
            ("profile", "半脸语义轮廓", "只拟合 +X 半脸的分层轮廓、鼻口投影和整体比例"),
            ("surface", "半脸稳健表面", "只做 +X 半脸皮肤的最近表面拟合"),
        )
    return (
        ("hybrid", "Half-face semantics + surface", "Fit +X half-face semantics, then refine its surface"),
        ("profile", "Half-face semantic profile", "Fit +X layered silhouette and nose/mouth projection"),
        ("surface", "Half-face robust surface", "Fit only the +X skin observation surface"),
    )

_suspend_updates = False
_push_due_at = 0.0
_last_state_mtime = 0
_response_models: dict[str, ResponseModel] = {}
_topologies = {}
_contract_ok = {"body": True, "face": True}
_capture_anchors = {}
_loaded_response_directory = ""
_abmx_available = False
_abmx_modifiers = []
_hair_baseline_matrix = None
_hair_last_matrix = None
_hair_last_maker_matrix = None
_hair_applying_state = False
BLENDER_REQUEST_SCHEMA = "kkchara.blender-command.v1"
BLENDER_RESPONSE_SCHEMA = "kkchara.blender-response.v1"


def _prop_name(domain: str, index: int) -> str:
    return f"{domain}_{index:02d}"


def _settings(context=None):
    scene = (context or bpy.context).scene
    return scene.kkchara_live


def _values(settings, domain: str) -> list[float]:
    names = FACE_SLIDERS if domain == "face" else BODY_SLIDERS
    return [float(getattr(settings, _prop_name(domain, index))) for index in range(len(names))]


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _preset_slug(value: str) -> str:
    slug = "".join(character if character.isalnum() or character in "-_" else "_" for character in value)
    slug = slug.strip("_-. ")
    return slug or "body-preset"


def _body_preset_root(settings) -> Path:
    return (
        Path(settings.game_root).expanduser().resolve()
        / "UserData"
        / "KKChara"
        / BODY_PRESET_DIRECTORY
    )


def _body_preset_path(settings, requested=None, *, for_save=False) -> Path:
    raw = str(requested or getattr(settings, "body_preset_path", "") or "").strip()
    if raw:
        destination = Path(bpy.path.abspath(raw)).expanduser().resolve()
    elif for_save:
        name = str(getattr(settings, "body_preset_name", "Body preset") or "Body preset")
        destination = _body_preset_root(settings) / f"{_preset_slug(name)}.json"
    else:
        raise ValueError("Body preset path is empty")
    if destination.suffix.lower() != ".json":
        raise ValueError("Body preset path must end with .json")
    return destination


def _validated_body_preset(document, settings=None):
    if not isinstance(document, dict):
        raise ValueError("Body preset must be a JSON object")
    if document.get("schema") != BODY_PRESET_SCHEMA:
        raise ValueError(f"Unsupported body preset schema: {document.get('schema')!r}")
    names = document.get("bodySliderNames")
    if names != list(BODY_SLIDERS):
        raise ValueError("Body preset slider order does not match this KK Live build")
    values = document.get("body")
    if not isinstance(values, list) or len(values) != len(BODY_SLIDERS):
        raise ValueError(f"Body preset must contain exactly {len(BODY_SLIDERS)} values")
    normalized = [float(value) for value in values]
    if not all(math.isfinite(value) for value in normalized):
        raise ValueError("Body preset contains a non-finite value")
    allow_extended = bool(getattr(settings, "allow_extended", False)) if settings is not None else False
    if not allow_extended:
        violations = [
            f"{BODY_SLIDERS[index]}={value:.6g}"
            for index, value in enumerate(normalized)
            if value < 0.0 or value > 1.0
        ]
        if violations:
            raise ValueError(
                "Body preset requires Extended -1..2 (SliderUnlocker): " + ", ".join(violations)
            )
    return normalized


def _save_body_preset(settings, payload=None):
    payload = dict(payload or {})
    allowed = {"path", "name", "overwrite", "metadata"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown body preset fields: {', '.join(unknown)}")
    name = str(payload.get("name") or settings.body_preset_name or "Body preset").strip()
    destination = _body_preset_path(settings, payload.get("path"), for_save=True)
    if destination.exists() and not bool(payload.get("overwrite", settings.body_preset_overwrite)):
        raise FileExistsError(f"Body preset already exists: {destination}")
    metadata = payload.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise ValueError("Body preset metadata must be a JSON object")
    body = _values(settings, "body")
    _validated_body_preset(
        {
            "schema": BODY_PRESET_SCHEMA,
            "bodySliderNames": list(BODY_SLIDERS),
            "body": body,
        },
        settings,
    )
    document = {
        "schema": BODY_PRESET_SCHEMA,
        "name": name,
        "bodySliderNames": list(BODY_SLIDERS),
        "body": body,
        "metadata": {
            **metadata,
            "savedBy": "KKChara Live Tracing",
            "blenderVersion": ".".join(str(value) for value in bpy.app.version),
            "blendFile": bpy.data.filepath,
            "savedUnixNs": time.time_ns(),
        },
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{time.time_ns()}.tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, destination)
    settings.body_preset_path = str(destination)
    settings.body_preset_name = name
    settings.status = f"Saved body preset: {destination.name}"
    return {
        "path": str(destination),
        "sha256": _sha256_file(destination),
        "bodyCount": len(body),
        "name": name,
    }


def _load_body_preset(settings, payload=None):
    global _suspend_updates
    payload = dict(payload or {})
    allowed = {"path", "sendToMaker"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown body preset fields: {', '.join(unknown)}")
    source = _body_preset_path(settings, payload.get("path"), for_save=False)
    if not source.is_file():
        raise FileNotFoundError(f"Body preset not found: {source}")
    document = json.loads(source.read_text(encoding="utf-8"))
    values = _validated_body_preset(document, settings)
    _suspend_updates = True
    try:
        for index, value in enumerate(values):
            setattr(settings, _prop_name("body", index), value)
        settings.body_preset_path = str(source)
        settings.body_preset_name = str(document.get("name") or source.stem)
    finally:
        _suspend_updates = False
    _update_preview(settings, {"body"})
    sent = bool(payload.get("sendToMaker", False))
    if sent:
        _send(settings)
    else:
        settings.status = f"Loaded body preset: {source.name}"
    return {
        "path": str(source),
        "sha256": _sha256_file(source),
        "bodyCount": len(values),
        "name": settings.body_preset_name,
        "body": values,
        "sentToMaker": sent,
    }


def _control_root(settings) -> Path:
    return Path(settings.game_root).expanduser().resolve() / "UserData" / "KKChara" / "blender-control"


def _write_control_response(settings, request_id: str, ok: bool, *, result=None, error=None):
    directory = _control_root(settings) / "responses"
    directory.mkdir(parents=True, exist_ok=True)
    document = {
        "schema": BLENDER_RESPONSE_SCHEMA,
        "requestId": request_id,
        "ok": bool(ok),
        "result": result if result is not None else {},
        "error": error,
        "blenderVersion": ".".join(str(value) for value in bpy.app.version),
        "blendFile": bpy.data.filepath,
        "completedUnixNs": time.time_ns(),
    }
    destination = directory / f"{request_id}.json"
    temporary = directory / f".{request_id}.{time.time_ns()}.tmp"
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, destination)


def _evaluated_mesh_geometry(object_name: str):
    obj = bpy.data.objects.get(object_name)
    if obj is None:
        raise ValueError(f"object not found: {object_name}")
    if obj.type != "MESH":
        raise ValueError(f"object is not a mesh: {object_name}")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh(preserve_all_data_layers=False, depsgraph=depsgraph)
    try:
        matrix = evaluated.matrix_world
        vertices = np.asarray(
            [tuple(matrix @ vertex.co) for vertex in mesh.vertices],
            dtype=np.float64,
        )
        mesh.calc_loop_triangles()
        triangles = tuple(tuple(loop.vertices) for loop in mesh.loop_triangles)
    finally:
        evaluated.to_mesh_clear()
    if not len(vertices) or not triangles:
        raise ValueError(f"object has no evaluated triangle geometry: {object_name}")
    return obj, vertices, triangles


def _largest_component_geometry(vertices: np.ndarray, triangles):
    triangle_array = np.asarray(triangles, dtype=np.int64)
    parent = np.arange(len(vertices), dtype=np.int64)

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first, second):
        first_root = find(int(first))
        second_root = find(int(second))
        if first_root != second_root:
            parent[second_root] = first_root

    for first, second, third in triangle_array:
        union(first, second)
        union(first, third)
    used = np.unique(triangle_array.reshape(-1))
    groups = {}
    for index in used:
        groups.setdefault(find(int(index)), []).append(int(index))
    if not groups:
        raise ValueError("mesh has no connected triangle component")
    selected = np.asarray(max(groups.values(), key=len), dtype=np.int64)
    selected.sort()
    remap = np.full(len(vertices), -1, dtype=np.int64)
    remap[selected] = np.arange(len(selected), dtype=np.int64)
    mask = np.all(remap[triangle_array] >= 0, axis=1)
    component_triangles = remap[triangle_array[mask]]
    return vertices[selected], tuple(tuple(int(value) for value in row) for row in component_triangles), selected


def _masked_geometry(vertices: np.ndarray, triangles, mask: np.ndarray):
    triangle_array = np.asarray(triangles, dtype=np.int64)
    selected_triangles = triangle_array[np.all(mask[triangle_array], axis=1)]
    if not len(selected_triangles):
        raise ValueError("geometry mask removed every triangle")
    selected = np.unique(selected_triangles.reshape(-1))
    remap = np.full(len(vertices), -1, dtype=np.int64)
    remap[selected] = np.arange(len(selected), dtype=np.int64)
    compact_triangles = remap[selected_triangles]
    return (
        vertices[selected],
        tuple(tuple(int(value) for value in row) for row in compact_triangles),
        selected,
    )


def _mesh_summary(object_name: str, *, slices: int = 21):
    obj, vertices, triangles = _evaluated_mesh_geometry(object_name)
    lower = vertices.min(axis=0)
    upper = vertices.max(axis=0)
    dimensions = upper - lower
    triangle_array = np.asarray(triangles, dtype=np.int64)
    a = vertices[triangle_array[:, 0]]
    b = vertices[triangle_array[:, 1]]
    c = vertices[triangle_array[:, 2]]
    cross = np.cross(b - a, c - a)
    surface_area = float(np.linalg.norm(cross, axis=1).sum() * 0.5)
    signed_volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)
    z_min, z_max = float(lower[2]), float(upper[2])
    height = max(z_max - z_min, 1e-8)
    band = max(height * 0.0075, 1e-5)
    profiles = []
    for fraction in np.linspace(0.0, 1.0, max(3, int(slices))):
        z = z_min + height * float(fraction)
        selected = vertices[np.abs(vertices[:, 2] - z) <= band]
        if not len(selected):
            nearest = np.argsort(np.abs(vertices[:, 2] - z))[: min(32, len(vertices))]
            selected = vertices[nearest]
        section_lower = selected.min(axis=0)
        section_upper = selected.max(axis=0)
        profiles.append(
            {
                "zFraction": float(fraction),
                "z": z,
                "widthX": float(section_upper[0] - section_lower[0]),
                "depthY": float(section_upper[1] - section_lower[1]),
                "centerX": float((section_upper[0] + section_lower[0]) * 0.5),
                "centerY": float((section_upper[1] + section_lower[1]) * 0.5),
                "sampleCount": int(len(selected)),
            }
        )
    return {
        "object": object_name,
        "data": obj.data.name,
        "vertexCount": int(len(vertices)),
        "triangleCount": int(len(triangles)),
        "bounds": {"min": lower.tolist(), "max": upper.tolist()},
        "centroid": vertices.mean(axis=0).tolist(),
        "dimensions": dimensions.tolist(),
        "surfaceArea": surface_area,
        "signedVolume": signed_volume,
        "vertexSha256": hashlib.sha256(vertices.astype("<f4").tobytes()).hexdigest().upper(),
        "zProfiles": profiles,
    }


def _sample_indices(count: int, maximum: int) -> np.ndarray:
    if count <= maximum:
        return np.arange(count, dtype=np.int64)
    return np.linspace(0, count - 1, maximum, dtype=np.int64)


def _nearest_distances(points: np.ndarray, target_vertices: np.ndarray, target_triangles, maximum: int):
    tree = BVHTree.FromPolygons(
        [Vector(value) for value in target_vertices],
        target_triangles,
        all_triangles=True,
    )
    indices = _sample_indices(len(points), maximum)
    distances = []
    for index in indices:
        nearest = tree.find_nearest(Vector(points[index]))
        if nearest is not None:
            distances.append(float(nearest[3]))
    if not distances:
        raise ValueError("BVH comparison produced no distances")
    return np.asarray(distances, dtype=np.float64)


def _distance_statistics(values: np.ndarray):
    return {
        "sampleCount": int(len(values)),
        "mean": float(values.mean()),
        "rms": float(np.sqrt(np.mean(values * values))),
        "p50": float(np.percentile(values, 50)),
        "p95": float(np.percentile(values, 95)),
        "max": float(values.max()),
    }


def _alignment_offset(source_vertices: np.ndarray, target_vertices: np.ndarray, mode: str):
    if mode == "none":
        return np.zeros(3, dtype=np.float64)
    source_lower = source_vertices.min(axis=0)
    source_upper = source_vertices.max(axis=0)
    target_lower = target_vertices.min(axis=0)
    target_upper = target_vertices.max(axis=0)
    if mode == "bounds_center":
        return (source_lower + source_upper - target_lower - target_upper) * 0.5
    if mode == "feet_center":
        source_center = (source_lower + source_upper) * 0.5
        target_center = (target_lower + target_upper) * 0.5
        return np.asarray(
            (
                source_center[0] - target_center[0],
                source_center[1] - target_center[1],
                source_lower[2] - target_lower[2],
            )
        )
    raise ValueError("alignment must be none, bounds_center, or feet_center")


def _compare_meshes(
    source_name: str,
    target_name: str,
    maximum_samples: int = 5000,
    alignment: str = "bounds_center",
):
    _source, source_vertices, source_triangles = _evaluated_mesh_geometry(source_name)
    _target, target_vertices, target_triangles = _evaluated_mesh_geometry(target_name)
    offset = _alignment_offset(source_vertices, target_vertices, alignment)
    target_vertices = target_vertices + offset
    forward = _nearest_distances(
        source_vertices,
        target_vertices,
        target_triangles,
        maximum_samples,
    )
    reverse = _nearest_distances(
        target_vertices,
        source_vertices,
        source_triangles,
        maximum_samples,
    )
    combined = np.concatenate((forward, reverse))
    target_height = float(np.ptp(target_vertices[:, 2]))
    return {
        "source": source_name,
        "target": target_name,
        "alignment": alignment,
        "targetTranslation": offset.tolist(),
        "metric": "bidirectional evaluated-world-space point-to-triangle distance",
        "sourceToTarget": _distance_statistics(forward),
        "targetToSource": _distance_statistics(reverse),
        "symmetric": _distance_statistics(combined),
        "targetHeight": target_height,
        "normalizedSymmetricRms": float(np.sqrt(np.mean(combined * combined)) / max(target_height, 1e-8)),
    }


def _response_influence(settings, domain: str):
    _ensure_response_resources(settings)
    if domain not in ("body", "face"):
        raise ValueError("domain must be body or face")
    model = _response_models[domain]
    derivatives = model.derivatives
    converted = np.empty_like(derivatives)
    converted[:, :, 0] = derivatives[:, :, 0]
    converted[:, :, 1] = -derivatives[:, :, 2]
    converted[:, :, 2] = derivatives[:, :, 1]
    baseline = unity_to_blender(model.baseline_vertices)
    z_min = float(baseline[:, 2].min())
    height = max(float(np.ptp(baseline[:, 2])), 1e-8)
    records = []
    for index, name in enumerate(model.slider_names):
        derivative = converted[index]
        magnitudes = np.linalg.norm(derivative, axis=1)
        strongest = int(np.argmax(magnitudes))
        axis_rms = np.sqrt(np.mean(derivative * derivative, axis=0))
        weighted_z = float(
            np.sum((baseline[:, 2] - z_min) * magnitudes) / max(float(magnitudes.sum()), 1e-12) / height
        )
        records.append(
            {
                "index": index,
                "name": name,
                "rms": float(np.sqrt(np.mean(magnitudes * magnitudes))),
                "max": float(magnitudes[strongest]),
                "axisRms": axis_rms.tolist(),
                "strongestVertex": strongest,
                "strongestZFraction": float((baseline[strongest, 2] - z_min) / height),
                "weightedZFraction": weighted_z,
            }
        )
    return {
        "domain": domain,
        "renderer": model.renderer_name,
        "vertexCount": int(len(model.baseline_vertices)),
        "responseDirectory": settings.response_directory,
        "parameters": records,
    }


def _fit_native_body_surface(settings, payload):
    _ensure_response_resources(settings)
    model = _response_models["body"]
    preview = bpy.data.objects.get("KKChara_BodyPreview")
    if preview is None:
        raise ValueError("KKChara_BodyPreview is not loaded")
    target_name = str(payload.get("target", "Hoheto_Target_Body"))
    _target, raw_target_vertices, target_triangles = _evaluated_mesh_geometry(target_name)
    alignment = str(payload.get("alignment", "bounds_center"))
    iterations = max(1, min(int(payload.get("iterations", 6)), 20))
    maximum_samples = max(250, min(int(payload.get("maximum_samples", 6000)), len(model.baseline_vertices)))
    regularization = float(payload.get("regularization", 1e-3))
    trust = float(payload.get("trust", 0.18))
    allow_extended = bool(payload.get("allow_extended", settings.allow_extended))
    lower, upper = (-1.0, 2.0) if allow_extended else (0.0, 1.0)
    z_min_fraction = float(payload.get("z_min_fraction", 0.02))
    z_max_fraction = float(payload.get("z_max_fraction", 0.98))

    response_derivatives = model.derivatives
    converted = np.empty_like(response_derivatives)
    converted[:, :, 0] = response_derivatives[:, :, 0]
    converted[:, :, 1] = -response_derivatives[:, :, 2]
    converted[:, :, 2] = response_derivatives[:, :, 1]
    world_linear = np.asarray(preview.matrix_world.to_3x3(), dtype=np.float64)
    world_derivatives = np.einsum("ab,snb->sna", world_linear, converted.astype(np.float64))
    current = np.asarray(_values(settings, "body"), dtype=np.float64)
    initial = current.copy()
    history = []

    for iteration in range(iterations):
        _update_preview(settings, {"body"})
        _preview, source_vertices, _source_triangles = _evaluated_mesh_geometry("KKChara_BodyPreview")
        offset = _alignment_offset(source_vertices, raw_target_vertices, alignment)
        target_vertices = raw_target_vertices + offset
        tree = BVHTree.FromPolygons(
            [Vector(value) for value in target_vertices],
            target_triangles,
            all_triangles=True,
        )
        z_min = float(source_vertices[:, 2].min())
        z_height = max(float(np.ptp(source_vertices[:, 2])), 1e-8)
        eligible = np.flatnonzero(
            ((source_vertices[:, 2] - z_min) / z_height >= z_min_fraction)
            & ((source_vertices[:, 2] - z_min) / z_height <= z_max_fraction)
        )
        if not len(eligible):
            raise ValueError("native fit z range selected no vertices")
        if len(eligible) > maximum_samples:
            eligible = eligible[np.linspace(0, len(eligible) - 1, maximum_samples, dtype=np.int64)]
        source_points = source_vertices[eligible]
        targets = np.empty_like(source_points)
        valid = np.ones(len(source_points), dtype=bool)
        for row, point in enumerate(source_points):
            nearest = tree.find_nearest(Vector(point))
            if nearest is None:
                valid[row] = False
            else:
                targets[row] = nearest[0]
        eligible = eligible[valid]
        source_points = source_points[valid]
        targets = targets[valid]
        residual = (targets - source_points).reshape(-1)
        design = world_derivatives[:, eligible, :].transpose(1, 2, 0).reshape(-1, len(current))
        gram = design.T @ design
        ridge = max(float(np.trace(gram) / len(current)) * regularization, 1e-10)
        right = design.T @ residual - ridge * (current - initial)
        step = np.linalg.solve(gram + np.eye(len(current)) * ridge, right)
        step = np.clip(step, -trust, trust)
        proposed = np.clip(current + step, lower, upper)
        actual_step = proposed - current
        current = proposed
        global _suspend_updates
        _suspend_updates = True
        try:
            settings.allow_extended = allow_extended
            for index, value in enumerate(current):
                setattr(settings, _prop_name("body", index), float(value))
        finally:
            _suspend_updates = False
        history.append(
            {
                "iteration": iteration + 1,
                "correspondenceCount": int(len(source_points)),
                "oneWayRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                "stepL2": float(np.linalg.norm(actual_step)),
                "maximumStep": float(np.max(np.abs(actual_step))),
                "boundCount": int(np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))),
            }
        )
        if float(np.linalg.norm(actual_step)) < 1e-5:
            break
    _update_preview(settings, {"body"})
    comparison = _compare_meshes(
        "KKChara_BodyPreview",
        target_name,
        maximum_samples=maximum_samples,
        alignment=alignment,
    )
    if payload.get("send_to_maker"):
        _send(settings)
    return {
        "body": current.tolist(),
        "initialBody": initial.tolist(),
        "history": history,
        "comparison": comparison,
        "sentToMaker": bool(payload.get("send_to_maker")),
        "experimental": True,
        "warning": "Nearest-surface Gauss-Newton fit; validate anatomy and animation before saving a card.",
    }


def _profile_features(
    vertices: np.ndarray,
    fractions: np.ndarray,
    *,
    pose_safe: bool = False,
):
    lower = vertices.min(axis=0)
    upper = vertices.max(axis=0)
    height = max(float(upper[2] - lower[2]), 1e-8)
    band = height * 0.012
    features = [height]
    names = ["height"]
    for fraction in fractions:
        z = float(lower[2] + height * fraction)
        section = vertices[np.abs(vertices[:, 2] - z) <= band]
        if len(section) < 24:
            nearest = np.argsort(np.abs(vertices[:, 2] - z))[: min(64, len(vertices))]
            section = vertices[nearest]
        if pose_safe and fraction >= 0.42:
            # Standing-pose arms and hands occupy the outermost X samples.
            # Trim them from torso sections so an arm swing is not solved as
            # shoulder, waist, or bust width. Legs retain their full span.
            x_low, x_high = np.percentile(section[:, 0], (12.0, 88.0))
            y_low, y_high = np.percentile(section[:, 1], (5.0, 95.0))
        else:
            x_low, x_high = np.percentile(section[:, 0], (2.0, 98.0))
            y_low, y_high = np.percentile(section[:, 1], (2.0, 98.0))
        features.extend((float(x_high - x_low), float(y_high - y_low)))
        names.extend((f"width_{fraction:.4f}", f"depth_{fraction:.4f}"))
    return np.asarray(features, dtype=np.float64), names


def _fit_native_body_profile(settings, payload):
    global _suspend_updates
    _ensure_response_resources(settings)
    model = _response_models["body"]
    preview = bpy.data.objects.get("KKChara_BodyPreview")
    if preview is None:
        raise ValueError("KKChara_BodyPreview is not loaded")
    target_name = str(payload.get("target", "Hoheto_Target_Body"))
    _target, target_vertices, _target_triangles = _evaluated_mesh_geometry(target_name)
    iterations = max(1, min(int(payload.get("iterations", 5)), 20))
    regularization = float(payload.get("regularization", 0.04))
    trust = float(payload.get("trust", 0.08))
    maximum_total_delta = float(payload.get("maximum_total_delta", 0.45))
    allow_extended = bool(payload.get("allow_extended", settings.allow_extended))
    lower, upper = (-1.0, 2.0) if allow_extended else (0.0, 1.0)
    fractions = np.linspace(
        float(payload.get("z_min_fraction", 0.04)),
        float(payload.get("z_max_fraction", 0.96)),
        max(9, min(int(payload.get("slices", 31)), 61)),
    )
    pose_safe = str(payload.get("pose_mode", "POSE_SAFE")) == "POSE_SAFE"
    active_names = payload.get("active_sliders")
    if active_names is None:
        active = [index for index in range(len(BODY_SLIDERS)) if index not in (11, 12, 13)]
    else:
        if not isinstance(active_names, list):
            raise ValueError("active_sliders must be a list")
        unknown = sorted(set(active_names) - set(BODY_SLIDERS))
        if unknown:
            raise ValueError("unknown active body sliders: " + ", ".join(unknown))
        active = [BODY_SLIDERS.index(name) for name in active_names]
    if not active:
        raise ValueError("native profile fit requires at least one active slider")

    response_derivatives = model.derivatives
    converted = np.empty_like(response_derivatives)
    converted[:, :, 0] = response_derivatives[:, :, 0]
    converted[:, :, 1] = -response_derivatives[:, :, 2]
    converted[:, :, 2] = response_derivatives[:, :, 1]
    world_linear = np.asarray(preview.matrix_world.to_3x3(), dtype=np.float64)
    world_derivatives = np.einsum("ab,snb->sna", world_linear, converted.astype(np.float64))
    target_features, feature_names = _profile_features(
        target_vertices,
        fractions,
        pose_safe=pose_safe,
    )
    feature_scale = np.full(len(target_features), max(float(target_features[0]), 1e-8))
    feature_weights = np.ones(len(target_features), dtype=np.float64)
    feature_weights[0] = 2.0
    current = np.asarray(_values(settings, "body"), dtype=np.float64)
    initial = current.copy()
    history = []

    for iteration in range(iterations):
        _update_preview(settings, {"body"})
        _preview, source_vertices, _source_triangles = _evaluated_mesh_geometry("KKChara_BodyPreview")
        source_features, _names = _profile_features(
            source_vertices,
            fractions,
            pose_safe=pose_safe,
        )
        residual = (target_features - source_features) / feature_scale * feature_weights
        design_columns = []
        numerical_delta = 0.05
        for index in active:
            perturbed_features, _unused = _profile_features(
                source_vertices + world_derivatives[index] * numerical_delta,
                fractions,
                pose_safe=pose_safe,
            )
            derivative = (perturbed_features - source_features) / numerical_delta
            design_columns.append(derivative / feature_scale * feature_weights)
        design = np.stack(design_columns, axis=1)
        gram = design.T @ design
        ridge = max(float(np.trace(gram) / len(active)) * regularization, 1e-10)
        active_current = current[active]
        active_initial = initial[active]
        right = design.T @ residual - ridge * (active_current - active_initial)
        step = np.linalg.solve(gram + np.eye(len(active)) * ridge, right)
        step = np.clip(step, -trust, trust)
        proposed = np.clip(active_current + step, lower, upper)
        proposed = np.clip(
            proposed,
            active_initial - maximum_total_delta,
            active_initial + maximum_total_delta,
        )
        actual_step = proposed - active_current
        current[active] = proposed
        _suspend_updates = True
        try:
            settings.allow_extended = allow_extended
            for index, value in enumerate(current):
                setattr(settings, _prop_name("body", index), float(value))
        finally:
            _suspend_updates = False
        history.append(
            {
                "iteration": iteration + 1,
                "profileRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                "stepL2": float(np.linalg.norm(actual_step)),
                "maximumStep": float(np.max(np.abs(actual_step))),
                "boundCount": int(np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))),
            }
        )
        if float(np.linalg.norm(actual_step)) < 1e-5:
            break
    _update_preview(settings, {"body"})
    _preview, final_vertices, _triangles = _evaluated_mesh_geometry("KKChara_BodyPreview")
    final_features, _names = _profile_features(
        final_vertices,
        fractions,
        pose_safe=pose_safe,
    )
    final_residual = (target_features - final_features) / feature_scale * feature_weights
    comparison = _compare_meshes(
        "KKChara_BodyPreview",
        target_name,
        maximum_samples=int(payload.get("maximum_samples", 6000)),
        alignment=str(payload.get("alignment", "bounds_center")),
    )
    if payload.get("send_to_maker"):
        _send(settings)
    return {
        "strategy": "normalized robust cross-section profile",
        "poseMode": "pose-safe standing" if pose_safe else "matched pose",
        "body": current.tolist(),
        "initialBody": initial.tolist(),
        "activeSliders": [BODY_SLIDERS[index] for index in active],
        "frozenSliders": [name for index, name in enumerate(BODY_SLIDERS) if index not in active],
        "featureNames": feature_names,
        "history": history,
        "finalProfileRms": float(np.sqrt(np.mean(final_residual * final_residual))),
        "comparison": comparison,
        "sentToMaker": bool(payload.get("send_to_maker")),
        "experimental": True,
        "warning": "Profile fit is topology-independent; validate front/profile anatomy and animation.",
    }


def _fit_native_body(settings, payload):
    strategy = str(payload.get("strategy", "profile"))
    if strategy == "profile":
        return _fit_native_body_profile(settings, payload)
    if strategy == "surface":
        return _fit_native_body_surface(settings, payload)
    raise ValueError("native body fit strategy must be profile or surface")


def _face_profile_features(vertices: np.ndarray, triangles, *, slices: int = 19):
    skin, _skin_triangles, _indices = _largest_component_geometry(vertices, triangles)
    observation = canonical_face_observation_masks(skin)
    front_half = skin[observation.front_half]
    if len(front_half) < 100:
        raise ValueError("face mesh has too few canonical half-face vertices")
    lower = front_half.min(axis=0)
    upper = front_half.max(axis=0)
    dimensions = upper - lower
    height = max(float(dimensions[2]), 1e-8)
    half_width = max(float(upper[0] - observation.center_x), 1e-8)
    width = half_width * 2.0
    depth = max(float(dimensions[1]), 1e-8)
    features = [height, width, depth]
    names = ["face_height", "face_width", "face_depth"]
    weights = [1.6, 1.2, 0.8]
    center_x = observation.center_x
    center_y = float((lower[1] + upper[1]) * 0.5)
    band = height * 0.025
    fractions = np.linspace(0.08, 0.92, max(11, min(int(slices), 31)))
    for fraction in fractions:
        z = float(lower[2] + height * fraction)
        section = front_half[np.abs(front_half[:, 2] - z) <= band]
        if len(section) < 10:
            nearest = np.argsort(np.abs(front_half[:, 2] - z))[: min(32, len(front_half))]
            section = front_half[nearest]
        x_high = float(np.percentile(section[:, 0], 98.0))
        y_front, y_back = np.percentile(section[:, 1], (3.0, 97.0))
        local_width = max((x_high - center_x) * 2.0, width * 0.01)
        center_strip = section[np.abs(section[:, 0] - center_x) <= max(local_width * 0.14, width * 0.025)]
        if len(center_strip) < 5:
            center_strip = section[np.argsort(np.abs(section[:, 0] - center_x))[: min(16, len(section))]]
        center_front = float(np.percentile(center_strip[:, 1], 5.0))
        features.extend(
            (
                float(local_width),
                float(y_back - y_front),
                center_y - center_front,
            )
        )
        label = f"{fraction:.4f}"
        names.extend((f"width_{label}", f"depth_{label}", f"center_front_{label}"))
        weights.extend((1.0, 0.75, 1.15))
    return (
        np.asarray(features, dtype=np.float64),
        names,
        np.asarray(weights, dtype=np.float64),
    )


def _face_surface_comparison(source_name: str, target_name: str, *, alignment="bounds_center", maximum_samples=4000):
    _source, source_vertices, source_triangles = _evaluated_mesh_geometry(source_name)
    _target, target_vertices, target_triangles = _evaluated_mesh_geometry(target_name)
    source_skin, source_skin_triangles, _source_indices = _largest_component_geometry(
        source_vertices, source_triangles
    )
    target_skin, target_skin_triangles, _target_indices = _largest_component_geometry(
        target_vertices, target_triangles
    )
    offset = _alignment_offset(source_skin, target_skin, alignment)
    target_skin = target_skin + offset
    source_observation = canonical_face_observation_masks(source_skin)
    target_observation = canonical_face_observation_masks(target_skin)
    source_half, source_half_triangles, _source_half_indices = _masked_geometry(
        source_skin,
        source_skin_triangles,
        source_observation.half,
    )
    target_half, target_half_triangles, _target_half_indices = _masked_geometry(
        target_skin,
        target_skin_triangles,
        target_observation.half,
    )
    source_front = source_skin[source_observation.front_half]
    target_front = target_skin[target_observation.front_half]
    forward = _nearest_distances(
        source_front,
        target_half,
        target_half_triangles,
        maximum_samples,
    )
    reverse = _nearest_distances(
        target_front,
        source_half,
        source_half_triangles,
        maximum_samples,
    )
    combined = np.concatenate((forward, reverse))
    target_height = max(float(np.ptp(target_skin[:, 2])), 1e-8)
    return {
        "source": source_name,
        "target": target_name,
        "alignment": alignment,
        "targetTranslation": offset.tolist(),
        "metric": "canonical-positive-X half-face bidirectional point-to-triangle distance",
        "observationSide": "positive_x",
        "sourceToTarget": _distance_statistics(forward),
        "targetToSource": _distance_statistics(reverse),
        "symmetric": _distance_statistics(combined),
        "targetHeight": target_height,
        "normalizedSymmetricRms": float(np.sqrt(np.mean(combined * combined)) / target_height),
        "sourceSkinVertices": int(len(source_skin)),
        "targetSkinVertices": int(len(target_skin)),
        "sourceHalfVertices": int(len(source_half)),
        "targetHalfVertices": int(len(target_half)),
        "sourceFrontHalfVertices": int(len(source_front)),
        "targetFrontHalfVertices": int(len(target_front)),
    }


def _assign_face_solution(settings, values):
    global _suspend_updates
    numbers = np.asarray(tuple(values), dtype=np.float64)
    if numbers.shape != (len(FACE_SLIDERS),):
        raise ValueError("face solution must contain exactly 52 values")
    _suspend_updates = True
    try:
        for index, value in enumerate(numbers):
            setattr(settings, _prop_name("face", index), float(value))
    finally:
        _suspend_updates = False
    _update_preview(settings, {"face"})


def _fit_native_face_profile(settings, payload):
    _ensure_response_resources(settings)
    model = _response_models["face"]
    preview = bpy.data.objects.get("KKChara_FacePreview")
    if preview is None:
        raise ValueError("KKChara_FacePreview is not loaded")
    target_name = str(payload.get("target", settings.target_face_object))
    _target, target_vertices, target_triangles = _evaluated_mesh_geometry(target_name)
    iterations = max(1, min(int(payload.get("profile_iterations", payload.get("iterations", 7))), 20))
    regularization = float(payload.get("profile_regularization", payload.get("regularization", 0.06)))
    trust = float(payload.get("profile_trust", payload.get("trust", 0.05)))
    maximum_total_delta = float(payload.get("maximum_total_delta", 0.35))
    allow_extended = bool(payload.get("allow_extended", settings.allow_extended))
    lower, upper = (-1.0, 2.0) if allow_extended else (0.0, 1.0)
    slices = int(payload.get("face_slices", 19))

    derivatives = model.derivatives
    converted = np.empty_like(derivatives)
    converted[:, :, 0] = derivatives[:, :, 0]
    converted[:, :, 1] = -derivatives[:, :, 2]
    converted[:, :, 2] = derivatives[:, :, 1]
    world_linear = np.asarray(preview.matrix_world.to_3x3(), dtype=np.float64)
    world_derivatives = np.einsum("ab,snb->sna", world_linear, converted.astype(np.float64))
    target_features, feature_names, feature_weights = _face_profile_features(
        target_vertices,
        target_triangles,
        slices=slices,
    )
    feature_scale = np.full(len(target_features), max(float(target_features[0]), 1e-8))
    current = np.asarray(_values(settings, "face"), dtype=np.float64)
    initial = current.copy()
    active = list(range(len(FACE_SLIDERS)))
    history = []

    for iteration in range(iterations):
        _update_preview(settings, {"face"})
        _preview, source_vertices, source_triangles = _evaluated_mesh_geometry("KKChara_FacePreview")
        source_features, _names, _weights = _face_profile_features(
            source_vertices,
            source_triangles,
            slices=slices,
        )
        residual = (target_features - source_features) / feature_scale * feature_weights
        numerical_delta = 0.04
        design_columns = []
        for index in active:
            perturbed, _unused_names, _unused_weights = _face_profile_features(
                source_vertices + world_derivatives[index] * numerical_delta,
                source_triangles,
                slices=slices,
            )
            derivative = (perturbed - source_features) / numerical_delta
            design_columns.append(derivative / feature_scale * feature_weights)
        design = np.stack(design_columns, axis=1)
        responsive = np.linalg.norm(design, axis=0) > 1e-7
        if not np.any(responsive):
            raise ValueError("face response has no observable profile columns")
        responsive_indices = np.flatnonzero(responsive)
        reduced = design[:, responsive]
        gram = reduced.T @ reduced
        ridge = max(float(np.trace(gram) / len(responsive_indices)) * regularization, 1e-10)
        selected = np.asarray(active, dtype=np.int64)[responsive_indices]
        right = reduced.T @ residual - ridge * (current[selected] - initial[selected])
        step = np.linalg.solve(gram + np.eye(len(selected)) * ridge, right)
        step = np.clip(step, -trust, trust)
        proposed = np.clip(current[selected] + step, lower, upper)
        proposed = np.clip(
            proposed,
            initial[selected] - maximum_total_delta,
            initial[selected] + maximum_total_delta,
        )
        actual_step = proposed - current[selected]
        current[selected] = proposed
        _assign_face_solution(settings, current)
        history.append(
            {
                "iteration": iteration + 1,
                "profileRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                "responsiveSliderCount": int(len(selected)),
                "stepL2": float(np.linalg.norm(actual_step)),
                "maximumStep": float(np.max(np.abs(actual_step))),
                "boundCount": int(np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))),
            }
        )
        if float(np.linalg.norm(actual_step)) < 1e-5:
            break

    _update_preview(settings, {"face"})
    _preview, final_vertices, final_triangles = _evaluated_mesh_geometry("KKChara_FacePreview")
    final_features, _names, _weights = _face_profile_features(
        final_vertices,
        final_triangles,
        slices=slices,
    )
    final_residual = (target_features - final_features) / feature_scale * feature_weights
    comparison = _face_surface_comparison(
        "KKChara_FacePreview",
        target_name,
        alignment=str(payload.get("alignment", "bounds_center")),
        maximum_samples=int(payload.get("maximum_samples", 4000)),
    )
    score = float(np.sqrt(np.mean(final_residual * final_residual))) + float(
        comparison["normalizedSymmetricRms"]
    )
    return {
        "strategy": "normalized semantic face profile",
        "face": current.tolist(),
        "initialFace": initial.tolist(),
        "activeSliders": [FACE_SLIDERS[index] for index in active],
        "featureNames": feature_names,
        "history": history,
        "finalProfileRms": float(np.sqrt(np.mean(final_residual * final_residual))),
        "comparison": comparison,
        "score": score,
        "sentToMaker": False,
        "experimental": True,
    }


def _fit_native_face_surface(settings, payload):
    _ensure_response_resources(settings)
    model = _response_models["face"]
    preview = bpy.data.objects.get("KKChara_FacePreview")
    if preview is None:
        raise ValueError("KKChara_FacePreview is not loaded")
    target_name = str(payload.get("target", settings.target_face_object))
    _target, raw_target_vertices, raw_target_triangles = _evaluated_mesh_geometry(target_name)
    target_vertices, target_triangles, _target_indices = _largest_component_geometry(
        raw_target_vertices, raw_target_triangles
    )
    target_observation = canonical_face_observation_masks(target_vertices)
    target_half, target_half_triangles, _target_half_indices = _masked_geometry(
        target_vertices,
        target_triangles,
        target_observation.half,
    )
    iterations = max(1, min(int(payload.get("surface_iterations", payload.get("iterations", 5))), 16))
    regularization = float(payload.get("surface_regularization", payload.get("regularization", 0.03)))
    trust = float(payload.get("surface_trust", payload.get("trust", 0.03)))
    maximum_total_delta = float(payload.get("surface_maximum_total_delta", 0.15))
    maximum_samples = max(400, min(int(payload.get("maximum_samples", 4000)), len(model.baseline_vertices)))
    alignment = str(payload.get("alignment", "bounds_center"))
    trim_quantile = min(max(float(payload.get("surface_trim_quantile", 0.92)), 0.65), 1.0)
    allow_extended = bool(payload.get("allow_extended", settings.allow_extended))
    lower, upper = (-1.0, 2.0) if allow_extended else (0.0, 1.0)

    derivatives = model.derivatives
    converted = np.empty_like(derivatives)
    converted[:, :, 0] = derivatives[:, :, 0]
    converted[:, :, 1] = -derivatives[:, :, 2]
    converted[:, :, 2] = derivatives[:, :, 1]
    world_linear = np.asarray(preview.matrix_world.to_3x3(), dtype=np.float64)
    world_derivatives = np.einsum("ab,snb->sna", world_linear, converted.astype(np.float64))
    current = np.asarray(_values(settings, "face"), dtype=np.float64)
    initial = current.copy()
    history = []

    for iteration in range(iterations):
        _update_preview(settings, {"face"})
        _preview, source_vertices, source_triangles = _evaluated_mesh_geometry("KKChara_FacePreview")
        source_skin, _source_skin_triangles, source_indices = _largest_component_geometry(
            source_vertices, source_triangles
        )
        offset = _alignment_offset(source_skin, target_vertices, alignment)
        aligned_target = target_half + offset
        tree = BVHTree.FromPolygons(
            [Vector(value) for value in aligned_target],
            target_half_triangles,
            all_triangles=True,
        )
        source_observation = canonical_face_observation_masks(source_skin)
        eligible = source_indices[source_observation.front_half]
        if len(eligible) > maximum_samples:
            eligible = eligible[np.linspace(0, len(eligible) - 1, maximum_samples, dtype=np.int64)]
        source_points = source_vertices[eligible]
        targets = np.empty_like(source_points)
        valid = np.ones(len(source_points), dtype=bool)
        distances = np.empty(len(source_points), dtype=np.float64)
        for row, point in enumerate(source_points):
            nearest = tree.find_nearest(Vector(point))
            if nearest is None:
                valid[row] = False
                distances[row] = np.inf
            else:
                targets[row] = nearest[0]
                distances[row] = float((Vector(point) - nearest[0]).length)
        finite_distances = distances[valid]
        if not len(finite_distances):
            raise ValueError("face surface fit found no valid correspondences")
        cutoff = float(np.quantile(finite_distances, trim_quantile))
        valid &= distances <= cutoff
        eligible = eligible[valid]
        source_points = source_points[valid]
        targets = targets[valid]
        residual = (targets - source_points).reshape(-1)
        design = world_derivatives[:, eligible, :].transpose(1, 2, 0).reshape(-1, len(current))
        responsive = np.linalg.norm(design, axis=0) > 1e-8
        selected = np.flatnonzero(responsive)
        reduced = design[:, responsive]
        gram = reduced.T @ reduced
        ridge = max(float(np.trace(gram) / max(len(selected), 1)) * regularization, 1e-10)
        right = reduced.T @ residual - ridge * (current[selected] - initial[selected])
        step = np.linalg.solve(gram + np.eye(len(selected)) * ridge, right)
        step = np.clip(step, -trust, trust)
        proposed = np.clip(current[selected] + step, lower, upper)
        proposed = np.clip(
            proposed,
            initial[selected] - maximum_total_delta,
            initial[selected] + maximum_total_delta,
        )
        actual_step = proposed - current[selected]
        current[selected] = proposed
        _assign_face_solution(settings, current)
        history.append(
            {
                "iteration": iteration + 1,
                "observationSide": "positive_x",
                "correspondenceCount": int(len(source_points)),
                "trimDistance": cutoff,
                "oneWayRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                "stepL2": float(np.linalg.norm(actual_step)),
                "maximumStep": float(np.max(np.abs(actual_step))),
                "boundCount": int(np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))),
            }
        )
        if float(np.linalg.norm(actual_step)) < 1e-5:
            break

    _update_preview(settings, {"face"})
    _preview, final_vertices, final_triangles = _evaluated_mesh_geometry("KKChara_FacePreview")
    target_features, _feature_names, feature_weights = _face_profile_features(
        raw_target_vertices, raw_target_triangles
    )
    final_features, _unused_names, _unused_weights = _face_profile_features(
        final_vertices, final_triangles
    )
    feature_scale = np.full(len(target_features), max(float(target_features[0]), 1e-8))
    final_residual = (target_features - final_features) / feature_scale * feature_weights
    comparison = _face_surface_comparison(
        "KKChara_FacePreview",
        target_name,
        alignment=alignment,
        maximum_samples=maximum_samples,
    )
    score = float(np.sqrt(np.mean(final_residual * final_residual))) + float(
        comparison["normalizedSymmetricRms"]
    )
    return {
        "strategy": "trimmed canonical half-face surface",
        "observationSide": "positive_x",
        "face": current.tolist(),
        "initialFace": initial.tolist(),
        "history": history,
        "finalProfileRms": float(np.sqrt(np.mean(final_residual * final_residual))),
        "comparison": comparison,
        "score": score,
        "sentToMaker": False,
        "experimental": True,
    }


def _fit_native_face(settings, payload):
    strategy = str(payload.get("strategy", "hybrid"))
    initial = list(_values(settings, "face"))
    if strategy == "profile":
        result = _fit_native_face_profile(settings, payload)
    elif strategy == "surface":
        result = _fit_native_face_surface(settings, payload)
    elif strategy == "hybrid":
        profile = _fit_native_face_profile(settings, payload)
        surface = _fit_native_face_surface(settings, payload)
        result = {
            "schema": "kkchara.face-hybrid-fit.v1",
            "strategy": "canonical half-face semantic profile followed by trimmed surface refinement",
            "observationSide": "positive_x",
            "initialFace": initial,
            "face": surface["face"],
            "profile": profile,
            "surface": surface,
            "finalProfileRms": surface["finalProfileRms"],
            "comparison": surface["comparison"],
            "score": surface["score"],
            "sentToMaker": False,
            "experimental": True,
            "warning": "Validate front, profile, three-quarter, blink, and mouth-open views before saving.",
        }
    else:
        raise ValueError("native face fit strategy must be hybrid, profile, or surface")
    if payload.get("send_to_maker"):
        _send(settings)
        result["sentToMaker"] = True
    return result


def _abmx_plan_modifiers(plan, coefficients):
    names = [str(value) for value in plan.get("parameterNames", [])]
    starts = [int(value) for value in plan.get("parameterStarts", [])]
    counts = [int(value) for value in plan.get("parameterCounts", [])]
    bones = [str(value) for value in plan.get("bones", [])]
    values = np.asarray(coefficients, dtype=np.float64)
    if values.shape != (len(names),) or len(starts) != len(names) or len(counts) != len(names):
        raise ValueError("ABMX plan parameter arrays are inconsistent")
    delta_arrays = {
        key: np.asarray(plan.get(key, []), dtype=np.float64)
        for key in (
            "scaleDeltaX",
            "scaleDeltaY",
            "scaleDeltaZ",
            "lengthDelta",
            "positionDeltaX",
            "positionDeltaY",
            "positionDeltaZ",
            "rotationDeltaX",
            "rotationDeltaY",
            "rotationDeltaZ",
        )
    }
    if any(array.shape != (len(bones),) for array in delta_arrays.values()):
        raise ValueError("ABMX plan bone arrays are inconsistent")
    modifiers = {}
    for parameter_index, coefficient in enumerate(values):
        start = starts[parameter_index]
        end = start + counts[parameter_index]
        if start < 0 or end > len(bones) or start == end:
            raise ValueError("ABMX plan parameter range is invalid")
        for record_index in range(start, end):
            bone = bones[record_index]
            modifier = modifiers.setdefault(
                bone,
                {
                    "bone": bone,
                    "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
                    "length": 1.0,
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                    "rotation": {"x": 0.0, "y": 0.0, "z": 0.0},
                },
            )
            for axis, key in zip("xyz", ("scaleDeltaX", "scaleDeltaY", "scaleDeltaZ"), strict=True):
                modifier["scale"][axis] += float(coefficient * delta_arrays[key][record_index])
            modifier["length"] += float(coefficient * delta_arrays["lengthDelta"][record_index])
            for axis, key in zip(
                "xyz",
                ("positionDeltaX", "positionDeltaY", "positionDeltaZ"),
                strict=True,
            ):
                modifier["position"][axis] += float(coefficient * delta_arrays[key][record_index])
            for axis, key in zip(
                "xyz",
                ("rotationDeltaX", "rotationDeltaY", "rotationDeltaZ"),
                strict=True,
            ):
                modifier["rotation"][axis] += float(coefficient * delta_arrays[key][record_index])
    return list(modifiers.values())


def _fit_abmx_surface_coefficients(
    baseline_vertices,
    derivatives,
    target_vertices,
    target_triangles,
    active,
    payload,
):
    iterations = max(1, min(int(payload.get("iterations", 8)), 20))
    maximum_samples = max(250, min(int(payload.get("maximum_samples", 6000)), len(baseline_vertices)))
    regularization = float(payload.get("regularization", 0.02))
    trust = float(payload.get("trust", 0.5))
    lower = float(payload.get("lower", -5.0))
    upper = float(payload.get("upper", 5.0))
    maximum_total = float(payload.get("maximum_total", 5.0))
    maximum_correspondence = float(payload.get("maximum_correspondence", 0.09))
    alignment = str(payload.get("alignment", "feet_center"))
    z_min_fraction = float(payload.get("z_min_fraction", 0.08))
    z_max_fraction = float(payload.get("z_max_fraction", 0.94))

    active_derivatives = derivatives[active]
    influence = np.sqrt(np.sum(active_derivatives * active_derivatives, axis=(0, 2)))
    z_min = float(baseline_vertices[:, 2].min())
    z_height = max(float(np.ptp(baseline_vertices[:, 2])), 1e-8)
    eligible = np.flatnonzero(
        (influence > 1e-9)
        & ((baseline_vertices[:, 2] - z_min) / z_height >= z_min_fraction)
        & ((baseline_vertices[:, 2] - z_min) / z_height <= z_max_fraction)
    )
    if not len(eligible):
        raise ValueError("ABMX surface fit selected no influenced vertices")
    if len(eligible) > maximum_samples:
        order = np.argsort(influence[eligible])
        eligible = eligible[order[np.linspace(0, len(order) - 1, maximum_samples, dtype=np.int64)]]

    current = np.zeros(derivatives.shape[0], dtype=np.float64)
    history = []
    for iteration in range(iterations):
        source_vertices = baseline_vertices + np.tensordot(current, derivatives, axes=(0, 0))
        offset = _alignment_offset(source_vertices, target_vertices, alignment)
        aligned_target = target_vertices + offset
        tree = BVHTree.FromPolygons(
            [Vector(value) for value in aligned_target],
            target_triangles,
            all_triangles=True,
        )
        source_points = source_vertices[eligible]
        nearest_points = np.empty_like(source_points)
        normals = np.empty_like(source_points)
        valid = np.ones(len(source_points), dtype=bool)
        distances = np.empty(len(source_points), dtype=np.float64)
        for row, point in enumerate(source_points):
            nearest = tree.find_nearest(Vector(point))
            if nearest is None:
                valid[row] = False
                continue
            nearest_points[row] = nearest[0]
            normals[row] = nearest[1]
            distances[row] = float(nearest[3])
        valid &= np.isfinite(distances) & (distances <= maximum_correspondence)
        if int(np.sum(valid)) < max(64, len(active) * 4):
            raise ValueError("ABMX surface fit has too few valid point-to-surface correspondences")
        selected = eligible[valid]
        source_points = source_points[valid]
        nearest_points = nearest_points[valid]
        normals = normals[valid]
        residual = np.einsum("ij,ij->i", nearest_points - source_points, normals)
        design = np.einsum(
            "pij,ij->ip",
            active_derivatives[:, selected, :],
            normals,
        )
        absolute_residual = np.abs(residual)
        huber = max(float(np.percentile(absolute_residual, 65)), 1e-5)
        weights = np.minimum(1.0, huber / np.maximum(absolute_residual, 1e-8))
        weighted_design = design * np.sqrt(weights)[:, None]
        weighted_residual = residual * np.sqrt(weights)
        gram = weighted_design.T @ weighted_design
        ridge = max(float(np.trace(gram) / len(active)) * regularization, 1e-10)
        step = np.linalg.solve(
            gram + np.eye(len(active)) * ridge,
            weighted_design.T @ weighted_residual,
        )
        step = np.clip(step, -trust, trust)
        proposed = np.clip(current[active] + step, lower, upper)
        proposed = np.clip(proposed, -maximum_total, maximum_total)
        actual_step = proposed - current[active]
        current[active] = proposed
        history.append(
            {
                "iteration": iteration + 1,
                "correspondenceCount": int(len(residual)),
                "pointToPlaneRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                "pointToPlaneP95BeforeStep": float(np.percentile(absolute_residual, 95)),
                "stepL2": float(np.linalg.norm(actual_step)),
                "maximumStep": float(np.max(np.abs(actual_step))),
                "boundCount": int(
                    np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))
                ),
            }
        )
        if float(np.linalg.norm(actual_step)) < 1e-5:
            break
    return current, history


def _fit_abmx_body(settings, payload):
    global _abmx_modifiers
    response_path = Path(str(payload.get("response", ""))).expanduser().resolve()
    plan_path = Path(str(payload.get("plan", ""))).expanduser().resolve()
    if not response_path.is_file() or not plan_path.is_file():
        raise ValueError("fit_abmx_body requires existing response and plan paths")
    model = ResponseModel.load(response_path)
    if model.domain != "abmx":
        raise ValueError("fit_abmx_body response domain must be abmx")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("schema") != "kkchara.abmx-sampling-plan.v1":
        raise ValueError("unsupported ABMX sampling plan schema")
    if tuple(plan.get("parameterNames", ())) != model.slider_names:
        raise ValueError("ABMX response and plan parameter names differ")

    topology_path, _capture = find_capture_mesh(
        settings.game_root,
        model.renderer_name,
        len(model.baseline_vertices),
    )
    topology = load_obj_topology(topology_path)
    baseline_vertices = unity_to_blender(model.baseline_vertices)
    baseline_object = str(payload.get("baseline_object", "")).strip()
    if baseline_object:
        _baseline, captured_vertices, _captured_triangles = _evaluated_mesh_geometry(
            baseline_object
        )
        if len(captured_vertices) != len(baseline_vertices):
            raise ValueError(
                f"ABMX baseline object has {len(captured_vertices)} vertices; "
                f"response requires {len(baseline_vertices)}"
            )
        baseline_vertices = captured_vertices
    derivatives = np.empty_like(model.derivatives)
    derivatives[:, :, 0] = model.derivatives[:, :, 0]
    derivatives[:, :, 1] = -model.derivatives[:, :, 2]
    derivatives[:, :, 2] = model.derivatives[:, :, 1]
    preview_name = "KKChara_ABMXPreview"
    _create_mesh_object(
        preview_name,
        baseline_vertices,
        topology.triangles,
        (0.3, 0.8, 1.0, 0.6),
    )
    preview = bpy.data.objects[preview_name]
    target_name = str(payload.get("target", "Hoheto_Target_Body"))
    _target, target_vertices, target_triangles = _evaluated_mesh_geometry(target_name)
    fractions = np.linspace(
        float(payload.get("z_min_fraction", 0.04)),
        float(payload.get("z_max_fraction", 0.96)),
        max(9, min(int(payload.get("slices", 41)), 81)),
    )
    pose_safe = str(payload.get("pose_mode", "POSE_SAFE")) == "POSE_SAFE"
    target_features, feature_names = _profile_features(
        target_vertices,
        fractions,
        pose_safe=pose_safe,
    )
    feature_scale = np.full(len(target_features), max(float(target_features[0]), 1e-8))
    feature_weights = np.ones(len(target_features), dtype=np.float64)
    feature_weights[0] = 3.0
    names = list(model.slider_names)
    active_names = payload.get("active_parameters")
    if active_names is None:
        active = list(range(len(names)))
    else:
        if not isinstance(active_names, list):
            raise ValueError("active_parameters must be a list")
        unknown = sorted(set(active_names) - set(names))
        if unknown:
            raise ValueError("unknown active ABMX parameters: " + ", ".join(unknown))
        active = [names.index(name) for name in active_names]
    if not active:
        raise ValueError("fit_abmx_body requires at least one active parameter")

    requested_strategy = str(payload.get("strategy", "profile"))
    manual_coefficients = payload.get("coefficients")
    if manual_coefficients is not None:
        current = np.zeros(len(names), dtype=np.float64)
        if isinstance(manual_coefficients, dict):
            unknown = sorted(set(manual_coefficients) - set(names))
            if unknown:
                raise ValueError("unknown manual ABMX coefficients: " + ", ".join(unknown))
            for name, value in manual_coefficients.items():
                current[names.index(name)] = float(value)
        elif isinstance(manual_coefficients, list):
            values = np.asarray(manual_coefficients, dtype=np.float64)
            if values.shape != (len(names),):
                raise ValueError("manual ABMX coefficient list must match parameter count")
            current = values
        else:
            raise ValueError("ABMX coefficients must be an object or list")
        if not np.all(np.isfinite(current)):
            raise ValueError("manual ABMX coefficients contain a non-finite value")
        fit_strategy = "manual"
        history = [
            {
                "iteration": 0,
                "manual": True,
                "activeCount": int(np.sum(np.abs(current) > 1e-9)),
                "maximumCoefficient": float(np.max(np.abs(current))),
            }
        ]
    elif requested_strategy == "surface":
        fit_strategy = "surface"
        current, history = _fit_abmx_surface_coefficients(
            baseline_vertices,
            derivatives,
            target_vertices,
            target_triangles,
            active,
            payload,
        )
    elif requested_strategy == "profile":
        fit_strategy = "profile"
        iterations = max(1, min(int(payload.get("iterations", 6)), 20))
        regularization = float(payload.get("regularization", 0.08))
        trust = float(payload.get("trust", 0.5))
        lower = float(payload.get("lower", -2.5))
        upper = float(payload.get("upper", 2.5))
        maximum_total = float(payload.get("maximum_total", 2.5))
        current = np.zeros(len(names), dtype=np.float64)
        history = []
        for iteration in range(iterations):
            source_vertices = baseline_vertices + np.tensordot(current, derivatives, axes=(0, 0))
            source_features, _unused = _profile_features(
                source_vertices,
                fractions,
                pose_safe=pose_safe,
            )
            residual = (target_features - source_features) / feature_scale * feature_weights
            columns = []
            numerical_delta = 0.25
            for index in active:
                perturbed, _unused = _profile_features(
                    source_vertices + derivatives[index] * numerical_delta,
                    fractions,
                    pose_safe=pose_safe,
                )
                columns.append(
                    (perturbed - source_features)
                    / numerical_delta
                    / feature_scale
                    * feature_weights
                )
            design = np.stack(columns, axis=1)
            gram = design.T @ design
            ridge = max(float(np.trace(gram) / len(active)) * regularization, 1e-10)
            step = np.linalg.solve(gram + np.eye(len(active)) * ridge, design.T @ residual)
            step = np.clip(step, -trust, trust)
            proposed = np.clip(current[active] + step, lower, upper)
            proposed = np.clip(proposed, -maximum_total, maximum_total)
            actual_step = proposed - current[active]
            current[active] = proposed
            history.append(
                {
                    "iteration": iteration + 1,
                    "profileRmsBeforeStep": float(np.sqrt(np.mean(residual * residual))),
                    "stepL2": float(np.linalg.norm(actual_step)),
                    "maximumStep": float(np.max(np.abs(actual_step))),
                    "boundCount": int(
                        np.sum((current <= lower + 1e-8) | (current >= upper - 1e-8))
                    ),
                }
            )
            if float(np.linalg.norm(actual_step)) < 1e-5:
                break
    else:
        raise ValueError("ABMX fit strategy must be profile or surface")

    final_vertices = baseline_vertices + np.tensordot(current, derivatives, axes=(0, 0))
    preview.data.vertices.foreach_set("co", final_vertices.astype(np.float32).ravel())
    preview.data.update()
    alignment = str(payload.get("alignment", "bounds_center"))
    target_offset = _alignment_offset(final_vertices, target_vertices, alignment)
    _create_mesh_object(
        "Hoheto_Target_Body_Aligned",
        target_vertices + target_offset,
        target_triangles,
        (0.85, 0.85, 0.85, 0.45),
    )
    final_features, _unused = _profile_features(
        final_vertices,
        fractions,
        pose_safe=pose_safe,
    )
    final_residual = (target_features - final_features) / feature_scale * feature_weights
    modifiers = _abmx_plan_modifiers(plan, current)
    _abmx_modifiers = modifiers
    comparison = _compare_meshes(
        preview_name,
        target_name,
        maximum_samples=int(payload.get("maximum_samples", 6000)),
        alignment=alignment,
    )
    if payload.get("send_to_maker"):
        _send(settings, abmx=modifiers)
    return {
        "strategy": f"runtime-sampled ABMX {fit_strategy} fit",
        "poseMode": "pose-safe standing" if pose_safe else "matched pose",
        "baselineObject": baseline_object or None,
        "response": str(response_path),
        "plan": str(plan_path),
        "parameterNames": names,
        "coefficients": current.tolist(),
        "modifiers": modifiers,
        "featureNames": feature_names,
        "history": history,
        "finalProfileRms": float(np.sqrt(np.mean(final_residual * final_residual))),
        "alignedTarget": "Hoheto_Target_Body_Aligned",
        "targetTranslation": target_offset.tolist(),
        "comparison": comparison,
        "sentToMaker": bool(payload.get("send_to_maker")),
        "experimental": True,
        "warning": "ABMX linearization must be confirmed by a fresh Maker capture and animation test.",
    }


def _hair_landmarks(payload, points_key, objects_key):
    raw_points = payload.get(points_key)
    raw_objects = payload.get(objects_key)
    if raw_points is not None and raw_objects is not None:
        raise ValueError(f"provide either {points_key} or {objects_key}, not both")
    if raw_objects is not None:
        if not isinstance(raw_objects, list) or len(raw_objects) < 3:
            raise ValueError(f"{objects_key} must contain at least three object names")
        points = []
        names = []
        for raw_name in raw_objects:
            name = str(raw_name)
            obj = bpy.data.objects.get(name)
            if obj is None:
                raise ValueError(f"landmark object not found: {name}")
            points.append(list(obj.matrix_world.translation))
            names.append(name)
        return np.asarray(points, dtype=np.float64), names
    if not isinstance(raw_points, list):
        raise ValueError(f"{points_key} must contain paired [x, y, z] points")
    return np.asarray(raw_points, dtype=np.float64), None


def _hair_report_path(payload):
    raw_path = payload.get("output_path")
    if raw_path is None:
        return None
    path = Path(str(raw_path)).expanduser().resolve()
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        common = Path(os.path.commonpath((str(path), str(artifacts_root))))
    except ValueError as exception:
        raise ValueError("hair fit output_path must be under project artifacts") from exception
    if common != artifacts_root or path.suffix.lower() != ".json":
        raise ValueError("hair fit output_path must be a JSON file under project artifacts")
    if path.exists() and not bool(payload.get("overwrite", False)):
        raise FileExistsError(f"hair fit output already exists: {path}")
    return path


def _fit_hair_attachment(payload):
    allowed = {
        "source_landmarks",
        "target_landmarks",
        "source_anchor_objects",
        "target_anchor_objects",
        "allow_scale",
        "apply",
        "objects",
        "maker_units_per_meter",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown hair attachment fields: {', '.join(unknown)}")
    source, source_names = _hair_landmarks(
        payload, "source_landmarks", "source_anchor_objects"
    )
    target, target_names = _hair_landmarks(
        payload, "target_landmarks", "target_anchor_objects"
    )
    fit = fit_similarity_transform(
        source,
        target,
        allow_scale=bool(payload.get("allow_scale", True)),
    )
    units = float(payload.get("maker_units_per_meter", 100.0))
    if not math.isfinite(units) or not 1.0 <= units <= 10000.0:
        raise ValueError("maker_units_per_meter must stay inside 1..10000")
    output_path = _hair_report_path(payload)

    # Blender = C * Unity, where Unity (x, y, z) becomes Blender (x, -z, y).
    unity_to_blender_basis = np.asarray(
        ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
        dtype=np.float64,
    )
    blender_to_unity_basis = unity_to_blender_basis.T
    unity_rotation = blender_to_unity_basis @ fit.rotation @ unity_to_blender_basis
    unity_translation = blender_to_unity_basis @ fit.translation
    maker_rotation = Matrix(unity_rotation.tolist()).to_euler("XYZ")
    maker_position = (unity_translation * units).tolist()
    maker_rotation_degrees = [math.degrees(float(value)) for value in maker_rotation]
    maker_scale = [fit.scale, fit.scale, fit.scale]
    add_move = [
        2,
        3,
        [
            maker_position,
            maker_rotation_degrees,
            maker_scale,
            list(maker_position),
            list(maker_rotation_degrees),
            list(maker_scale),
        ],
    ]

    object_names = payload.get("objects") or []
    if not isinstance(object_names, list):
        raise ValueError("objects must be an array of Blender object names")
    selected = []
    for raw_name in object_names:
        name = str(raw_name)
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise ValueError(f"hair attachment object not found: {name}")
        selected.append(obj)
    apply_transform = bool(payload.get("apply", False))
    if apply_transform and not selected:
        raise ValueError("apply=true requires at least one object")
    selected_set = set(selected)
    roots = [obj for obj in selected if obj.parent not in selected_set]
    if apply_transform:
        transform = Matrix(fit.matrix.tolist())
        for obj in roots:
            obj.matrix_world = transform @ obj.matrix_world

    result = {
        "schema": "kkchara.hair-attachment-fit.v1",
        "sourceLandmarks": source.tolist(),
        "targetLandmarks": target.tolist(),
        "sourceAnchorObjects": source_names,
        "targetAnchorObjects": target_names,
        "allowScale": bool(payload.get("allow_scale", True)),
        "scale": fit.scale,
        "rotation": fit.rotation.tolist(),
        "translation": fit.translation.tolist(),
        "matrix": fit.matrix.tolist(),
        "residuals": fit.residuals.tolist(),
        "rmse": fit.rmse,
        "maximumError": fit.maximum_error,
        "makerUnitsPerMeter": units,
        "makerAddMove": add_move,
        "requestedObjects": [obj.name for obj in selected],
        "transformedRoots": [obj.name for obj in roots] if apply_transform else [],
        "applied": apply_transform,
        "metadata": payload.get("metadata") or {},
        "warning": "Apply mesh and armature roots together, then confirm with a fresh Maker capture.",
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["outputPath"] = str(output_path)
    return result


def _complete_anatomy_target(settings, payload):
    allowed = {
        "template_object",
        "observation_object",
        "output_object",
        "observed_distance",
        "hidden_distance",
        "maximum_displacement",
        "smoothing_iterations",
        "mirror_observation",
        "use_as_target",
        "hide_observation",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown anatomy-completion fields: {', '.join(unknown)}")

    template_name = str(payload.get("template_object", "KKChara_BodyPreview"))
    observation_name = str(payload.get("observation_object", settings.target_object))
    output_name = str(payload.get("output_object", "KKChara_CompletedBodyTarget"))
    if not output_name or any(character in output_name for character in "/\\"):
        raise ValueError("output_object must be a plain Blender object name")
    _template_object, template_vertices, template_triangles = _evaluated_mesh_geometry(
        template_name
    )
    observation_object, observation_vertices, _observation_triangles = (
        _evaluated_mesh_geometry(observation_name)
    )
    result = complete_anatomy_from_partial(
        template_vertices,
        template_triangles,
        observation_vertices,
        observed_distance=float(payload.get("observed_distance", 0.012)),
        hidden_distance=float(payload.get("hidden_distance", 0.04)),
        maximum_displacement=float(payload.get("maximum_displacement", 0.035)),
        smoothing_iterations=int(payload.get("smoothing_iterations", 12)),
        mirror_observation=bool(payload.get("mirror_observation", True)),
    )

    completed = _create_mesh_object(
        output_name,
        result.vertices,
        template_triangles,
        (0.88, 0.58, 0.50, 1.0),
    )
    for polygon in completed.data.polygons:
        polygon.use_smooth = True
    completed["kkchara_role"] = "completed_anatomy_target"
    completed["kkchara_template_object"] = template_name
    completed["kkchara_observation_object"] = observation_name
    completed["kkchara_uncertainty_warning"] = (
        "Hidden anatomy is a Koikatu-template prior, not recovered source geometry."
    )
    confidence = completed.data.attributes.new(
        "kkchara_completion_confidence", type="FLOAT", domain="POINT"
    )
    confidence.data.foreach_set("value", result.confidence.astype(np.float32))
    displacement = completed.data.attributes.new(
        "kkchara_completion_displacement", type="FLOAT_VECTOR", domain="POINT"
    )
    displacement.data.foreach_set("vector", result.displacement.astype(np.float32).reshape(-1))
    nearest_distance = completed.data.attributes.new(
        "kkchara_completion_distance", type="FLOAT", domain="POINT"
    )
    nearest_distance.data.foreach_set("value", result.nearest_distance.astype(np.float32))

    material = bpy.data.materials.get("KKChara_Completed_Anatomy_Skin")
    if material is None:
        material = bpy.data.materials.new("KKChara_Completed_Anatomy_Skin")
        material.use_nodes = True
    material.diffuse_color = (0.88, 0.58, 0.50, 1.0)
    principled = material.node_tree.nodes.get("Principled BSDF") if material.node_tree else None
    if principled is not None:
        principled.inputs["Base Color"].default_value = (0.88, 0.58, 0.50, 1.0)
        principled.inputs["Roughness"].default_value = 0.72
    completed.data.materials.append(material)

    use_as_target = bool(payload.get("use_as_target", True))
    if use_as_target:
        settings.target_object = completed.name
    if bool(payload.get("hide_observation", False)):
        observation_object.hide_set(True)
        observation_object.hide_render = True
    completed.hide_set(False)
    completed.hide_render = False
    completed.select_set(True)
    bpy.context.view_layer.objects.active = completed
    _tag_viewports_redraw()

    document = {
        "schema": "kkchara.anatomy-completion.v1",
        "templateObject": template_name,
        "observationObject": observation_name,
        "outputObject": completed.name,
        "usedAsTarget": use_as_target,
        "metrics": result.metrics,
        "confidenceAttribute": confidence.name,
        "displacementAttribute": displacement.name,
        "distanceAttribute": nearest_distance.name,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "This is a continuous anatomical proxy. Clothing-occluded regions remain a "
            "Koikatu-template prior and must retain lower fit weight."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        document["outputPath"] = str(output_path)
    return document


def _duplicate_evaluated_mesh(source, output_name):
    if source is None or source.type != "MESH":
        raise ValueError("clothing source must be an existing mesh object")
    if not output_name or any(character in output_name for character in "/\\"):
        raise ValueError("output_object must be a plain Blender object name")
    dependency_graph = bpy.context.evaluated_depsgraph_get()
    evaluated = source.evaluated_get(dependency_graph)
    mesh = bpy.data.meshes.new_from_object(
        evaluated,
        preserve_all_data_layers=True,
        depsgraph=dependency_graph,
    )
    mesh.name = output_name + "_Mesh"
    output = bpy.data.objects.new(output_name, mesh)
    bpy.context.scene.collection.objects.link(output)
    output.matrix_world = evaluated.matrix_world.copy()
    return output


def _clothing_clearances(obj, default_clearance, material_clearance):
    values = np.zeros(len(obj.data.vertices), dtype=np.float64)
    assigned = np.zeros(len(obj.data.vertices), dtype=bool)
    by_index = {}
    by_name = {}
    for raw_key, raw_value in material_clearance.items():
        value = float(raw_value)
        if not math.isfinite(value) or not 0.0 <= value <= 0.05:
            raise ValueError("material clearance values must stay inside 0..0.05 meters")
        try:
            by_index[int(raw_key)] = value
        except (TypeError, ValueError):
            by_name[str(raw_key)] = value
    for polygon in obj.data.polygons:
        material_index = int(polygon.material_index)
        material_name = ""
        if material_index < len(obj.data.materials) and obj.data.materials[material_index] is not None:
            material_name = obj.data.materials[material_index].name
        value = by_index.get(material_index, by_name.get(material_name, float(default_clearance)))
        for vertex_index in polygon.vertices:
            if assigned[vertex_index]:
                values[vertex_index] = max(values[vertex_index], value)
            else:
                values[vertex_index] = value
                assigned[vertex_index] = True
    values[~assigned] = float(default_clearance)
    return values


def _fit_clothing_to_body(settings, payload):
    allowed = {
        "clothing_object",
        "body_object",
        "output_object",
        "clearance",
        "material_clearance",
        "contact_distance",
        "maximum_displacement",
        "smoothing_iterations",
        "safety_displacement",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown clothing-fit fields: {', '.join(unknown)}")
    clothing_name = str(payload.get("clothing_object", settings.clothing_object))
    body_name = str(payload.get("body_object", settings.clothing_body_object))
    output_name = str(payload.get("output_object", settings.clothing_output_object))
    source = bpy.data.objects.get(clothing_name)
    if source is None or source.type != "MESH":
        raise ValueError(f"clothing object not found: {clothing_name}")
    _body, body_vertices, body_triangles = _evaluated_mesh_geometry(body_name)
    output = _duplicate_evaluated_mesh(source, output_name)
    _output, clothing_vertices, clothing_triangles = _evaluated_mesh_geometry(output.name)
    material_clearance = payload.get("material_clearance") or {}
    if not isinstance(material_clearance, dict):
        raise ValueError("material_clearance must be an object keyed by material index or name")
    clearances = _clothing_clearances(
        output,
        float(payload.get("clearance", settings.clothing_clearance)),
        material_clearance,
    )
    result = fit_clothing_surface_to_body(
        clothing_vertices,
        clothing_triangles,
        body_vertices,
        body_triangles,
        clearance=clearances,
        contact_distance=float(
            payload.get("contact_distance", settings.clothing_contact_distance)
        ),
        maximum_displacement=float(
            payload.get("maximum_displacement", settings.clothing_maximum_displacement)
        ),
        smoothing_iterations=int(
            payload.get("smoothing_iterations", settings.clothing_smoothing_iterations)
        ),
        safety_displacement=float(
            payload.get("safety_displacement", settings.clothing_safety_displacement)
        ),
    )
    inverse = np.asarray(output.matrix_world.inverted(), dtype=np.float64)
    local_vertices = transform_points(inverse, result.vertices)
    output.data.vertices.foreach_set("co", local_vertices.astype(np.float32).reshape(-1))
    output.data.update()
    output["kkchara_role"] = "fitted_clothing_preview"
    output["kkchara_source_clothing"] = clothing_name
    output["kkchara_body_target"] = body_name
    output["kkchara_pose_contract"] = "source and Maker must already share one T-pose"
    displacement = output.data.attributes.new(
        "kkchara_clothing_displacement", type="FLOAT_VECTOR", domain="POINT"
    )
    displacement.data.foreach_set(
        "vector", result.displacement.astype(np.float32).reshape(-1)
    )
    nearest = output.data.attributes.new(
        "kkchara_nearest_body_vertex", type="INT", domain="POINT"
    )
    nearest.data.foreach_set("value", result.nearest_body_indices.astype(np.int32))
    settings.clothing_output_object = output.name
    output.select_set(True)
    bpy.context.view_layer.objects.active = output
    _tag_viewports_redraw()
    document = {
        "schema": "kkchara.clothing-fit.v1",
        "sourceObject": clothing_name,
        "bodyObject": body_name,
        "outputObject": output.name,
        "metrics": result.metrics,
        "displacementAttribute": displacement.name,
        "nearestBodyVertexAttribute": nearest.name,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "Geometry fit only. Preserve the source rig and transfer Koikatu weights before zipmod export."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    return document


_LAYERED_BARYCENTRIC = np.asarray(
    (
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
        (0.5, 0.5, 0.0),
        (0.0, 0.5, 0.5),
        (0.5, 0.0, 0.5),
        (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
        (0.6, 0.2, 0.2),
        (0.2, 0.6, 0.2),
        (0.2, 0.2, 0.6),
    ),
    dtype=np.float64,
)


def _layered_mesh_object(name):
    obj = bpy.data.objects.get(str(name))
    if obj is None or obj.type != "MESH":
        raise ValueError(f"layered clothing mesh object not found: {name}")
    if not len(obj.data.vertices) or not len(obj.data.polygons):
        raise ValueError(f"layered clothing object has no surface geometry: {name}")
    return obj


def _layered_world_positions(obj):
    return np.asarray(
        [tuple(obj.matrix_world @ vertex.co) for vertex in obj.data.vertices],
        dtype=np.float64,
    )


def _layered_triangles(obj):
    obj.data.calc_loop_triangles()
    return np.asarray(
        [tuple(item.vertices) for item in obj.data.loop_triangles],
        dtype=np.int64,
    )


def _layered_bvh(obj):
    vertices = _layered_world_positions(obj)
    triangles = _layered_triangles(obj)
    return BVHTree.FromPolygons(
        [Vector(point) for point in vertices],
        [tuple(int(value) for value in triangle) for triangle in triangles],
        all_triangles=True,
    )


def _layered_query(points, tree):
    locations = np.zeros_like(points)
    normals = np.zeros_like(points)
    distances = np.full(len(points), np.inf, dtype=np.float64)
    signed = np.full(len(points), np.inf, dtype=np.float64)
    for index, point in enumerate(points):
        nearest = tree.find_nearest(Vector(point))
        if nearest is None or nearest[0] is None or nearest[1] is None:
            continue
        location, normal = nearest[0], nearest[1]
        locations[index] = tuple(location)
        normals[index] = tuple(normal)
        distances[index] = float(nearest[3])
        signed[index] = float(np.dot(point - locations[index], normals[index]))
    return locations, normals, distances, signed


def _layered_wrapper_penetration(obj, driver_tree, contact_limit, penetration_epsilon):
    vertices = _layered_world_positions(obj)
    triangles = _layered_triangles(obj)
    samples = np.einsum(
        "sk,tkc->tsc",
        _LAYERED_BARYCENTRIC,
        vertices[triangles],
    )
    _locations, normals, distances, signed = _layered_query(
        samples.reshape((-1, 3)), driver_tree
    )
    penetrating = (distances <= contact_limit) & (signed < -penetration_epsilon)
    shape = (len(triangles), len(_LAYERED_BARYCENTRIC))
    return (
        triangles,
        normals.reshape((*shape, 3)),
        signed.reshape(shape),
        penetrating.reshape(shape),
    )


def _layered_wrapper_summary(obj, driver_tree, contact_limit, penetration_epsilon):
    triangles, _normals, signed, penetrating = _layered_wrapper_penetration(
        obj, driver_tree, contact_limit, penetration_epsilon
    )
    affected = np.any(penetrating, axis=1)
    values = signed[penetrating]
    return {
        "insideDriverSamples": int(np.count_nonzero(penetrating)),
        "affectedTriangles": int(np.count_nonzero(affected)),
        "affectedVertices": (
            int(len(np.unique(triangles[affected].reshape(-1)))) if np.any(affected) else 0
        ),
        "maximumInsideDepthMeters": float((-values).max()) if len(values) else 0.0,
    }


def _layered_apply_world_displacement(obj, displacement):
    inverse_linear = np.asarray(obj.matrix_world.inverted().to_3x3(), dtype=np.float64)
    local = displacement @ inverse_linear.T
    coordinates = np.asarray([tuple(vertex.co) for vertex in obj.data.vertices], dtype=np.float64)
    if obj.data.shape_keys is not None:
        for key in obj.data.shape_keys.key_blocks:
            key_coordinates = np.asarray(
                [tuple(vertex.co) for vertex in key.data], dtype=np.float64
            )
            key.data.foreach_set(
                "co", (key_coordinates + local).astype(np.float32).reshape(-1)
            )
    obj.data.vertices.foreach_set(
        "co", (coordinates + local).astype(np.float32).reshape(-1)
    )
    obj.data.update()


def _layered_solve_wrapper(
    obj,
    driver_tree,
    *,
    clearance,
    movement_cap,
    contact_limit,
    penetration_epsilon,
    maximum_iterations,
    frozen_axis,
):
    total = np.zeros((len(obj.data.vertices), 3), dtype=np.float64)
    initial = _layered_wrapper_summary(
        obj, driver_tree, contact_limit, penetration_epsilon
    )
    history = []
    previous = initial["insideDriverSamples"]
    for iteration in range(maximum_iterations):
        triangles, normals, signed, penetrating = _layered_wrapper_penetration(
            obj, driver_tree, contact_limit, penetration_epsilon
        )
        affected = np.flatnonzero(np.any(penetrating, axis=1))
        if not len(affected):
            break
        normal_accum = np.zeros_like(total)
        weight_accum = np.zeros(len(total), dtype=np.float64)
        required_max = np.zeros(len(total), dtype=np.float64)
        for triangle_index in affected:
            for sample_index in np.flatnonzero(penetrating[triangle_index]):
                normal = normals[triangle_index, sample_index].copy()
                normal[frozen_axis] = 0.0
                length = float(np.linalg.norm(normal))
                if length <= 1.0e-12:
                    continue
                normal /= length
                required = max(clearance - signed[triangle_index, sample_index], 0.0)
                for vertex_index in triangles[triangle_index]:
                    normal_accum[vertex_index] += normal * required
                    weight_accum[vertex_index] += required
                    required_max[vertex_index] = max(
                        required_max[vertex_index], required
                    )
        eligible = weight_accum > 0.0
        directions = np.zeros_like(total)
        directions[eligible] = normal_accum[eligible] / weight_accum[eligible, None]
        lengths = np.linalg.norm(directions, axis=1)
        valid = eligible & (lengths > 1.0e-12)
        directions[valid] /= lengths[valid, None]
        remaining = np.maximum(movement_cap - np.linalg.norm(total, axis=1), 0.0)
        steps = np.minimum(required_max, remaining)
        increment = directions * steps[:, None]
        increment[~valid] = 0.0
        moved = np.linalg.norm(increment, axis=1) > 0.0
        if not np.any(moved):
            break
        _layered_apply_world_displacement(obj, increment)
        total += increment
        current = _layered_wrapper_summary(
            obj, driver_tree, contact_limit, penetration_epsilon
        )
        history.append(
            {
                "iteration": iteration + 1,
                "insideSamplesBefore": previous,
                "insideSamplesAfter": current["insideDriverSamples"],
                "movedVertices": int(np.count_nonzero(moved)),
                "maximumIncrementMeters": float(np.linalg.norm(increment, axis=1).max()),
            }
        )
        if current["insideDriverSamples"] >= previous:
            break
        previous = current["insideDriverSamples"]
    final = _layered_wrapper_summary(
        obj, driver_tree, contact_limit, penetration_epsilon
    )
    lengths = np.linalg.norm(total, axis=1)
    return total, {
        "classification": "WRAPS_LOOSE_GARMENT",
        "clearanceMeters": clearance,
        "movementCapMeters": movement_cap,
        "frozenWorldAxis": "XYZ"[frozen_axis],
        "before": initial,
        "after": final,
        "iterations": history,
        "movedVertices": int(np.count_nonzero(lengths > 0.0)),
        "maximumMovementMeters": float(lengths.max()) if len(lengths) else 0.0,
        "manualReviewRequired": bool(
            final["insideDriverSamples"] >= initial["insideDriverSamples"]
            and initial["insideDriverSamples"] > 0
        ),
    }


def _layered_connected_components(obj):
    adjacency = [set() for _vertex in obj.data.vertices]
    for edge in obj.data.edges:
        first, second = edge.vertices
        adjacency[first].add(second)
        adjacency[second].add(first)
    unseen = set(range(len(adjacency)))
    components = []
    while unseen:
        seed = unseen.pop()
        stack = [seed]
        component = [seed]
        while stack:
            current = stack.pop()
            neighbors = adjacency[current] & unseen
            unseen.difference_update(neighbors)
            stack.extend(neighbors)
            component.extend(neighbors)
        components.append(np.asarray(sorted(component), dtype=np.int64))
    return components


def _layered_solve_decor(
    obj,
    support_tree,
    *,
    contact_offset,
    translation_cap,
    contact_limit,
    apply,
):
    points = _layered_world_positions(obj)
    displacement = np.zeros_like(points)
    records = []
    for component_index, component in enumerate(_layered_connected_components(obj)):
        component_points = points[component]
        _locations, normals, distances, signed = _layered_query(
            component_points, support_tree
        )
        nearest_local = int(np.argmin(distances))
        minimum_distance = float(distances[nearest_local])
        translation = np.zeros(3, dtype=np.float64)
        applied = False
        if np.isfinite(minimum_distance) and minimum_distance <= contact_limit:
            normal = normals[nearest_local]
            length = float(np.linalg.norm(normal))
            if length > 1.0e-12:
                normal /= length
                amount = float(
                    np.clip(
                        contact_offset - signed[nearest_local],
                        -translation_cap,
                        translation_cap,
                    )
                )
                translation = normal * amount
                displacement[component] = translation
                applied = abs(amount) > 0.0
        records.append(
            {
                "component": component_index,
                "vertices": int(len(component)),
                "minimumSupportDistanceMetersBefore": minimum_distance,
                "minimumSignedDistanceMetersBefore": float(signed[nearest_local]),
                "translationWorld": translation.tolist(),
                "translationMeters": float(np.linalg.norm(translation)),
                "applied": bool(applied and apply),
            }
        )
    if apply:
        _layered_apply_world_displacement(obj, displacement)
    lengths = np.linalg.norm(displacement, axis=1)
    return displacement, {
        "classification": "NON_WRAPPING_CONTACT_DECOR",
        "components": records,
        "componentCount": len(records),
        "movedComponents": int(sum(record["applied"] for record in records)),
        "movedVertices": int(np.count_nonzero(lengths > 0.0)) if apply else 0,
        "maximumComponentTranslationMeters": (
            max((record["translationMeters"] for record in records), default=0.0)
            if apply
            else 0.0
        ),
        "contactOffsetMeters": contact_offset,
    }


def _layered_duplicate(obj, suffix):
    name = obj.name + suffix
    if bpy.data.objects.get(name) is not None:
        raise FileExistsError(f"layered preview object already exists: {name}")
    output = obj.copy()
    output.data = obj.data.copy()
    output.name = name
    collection = obj.users_collection[0] if obj.users_collection else bpy.context.scene.collection
    collection.objects.link(output)
    output["kkchara_role"] = "layered_clothing_accessory_preview"
    output["kkchara_source_object"] = obj.name
    return output


def _layered_add_displacement_attributes(obj, displacement, prefix):
    vector = obj.data.attributes.get(prefix + "_displacement")
    if vector is None:
        vector = obj.data.attributes.new(
            prefix + "_displacement", type="FLOAT_VECTOR", domain="POINT"
        )
    vector.data.foreach_set("vector", displacement.astype(np.float32).reshape(-1))
    flag = obj.data.attributes.get(prefix + "_mask")
    if flag is None:
        flag = obj.data.attributes.new(prefix + "_mask", type="FLOAT", domain="POINT")
    flag.data.foreach_set(
        "value", (np.linalg.norm(displacement, axis=1) > 0.0).astype(np.float32)
    )


def _layered_records(raw, *, kind):
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{kind}_objects must be a non-empty list")
    records = []
    for item in raw:
        record = {"object": item} if isinstance(item, str) else dict(item)
        if not str(record.get("object", "")).strip():
            raise ValueError(f"every {kind} record requires an object name")
        records.append(record)
    return records


def _fit_layered_clothing_accessories(settings, payload):
    allowed = {
        "driver_object",
        "wrapper_objects",
        "decor_objects",
        "mode",
        "output_suffix",
        "clearance",
        "movement_cap",
        "contact_limit",
        "penetration_epsilon",
        "maximum_iterations",
        "frozen_world_axis",
        "decor_contact_offset",
        "decor_translation_cap",
        "decor_contact_limit",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown layered clothing fields: {', '.join(unknown)}")
    mode = str(payload.get("mode", "AUDIT")).upper()
    if mode not in {"AUDIT", "APPLY_PREVIEW"}:
        raise ValueError("layered clothing mode must be AUDIT or APPLY_PREVIEW")
    apply = mode == "APPLY_PREVIEW"
    suffix = str(payload.get("output_suffix", "_LayeredFit")).strip()
    if apply and (not suffix or not suffix.startswith("_")):
        raise ValueError("APPLY_PREVIEW output_suffix must start with an underscore")
    axis_name = str(payload.get("frozen_world_axis", "X")).upper()
    if axis_name not in {"X", "Y", "Z"}:
        raise ValueError("frozen_world_axis must be X, Y, or Z")
    axis = "XYZ".index(axis_name)
    clearance = float(payload.get("clearance", settings.layered_clearance))
    movement_cap = float(payload.get("movement_cap", settings.layered_movement_cap))
    contact_limit = float(payload.get("contact_limit", 0.04))
    penetration_epsilon = float(payload.get("penetration_epsilon", 0.00025))
    maximum_iterations = int(payload.get("maximum_iterations", 3))
    decor_offset = float(
        payload.get("decor_contact_offset", settings.layered_decor_contact_offset)
    )
    decor_cap = float(
        payload.get("decor_translation_cap", settings.layered_decor_translation_cap)
    )
    decor_limit = float(payload.get("decor_contact_limit", 0.01))
    for label, value, lower, upper in (
        ("clearance", clearance, 0.0, 0.05),
        ("movement_cap", movement_cap, 0.0, 0.10),
        ("contact_limit", contact_limit, 0.0001, 0.50),
        ("penetration_epsilon", penetration_epsilon, 0.0, 0.01),
        ("decor_contact_offset", decor_offset, 0.0, 0.01),
        ("decor_translation_cap", decor_cap, 0.0, 0.05),
        ("decor_contact_limit", decor_limit, 0.0001, 0.10),
    ):
        if not math.isfinite(value) or not lower <= value <= upper:
            raise ValueError(f"{label} must stay inside {lower}..{upper} meters")
    if not 1 <= maximum_iterations <= 8:
        raise ValueError("maximum_iterations must stay inside 1..8")

    driver_name = str(payload.get("driver_object", settings.layered_driver_object))
    driver = _layered_mesh_object(driver_name)
    wrapper_records = _layered_records(
        payload.get("wrapper_objects")
        or [{"object": settings.layered_wrapper_object}],
        kind="wrapper",
    )
    decor_records = _layered_records(
        payload.get("decor_objects")
        or [
            {
                "object": settings.layered_decor_object,
                "support_wrapper": settings.layered_wrapper_object,
            }
        ],
        kind="decor",
    )
    source_wrappers = {
        record["object"]: _layered_mesh_object(record["object"])
        for record in wrapper_records
    }
    if driver_name in source_wrappers:
        raise ValueError("driver_object cannot also be a wrapper target")
    source_decor = {
        record["object"]: _layered_mesh_object(record["object"])
        for record in decor_records
    }
    if set(source_wrappers) & set(source_decor):
        raise ValueError("wrapper and decor object sets must be disjoint")
    for record in decor_records:
        support = str(record.get("support_wrapper", ""))
        if support not in source_wrappers:
            raise ValueError(
                f"decor support_wrapper must name a wrapper in this request: {support}"
            )

    source_positions = {
        name: _layered_world_positions(obj).copy()
        for name, obj in {
            driver_name: driver,
            **source_wrappers,
            **source_decor,
        }.items()
    }
    targets = source_wrappers
    decor_targets = source_decor
    if apply:
        targets = {name: _layered_duplicate(obj, suffix) for name, obj in source_wrappers.items()}
        decor_targets = {
            name: _layered_duplicate(obj, suffix) for name, obj in source_decor.items()
        }

    driver_tree = _layered_bvh(driver)
    wrapper_results = {}
    for record in wrapper_records:
        source_name = str(record["object"])
        obj = targets[source_name]
        record_clearance = float(record.get("clearance", clearance))
        record_cap = float(record.get("movement_cap", movement_cap))
        if apply:
            displacement, result = _layered_solve_wrapper(
                obj,
                driver_tree,
                clearance=record_clearance,
                movement_cap=record_cap,
                contact_limit=contact_limit,
                penetration_epsilon=penetration_epsilon,
                maximum_iterations=maximum_iterations,
                frozen_axis=axis,
            )
            _layered_add_displacement_attributes(obj, displacement, "kkchara_wrapper")
            obj["kkchara_accessory_class"] = "WRAPS_LOOSE_GARMENT"
        else:
            summary = _layered_wrapper_summary(
                obj, driver_tree, contact_limit, penetration_epsilon
            )
            result = {
                "classification": "WRAPS_LOOSE_GARMENT",
                "clearanceMeters": record_clearance,
                "movementCapMeters": record_cap,
                "frozenWorldAxis": axis_name,
                "before": summary,
                "after": summary,
                "iterations": [],
                "movedVertices": 0,
                "maximumMovementMeters": 0.0,
                "manualReviewRequired": bool(summary["insideDriverSamples"]),
            }
        result["sourceObject"] = source_name
        result["outputObject"] = obj.name
        wrapper_results[source_name] = result

    decor_results = {}
    for record in decor_records:
        source_name = str(record["object"])
        support_name = str(record["support_wrapper"])
        obj = decor_targets[source_name]
        support = targets[support_name]
        displacement, result = _layered_solve_decor(
            obj,
            _layered_bvh(support),
            contact_offset=float(record.get("contact_offset", decor_offset)),
            translation_cap=float(record.get("translation_cap", decor_cap)),
            contact_limit=float(record.get("contact_limit", decor_limit)),
            apply=apply,
        )
        if apply:
            _layered_add_displacement_attributes(
                obj, displacement, "kkchara_contact_decor"
            )
            obj["kkchara_accessory_class"] = "NON_WRAPPING_CONTACT_DECOR"
            obj["kkchara_support_wrapper"] = support.name
        result["sourceObject"] = source_name
        result["outputObject"] = obj.name
        result["supportWrapper"] = support.name
        decor_results[source_name] = result

    source_unchanged = all(
        np.array_equal(source_positions[name], _layered_world_positions(obj))
        for name, obj in {
            driver_name: driver,
            **source_wrappers,
            **source_decor,
        }.items()
    )
    if not source_unchanged:
        raise RuntimeError("layered clothing source-preservation gate failed")
    document = {
        "schema": "kkchara.layered-clothing-accessories.v1",
        "status": "PREVIEW_DERIVATIVE_CREATED" if apply else "AUDIT_ONLY",
        "mode": mode,
        "driverLooseGarment": driver_name,
        "wrapperObjects": wrapper_results,
        "nonWrappingDecorObjects": decor_results,
        "policy": {
            "wrapperLogic": (
                "Move only penetrating wrapper face groups in the radial plane while "
                "freezing one world axis"
            ),
            "nonWrapperLogic": (
                "Keep every connected decor component rigid and translate its nearest "
                "support point to the contact offset"
            ),
            "sourceObjectsUnchanged": source_unchanged,
            "smoothGeometry": False,
            "modifyTopology": False,
        },
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "manualReviewRequired": True,
        "warning": (
            "Offline Blender preview only. Open or folded support surfaces can invert nearest-normal "
            "signs; inspect fixed views before acceptance. This action does not modify rig, weights, "
            "bindpose, Unity, Maker, zipmods, or cards."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    if apply:
        created = [*targets.values(), *decor_targets.values()]
        bpy.ops.object.select_all(action="DESELECT")
        for obj in created:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = created[0]
        _tag_viewports_redraw()
    return document


def _clothing_duplicate_named(source, output_name):
    name = str(output_name).strip()
    if not name or name == source.name:
        raise ValueError("clothing output_object must use a new non-empty name")
    if bpy.data.objects.get(name) is not None:
        raise FileExistsError(f"clothing preview object already exists: {name}")
    output = source.copy()
    output.data = source.data.copy()
    output.name = name
    collection = source.users_collection[0] if source.users_collection else bpy.context.scene.collection
    collection.objects.link(output)
    return output


def _clothing_group_mask(obj, name):
    group = obj.vertex_groups.get(str(name))
    if group is None:
        raise ValueError(f"clothing vertex group not found: {name}")
    mask = np.zeros(len(obj.data.vertices), dtype=bool)
    for vertex in obj.data.vertices:
        mask[vertex.index] = any(
            membership.group == group.index and float(membership.weight) > 0.0
            for membership in vertex.groups
        )
    if not np.any(mask):
        raise ValueError(f"clothing vertex group is empty: {name}")
    return mask


def _apply_clothing_region_fit(settings, payload):
    allowed = {
        "source_object",
        "fitted_object",
        "fit_vertex_group",
        "output_object",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown clothing region-fit fields: {', '.join(unknown)}")
    source = _layered_mesh_object(
        payload.get("source_object", settings.clothing_object)
    )
    fitted = _layered_mesh_object(str(payload.get("fitted_object", "")))
    if len(source.data.vertices) != len(fitted.data.vertices):
        raise ValueError("source and fitted clothing vertex counts differ")
    if len(source.data.polygons) != len(fitted.data.polygons):
        raise ValueError("source and fitted clothing polygon counts differ")
    matrix_delta = max(
        abs(float(source.matrix_world[row][column] - fitted.matrix_world[row][column]))
        for row in range(4)
        for column in range(4)
    )
    if matrix_delta > 1.0e-10:
        raise ValueError("source and fitted clothing object matrices differ")
    group_name = str(payload.get("fit_vertex_group", "")).strip()
    mask = _clothing_group_mask(source, group_name)
    output = _clothing_duplicate_named(
        source,
        payload.get("output_object", source.name + "_RegionFit"),
    )
    source_local = np.asarray(
        [tuple(vertex.co) for vertex in source.data.vertices], dtype=np.float64
    )
    fitted_local = np.asarray(
        [tuple(vertex.co) for vertex in fitted.data.vertices], dtype=np.float64
    )
    final = source_local.copy()
    final[mask] = fitted_local[mask]
    output.data.vertices.foreach_set("co", final.astype(np.float32).reshape(-1))
    output.data.update()
    displacement = final - source_local
    _layered_add_displacement_attributes(output, displacement, "kkchara_region_fit")
    output["kkchara_role"] = "clothing_region_fit_preview"
    output["kkchara_source_object"] = source.name
    output["kkchara_fitted_object"] = fitted.name
    output["kkchara_fit_vertex_group"] = group_name
    lengths = np.linalg.norm(displacement, axis=1)
    document = {
        "schema": "kkchara.clothing-region-fit.v1",
        "status": "PREVIEW_DERIVATIVE_CREATED",
        "sourceObject": source.name,
        "fittedObject": fitted.name,
        "outputObject": output.name,
        "fitVertexGroup": group_name,
        "fitVertices": int(np.count_nonzero(mask)),
        "changedVertices": int(np.count_nonzero(lengths > 1.0e-9)),
        "maximumCorrectionMeters": float(lengths.max()) if len(lengths) else 0.0,
        "nonTargetMaximumCorrectionMeters": (
            float(lengths[~mask].max()) if np.any(~mask) else 0.0
        ),
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": "Coarse region copy only. Source topology must already correspond exactly.",
    }
    return _write_optional_clothing_report(document, payload)


def _write_optional_clothing_report(document, payload):
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    return document


def _copy_nearest_vertex_groups(source, target, attribute_name):
    source_points = _layered_world_positions(source)
    tree = KDTree(len(source_points))
    for index, point in enumerate(source_points):
        tree.insert(Vector(point), index)
    tree.balance()
    for group in list(target.vertex_groups):
        target.vertex_groups.remove(group)
    used = sorted(
        {
            membership.group
            for vertex in source.data.vertices
            for membership in vertex.groups
            if float(membership.weight) > 0.0
        }
    )
    mapping = {
        index: target.vertex_groups.new(name=source.vertex_groups[index].name)
        for index in used
    }
    nearest_indices = np.zeros(len(target.data.vertices), dtype=np.int32)
    distances = np.zeros(len(target.data.vertices), dtype=np.float64)
    for target_index, point in enumerate(_layered_world_positions(target)):
        _location, source_index, distance = tree.find(Vector(point))
        nearest_indices[target_index] = int(source_index)
        distances[target_index] = float(distance)
        for membership in source.data.vertices[source_index].groups:
            group = mapping.get(membership.group)
            if group is not None and float(membership.weight) > 0.0:
                group.add([target_index], float(membership.weight), "REPLACE")
    attribute = target.data.attributes.new(attribute_name, type="INT", domain="POINT")
    attribute.data.foreach_set("value", nearest_indices)
    return {
        "copiedUsedGroupCount": len(used),
        "nearestDistanceMeanMeters": float(distances.mean()) if len(distances) else 0.0,
        "nearestDistanceMaximumMeters": float(distances.max()) if len(distances) else 0.0,
    }


def _clothing_plane_local(obj, world_z):
    point = obj.matrix_world.inverted() @ Vector((0.0, 0.0, float(world_z)))
    normal = obj.matrix_world.to_3x3().transposed() @ Vector((0.0, 0.0, 1.0))
    return point, normal.normalized()


def _generate_hosiery_uvs(obj, top_z):
    for layer_name in ("UVMap", "UV1"):
        layer = obj.data.uv_layers.get(layer_name) or obj.data.uv_layers.new(
            name=layer_name
        )
        for loop in obj.data.loops:
            point = obj.data.vertices[loop.vertex_index].co
            side_center = -0.045 if point.x < 0.0 else 0.045
            angle = math.atan2(float(point.y), float(point.x) - side_center)
            layer.data[loop.index].uv = (
                (angle / (2.0 * math.pi)) % 1.0,
                min(max(float(point.z) / max(float(top_z), 1.0e-8), 0.0), 1.0),
            )


def _build_body_conforming_hosiery(settings, payload):
    allowed = {
        "body_object",
        "source_hosiery_object",
        "material_source_object",
        "output_object",
        "top_z",
        "clearance",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown body-conforming hosiery fields: {', '.join(unknown)}")
    body = _layered_mesh_object(
        payload.get("body_object", settings.clothing_body_object)
    )
    source = _layered_mesh_object(str(payload.get("source_hosiery_object", "")))
    material_source = _layered_mesh_object(
        payload.get("material_source_object", source.name)
    )
    top_z = float(payload.get("top_z", 0.77))
    clearance = float(payload.get("clearance", 0.0006))
    if not math.isfinite(top_z):
        raise ValueError("hosiery top_z must be finite")
    if not math.isfinite(clearance) or not 0.0 <= clearance <= 0.01:
        raise ValueError("hosiery clearance must stay inside 0..0.01 meters")
    output = _clothing_duplicate_named(
        body,
        payload.get("output_object", "KKChara_BodyConformingHosieryPreview"),
    )
    body_index = output.data.attributes.new(
        "kkchara_body_vertex_index", type="INT", domain="POINT"
    )
    body_index.data.foreach_set(
        "value", np.arange(len(output.data.vertices), dtype=np.int32)
    )
    mesh = bmesh.new()
    mesh.from_mesh(output.data)
    point, normal = _clothing_plane_local(output, top_z)
    bmesh.ops.bisect_plane(
        mesh,
        geom=list(mesh.verts) + list(mesh.edges) + list(mesh.faces),
        plane_co=point,
        plane_no=normal,
        clear_inner=False,
        clear_outer=True,
    )
    mesh.normal_update()
    for vertex in mesh.verts:
        if vertex.normal.length_squared > 1.0e-16:
            vertex.co += vertex.normal.normalized() * clearance
    mesh.to_mesh(output.data)
    mesh.free()
    output.data.update()
    output.data.materials.clear()
    for material in material_source.data.materials:
        output.data.materials.append(material)
    for polygon in output.data.polygons:
        polygon.material_index = 0
        polygon.use_smooth = True
    _generate_hosiery_uvs(output, top_z)
    weight_report = _copy_nearest_vertex_groups(
        source, output, "kkchara_nearest_source_hosiery_vertex"
    )
    output.data.use_mirror_x = True
    output["kkchara_role"] = "body_conforming_hosiery_preview"
    output["kkchara_source_body"] = body.name
    output["kkchara_source_hosiery"] = source.name
    output["kkchara_clearance_meters"] = clearance
    world = _layered_world_positions(output)
    document = {
        "schema": "kkchara.body-conforming-hosiery.v1",
        "status": "PREVIEW_DERIVATIVE_CREATED",
        "bodyObject": body.name,
        "sourceHosieryObject": source.name,
        "outputObject": output.name,
        "method": (
            "Copy the accepted body surface from waist to toes, cut at top_z, and offset "
            "along body normals without smoothing"
        ),
        "topZMeters": top_z,
        "clearanceMeters": clearance,
        "vertices": len(output.data.vertices),
        "polygons": len(output.data.polygons),
        "components": len(_layered_connected_components(output)),
        "bounds": {"minimum": world.min(axis=0).tolist(), "maximum": world.max(axis=0).tolist()},
        "uvPolicy": "generated cylindrical hosiery UVs; original UVs cannot map to replacement topology",
        "weightPolicy": "nearest original hosiery groups copied only as a rig-repair starting point",
        "weightTransfer": weight_report,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "manualReviewRequired": True,
        "warning": (
            "Replacement topology preview. Crotch/toe openings and generated UVs require manual review; "
            "weights and bindposes are not accepted."
        ),
    }
    return _write_optional_clothing_report(document, payload)


def _fit_shoe_envelopes(settings, payload):
    allowed = {
        "shoes_object",
        "body_object",
        "output_object",
        "foot_max_z",
        "minimum_uniform_scale",
        "envelope_margin",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown shoe-envelope fields: {', '.join(unknown)}")
    shoes = _layered_mesh_object(str(payload.get("shoes_object", "")))
    body = _layered_mesh_object(
        payload.get("body_object", settings.clothing_body_object)
    )
    foot_max_z = float(payload.get("foot_max_z", 0.105))
    minimum_scale = float(payload.get("minimum_uniform_scale", 1.05))
    margin = float(payload.get("envelope_margin", 0.003))
    if not 1.0 <= minimum_scale <= 2.0:
        raise ValueError("minimum_uniform_scale must stay inside 1..2")
    if not 0.0 <= margin <= 0.05:
        raise ValueError("envelope_margin must stay inside 0..0.05 meters")
    output = _clothing_duplicate_named(
        shoes, payload.get("output_object", shoes.name + "_EnvelopeFit")
    )
    before = _layered_world_positions(output)
    after = before.copy()
    body_world = _layered_world_positions(body)
    side_indices = {-1: [], 1: []}
    components = _layered_connected_components(output)
    for component in components:
        side = -1 if float(np.median(before[component, 0])) < 0.0 else 1
        side_indices[side].extend(component.tolist())
    reports = {}
    for side in (-1, 1):
        indices = np.asarray(sorted(side_indices[side]), dtype=np.int64)
        if not len(indices):
            continue
        shoe_points = before[indices]
        foot_points = body_world[
            (body_world[:, 0] * side > 0.002) & (body_world[:, 2] <= foot_max_z)
        ]
        if len(foot_points) < 20:
            raise ValueError(f"insufficient body foot vertices for side {side}")
        foot_min = np.percentile(foot_points, 1.0, axis=0)
        foot_max = np.percentile(foot_points, 99.0, axis=0)
        shoe_min = shoe_points.min(axis=0)
        shoe_max = shoe_points.max(axis=0)
        required = float(
            np.max(
                (foot_max - foot_min + 2.0 * margin)
                / np.maximum(shoe_max - shoe_min, 1.0e-8)
            )
        )
        scale = max(minimum_scale, required)
        shoe_center = (shoe_min + shoe_max) * 0.5
        foot_center = (foot_min + foot_max) * 0.5
        transformed = foot_center + (shoe_points - shoe_center) * scale
        after[indices] = transformed
        final_min = transformed.min(axis=0)
        final_max = transformed.max(axis=0)
        reports["negativeX" if side < 0 else "positiveX"] = {
            "vertices": int(len(indices)),
            "uniformScale": scale,
            "translationMeters": (foot_center - shoe_center).tolist(),
            "robustFootEnvelope": {"minimum": foot_min.tolist(), "maximum": foot_max.tolist()},
            "shoeBoundsBefore": {"minimum": shoe_min.tolist(), "maximum": shoe_max.tolist()},
            "shoeBoundsAfter": {"minimum": final_min.tolist(), "maximum": final_max.tolist()},
            "robustFootEnvelopeContained": bool(
                np.all(final_min <= foot_min - margin + 1.0e-8)
                and np.all(final_max >= foot_max + margin - 1.0e-8)
            ),
        }
    displacement = after - before
    _layered_apply_world_displacement(output, displacement)
    _layered_add_displacement_attributes(output, displacement, "kkchara_shoe_envelope")
    output["kkchara_role"] = "shoe_envelope_preview"
    document = {
        "schema": "kkchara.shoe-envelope-fit.v1",
        "status": "PREVIEW_DERIVATIVE_CREATED",
        "sourceObject": shoes.name,
        "bodyObject": body.name,
        "outputObject": output.name,
        "method": "One shared uniform scale and translation per foot side; no foot shrinkwrap",
        "minimumUniformScale": minimum_scale,
        "footMaximumZMeters": foot_max_z,
        "envelopeMarginMeters": margin,
        "sides": reports,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "manualReviewRequired": True,
        "warning": "Hide overlapping foot geometry later with a body mask; do not deform shoes to toes.",
    }
    return _write_optional_clothing_report(document, payload)


def _build_surface_leg_ring(settings, payload):
    allowed = {
        "hosiery_object",
        "source_ring_object",
        "output_object",
        "outer_clearance",
        "solidify_thickness",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown surface leg-ring fields: {', '.join(unknown)}")
    hosiery = _layered_mesh_object(str(payload.get("hosiery_object", "")))
    source_ring = _layered_mesh_object(str(payload.get("source_ring_object", "")))
    clearance = float(payload.get("outer_clearance", 0.0012))
    thickness = float(payload.get("solidify_thickness", 0.0008))
    if not 0.0 <= clearance <= 0.02 or not 0.0 <= thickness <= 0.02:
        raise ValueError("leg-ring clearance and thickness must stay inside 0..0.02 meters")
    source_world = _layered_world_positions(source_ring)
    z_min = float(source_world[:, 2].min())
    z_max = float(source_world[:, 2].max())
    side = -1 if float(np.median(source_world[:, 0])) < 0.0 else 1
    output = _clothing_duplicate_named(
        hosiery, payload.get("output_object", source_ring.name + "_SurfaceDerived")
    )
    mesh = bmesh.new()
    mesh.from_mesh(output.data)
    lower_point, lower_normal = _clothing_plane_local(output, z_min)
    upper_point, upper_normal = _clothing_plane_local(output, z_max)
    bmesh.ops.bisect_plane(
        mesh,
        geom=list(mesh.verts) + list(mesh.edges) + list(mesh.faces),
        plane_co=lower_point,
        plane_no=lower_normal,
        clear_inner=True,
        clear_outer=False,
    )
    bmesh.ops.bisect_plane(
        mesh,
        geom=list(mesh.verts) + list(mesh.edges) + list(mesh.faces),
        plane_co=upper_point,
        plane_no=upper_normal,
        clear_inner=False,
        clear_outer=True,
    )
    remove = [vertex for vertex in mesh.verts if (output.matrix_world @ vertex.co).x * side <= 0.0]
    if remove:
        bmesh.ops.delete(mesh, geom=remove, context="VERTS")
    mesh.normal_update()
    for vertex in mesh.verts:
        if vertex.normal.length_squared > 1.0e-16:
            vertex.co += vertex.normal.normalized() * clearance
    mesh.to_mesh(output.data)
    mesh.free()
    output.data.update()
    output.data.materials.clear()
    for material in source_ring.data.materials:
        output.data.materials.append(material)
    for polygon in output.data.polygons:
        polygon.material_index = 0
        polygon.use_smooth = True
    _generate_hosiery_uvs(output, z_max)
    weights = _copy_nearest_vertex_groups(
        source_ring, output, "kkchara_nearest_source_ring_vertex"
    )
    if thickness > 0.0:
        solidify = output.modifiers.new(name="KKChara_LegRing_Thickness", type="SOLIDIFY")
        solidify.thickness = thickness
        solidify.offset = 0.0
    output["kkchara_role"] = "surface_derived_leg_ring_preview"
    document = {
        "schema": "kkchara.surface-derived-leg-ring.v1",
        "status": "PREVIEW_DERIVATIVE_CREATED",
        "hosieryObject": hosiery.name,
        "sourceRingObject": source_ring.name,
        "outputObject": output.name,
        "side": "negativeX" if side < 0 else "positiveX",
        "sourceZRangeMeters": [z_min, z_max],
        "outerClearanceMeters": clearance,
        "solidifyThicknessMeters": thickness,
        "vertices": len(output.data.vertices),
        "polygons": len(output.data.polygons),
        "weightTransfer": weights,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "manualReviewRequired": True,
        "warning": "Surface-derived replacement ring; generated UVs and copied weights are provisional.",
    }
    return _write_optional_clothing_report(document, payload)


def _loose_collision_domains(body):
    vertices = _layered_world_positions(body)
    triangles = _layered_triangles(body)
    centers = vertices[triangles].mean(axis=1)
    masks = {
        "all": np.ones(len(triangles), dtype=bool),
        "torso": (
            (np.abs(centers[:, 0]) <= 0.18)
            & (centers[:, 2] >= 0.45)
            & (centers[:, 2] <= 1.16)
        ),
        "pelvis": (
            (np.abs(centers[:, 0]) <= 0.18)
            & (centers[:, 2] >= 0.48)
            & (centers[:, 2] <= 0.99)
        ),
        "arm_neg": (
            (centers[:, 0] <= -0.085)
            & (centers[:, 2] >= 0.78)
            & (centers[:, 2] <= 1.16)
        ),
        "arm_pos": (
            (centers[:, 0] >= 0.085)
            & (centers[:, 2] >= 0.78)
            & (centers[:, 2] <= 1.16)
        ),
    }
    trees = {}
    for name, mask in masks.items():
        selected = triangles[mask]
        if len(selected):
            trees[name] = BVHTree.FromPolygons(
                [Vector(point) for point in vertices],
                [tuple(int(value) for value in triangle) for triangle in selected],
                all_triangles=True,
            )
    return trees


def _loose_collision_query(points, domain, trees):
    if domain == "arms":
        labels = np.where(points[:, 0] < 0.0, "arm_neg", "arm_pos")
    else:
        labels = np.full(len(points), domain, dtype=object)
    locations = np.zeros_like(points)
    normals = np.zeros_like(points)
    distances = np.full(len(points), np.inf, dtype=np.float64)
    for label in sorted(set(labels.tolist())):
        tree = trees.get(label)
        if tree is None:
            raise ValueError(f"empty or unknown loose-clothing collision domain: {label}")
        indices = np.flatnonzero(labels == label)
        found_locations, found_normals, found_distances, _signed = _layered_query(
            points[indices], tree
        )
        locations[indices] = found_locations
        normals[indices] = found_normals
        distances[indices] = found_distances
    signed = np.einsum("ij,ij->i", points - locations, normals)
    signed[~np.isfinite(distances)] = np.inf
    return normals, distances, signed


def _loose_face_penetration(obj, domain, trees, contact_limit, epsilon):
    vertices = _layered_world_positions(obj)
    triangles = _layered_triangles(obj)
    samples = np.einsum(
        "sk,tkc->tsc", _LAYERED_BARYCENTRIC, vertices[triangles]
    )
    normals, distances, signed = _loose_collision_query(
        samples.reshape((-1, 3)), domain, trees
    )
    shape = (len(triangles), len(_LAYERED_BARYCENTRIC))
    penetrating = (distances <= contact_limit) & (signed < -epsilon)
    return (
        triangles,
        normals.reshape((*shape, 3)),
        signed.reshape(shape),
        penetrating.reshape(shape),
    )


def _loose_face_summary(obj, domain, trees, contact_limit, epsilon):
    triangles, _normals, signed, penetrating = _loose_face_penetration(
        obj, domain, trees, contact_limit, epsilon
    )
    affected = np.any(penetrating, axis=1)
    values = signed[penetrating]
    return {
        "penetratingSamples": int(np.count_nonzero(penetrating)),
        "affectedTriangles": int(np.count_nonzero(affected)),
        "affectedVertices": (
            int(len(np.unique(triangles[affected].reshape(-1)))) if np.any(affected) else 0
        ),
        "maximumPenetrationMeters": float((-values).max()) if len(values) else 0.0,
    }


def _loose_solve_faces(
    obj,
    domain,
    trees,
    *,
    contact_limit,
    epsilon,
    clearance,
    movement_cap,
    maximum_iterations,
):
    total = np.zeros((len(obj.data.vertices), 3), dtype=np.float64)
    initial = _loose_face_summary(obj, domain, trees, contact_limit, epsilon)
    previous = initial["penetratingSamples"]
    history = []
    for iteration in range(maximum_iterations):
        triangles, normals, signed, penetrating = _loose_face_penetration(
            obj, domain, trees, contact_limit, epsilon
        )
        affected = np.flatnonzero(np.any(penetrating, axis=1))
        if not len(affected):
            break
        normal_accum = np.zeros_like(total)
        weight_accum = np.zeros(len(total), dtype=np.float64)
        required_max = np.zeros(len(total), dtype=np.float64)
        for triangle_index in affected:
            for sample_index in np.flatnonzero(penetrating[triangle_index]):
                required = max(clearance - signed[triangle_index, sample_index], 0.0)
                normal = normals[triangle_index, sample_index]
                for vertex_index in triangles[triangle_index]:
                    normal_accum[vertex_index] += normal * required
                    weight_accum[vertex_index] += required
                    required_max[vertex_index] = max(
                        required_max[vertex_index], required
                    )
        eligible = weight_accum > 0.0
        directions = np.zeros_like(total)
        directions[eligible] = normal_accum[eligible] / weight_accum[eligible, None]
        lengths = np.linalg.norm(directions, axis=1)
        valid = eligible & (lengths > 1.0e-12)
        directions[valid] /= lengths[valid, None]
        remaining = np.maximum(movement_cap - np.linalg.norm(total, axis=1), 0.0)
        steps = np.minimum(required_max, remaining)
        increment = directions * steps[:, None]
        increment[~valid] = 0.0
        if not np.any(np.linalg.norm(increment, axis=1) > 0.0):
            break
        _layered_apply_world_displacement(obj, increment)
        total += increment
        current = _loose_face_summary(obj, domain, trees, contact_limit, epsilon)
        history.append(
            {
                "iteration": iteration + 1,
                "penetratingSamplesBefore": previous,
                "penetratingSamplesAfter": current["penetratingSamples"],
                "movedVertices": int(
                    np.count_nonzero(np.linalg.norm(increment, axis=1) > 0.0)
                ),
                "maximumIncrementMeters": float(
                    np.linalg.norm(increment, axis=1).max()
                ),
            }
        )
        if current["penetratingSamples"] >= previous:
            break
        previous = current["penetratingSamples"]
    final = _loose_face_summary(obj, domain, trees, contact_limit, epsilon)
    lengths = np.linalg.norm(total, axis=1)
    return total, {
        "sampling": "FACE_BARYCENTRIC",
        "before": initial,
        "after": final,
        "iterations": history,
        "movedVertices": int(np.count_nonzero(lengths > 0.0)),
        "maximumMovementMeters": float(lengths.max()) if len(lengths) else 0.0,
        "manualReviewRequired": bool(
            final["penetratingSamples"] >= initial["penetratingSamples"]
            and initial["penetratingSamples"] > 0
        ),
    }


def _loose_move_follower(follower, driver_before, driver_displacement, distance_limit):
    points = _layered_world_positions(follower)
    displacement = np.zeros_like(points)
    nearest_distances = np.full(len(points), np.inf, dtype=np.float64)
    tree = KDTree(len(driver_before))
    for index, point in enumerate(driver_before):
        tree.insert(Vector(point), index)
    tree.balance()
    for index, point in enumerate(points):
        _location, driver_index, distance = tree.find(Vector(point))
        nearest_distances[index] = float(distance)
        if float(distance) <= distance_limit:
            displacement[index] = driver_displacement[int(driver_index)]
    _layered_apply_world_displacement(follower, displacement)
    _layered_add_displacement_attributes(
        follower, displacement, "kkchara_collision_follower"
    )
    lengths = np.linalg.norm(displacement, axis=1)
    return {
        "vertices": len(points),
        "movedVertices": int(np.count_nonzero(lengths > 0.0)),
        "maximumMovementMeters": float(lengths.max()) if len(lengths) else 0.0,
        "maximumDriverDistanceMeters": (
            float(nearest_distances.max()) if len(nearest_distances) else 0.0
        ),
        "distanceLimitMeters": distance_limit,
    }


def _fit_loose_clothing_collision(settings, payload):
    allowed = {
        "body_object",
        "objects",
        "output_suffix",
        "contact_limit",
        "penetration_epsilon",
        "clearance",
        "movement_cap",
        "sampling",
        "maximum_iterations",
        "followers",
        "follower_distance_limit",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown loose-clothing collision fields: {', '.join(unknown)}")
    body = _layered_mesh_object(
        payload.get("body_object", settings.clothing_body_object)
    )
    records = _layered_records(payload.get("objects"), kind="loose_clothing")
    suffix = str(payload.get("output_suffix", "_CollisionFit"))
    if not suffix.startswith("_"):
        raise ValueError("loose-clothing output_suffix must start with an underscore")
    contact_limit = float(payload.get("contact_limit", 0.03))
    epsilon = float(payload.get("penetration_epsilon", 0.00025))
    default_clearance = float(payload.get("clearance", 0.0025))
    default_cap = float(payload.get("movement_cap", 0.01))
    sampling = str(payload.get("sampling", "VERTEX")).upper()
    if sampling not in {"VERTEX", "FACE"}:
        raise ValueError("loose-clothing sampling must be VERTEX or FACE")
    maximum_iterations = int(payload.get("maximum_iterations", 3))
    if not 1 <= maximum_iterations <= 8:
        raise ValueError("maximum_iterations must stay inside 1..8")
    trees = _loose_collision_domains(body)
    results = {}
    driver_before = {}
    driver_displacements = {}
    outputs = {}
    for record in records:
        source = _layered_mesh_object(record["object"])
        output = _layered_duplicate(source, suffix)
        outputs[source.name] = output
        domain = str(record.get("domain", "all"))
        clearance = float(record.get("clearance", default_clearance))
        cap = float(record.get("movement_cap", default_cap))
        before = _layered_world_positions(output)
        driver_before[source.name] = before.copy()
        record_sampling = str(record.get("sampling", sampling)).upper()
        if record_sampling == "FACE":
            displacement, result = _loose_solve_faces(
                output,
                domain,
                trees,
                contact_limit=contact_limit,
                epsilon=epsilon,
                clearance=clearance,
                movement_cap=cap,
                maximum_iterations=int(
                    record.get("maximum_iterations", maximum_iterations)
                ),
            )
            driver_displacements[source.name] = displacement
            _layered_add_displacement_attributes(
                output, displacement, "kkchara_loose_collision"
            )
            result.update(
                {
                    "sourceObject": source.name,
                    "outputObject": output.name,
                    "domain": domain,
                    "clearanceMeters": clearance,
                    "movementCapMeters": cap,
                }
            )
            output["kkchara_role"] = "loose_clothing_collision_preview"
            output["kkchara_collision_domain"] = domain
            results[source.name] = result
            continue
        normals, distances, signed = _loose_collision_query(before, domain, trees)
        penetrating = (distances <= contact_limit) & (signed < -epsilon)
        requested = np.maximum(clearance - signed, 0.0)
        step = np.minimum(requested, cap)
        move = penetrating & (step > 0.0)
        displacement = np.zeros_like(before)
        displacement[move] = normals[move] * step[move, None]
        driver_displacements[source.name] = displacement
        _layered_apply_world_displacement(output, displacement)
        _layered_add_displacement_attributes(output, displacement, "kkchara_loose_collision")
        after = _layered_world_positions(output)
        _after_normals, after_distances, after_signed = _loose_collision_query(
            after, domain, trees
        )
        after_penetrating = (after_distances <= contact_limit) & (after_signed < -epsilon)
        lengths = np.linalg.norm(displacement, axis=1)
        output["kkchara_role"] = "loose_clothing_collision_preview"
        output["kkchara_collision_domain"] = domain
        results[source.name] = {
            "sourceObject": source.name,
            "outputObject": output.name,
            "domain": domain,
            "sampling": "VERTEX",
            "penetratingBefore": int(np.count_nonzero(penetrating)),
            "penetratingAfter": int(np.count_nonzero(after_penetrating)),
            "movedVertices": int(np.count_nonzero(move)),
            "clearanceMeters": clearance,
            "movementCapMeters": cap,
            "maximumMovementMeters": float(lengths.max()) if len(lengths) else 0.0,
            "manualReviewRequired": bool(
                np.count_nonzero(after_penetrating) >= np.count_nonzero(penetrating)
                and np.any(penetrating)
            ),
        }
    follower_results = {}
    raw_followers = payload.get("followers") or []
    if not isinstance(raw_followers, list):
        raise ValueError("followers must be a list")
    follower_limit = float(payload.get("follower_distance_limit", 0.05))
    for raw in raw_followers:
        record = dict(raw)
        source = _layered_mesh_object(str(record.get("object", "")))
        driver_name = str(record.get("driver", ""))
        if driver_name not in outputs:
            raise ValueError(f"follower driver must name a fitted object: {driver_name}")
        output = _layered_duplicate(source, suffix)
        result = _loose_move_follower(
            output,
            driver_before[driver_name],
            driver_displacements[driver_name],
            float(record.get("distance_limit", follower_limit)),
        )
        result.update(
            {
                "sourceObject": source.name,
                "outputObject": output.name,
                "driver": outputs[driver_name].name,
            }
        )
        output["kkchara_role"] = "loose_clothing_collision_follower_preview"
        output["kkchara_collision_driver"] = outputs[driver_name].name
        follower_results[source.name] = result
    document = {
        "schema": "kkchara.loose-clothing-collision-fit.v1",
        "status": "PREVIEW_DERIVATIVES_CREATED",
        "bodyObject": body.name,
        "objects": results,
        "followers": follower_results,
        "policy": {
            "moveOnlyPenetratingVertices": True,
            "allowInwardMovement": False,
            "shrinkwrapWholeGarment": False,
            "smoothGeometry": False,
        },
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "manualReviewRequired": True,
        "warning": "Static collision-only previews. Face intersections and animated deformation still require review.",
    }
    return _write_optional_clothing_report(document, payload)


def _audit_clothing_rig(settings, payload):
    allowed = {
        "objects",
        "armature_object",
        "maximum_influences",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown clothing-rig audit fields: {', '.join(unknown)}")
    raw_names = payload.get("objects") or [settings.clothing_output_object]
    if not isinstance(raw_names, list) or not raw_names:
        raise ValueError("clothing-rig objects must be a non-empty list")
    objects = [_layered_mesh_object(str(name)) for name in raw_names]
    maximum_influences = int(payload.get("maximum_influences", 4))
    if not 1 <= maximum_influences <= 8:
        raise ValueError("maximum_influences must stay inside 1..8")

    explicit_armature = str(payload.get("armature_object", "")).strip()
    armatures = {}
    if explicit_armature:
        armature = bpy.data.objects.get(explicit_armature)
        if armature is None or armature.type != "ARMATURE":
            raise ValueError(f"clothing armature object not found: {explicit_armature}")
        armatures[armature.name] = armature
    for obj in objects:
        for modifier in obj.modifiers:
            if modifier.type == "ARMATURE" and modifier.object is not None:
                armatures[modifier.object.name] = modifier.object
    bone_names = {
        bone.name
        for armature in armatures.values()
        for bone in armature.data.bones
    }

    object_records = {}
    total_unweighted = 0
    total_over_limit = 0
    unmatched_assigned = set()
    for obj in objects:
        group_names = {group.index: group.name for group in obj.vertex_groups}
        assigned_counts = {name: 0 for name in group_names.values()}
        metadata_groups = sorted(
            name
            for name in group_names.values()
            if name.startswith("FIT_") or name.startswith("mmd_")
        )
        metadata_group_set = set(metadata_groups)
        influence_histogram = {}
        unweighted = 0
        over_limit = 0
        normalization_errors = []
        for vertex in obj.data.vertices:
            positive = [
                item
                for item in vertex.groups
                if float(item.weight) > 1.0e-8
                and group_names.get(item.group, "") not in metadata_group_set
            ]
            influence_count = len(positive)
            influence_histogram[str(influence_count)] = (
                influence_histogram.get(str(influence_count), 0) + 1
            )
            if influence_count == 0:
                unweighted += 1
                continue
            if influence_count > maximum_influences:
                over_limit += 1
            normalization_errors.append(
                abs(sum(float(item.weight) for item in positive) - 1.0)
            )
            for item in positive:
                name = group_names.get(item.group, f"<missing-index:{item.group}>")
                assigned_counts[name] = assigned_counts.get(name, 0) + 1
        assigned_groups = sorted(name for name, count in assigned_counts.items() if count)
        unmatched = sorted(name for name in assigned_groups if name not in bone_names)
        unmatched_assigned.update(unmatched)
        modifier_armatures = sorted(
            {
                modifier.object.name
                for modifier in obj.modifiers
                if modifier.type == "ARMATURE" and modifier.object is not None
            }
        )
        object_records[obj.name] = {
            "vertices": len(obj.data.vertices),
            "edges": len(obj.data.edges),
            "polygons": len(obj.data.polygons),
            "shapeKeys": (
                max(len(obj.data.shape_keys.key_blocks) - 1, 0)
                if obj.data.shape_keys is not None
                else 0
            ),
            "vertexGroups": len(obj.vertex_groups),
            "metadataVertexGroups": metadata_groups,
            "assignedVertexGroups": assigned_groups,
            "unmatchedAssignedGroups": unmatched,
            "armatureModifiers": modifier_armatures,
            "unweightedVertices": unweighted,
            "verticesOverInfluenceLimit": over_limit,
            "influenceHistogram": influence_histogram,
            "maximumNormalizationError": (
                max(normalization_errors) if normalization_errors else 0.0
            ),
            "meanNormalizationError": (
                float(np.mean(normalization_errors)) if normalization_errors else 0.0
            ),
        }
        total_unweighted += unweighted
        total_over_limit += over_limit

    armature_records = {}
    for name, armature in armatures.items():
        bones = armature.data.bones
        deform_bones = [bone.name for bone in bones if bone.use_deform]
        armature_records[name] = {
            "bones": len(bones),
            "deformBones": len(deform_bones),
            "rootBones": sorted(bone.name for bone in bones if bone.parent is None),
            "boneNames": sorted(bone.name for bone in bones),
        }
    document = {
        "schema": "kkchara.clothing-rig-audit.v1",
        "status": "READ_ONLY_AUDIT",
        "objects": object_records,
        "armatures": armature_records,
        "summary": {
            "meshObjects": len(objects),
            "armatureObjects": len(armatures),
            "unweightedVertices": total_unweighted,
            "verticesOverInfluenceLimit": total_over_limit,
            "unmatchedAssignedGroups": sorted(unmatched_assigned),
            "maximumInfluences": maximum_influences,
        },
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "Read-only structural audit. Bone-name presence and normalized weights do not prove rest-pose, "
            "bindpose, semantic anchor, deformation-axis, or animated correctness."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    return document


def _audit_afu_head_hair_runtime_contract(payload):
    """Read-only audit for the accepted Afu Head V016 / Hair V005 root contract."""
    allowed = {
        "hair_objects",
        "armature_object",
        "n_move_object",
        "calibration_object",
        "expected_renderer_count",
        "expected_bone_count",
        "expected_chain_root_count",
        "expected_chain_roots",
        "required_structural_bones",
        "declared_root_bone",
        "root_bone_property",
        "maximum_influences",
        "identity_tolerance",
        "weight_tolerance",
        "expected_calibration_translation",
        "calibration_tolerance",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown Afu head/hair audit fields: {', '.join(unknown)}")

    raw_names = payload.get("hair_objects") or [
        "Afu_Hair_Back",
        "Afu_Hair_Front",
        "Afu_Hair_Ribbon",
        "Afu_Hair_Ribbon1",
    ]
    if not isinstance(raw_names, list) or not raw_names:
        raise ValueError("hair_objects must be a non-empty list")
    objects = []
    for raw_name in raw_names:
        obj = bpy.data.objects.get(str(raw_name))
        if obj is None or obj.type != "MESH":
            raise ValueError(f"Afu hair mesh object not found: {raw_name}")
        objects.append(obj)

    explicit_armature = str(payload.get("armature_object", "")).strip()
    armatures = {}
    if explicit_armature:
        armature = bpy.data.objects.get(explicit_armature)
        if armature is None or armature.type != "ARMATURE":
            raise ValueError(f"Afu hair armature object not found: {explicit_armature}")
        armatures[armature.name] = armature
    for obj in objects:
        for modifier in obj.modifiers:
            if modifier.type == "ARMATURE" and modifier.object is not None:
                armatures[modifier.object.name] = modifier.object
    if not armatures:
        raise ValueError("Afu hair audit found no armature modifier")
    if len(armatures) != 1:
        raise ValueError("Afu hair audit requires one shared armature; pass armature_object explicitly")
    armature = next(iter(armatures.values()))

    maximum_influences = int(payload.get("maximum_influences", 2))
    if not 1 <= maximum_influences <= 8:
        raise ValueError("maximum_influences must stay inside 1..8")
    identity_tolerance = float(payload.get("identity_tolerance", 1.0e-6))
    weight_tolerance = float(payload.get("weight_tolerance", 1.0e-5))
    calibration_tolerance = float(payload.get("calibration_tolerance", 1.0e-6))
    if min(identity_tolerance, weight_tolerance, calibration_tolerance) <= 0.0:
        raise ValueError("audit tolerances must be positive")

    expected_calibration = np.asarray(
        payload.get("expected_calibration_translation", [0.0, -0.065, 0.004]),
        dtype=np.float64,
    )
    if expected_calibration.shape != (3,) or not np.isfinite(expected_calibration).all():
        raise ValueError("expected_calibration_translation must contain three finite values")
    required_structural = [
        str(name)
        for name in payload.get(
            "required_structural_bones", ["Spine", "Chest", "Neck", "Head"]
        )
    ]
    if len(required_structural) < 2 or len(set(required_structural)) != len(required_structural):
        raise ValueError("required_structural_bones must contain unique ordered names")

    bone_names = {bone.name for bone in armature.data.bones}
    bone_by_name = {bone.name: bone for bone in armature.data.bones}
    object_records = {}
    assigned_totals = {}
    assigned_groups = set()
    unmatched_groups = set()
    total_vertices = 0
    total_unweighted = 0
    total_over_limit = 0
    maximum_normalization_error = 0.0
    root_bone_property = str(payload.get("root_bone_property", "kkchara_root_bone"))
    declared_root_bone = str(payload.get("declared_root_bone", "Spine"))
    root_property_missing = []
    root_property_mismatched = {}

    for obj in objects:
        group_names = {group.index: group.name for group in obj.vertex_groups}
        metadata_groups = {
            name
            for name in group_names.values()
            if name.startswith("FIT_") or name.startswith("mmd_")
        }
        influence_histogram = {}
        unweighted = 0
        over_limit = 0
        normalization_errors = []
        local_counts = {}
        for vertex in obj.data.vertices:
            positive = [
                item
                for item in vertex.groups
                if float(item.weight) > 1.0e-8
                and group_names.get(item.group, "") not in metadata_groups
            ]
            count = len(positive)
            influence_histogram[str(count)] = influence_histogram.get(str(count), 0) + 1
            if count == 0:
                unweighted += 1
                continue
            if count > maximum_influences:
                over_limit += 1
            normalization_errors.append(abs(sum(float(item.weight) for item in positive) - 1.0))
            for item in positive:
                name = group_names.get(item.group, f"<missing-index:{item.group}>")
                local_counts[name] = local_counts.get(name, 0) + 1
                assigned_totals[name] = assigned_totals.get(name, 0) + 1
                assigned_groups.add(name)
                if name not in bone_names:
                    unmatched_groups.add(name)
        object_maximum_error = max(normalization_errors) if normalization_errors else 0.0
        total_vertices += len(obj.data.vertices)
        total_unweighted += unweighted
        total_over_limit += over_limit
        maximum_normalization_error = max(maximum_normalization_error, object_maximum_error)

        stored_root_bone = obj.get(root_bone_property)
        if stored_root_bone is None:
            root_property_missing.append(obj.name)
        elif str(stored_root_bone) != declared_root_bone:
            root_property_mismatched[obj.name] = str(stored_root_bone)
        modifier_armatures = sorted(
            {
                modifier.object.name
                for modifier in obj.modifiers
                if modifier.type == "ARMATURE" and modifier.object is not None
            }
        )
        object_records[obj.name] = {
            "vertices": len(obj.data.vertices),
            "polygons": len(obj.data.polygons),
            "materials": len(obj.data.materials),
            "armatureModifiers": modifier_armatures,
            "unweightedVertices": unweighted,
            "verticesOverInfluenceLimit": over_limit,
            "influenceHistogram": influence_histogram,
            "maximumNormalizationError": object_maximum_error,
            "assignedGroups": sorted(local_counts),
            "rootBoneProperty": stored_root_bone,
        }

    structural_missing = [name for name in required_structural if name not in bone_names]
    hierarchy_breaks = []
    for parent_name, child_name in zip(required_structural, required_structural[1:]):
        child = bone_by_name.get(child_name)
        actual_parent = child.parent.name if child is not None and child.parent is not None else None
        if actual_parent != parent_name:
            hierarchy_breaks.append(
                {"bone": child_name, "expectedParent": parent_name, "actualParent": actual_parent}
            )

    head_name = required_structural[-1]

    def descends_from_head(bone):
        parent = bone.parent
        while parent is not None:
            if parent.name == head_name:
                return True
            parent = parent.parent
        return False

    inferred_chain_roots = sorted(
        bone.name
        for bone in armature.data.bones
        if bone.name not in required_structural
        and bone.parent is not None
        and bone.parent.name == head_name
        and (
            bone.name in assigned_groups
            or any(
                candidate.name in assigned_groups and candidate.parent is bone
                for candidate in armature.data.bones
            )
        )
    )
    expected_chain_roots = [str(name) for name in payload.get("expected_chain_roots", [])]
    expected_chain_root_count = int(payload.get("expected_chain_root_count", 22))
    if expected_chain_root_count < 0:
        raise ValueError("expected_chain_root_count must be non-negative")
    missing_chain_roots = sorted(set(expected_chain_roots) - bone_names)
    local_probe_candidates = sorted(
        (
            {"bone": name, "weightedVertices": count}
            for name, count in assigned_totals.items()
            if name in bone_by_name
            and name not in required_structural
            and descends_from_head(bone_by_name[name])
            and 0 < count < total_vertices
        ),
        key=lambda item: (-item["weightedVertices"], item["bone"]),
    )

    def matrix_report(object_name):
        obj = bpy.data.objects.get(object_name)
        if obj is None:
            return {"object": object_name, "exists": False}
        matrix = np.asarray(
            [[float(obj.matrix_local[row][column]) for column in range(4)] for row in range(4)],
            dtype=np.float64,
        )
        return {
            "object": obj.name,
            "exists": True,
            "parent": obj.parent.name if obj.parent is not None else None,
            "localMatrix": matrix.tolist(),
            "localTranslation": matrix[:3, 3].tolist(),
            "identityMaximumError": float(np.max(np.abs(matrix - np.eye(4)))),
        }

    n_move_name = str(payload.get("n_move_object", "N_move"))
    calibration_name = str(payload.get("calibration_object", "AfuMountCalibration"))
    n_move = matrix_report(n_move_name)
    calibration = matrix_report(calibration_name)
    expected_calibration_matrix = np.eye(4, dtype=np.float64)
    expected_calibration_matrix[:3, 3] = expected_calibration
    if calibration["exists"]:
        calibration_matrix = np.asarray(calibration["localMatrix"], dtype=np.float64)
        calibration["expectedTranslation"] = expected_calibration.tolist()
        calibration["expectedMatrixMaximumError"] = float(
            np.max(np.abs(calibration_matrix - expected_calibration_matrix))
        )
    else:
        calibration["expectedTranslation"] = expected_calibration.tolist()
        calibration["expectedMatrixMaximumError"] = None

    expected_renderer_count = int(payload.get("expected_renderer_count", 4))
    expected_bone_count = int(payload.get("expected_bone_count", 116))
    gates = {
        "rendererCount": len(objects) == expected_renderer_count,
        "boneCount": len(bone_names) == expected_bone_count,
        "noUnweightedVertices": total_unweighted == 0,
        "influenceLimit": total_over_limit == 0,
        "normalizedWeights": maximum_normalization_error <= weight_tolerance,
        "assignedGroupsResolve": not unmatched_groups,
        "structuralBonesPresent": not structural_missing,
        "structuralHierarchy": not hierarchy_breaks,
        "nMoveIdentity": bool(
            n_move["exists"] and n_move["identityMaximumError"] <= identity_tolerance
        ),
        "calibrationParent": bool(
            calibration["exists"] and calibration.get("parent") == n_move_name
        ),
        "calibrationMatrix": bool(
            calibration["exists"]
            and calibration["expectedMatrixMaximumError"] <= calibration_tolerance
        ),
        "declaredRendererRootBone": bool(
            declared_root_bone in bone_names
            and not root_property_missing
            and not root_property_mismatched
        ),
        "chainRoots": bool(
            not missing_chain_roots
            and (
                len(inferred_chain_roots) == expected_chain_root_count
                if not expected_chain_roots
                else True
            )
        ),
        "localChainDeformationPotential": bool(local_probe_candidates),
    }
    document = {
        "schema": "kkchara.afu-head-hair-runtime-contract-audit.v1",
        "status": "READ_ONLY_AUDIT",
        "verdict": "PASS" if all(gates.values()) else "GAPS",
        "objects": object_records,
        "armature": {
            "object": armature.name,
            "bones": len(bone_names),
            "rootBones": sorted(bone.name for bone in armature.data.bones if bone.parent is None),
            "requiredStructuralBones": required_structural,
            "missingStructuralBones": structural_missing,
            "hierarchyBreaks": hierarchy_breaks,
        },
        "weights": {
            "vertices": total_vertices,
            "unweightedVertices": total_unweighted,
            "verticesOverInfluenceLimit": total_over_limit,
            "maximumInfluences": maximum_influences,
            "maximumNormalizationError": maximum_normalization_error,
            "unmatchedAssignedGroups": sorted(unmatched_groups),
        },
        "mount": {
            "nMove": n_move,
            "calibration": calibration,
            "acceptedPermanentTranslation": expected_calibration.tolist(),
            "rule": "N_move is reserved for Maker/card addMove; permanent placement belongs to its child",
        },
        "rendererRootBone": {
            "expected": declared_root_bone,
            "sceneProperty": root_bone_property,
            "missingPropertyObjects": root_property_missing,
            "mismatchedPropertyObjects": root_property_mismatched,
            "warning": (
                "A Blender custom property is preparation evidence only; reopen the Unity bundle "
                "to prove SkinnedMeshRenderer.rootBone."
            ),
        },
        "chains": {
            "expectedCount": expected_chain_root_count,
            "expectedNames": expected_chain_roots,
            "missingExpectedNames": missing_chain_roots,
            "inferredRoots": inferred_chain_roots,
            "localProbeCandidates": local_probe_candidates[:20],
        },
        "gates": gates,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "Read-only structural audit. It does not modify geometry, pose, weights, N_move, calibration, "
            "or deployment files. A pass does not prove Unity bindposes, DynamicBone, Sideloader provenance, "
            "or actual game deformation."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    return document


def _headmod_interface_mask(raw_path, vertex_count):
    path = _artifact_input_file(
        raw_path,
        DEFAULT_AFU_HEADMOD_INTERFACE_MASK,
        "Head Mod interface mask",
    )
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") not in {
        "kkchara.afu-headmod-outline-mask.v2",
        "kkchara.headmod-interface-mask.v1",
    }:
        raise ValueError("Head Mod interface mask has an unsupported schema")
    values = np.asarray(document.get("interfaceLock"), dtype=np.float64)
    if values.shape != (vertex_count,) or not np.isfinite(values).all():
        raise ValueError("Head Mod interface mask must contain one finite value per vertex")
    if np.any(values < 0.0) or np.any(values > 1.0):
        raise ValueError("Head Mod interface mask values must stay inside 0..1")
    return path, values


def _headmod_report_path(payload):
    raw_path = payload.get("output_path")
    if raw_path is None:
        return None
    path = Path(str(raw_path)).expanduser().resolve()
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        path.relative_to(artifacts_root)
    except ValueError as exception:
        raise ValueError("Head Mod residual output_path must be under project artifacts") from exception
    if path.suffix.lower() != ".json":
        raise ValueError("Head Mod residual output_path must be a JSON file")
    if path.exists() and not bool(payload.get("overwrite", False)):
        raise FileExistsError(f"Head Mod residual output already exists: {path}")
    return path


def _fit_headmod_residual(settings, payload):
    allowed = {
        "head_object",
        "source_object",
        "output_object",
        "interface_mask_path",
        "maximum_displacement",
        "strength",
        "observed_distance",
        "hidden_distance",
        "smoothing_iterations",
        "smoothing_weight",
        "front_sign",
        "enforce_symmetry",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown Head Mod residual fields: {', '.join(unknown)}")
    head_name = str(
        payload.get(
            "head_object",
            getattr(settings, "headmod_head_object", "Afu_HeadMod_Experimental"),
        )
    )
    source_name = str(
        payload.get(
            "source_object",
            getattr(settings, "headmod_source_object", "HeadMod_Aligned_Face"),
        )
    )
    output_name = str(
        payload.get(
            "output_object",
            getattr(settings, "headmod_output_object", "Afu_HeadMod_ResidualPreview"),
        )
    )
    if not output_name or output_name == head_name:
        raise ValueError("Head Mod residual output must use a new object name")
    head = bpy.data.objects.get(head_name)
    if head is None or head.type != "MESH":
        raise ValueError(f"Head Mod object not found: {head_name}")
    source = bpy.data.objects.get(source_name)
    if source is None or source.type != "MESH":
        raise ValueError(f"Head Mod source surface not found: {source_name}")
    if head.data.shape_keys is not None:
        active_shapes = [
            key.name for key in head.data.shape_keys.key_blocks[1:] if abs(float(key.value)) > 1e-8
        ]
        if active_shapes:
            raise ValueError(
                "Head Mod residual fitting requires a neutral expression; active shapes: "
                + ", ".join(active_shapes[:8])
            )

    head.data.calc_loop_triangles()
    triangles = np.asarray(
        [tuple(item.vertices) for item in head.data.loop_triangles], dtype=np.int64
    )
    head_vertices = np.asarray(
        [tuple(head.matrix_world @ vertex.co) for vertex in head.data.vertices],
        dtype=np.float64,
    )
    _source_object, source_vertices, source_triangles = _evaluated_mesh_geometry(source_name)
    tree = BVHTree.FromPolygons(
        [Vector(point) for point in source_vertices],
        [tuple(int(value) for value in triangle) for triangle in source_triangles],
        all_triangles=True,
    )
    closest = np.empty_like(head_vertices)
    for index, point in enumerate(head_vertices):
        location, _normal, _triangle, _distance = tree.find_nearest(Vector(point))
        if location is None:
            raise ValueError(f"source BVH returned no closest point for Head Mod vertex {index}")
        closest[index] = tuple(location)

    mask_path, interface_lock = _headmod_interface_mask(
        payload.get(
            "interface_mask_path",
            getattr(settings, "headmod_interface_mask_path", ""),
        ),
        len(head_vertices),
    )
    maximum_displacement = float(
        payload.get(
            "maximum_displacement",
            getattr(settings, "headmod_maximum_displacement", 0.00035),
        )
    )
    strength = float(
        payload.get("strength", getattr(settings, "headmod_residual_strength", 0.28))
    )
    smoothing_iterations = int(
        payload.get(
            "smoothing_iterations",
            getattr(settings, "headmod_smoothing_iterations", 8),
        )
    )
    result = fit_headmod_surface_residual(
        head_vertices,
        triangles,
        closest,
        interface_lock=interface_lock,
        maximum_displacement=maximum_displacement,
        strength=strength,
        observed_distance=float(payload.get("observed_distance", 0.004)),
        hidden_distance=float(payload.get("hidden_distance", 0.012)),
        smoothing_iterations=smoothing_iterations,
        smoothing_weight=float(payload.get("smoothing_weight", 0.35)),
        front_sign=int(payload.get("front_sign", -1)),
        enforce_symmetry=bool(payload.get("enforce_symmetry", True)),
    )

    existing = bpy.data.objects.get(output_name)
    if existing is not None:
        if not bool(payload.get("overwrite", False)):
            raise FileExistsError(f"Head Mod residual object already exists: {output_name}")
        bpy.data.objects.remove(existing, do_unlink=True)
    output = head.copy()
    output.data = head.data.copy()
    output.name = output_name
    bpy.context.scene.collection.objects.link(output)
    inverse_linear = np.asarray(output.matrix_world.inverted().to_3x3(), dtype=np.float64)
    local_displacement = result.displacement @ inverse_linear.T
    mesh_coordinates = np.asarray(
        [tuple(vertex.co) for vertex in output.data.vertices], dtype=np.float64
    )
    if output.data.shape_keys is None:
        output.data.vertices.foreach_set(
            "co", (mesh_coordinates + local_displacement).astype(np.float32).reshape(-1)
        )
        shape_count = 0
    else:
        for key in output.data.shape_keys.key_blocks:
            coordinates = np.asarray([tuple(vertex.co) for vertex in key.data], dtype=np.float64)
            key.data.foreach_set(
                "co", (coordinates + local_displacement).astype(np.float32).reshape(-1)
            )
        # Blender keeps Mesh.vertices as a separate neutral display cache even when a Basis
        # shape key exists. Synchronize both contracts so disk reopen, rendering, and asset
        # export all see the same protected residual surface.
        output.data.vertices.foreach_set(
            "co", (mesh_coordinates + local_displacement).astype(np.float32).reshape(-1)
        )
        shape_count = len(output.data.shape_keys.key_blocks) - 1
    output.data.update()

    attributes = {
        "kkchara_headmod_residual_weight": result.fit_weight,
        "kkchara_headmod_interface_protection": result.interface_protection,
        "kkchara_headmod_crown_protection": result.crown_protection,
        "kkchara_headmod_back_protection": result.back_protection,
        "kkchara_headmod_side_depth_protection": result.side_depth_protection,
        "kkchara_headmod_silhouette_protection": result.silhouette_protection,
    }
    for name, values in attributes.items():
        existing_attribute = output.data.attributes.get(name)
        if existing_attribute is not None:
            output.data.attributes.remove(existing_attribute)
        attribute = output.data.attributes.new(name, type="FLOAT", domain="POINT")
        attribute.data.foreach_set("value", np.asarray(values, dtype=np.float32))
    output["kkchara_role"] = "headmod_residual_preview"
    output["kkchara_headmod_baseline"] = head_name
    output["kkchara_headmod_source"] = source_name
    output["kkchara_headmod_interface_mask"] = str(mask_path)
    output["kkchara_headmod_shape_channels_preserved"] = int(shape_count)
    output.select_set(True)
    bpy.context.view_layer.objects.active = output
    _tag_viewports_redraw()

    document = {
        "schema": "kkchara.headmod-residual-fit.v1",
        "headObject": head_name,
        "sourceObject": source_name,
        "outputObject": output.name,
        "interfaceMask": str(mask_path),
        "shapeChannelsPreserved": int(shape_count),
        "metrics": result.metrics,
        "attributes": list(attributes),
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "Blender preview only. Build a new Head Type asset and validate neutral/profile/three-quarter, "
            "blink, smile, and mouth-open states in Maker before deployment."
        ),
    }
    output_path = _headmod_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    return document


def _latest_body_skinning_path(game_root):
    capture_root = Path(game_root) / "UserData" / "KKChara" / "captures"
    if not capture_root.is_dir():
        return None
    for directory in sorted(
        (path for path in capture_root.iterdir() if path.is_dir()), reverse=True
    ):
        candidate = directory / "body-skinning.json"
        if candidate.is_file():
            return candidate
    return None


def _load_body_skinning(path):
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("schema") != "kkchara.skinning.v1":
        raise ValueError("body skinning schema must be kkchara.skinning.v1")
    raw_vertices = np.asarray(document.get("runtimeVertices"), dtype=np.float64)
    if raw_vertices.ndim != 1 or len(raw_vertices) % 3:
        raise ValueError("body skinning runtimeVertices must be a flat XYZ array")
    vertices = unity_to_blender(raw_vertices.reshape((-1, 3)))
    records = document.get("weights")
    bones = document.get("bones")
    if not isinstance(records, list) or len(records) != len(vertices):
        raise ValueError("body skinning weights must match runtimeVertices")
    if not isinstance(bones, list) or not bones:
        raise ValueError("body skinning contains no bones")
    bone_names = [str(item.get("name", "")) for item in bones]
    if any(not name for name in bone_names) or len(set(bone_names)) != len(bone_names):
        raise ValueError("body skinning bone names must be non-empty and unique")
    weights = np.asarray([item.get("weights") for item in records], dtype=np.float64)
    indices = np.asarray([item.get("boneIndices") for item in records], dtype=np.int64)
    if weights.shape != indices.shape or weights.shape[1:] != (4,):
        raise ValueError("body skinning records must contain four weights and indices")
    if np.any(indices < 0) or np.any(indices >= len(bone_names)):
        raise ValueError("body skinning contains an invalid bone index")
    return document, vertices, weights, indices, bone_names


def _transfer_clothing_weights(settings, payload):
    allowed = {
        "clothing_object",
        "skinning_path",
        "neighbors",
        "maximum_influences",
        "maximum_distance",
        "clear_existing",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown clothing-weight fields: {', '.join(unknown)}")
    clothing_name = str(payload.get("clothing_object", settings.clothing_output_object))
    clothing, clothing_vertices, _triangles = _evaluated_mesh_geometry(clothing_name)
    if len(clothing.data.vertices) != len(clothing_vertices):
        raise ValueError(
            "clothing modifiers change the vertex count; apply them on a derivative before weight transfer"
        )
    skinning_value = str(payload.get("skinning_path", settings.clothing_skinning_path)).strip()
    skinning_path = Path(skinning_value).expanduser().resolve() if skinning_value else None
    if skinning_path is None or not skinning_path.is_file():
        skinning_path = _latest_body_skinning_path(settings.game_root)
    if skinning_path is None or not skinning_path.is_file():
        raise FileNotFoundError("no Maker T-pose body-skinning.json was found")
    _document, donor_vertices, donor_weights, donor_indices, bone_names = (
        _load_body_skinning(skinning_path)
    )
    result = transfer_skinning_weights_nearest(
        clothing_vertices,
        donor_vertices,
        donor_weights,
        donor_indices,
        neighbors=int(payload.get("neighbors", settings.clothing_weight_neighbors)),
        maximum_influences=int(payload.get("maximum_influences", 4)),
        maximum_distance=float(
            payload.get("maximum_distance", settings.clothing_weight_maximum_distance)
        ),
    )
    if bool(payload.get("clear_existing", True)):
        for group in list(clothing.vertex_groups):
            clothing.vertex_groups.remove(group)
    groups = {}
    used_bone_indices = np.unique(result.bone_indices[result.weights > 0.0])
    for bone_index in used_bone_indices:
        name = bone_names[int(bone_index)]
        groups[int(bone_index)] = clothing.vertex_groups.get(name) or clothing.vertex_groups.new(
            name=name
        )
    for vertex_index in range(len(clothing_vertices)):
        for bone_index, weight in zip(
            result.bone_indices[vertex_index], result.weights[vertex_index], strict=True
        ):
            if weight > 0.0:
                groups[int(bone_index)].add(
                    [vertex_index], float(weight), "REPLACE"
                )
    distance = clothing.data.attributes.get("kkchara_skinning_distance")
    if distance is not None:
        clothing.data.attributes.remove(distance)
    distance = clothing.data.attributes.new(
        "kkchara_skinning_distance", type="FLOAT", domain="POINT"
    )
    distance.data.foreach_set("value", result.nearest_distance.astype(np.float32))
    unresolved = clothing.data.attributes.get("kkchara_skinning_unresolved")
    if unresolved is not None:
        clothing.data.attributes.remove(unresolved)
    unresolved = clothing.data.attributes.new(
        "kkchara_skinning_unresolved", type="BOOLEAN", domain="POINT"
    )
    unresolved.data.foreach_set(
        "value",
        (result.nearest_distance > float(result.metrics["maximumDistanceMeters"])).astype(
            np.int8
        ),
    )
    clothing["kkchara_skinning_source"] = str(skinning_path)
    clothing["kkchara_weight_transfer_contract"] = (
        "near-body weights only; unresolved loose vertices require PMX semantic mapping"
    )
    settings.clothing_skinning_path = str(skinning_path)
    document = {
        "schema": "kkchara.clothing-weight-transfer.v1",
        "clothingObject": clothing.name,
        "skinningPath": str(skinning_path),
        "boneGroupCount": int(len(groups)),
        "distanceAttribute": distance.name,
        "unresolvedAttribute": unresolved.name,
        "metrics": result.metrics,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        "warning": (
            "This prepares near-body Koikatu weights only. Resolve loose PMX garment bones, "
            "recompute bind poses, and animate-test before export."
        ),
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        document["outputPath"] = str(output_path)
    _tag_viewports_redraw()
    return document


def _fit_head_body_hair_relationships(payload):
    allowed = {
        "strategy",
        "runtime_body_object",
        "runtime_face_object",
        "runtime_hair_objects",
        "target_body_object",
        "target_face_object",
        "target_hair_objects",
        "runtime_head_anchor",
        "target_head_anchor",
        "face_weight",
        "apply",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown head/body/hair relationship fields: {', '.join(unknown)}")

    def geometry(name):
        return _evaluated_mesh_geometry(str(name))[1]

    def combined(names, label):
        if not isinstance(names, list) or not names:
            raise ValueError(f"{label} must contain at least one object name")
        return np.concatenate([geometry(str(name)) for name in names], axis=0)

    runtime_body_name = str(payload.get("runtime_body_object", "KKChara_BodyPreview"))
    runtime_face_name = str(payload.get("runtime_face_object", "KKChara_FacePreview"))
    target_body_name = str(payload.get("target_body_object", "Afu_Target_BodyObserved"))
    target_face_name = str(payload.get("target_face_object", "Afu_Target_Face"))
    runtime_hair_names = payload.get("runtime_hair_objects") or [
        "KKChara_Runtime_Hair_Afu_Hair_Back",
        "KKChara_Runtime_Hair_Afu_Hair_Front",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon1",
    ]
    target_hair_names = payload.get("target_hair_objects") or [
        "Afu_Hair_Back",
        "Afu_Hair_Front",
        "Afu_Hair_Ribbon",
        "Afu_Hair_Ribbon1",
    ]
    runtime_anchor = payload.get("runtime_head_anchor", [0.0, 0.0410636961, 1.34679222])
    target_anchor = payload.get("target_head_anchor", [0.0, -0.039072, 1.3470])
    solution = solve_head_body_hair_relationships(
        geometry(runtime_body_name),
        geometry(runtime_face_name),
        combined(runtime_hair_names, "runtime_hair_objects"),
        geometry(target_body_name),
        geometry(target_face_name),
        combined(target_hair_names, "target_hair_objects"),
        runtime_head_anchor=runtime_anchor,
        target_head_anchor=target_anchor,
        strategy=str(payload.get("strategy", "face_anchor_first")),
        face_weight=float(payload.get("face_weight", 4.0)),
    )

    applied = bool(payload.get("apply", False))
    if applied:
        body = bpy.data.objects.get(runtime_body_name)
        face = bpy.data.objects.get(runtime_face_name)
        if body is None or face is None:
            raise ValueError("runtime body/face object disappeared before apply")
        body.matrix_world = Matrix(solution.body_matrix.tolist()) @ body.matrix_world
        face.matrix_world = Matrix(solution.face_matrix.tolist()) @ face.matrix_world
        selected_hair = [bpy.data.objects.get(str(name)) for name in runtime_hair_names]
        if any(obj is None for obj in selected_hair):
            raise ValueError("runtime hair object disappeared before apply")
        selected_set = set(selected_hair)
        for obj in selected_hair:
            if obj.parent not in selected_set:
                obj.matrix_world = Matrix(solution.hair_matrix.tolist()) @ obj.matrix_world
        _tag_viewports_redraw()

    face_delta = solution.face_matrix[:3, 3]
    result = {
        "schema": "kkchara.head-body-hair-fit.v1",
        "strategy": solution.strategy,
        "faceShapeLocked": solution.face_shape_locked,
        "faceParametersChanged": False,
        "bodyMatrix": solution.body_matrix.tolist(),
        "faceMatrix": solution.face_matrix.tolist(),
        "hairMatrix": solution.hair_matrix.tolist(),
        "score": solution.score,
        "metrics": solution.metrics,
        "objects": {
            "runtimeBody": runtime_body_name,
            "runtimeFace": runtime_face_name,
            "runtimeHair": list(runtime_hair_names),
            "targetBody": target_body_name,
            "targetFace": target_face_name,
            "targetHair": list(target_hair_names),
        },
        "makerAbmxCandidate": {
            "bone": "cf_s_head",
            "scale": [1.0, 1.0, 1.0],
            "length": 1.0,
            "position": [float(face_delta[0]), float(face_delta[2]), float(-face_delta[1])],
            "rotation": [0.0, 0.0, 0.0],
            "bone_location": 0,
            "status": "preview-only; validate local-axis sign with a fresh Maker capture before card injection",
        },
        "appliedToPreview": applied,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["outputPath"] = str(output_path)
    return result


def _fit_frozen_head_body_relationship(payload):
    allowed = {
        "strategy",
        "runtime_body_object",
        "runtime_face_object",
        "runtime_hair_objects",
        "target_body_object",
        "target_face_object",
        "target_hair_objects",
        "runtime_neck_anchor",
        "runtime_head_anchor",
        "face_weight",
        "minimum_neck_scale",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown frozen-head relationship fields: {', '.join(unknown)}")

    def geometry(name):
        return _evaluated_mesh_geometry(str(name))[1]

    def combined(names, label):
        if not isinstance(names, list) or not names:
            raise ValueError(f"{label} must contain at least one object name")
        return np.concatenate([geometry(str(name)) for name in names], axis=0)

    runtime_body_name = str(payload.get("runtime_body_object", "KKChara_BodyPreview"))
    runtime_face_name = str(payload.get("runtime_face_object", "KKChara_FacePreview"))
    target_body_name = str(payload.get("target_body_object", "Afu_Target_BodyObserved"))
    target_face_name = str(payload.get("target_face_object", "Afu_Target_Face"))
    runtime_hair_names = payload.get("runtime_hair_objects") or [
        "KKChara_Runtime_Hair_Afu_Hair_Back",
        "KKChara_Runtime_Hair_Afu_Hair_Front",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon1",
    ]
    target_hair_names = payload.get("target_hair_objects") or [
        "Afu_Hair_Back",
        "Afu_Hair_Front",
        "Afu_Hair_Ribbon",
        "Afu_Hair_Ribbon1",
    ]
    solution = solve_frozen_head_body_relationship(
        geometry(runtime_body_name),
        geometry(runtime_face_name),
        combined(runtime_hair_names, "runtime_hair_objects"),
        geometry(target_body_name),
        geometry(target_face_name),
        combined(target_hair_names, "target_hair_objects"),
        runtime_neck_anchor=payload.get(
            "runtime_neck_anchor", [0.0, 0.0401191562, 1.2890799]
        ),
        runtime_head_anchor=payload.get(
            "runtime_head_anchor", [0.0, 0.0410636961, 1.34679222]
        ),
        strategy=str(payload.get("strategy", "neck_length_compress")),
        face_weight=float(payload.get("face_weight", 4.0)),
        minimum_neck_scale=float(payload.get("minimum_neck_scale", 0.5)),
    )
    result = {
        "schema": "kkchara.frozen-head-body-fit.v1",
        "strategy": solution.strategy,
        "faceShapeLocked": solution.face_shape_locked,
        "faceParametersChanged": False,
        "faceMatrix": solution.face_matrix.tolist(),
        "hairMatrix": solution.hair_matrix.tolist(),
        "score": solution.score,
        "metrics": solution.metrics,
        "previewVertexCount": int(len(solution.body_vertices)),
        "makerCandidate": (
            {
                "kind": "abmx",
                "bone": "cf_j_neck",
                "scale": [1.0, 1.0, 1.0],
                "length": float(solution.metrics["neckScale"]),
                "position": [0.0, 0.0, 0.0],
                "rotation": [0.0, 0.0, 0.0],
                "status": "preview-only; validate neck axis and head translation by recapture",
            }
            if solution.strategy == "neck_length_compress"
            else {
                "kind": "native-height-or-skeleton",
                "bodyVerticalScale": float(solution.metrics["bodyVerticalScale"]),
                "status": "preview-only; solve through sampled height response and recapture",
            }
        ),
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["outputPath"] = str(output_path)
    return result


def _fit_hair_to_head_top(payload):
    allowed = {
        "runtime_face_object",
        "runtime_hair_objects",
        "target_face_object",
        "target_hair_objects",
        "face_matrix",
        "allow_scale",
        "top_quantile",
        "preserve_depth",
        "manual_root_object",
        "apply",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown hair/head-top fields: {', '.join(unknown)}")

    def geometry(name):
        return _evaluated_mesh_geometry(str(name))[1]

    def combined(names, label):
        if not isinstance(names, list) or not names:
            raise ValueError(f"{label} must contain at least one object name")
        return np.concatenate([geometry(str(name)) for name in names], axis=0)

    runtime_face_name = str(payload.get("runtime_face_object", "Afu_Runtime_Face_Input"))
    target_face_name = str(payload.get("target_face_object", "Afu_Target_Face_Relationship"))
    runtime_hair_names = payload.get("runtime_hair_objects") or [
        "Afu_Runtime_Hair_Back_Input",
        "Afu_Runtime_Hair_Front_Input",
        "Afu_Runtime_Hair_Ribbon_Input",
        "Afu_Runtime_Hair_Ribbon1_Input",
    ]
    target_hair_names = payload.get("target_hair_objects") or [
        "Afu_Hair_Back",
        "Afu_Hair_Front",
        "Afu_Hair_Ribbon",
        "Afu_Hair_Ribbon1",
    ]
    solution = solve_hair_to_head_top(
        geometry(runtime_face_name),
        combined(runtime_hair_names, "runtime_hair_objects"),
        geometry(target_face_name),
        combined(target_hair_names, "target_hair_objects"),
        face_matrix=payload.get("face_matrix"),
        allow_scale=bool(payload.get("allow_scale", True)),
        top_quantile=float(payload.get("top_quantile", 0.995)),
        preserve_depth=bool(payload.get("preserve_depth", True)),
    )
    manual_root_name = str(payload.get("manual_root_object", ""))
    manual_root_report = None
    combined_hair_matrix = solution.hair_matrix.copy()
    if manual_root_name:
        manual_root = bpy.data.objects.get(manual_root_name)
        if manual_root is None or manual_root.type != "EMPTY":
            raise ValueError(f"manual hair root Empty not found: {manual_root_name}")
        manual_matrix = np.asarray(manual_root.matrix_world, dtype=np.float64)
        combined_hair_matrix = manual_matrix @ solution.hair_matrix
        location, rotation, scale = manual_root.matrix_world.decompose()
        euler = rotation.to_euler("XYZ")
        manual_root_report = {
            "object": manual_root.name,
            "matrix": manual_matrix.tolist(),
            "locationMeters": [float(value) for value in location],
            "rotationDegrees": [math.degrees(float(value)) for value in euler],
            "scale": [float(value) for value in scale],
        }
    applied = bool(payload.get("apply", False))
    if applied:
        selected = [bpy.data.objects.get(str(name)) for name in runtime_hair_names]
        if any(obj is None for obj in selected):
            raise ValueError("runtime hair object disappeared before apply")
        selected_set = set(selected)
        for obj in selected:
            if obj.parent not in selected_set:
                obj.matrix_world = Matrix(solution.hair_matrix.tolist()) @ obj.matrix_world
        _tag_viewports_redraw()

    result = {
        "schema": "kkchara.hair-head-top-fit.v1",
        "faceShapeLocked": solution.face_shape_locked,
        "faceParametersChanged": False,
        "hairIndependentFromFace": True,
        "faceMatrix": solution.face_matrix.tolist(),
        "hairMatrix": solution.hair_matrix.tolist(),
        "manualRoot": manual_root_report,
        "combinedHairMatrix": combined_hair_matrix.tolist(),
        "scale": solution.scale,
        "score": solution.score,
        "metrics": solution.metrics,
        "objects": {
            "runtimeFace": runtime_face_name,
            "runtimeHair": list(runtime_hair_names),
            "targetFace": target_face_name,
            "targetHair": list(target_hair_names),
        },
        "appliedToPreview": applied,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["outputPath"] = str(output_path)
    return result


def _fit_hair_runtime_to_source(settings, payload):
    allowed = {
        "runtime_objects",
        "source_objects",
        "allow_scale",
        "maximum_points_per_object",
        "iterations",
        "trim_fraction",
        "maximum_rmse_meters",
        "minimum_scale",
        "maximum_scale",
        "apply",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown runtime hair fit fields: {', '.join(unknown)}")
    runtime_names = payload.get("runtime_objects") or [
        "KKChara_Runtime_Hair_Afu_Hair_Back",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon",
        "KKChara_Runtime_Hair_Afu_Hair_Ribbon1",
    ]
    source_names = payload.get("source_objects") or [
        "Afu_Hair_Back",
        "Afu_Hair_Ribbon",
        "Afu_Hair_Ribbon1",
    ]
    if not isinstance(runtime_names, list) or not isinstance(source_names, list):
        raise ValueError("runtime_objects and source_objects must be arrays")
    if not runtime_names or len(runtime_names) != len(source_names):
        raise ValueError("runtime_objects and source_objects must contain equal nonzero pairs")
    maximum = int(payload.get("maximum_points_per_object", 5000))
    if not 100 <= maximum <= 200000:
        raise ValueError("maximum_points_per_object must stay inside 100..200000")
    iterations = int(payload.get("iterations", 8))
    trim_fraction = float(payload.get("trim_fraction", 0.82))
    maximum_rmse = float(payload.get("maximum_rmse_meters", 0.04))
    minimum_scale = float(payload.get("minimum_scale", 0.5))
    maximum_scale = float(payload.get("maximum_scale", 2.0))
    if not 1 <= iterations <= 25:
        raise ValueError("iterations must stay inside 1..25")
    if not 0.5 <= trim_fraction <= 1.0:
        raise ValueError("trim_fraction must stay inside 0.5..1")
    if not 0.001 <= maximum_rmse <= 0.25:
        raise ValueError("maximum_rmse_meters must stay inside 0.001..0.25")
    if not 0.1 <= minimum_scale <= maximum_scale <= 10.0:
        raise ValueError("hair fit scale limits are invalid")
    root = _hair_root(settings)
    baseline = _hair_baseline_for(settings)
    if root is None or baseline is None:
        raise ValueError("prepare hair calibration before fitting runtime geometry")

    pairs = []
    pair_reports = []
    for runtime_name, source_name in zip(runtime_names, source_names, strict=True):
        runtime_obj, runtime_vertices, runtime_triangles = _evaluated_mesh_geometry(
            str(runtime_name)
        )
        source_obj, source_vertices, source_triangles = _evaluated_mesh_geometry(
            str(source_name)
        )
        if runtime_obj.parent is not root:
            raise ValueError(f"runtime hair object is not attached to the calibration root: {runtime_name}")
        if source_obj.parent is root:
            raise ValueError(f"source hair object is still attached to the calibration root: {source_name}")
        if len(runtime_vertices) > maximum:
            indices = np.linspace(0, len(runtime_vertices) - 1, maximum, dtype=np.int64)
            runtime_sample = runtime_vertices[indices]
        else:
            runtime_sample = runtime_vertices
        source_bvh = BVHTree.FromPolygons(
            [Vector(point) for point in source_vertices],
            source_triangles,
            all_triangles=True,
        )
        pairs.append(
            {
                "runtime": runtime_sample,
                "runtimeBounds": (runtime_vertices.min(axis=0), runtime_vertices.max(axis=0)),
                "sourceBounds": (source_vertices.min(axis=0), source_vertices.max(axis=0)),
                "sourceBvh": source_bvh,
            }
        )
        pair_reports.append(
            {
                "runtime": runtime_obj.name,
                "source": source_obj.name,
                "sampleCount": len(runtime_sample),
                "vertexCount": len(runtime_obj.data.vertices),
                "sourceVertexCount": len(source_obj.data.vertices),
                "triangleCount": len(runtime_triangles),
                "sourceTriangleCount": len(source_triangles),
            }
        )
    allow_scale = bool(payload.get("allow_scale", True))

    def transform_points(matrix, points):
        return (matrix[:3, :3] @ points.T).T + matrix[:3, 3]

    def nearest_surface(bvh, points):
        locations = []
        distances = []
        for point in points:
            nearest = bvh.find_nearest(Vector(point))
            if nearest is None or nearest[0] is None:
                raise ValueError("source hair surface lookup failed")
            locations.append(tuple(nearest[0]))
            distances.append(float(nearest[3]))
        return np.asarray(locations, dtype=np.float64), np.asarray(distances, dtype=np.float64)

    rotations = []
    for permutation in itertools.permutations(range(3)):
        for signs in itertools.product((-1.0, 1.0), repeat=3):
            rotation = np.zeros((3, 3), dtype=np.float64)
            for row, column in enumerate(permutation):
                rotation[row, column] = signs[row]
            if np.linalg.det(rotation) > 0.5:
                rotations.append(rotation)

    candidates = []
    for rotation in rotations:
        ratios = []
        weighted_offsets = []
        weights = []
        dimension_error = []
        for pair in pairs:
            runtime_lower, runtime_upper = pair["runtimeBounds"]
            source_lower, source_upper = pair["sourceBounds"]
            runtime_corners = np.asarray(
                list(itertools.product(*zip(runtime_lower, runtime_upper, strict=True))),
                dtype=np.float64,
            )
            rotated_corners = (rotation @ runtime_corners.T).T
            runtime_dimensions = rotated_corners.max(axis=0) - rotated_corners.min(axis=0)
            source_dimensions = source_upper - source_lower
            ratios.extend((source_dimensions / np.maximum(runtime_dimensions, 1e-8)).tolist())
        scale = float(np.median(ratios)) if allow_scale else 1.0
        if not minimum_scale <= scale <= maximum_scale:
            continue
        for pair in pairs:
            runtime_lower, runtime_upper = pair["runtimeBounds"]
            source_lower, source_upper = pair["sourceBounds"]
            runtime_center = (runtime_lower + runtime_upper) * 0.5
            source_center = (source_lower + source_upper) * 0.5
            weight = len(pair["runtime"])
            weighted_offsets.append((source_center - scale * (rotation @ runtime_center)) * weight)
            weights.append(weight)
            rotated_dimensions = np.abs(rotation) @ (runtime_upper - runtime_lower)
            dimension_error.extend(
                np.log(np.maximum(source_upper - source_lower, 1e-8))
                - np.log(np.maximum(scale * rotated_dimensions, 1e-8))
            )
        translation = np.sum(weighted_offsets, axis=0) / float(sum(weights))
        matrix = np.eye(4, dtype=np.float64)
        matrix[:3, :3] = scale * rotation
        matrix[:3, 3] = translation
        distances = []
        for pair in pairs:
            candidate_points = pair["runtime"]
            if len(candidate_points) > 700:
                indices = np.linspace(0, len(candidate_points) - 1, 700, dtype=np.int64)
                candidate_points = candidate_points[indices]
            _nearest, pair_distances = nearest_surface(
                pair["sourceBvh"],
                transform_points(matrix, candidate_points),
            )
            distances.append(pair_distances)
        combined = np.concatenate(distances)
        keep = max(3, int(len(combined) * trim_fraction))
        surface_rmse = float(np.sqrt(np.mean(np.partition(combined, keep - 1)[:keep] ** 2)))
        dimension_rmse = float(np.sqrt(np.mean(np.asarray(dimension_error) ** 2)))
        candidates.append((surface_rmse + 0.02 * dimension_rmse, matrix, surface_rmse))
    if not candidates:
        raise ValueError("no valid axis-aligned hair transform stayed inside the scale limits")
    _objective, correction, initial_rmse = min(candidates, key=lambda candidate: candidate[0])

    history = []
    for iteration in range(iterations):
        transformed_groups = []
        nearest_groups = []
        distance_groups = []
        for pair in pairs:
            transformed = transform_points(correction, pair["runtime"])
            nearest, distances = nearest_surface(pair["sourceBvh"], transformed)
            keep = max(3, int(len(distances) * trim_fraction))
            selected = np.argpartition(distances, keep - 1)[:keep]
            transformed_groups.append(transformed[selected])
            nearest_groups.append(nearest[selected])
            distance_groups.append(distances[selected])
        transformed_points = np.concatenate(transformed_groups, axis=0)
        nearest_points = np.concatenate(nearest_groups, axis=0)
        before = np.concatenate(distance_groups)
        incremental = fit_similarity_transform(
            transformed_points,
            nearest_points,
            allow_scale=False,
        )
        correction = incremental.matrix @ correction
        history.append(
            {
                "iteration": iteration + 1,
                "trimmedRmseMeters": float(np.sqrt(np.mean(before * before))),
                "translationStepMeters": float(np.linalg.norm(incremental.translation)),
                "maximumResidualMeters": float(np.max(before)),
            }
        )
        if float(np.linalg.norm(incremental.translation)) < 1e-6:
            break

    final_distances = []
    for pair in pairs:
        _nearest, distances = nearest_surface(
            pair["sourceBvh"],
            transform_points(correction, pair["runtime"]),
        )
        keep = max(3, int(len(distances) * trim_fraction))
        final_distances.append(np.partition(distances, keep - 1)[:keep])
    final_residuals = np.concatenate(final_distances)
    final_rmse = float(np.sqrt(np.mean(final_residuals * final_residuals)))
    total_scale = float(np.cbrt(np.linalg.det(correction[:3, :3])))
    if not minimum_scale <= total_scale <= maximum_scale:
        raise ValueError(f"hair surface fit scale {total_scale:.6f} is outside the acceptance range")
    if final_rmse > maximum_rmse:
        raise ValueError(
            f"hair surface fit RMSE {final_rmse:.6f} m exceeds {maximum_rmse:.6f} m; "
            "the preview was not changed"
        )
    current_root = root.matrix_world.copy()
    proposed_root = Matrix(correction.tolist()) @ current_root
    preview_delta = baseline.inverted() @ proposed_root
    applied = bool(payload.get("apply", True))
    if applied:
        root.matrix_world = proposed_root
        global _hair_last_matrix
        _hair_last_matrix = root.matrix_world.copy()
        _tag_viewports_redraw()

    result = {
        "schema": "kkchara.hair-runtime-fit.v1",
        "calibrationMode": "move_runtime_preview_to_source",
        "pairs": pair_reports,
        "sampleCount": sum(len(pair["runtime"]) for pair in pairs),
        "method": "axis-enumerated trimmed surface ICP",
        "allowScale": allow_scale,
        "scale": total_scale,
        "rotation": (correction[:3, :3] / total_scale).tolist(),
        "translation": correction[:3, 3].tolist(),
        "worldCorrectionMatrix": correction.tolist(),
        "previewDeltaMatrix": [
            [float(preview_delta[row][column]) for column in range(4)] for row in range(4)
        ],
        "initialTrimmedRmseMeters": initial_rmse,
        "rmseMeters": final_rmse,
        "maximumErrorMeters": float(np.max(final_residuals)),
        "trimFraction": trim_fraction,
        "history": history,
        "appliedToPreview": applied,
        "root": root.name,
        "metadata": payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
    }
    output_path = _hair_report_path(payload)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["outputPath"] = str(output_path)
    return result


def _render_views(object_names, output_directory: Path, resolution: int = 768):
    selected = []
    for name in object_names:
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise ValueError(f"object not found: {name}")
        selected.append(obj)
    geometries = [_evaluated_mesh_geometry(obj.name)[1] for obj in selected]
    all_vertices = np.concatenate(geometries, axis=0)
    lower = all_vertices.min(axis=0)
    upper = all_vertices.max(axis=0)
    center = (lower + upper) * 0.5
    dimensions = upper - lower
    distance = max(float(np.linalg.norm(dimensions)) * 2.0, 1.0)
    output_directory.mkdir(parents=True, exist_ok=True)

    scene = bpy.context.scene
    render = scene.render
    original = {
        "camera": scene.camera,
        "engine": scene.render.engine,
        "filepath": render.filepath,
        "resolution_x": render.resolution_x,
        "resolution_y": render.resolution_y,
        "resolution_percentage": render.resolution_percentage,
        "film_transparent": scene.render.film_transparent,
        "hide_render": {obj.name: obj.hide_render for obj in bpy.data.objects},
    }
    camera_data = bpy.data.cameras.new("KKChara_AutomationCamera")
    camera = bpy.data.objects.new("KKChara_AutomationCamera", camera_data)
    scene.collection.objects.link(camera)
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = max(float(dimensions[2]) * 1.08, float(dimensions[0]) * 1.35, 0.1)
    views = {
        "front": Vector((0.0, -1.0, 0.0)),
        "profile": Vector((1.0, 0.0, 0.0)),
        "threeQuarter": Vector((math.sqrt(0.5), -math.sqrt(0.5), 0.0)),
    }
    outputs = {}
    try:
        try:
            scene.render.engine = "BLENDER_WORKBENCH"
        except TypeError:
            pass
        scene.camera = camera
        render.resolution_x = int(resolution)
        render.resolution_y = int(resolution)
        render.resolution_percentage = 100
        scene.render.film_transparent = True
        for obj in bpy.data.objects:
            obj.hide_render = obj not in selected
        for label, direction in views.items():
            location = Vector(center) + direction * distance
            location.z = float(center[2])
            camera.location = location
            camera.rotation_euler = (Vector(center) - location).to_track_quat("-Z", "Y").to_euler()
            path = output_directory / f"{label}.png"
            render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            outputs[label] = str(path)
    finally:
        scene.camera = original["camera"]
        scene.render.engine = original["engine"]
        render.filepath = original["filepath"]
        render.resolution_x = original["resolution_x"]
        render.resolution_y = original["resolution_y"]
        render.resolution_percentage = original["resolution_percentage"]
        scene.render.film_transparent = original["film_transparent"]
        for name, hidden in original["hide_render"].items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                obj.hide_render = hidden
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
    return outputs


def _apply_parameter_payload(settings, payload):
    global _abmx_modifiers, _suspend_updates
    allow_extended = bool(payload.get("allow_extended", settings.allow_extended))
    minimum, maximum = (-1.0, 2.0) if allow_extended else (0.0, 1.0)
    changed = {"face": [], "body": []}
    _suspend_updates = True
    try:
        settings.allow_extended = allow_extended
        for domain, names in (("face", FACE_SLIDERS), ("body", BODY_SLIDERS)):
            array = payload.get(domain)
            if array is not None:
                if not isinstance(array, list) or len(array) != len(names):
                    raise ValueError(f"{domain} must contain exactly {len(names)} values")
                for index, value in enumerate(array):
                    number = float(value)
                    if not math.isfinite(number) or number < minimum or number > maximum:
                        raise ValueError(f"{domain}[{index}] must stay inside {minimum}..{maximum}")
                    setattr(settings, _prop_name(domain, index), number)
                    changed[domain].append(names[index])
            updates = payload.get(domain + "_map", {})
            if not isinstance(updates, dict):
                raise ValueError(f"{domain}_map must be an object")
            for name, value in updates.items():
                if name not in names:
                    raise ValueError(f"unknown {domain} parameter: {name}")
                number = float(value)
                if not math.isfinite(number) or number < minimum or number > maximum:
                    raise ValueError(f"{domain}.{name} must stay inside {minimum}..{maximum}")
                setattr(settings, _prop_name(domain, names.index(name)), number)
                changed[domain].append(name)
        body_settings = payload.get("body_settings", {})
        if body_settings:
            if not isinstance(body_settings, dict):
                raise ValueError("body_settings must be an object")
            for key, attribute in (
                ("typeBone", "type_bone"),
                ("bustSoftness", "bust_softness"),
                ("bustWeight", "bust_weight"),
            ):
                if key in body_settings:
                    setattr(settings, attribute, body_settings[key])
    finally:
        _suspend_updates = False
    _ensure_response_resources(settings)
    _update_preview(settings)
    abmx = payload.get("abmx")
    if abmx is not None:
        if not isinstance(abmx, list):
            raise ValueError("abmx must be a list")
        _abmx_modifiers = list(abmx)
    if payload.get("send_to_maker"):
        _send(settings, abmx=abmx)
    return changed


def _fit_configuration(settings):
    return {
        "interfaceLanguage": settings.interface_language,
        "sliderGroup": settings.slider_group,
        "targetObject": settings.target_object,
        "targetFaceObject": settings.target_face_object,
        "poseMode": settings.pose_mode,
        "nativeFitStrategy": settings.native_fit_strategy,
        "faceFitStrategy": settings.face_fit_strategy,
        "faceObservationDomain": "positive_x_half",
        "abmxFitStrategy": settings.abmx_fit_strategy,
        "allowExtended": bool(settings.allow_extended),
        "faceAllowExtended": bool(settings.face_allow_extended),
        "evaluateBaseCandidates": bool(settings.evaluate_base_candidates),
        "evaluateFaceCandidates": bool(settings.evaluate_face_candidates),
        "showFrozenCapture": bool(settings.show_frozen_capture),
        "autoPull": bool(settings.auto_pull),
        "autoPush": bool(settings.auto_push),
        "hairRoot": settings.hair_root_object,
        "hairCaptureDirectory": settings.hair_capture_directory,
        "hairAutoPush": bool(settings.hair_auto_push),
    }


def _configure_fit(settings, payload):
    enum_fields = {
        "interface_language": ("interface_language", {"ZH_CN", "EN"}),
        "slider_group": ("slider_group", set(GROUPS)),
        "pose_mode": ("pose_mode", {"POSE_SAFE", "MATCHED"}),
        "native_fit_strategy": ("native_fit_strategy", {"profile", "surface"}),
        "face_fit_strategy": ("face_fit_strategy", {"hybrid", "profile", "surface"}),
        "abmx_fit_strategy": ("abmx_fit_strategy", {"profile", "surface"}),
    }
    boolean_fields = {
        "allow_extended": "allow_extended",
        "face_allow_extended": "face_allow_extended",
        "evaluate_base_candidates": "evaluate_base_candidates",
        "evaluate_face_candidates": "evaluate_face_candidates",
        "show_frozen_capture": "show_frozen_capture",
        "auto_pull": "auto_pull",
        "auto_push": "auto_push",
    }
    object_fields = {
        "target_object": "target_object",
        "target_face_object": "target_face_object",
    }
    allowed = set(enum_fields) | set(boolean_fields) | set(object_fields)
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown fit configuration fields: {', '.join(unknown)}")

    changed = []
    for key, (attribute, choices) in enum_fields.items():
        if key not in payload:
            continue
        value = str(payload[key])
        if value not in choices:
            raise ValueError(f"{key} must be one of: {', '.join(sorted(choices))}")
        setattr(settings, attribute, value)
        changed.append(key)
    for key, attribute in boolean_fields.items():
        if key in payload:
            setattr(settings, attribute, bool(payload[key]))
            changed.append(key)
    for key, attribute in object_fields.items():
        if key not in payload:
            continue
        value = str(payload[key])
        obj = bpy.data.objects.get(value)
        if obj is None or obj.type != "MESH":
            raise ValueError(f"{key} must name an existing mesh object: {value}")
        setattr(settings, attribute, value)
        changed.append(key)
    _apply_preview_visibility(settings)
    _tag_viewports_redraw()
    return {"changed": changed, "configuration": _fit_configuration(settings)}


def _focus_workspace_objects(object_names, distance_scale):
    geometries = [_evaluated_mesh_geometry(name)[1] for name in object_names]
    vertices = np.concatenate(geometries, axis=0)
    lower = vertices.min(axis=0)
    upper = vertices.max(axis=0)
    center = (lower + upper) * 0.5
    maximum_dimension = max(float(np.max(upper - lower)), 1e-4)
    distance = maximum_dimension * distance_scale
    viewport_count = 0
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = area.spaces.active.region_3d
            region.view_location = tuple(float(value) for value in center)
            region.view_distance = distance
            region.view_perspective = "ORTHO"
            area.tag_redraw()
            viewport_count += 1
    return {
        "center": center.tolist(),
        "dimensions": (upper - lower).tolist(),
        "distance": distance,
        "viewportCount": viewport_count,
    }


def _prepare_workspace(settings, payload):
    mode = str(payload.get("mode", "face")).lower()
    if mode not in {"face", "body"}:
        raise ValueError("workspace mode must be face or body")
    allowed = {"mode", "focus", "distance_scale", "show_runtime", "show_abmx"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown workspace fields: {', '.join(unknown)}")
    distance_scale = float(payload.get("distance_scale", 2.6 if mode == "face" else 1.35))
    if not math.isfinite(distance_scale) or not 0.5 <= distance_scale <= 10.0:
        raise ValueError("distance_scale must stay inside 0.5..10")

    if mode == "face":
        visible_names = ["KKChara_FacePreview", settings.target_face_object]
        if payload.get("show_runtime"):
            visible_names.append("KKChara_Runtime_Face")
        settings.slider_group = "FACE_BASE"
        active_name = settings.target_face_object
    else:
        visible_names = ["KKChara_BodyPreview", settings.target_object]
        if payload.get("show_runtime"):
            visible_names.append("KKChara_Runtime_Body")
        if payload.get("show_abmx"):
            visible_names.append("KKChara_ABMXPreview")
        settings.slider_group = "BODY_BASE"
        active_name = settings.target_object

    visible_names = list(dict.fromkeys(name for name in visible_names if name))
    missing = [
        name
        for name in visible_names
        if bpy.data.objects.get(name) is None or bpy.data.objects[name].type != "MESH"
    ]
    if missing:
        raise ValueError(f"workspace objects were not found: {', '.join(missing)}")
    managed = [
        obj
        for obj in bpy.data.objects
        if obj.type == "MESH"
        and (obj.name.startswith("KKChara_") or obj.name.startswith("Hoheto_Target_"))
    ]
    visible_set = set(visible_names)
    for obj in managed:
        hidden = obj.name not in visible_set
        obj.hide_set(hidden)
        obj.hide_viewport = hidden
        obj.hide_render = hidden
        obj.select_set(False)
    for name in visible_names:
        bpy.data.objects[name].select_set(True)
    active = bpy.data.objects[active_name]
    bpy.context.view_layer.objects.active = active
    focus = (
        _focus_workspace_objects(visible_names, distance_scale)
        if bool(payload.get("focus", True))
        else None
    )
    return {
        "mode": mode,
        "visibleObjects": visible_names,
        "hiddenObjects": sorted(obj.name for obj in managed if obj.name not in visible_set),
        "activeObject": active.name,
        "sliderGroup": settings.slider_group,
        "focus": focus,
    }


def _save_blend_derivative(payload):
    allowed = {"path", "overwrite"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown save fields: {', '.join(unknown)}")
    raw_path = str(payload.get("path", "")).strip()
    if not raw_path:
        raise ValueError("save_blend requires a path")
    destination = Path(raw_path).expanduser().resolve()
    if destination.suffix.lower() != ".blend":
        raise ValueError("save_blend path must end with .blend")
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        common = Path(os.path.commonpath((str(destination), str(artifacts_root))))
    except ValueError as exception:
        raise ValueError("save_blend path must be under the project artifacts directory") from exception
    if common != artifacts_root:
        raise ValueError("save_blend path must be under the project artifacts directory")
    if destination.exists() and not bool(payload.get("overwrite", False)):
        raise FileExistsError(f"save_blend destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(destination))
    digest = hashlib.sha256(destination.read_bytes()).hexdigest().upper()
    return {"path": str(destination), "sha256": digest, "bytes": destination.stat().st_size}


def _dispatch_control_request(settings, action: str, payload):
    if action == "ping":
        return {
            "pong": True,
            "scene": bpy.context.scene.name,
            "meshObjects": sorted(obj.name for obj in bpy.data.objects if obj.type == "MESH"),
        }
    if action == "get_state":
        state = {
            "face": _values(settings, "face"),
            "body": _values(settings, "body"),
            "typeBone": int(settings.type_bone),
            "bustSoftness": float(settings.bust_softness),
            "bustWeight": float(settings.bust_weight),
            "character": settings.character,
            "headId": int(settings.head_id),
            "uncensorBodyGuid": settings.uncensor_guid,
            "status": settings.status,
            "responseDirectory": settings.response_directory,
            "abmxRealtimeConnected": _abmx_available,
            "abmx": _abmx_modifiers,
            "targetObject": settings.target_object,
            "targetFaceObject": settings.target_face_object,
            "poseMode": settings.pose_mode,
            "nativeFitStrategy": settings.native_fit_strategy,
            "faceFitStrategy": settings.face_fit_strategy,
            "faceObservationDomain": "positive_x_half",
            "faceAllowExtended": bool(settings.face_allow_extended),
            "abmxFitStrategy": settings.abmx_fit_strategy,
            "evaluateBaseCandidates": bool(settings.evaluate_base_candidates),
            "evaluateFaceCandidates": bool(settings.evaluate_face_candidates),
            "faceUvContractsPath": settings.face_uv_contracts_path,
            "faceAssetAuditPath": settings.face_asset_audit_path,
            "afuHeadModMaterial": {
                "headId": AFU_HEADMOD_HEAD_ID,
                "geometryLocked": bool(
                    bpy.context.scene.get("kkchara_afu_headmod_geometry_locked", False)
                ),
                "eyeWorkbenchPath": settings.afu_headmod_eye_workbench_path,
                "outputPath": settings.afu_headmod_material_output_path,
                "profilePath": bpy.context.scene.get("kkchara_afu_headmod_material_profile", ""),
                "acceptedEyeLayout": dict(AFU_HEADMOD_ACCEPTED_EYE_LAYOUT),
            },
            "hairCalibration": {
                "root": settings.hair_root_object,
                "captureDirectory": settings.hair_capture_directory,
                "slot": int(settings.hair_slot),
                "expectedType": int(settings.hair_expected_type),
                "expectedId": int(settings.hair_expected_id),
                "runtimeId": int(settings.hair_runtime_id),
                "expectedParent": settings.hair_expected_parent,
                "autoPush": bool(settings.hair_auto_push),
                "rootExists": _hair_root(settings) is not None,
            },
        }
        state["configuration"] = _fit_configuration(settings)
        return state
    if action == "save_body_preset":
        return _save_body_preset(settings, payload)
    if action == "load_body_preset":
        return _load_body_preset(settings, payload)
    if action == "configure_fit":
        return _configure_fit(settings, payload)
    if action == "prepare_workspace":
        return _prepare_workspace(settings, payload)
    if action == "save_blend":
        return _save_blend_derivative(payload)
    if action == "set_parameters":
        changed = _apply_parameter_payload(settings, payload)
        return {
            "changed": changed,
            "sentToMaker": bool(payload.get("send_to_maker")),
            "body": _values(settings, "body"),
            "face": _values(settings, "face"),
        }
    if action == "pull_maker":
        _apply_state(settings, load_live_state(state_path(settings.game_root)))
        return {"pulled": True, "character": settings.character}
    if action == "request_capture":
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture.request"
        request.parent.mkdir(parents=True, exist_ok=True)
        request.touch(exist_ok=False)
        return {"request": str(request)}
    if action == "request_tpose_capture":
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture-tpose.request"
        request.parent.mkdir(parents=True, exist_ok=True)
        request.touch(exist_ok=False)
        return {"request": str(request)}
    if action == "request_head_hair_capture":
        live = load_live_state(state_path(settings.game_root))
        if not str(live.get("character", "")).strip():
            raise RuntimeError("Maker has no active character; load the validation card before requesting capture")
        expected_head_id = payload.get("expected_head_id")
        if expected_head_id is not None and int(live.get("headId", -1)) != int(expected_head_id):
            raise RuntimeError(
                f"Maker Head ID is {int(live.get('headId', -1))}, expected {int(expected_head_id)}"
            )
        expected_hair_id = payload.get("expected_hair_id")
        if expected_hair_id is not None and int(live.get("accessoryId", -1)) != int(expected_hair_id):
            raise RuntimeError(
                f"Maker accessory ID is {int(live.get('accessoryId', -1))}, expected {int(expected_hair_id)}"
            )
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture-head-hair.request"
        request.parent.mkdir(parents=True, exist_ok=True)
        request.touch(exist_ok=False)
        return {"request": str(request)}
    if action == "import_capture":
        imported, anchored = _import_latest_capture(settings)
        return {"imported": imported, "anchored": anchored}
    if action == "import_head_hair_capture":
        return _import_head_hair_capture(settings, payload)
    if action == "audit_afu_neutral_runtime_scale":
        return _audit_afu_v020_neutral_runtime_scale(settings, payload)
    if action == "import_hair_capture":
        return _import_hair_capture(settings, payload)
    if action == "prepare_hair_calibration":
        return _import_hair_capture(settings, payload)
    if action == "send_hair_calibration":
        allowed = {"apply_to_maker", "output_path", "overwrite"}
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValueError(f"unknown hair calibration fields: {', '.join(unknown)}")
        return _send_hair_root(
            settings,
            apply_to_maker=bool(payload.get("apply_to_maker", True)),
            output_path=payload.get("output_path"),
            overwrite=bool(payload.get("overwrite", False)),
        )
    if action == "audit_face_assets":
        return _audit_face_assets(settings, payload)
    if action == "load_face_uv_contracts":
        return _load_face_uv_targets(settings, payload)
    if action == "prepare_face_material_workspace":
        return _prepare_face_material_workspace(settings, payload)
    if action == "prepare_afu_headmod_material_workspace":
        return _prepare_afu_headmod_material_workspace(settings, payload)
    if action == "bake_face_assets":
        return _bake_face_assets(settings, payload)
    if action == "build_face_material_residuals":
        return _build_face_material_residuals(payload)
    if action == "import_tpose_target":
        imported = _import_hoheto_tpose_target(settings, payload.get("path"))
        return {"object": imported.name, "source": imported.get("kkchara_source", "")}
    if action == "import_face_target":
        imported = _import_hoheto_face_target(settings, payload.get("path"))
        return {
            "object": imported.name,
            "source": imported.get("kkchara_source", ""),
            "skinVertices": int(imported.get("kkchara_source_skin_vertices", 0)),
        }
    if action == "geometry_summary":
        names = payload.get("objects") or ["KKChara_BodyPreview", "Hoheto_Target_Body"]
        return {"objects": [_mesh_summary(str(name), slices=int(payload.get("slices", 21))) for name in names]}
    if action == "compare_geometry":
        return _compare_meshes(
            str(payload.get("source", "KKChara_BodyPreview")),
            str(payload.get("target", "Hoheto_Target_Body")),
            maximum_samples=int(payload.get("maximum_samples", 5000)),
            alignment=str(payload.get("alignment", "bounds_center")),
        )
    if action == "response_influence":
        return _response_influence(settings, str(payload.get("domain", "body")))
    if action == "fit_native_body":
        return _fit_native_body(settings, payload)
    if action == "fit_native_face":
        return _fit_native_face(settings, payload)
    if action == "fit_headmod_residual":
        return _fit_headmod_residual(settings, payload)
    if action == "fit_abmx_body":
        return _fit_abmx_body(settings, payload)
    if action == "complete_anatomy_target":
        return _complete_anatomy_target(settings, payload)
    if action == "fit_clothing_to_body":
        return _fit_clothing_to_body(settings, payload)
    if action == "apply_clothing_region_fit":
        return _apply_clothing_region_fit(settings, payload)
    if action == "build_body_conforming_hosiery":
        return _build_body_conforming_hosiery(settings, payload)
    if action == "fit_shoe_envelopes":
        return _fit_shoe_envelopes(settings, payload)
    if action == "build_surface_leg_ring":
        return _build_surface_leg_ring(settings, payload)
    if action == "fit_loose_clothing_collision":
        return _fit_loose_clothing_collision(settings, payload)
    if action == "fit_layered_clothing_accessories":
        return _fit_layered_clothing_accessories(settings, payload)
    if action == "audit_clothing_rig":
        return _audit_clothing_rig(settings, payload)
    if action == "transfer_clothing_weights":
        return _transfer_clothing_weights(settings, payload)
    if action == "fit_hair_attachment":
        return _fit_hair_attachment(payload)
    if action == "fit_head_body_hair_relationships":
        return _fit_head_body_hair_relationships(payload)
    if action == "fit_frozen_head_body_relationship":
        return _fit_frozen_head_body_relationship(payload)
    if action == "fit_hair_to_head_top":
        return _fit_hair_to_head_top(payload)
    if action == "fit_hair_runtime_to_source":
        return _fit_hair_runtime_to_source(settings, payload)
    if action == "audit_afu_head_hair_runtime_contract":
        return _audit_afu_head_hair_runtime_contract(payload)
    if action == "render_views":
        names = payload.get("objects") or ["KKChara_BodyPreview", "Hoheto_Target_Body"]
        output = payload.get("output_directory")
        if output:
            output_directory = Path(output).expanduser().resolve()
        else:
            output_directory = _control_root(settings) / "renders" / str(time.time_ns())
        return {
            "objects": names,
            "outputs": _render_views(names, output_directory, int(payload.get("resolution", 768))),
        }
    raise ValueError(f"unsupported Blender action: {action}")


def _poll_control_request(settings):
    inbox = _control_root(settings) / "inbox"
    if not inbox.is_dir():
        return
    request_path = next(iter(sorted(inbox.glob("*.json"))), None)
    if request_path is None:
        return
    request_id = request_path.stem
    try:
        document = json.loads(request_path.read_text(encoding="utf-8"))
        if document.get("schema") != BLENDER_REQUEST_SCHEMA:
            raise ValueError(f"request schema must be {BLENDER_REQUEST_SCHEMA}")
        request_id = str(document.get("requestId", ""))
        if request_id != request_path.stem:
            raise ValueError("requestId must match the request filename")
        payload = document.get("payload", {})
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        result = _dispatch_control_request(settings, str(document.get("action", "")), payload)
        _write_control_response(settings, request_id, True, result=result)
        settings.status = f"Automation completed: {document.get('action')}"
    except Exception as exception:
        _write_control_response(settings, request_id, False, error=str(exception))
        settings.status = f"Automation failed: {exception}"
    finally:
        try:
            request_path.unlink()
        except FileNotFoundError:
            pass


def _tag_viewports_redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _apply_preview_visibility(settings):
    for domain in ("Body", "Face"):
        preview = bpy.data.objects.get(f"KKChara_{domain}Preview")
        if preview is not None:
            preview.hide_set(bool(settings.show_frozen_capture and settings.pose_mode == "MATCHED"))
        captured = bpy.data.objects.get(f"KKChara_Runtime_{domain}")
        if captured is not None:
            hide_captured = not settings.show_frozen_capture
            if domain == "Face" and settings.pose_mode == "MATCHED":
                hide_captured = True
            captured.hide_set(hide_captured)


def _make_slider_changed(domain: str):
    def _slider_changed(self, context):
        if _suspend_updates:
            return
        try:
            _ensure_response_resources(self)
            _update_preview(self, {domain})
        except Exception as exception:
            self.status = f"Local preview unavailable: {exception}"
        if self.auto_push:
            _schedule_push()

    return _slider_changed


def _non_geometry_changed(self, context):
    if _suspend_updates:
        return
    if self.auto_push:
        _schedule_push()


def _preview_visibility_changed(self, context):
    _apply_preview_visibility(self)
    _tag_viewports_redraw()


def _schedule_push():
    global _push_due_at
    _push_due_at = time.monotonic() + 0.18


def _timer():
    global _last_state_mtime, _push_due_at, _hair_last_matrix
    try:
        settings = _settings()
        _poll_control_request(settings)
        path = state_path(settings.game_root)
        if settings.auto_pull and path.is_file():
            mtime = path.stat().st_mtime_ns
            if mtime != _last_state_mtime:
                _apply_state(settings, load_live_state(path))
                _last_state_mtime = mtime
        if settings.hair_auto_push and not _hair_applying_state:
            root = _hair_root(settings)
            if root is not None:
                if _hair_last_matrix is None:
                    _hair_last_matrix = root.matrix_world.copy()
                elif not np.allclose(
                    np.asarray(root.matrix_world, dtype=np.float64),
                    np.asarray(_hair_last_matrix, dtype=np.float64),
                    atol=1e-6,
                ):
                    _send_hair_root(settings)
        if _push_due_at and time.monotonic() >= _push_due_at:
            _push_due_at = 0.0
            _send(settings)
    except Exception as exception:
        try:
            _settings().status = f"Live timer: {exception}"
        except Exception:
            pass
    return 0.2


def _apply_state(settings, document):
    global _abmx_available, _abmx_modifiers, _suspend_updates
    _suspend_updates = True
    response_error = ""
    try:
        for index, value in enumerate(document["face"]):
            setattr(settings, _prop_name("face", index), float(value))
        for index, value in enumerate(document["body"]):
            setattr(settings, _prop_name("body", index), float(value))
        settings.type_bone = int(document.get("typeBone", 0))
        settings.bust_softness = float(document.get("bustSoftness", 0.5))
        settings.bust_weight = float(document.get("bustWeight", 0.5))
        settings.character = str(document.get("character", ""))
        settings.head_id = int(document.get("headId", -1))
        settings.uncensor_guid = str(document.get("uncensorBodyGuid", ""))
        settings.body_contract = _contract_text(_document_contract(document, "body"))
        settings.face_contract = _contract_text(_document_contract(document, "face"))
        _abmx_available = bool(document.get("abmxAvailable", False))
        modifiers = document.get("abmx")
        if not isinstance(modifiers, list) or (
            not modifiers and int(document.get("abmxCount", 0)) > 0
        ):
            modifiers = _inflate_flat_abmx(document)
        _abmx_modifiers = list(modifiers)
        error = str(document.get("lastError", ""))
        try:
            _ensure_response_resources(settings)
        except Exception as exception:
            response_error = str(exception)
        mismatches = _update_contract_compatibility(document)
        if error:
            settings.status = error
        elif response_error:
            settings.status = "Response preview unavailable: " + response_error
        elif mismatches:
            settings.status = "Preview paused: " + ", ".join(mismatches)
        else:
            settings.status = f"Connected - state {document.get('sequence', '?')}"
    finally:
        _suspend_updates = False
    _update_preview(settings)
    _apply_hair_state(settings, document)


def _hair_root(settings):
    name = str(getattr(settings, "hair_root_object", "") or "")
    if not name:
        return None
    root = bpy.data.objects.get(name)
    return root if root is not None and root.type == "EMPTY" else None


def _hair_matrix_from_custom_property(root, key="kkchara_hair_baseline_matrix"):
    values = affine_matrix_from_flat_property(root.get(key))
    if values is None:
        return None
    return Matrix(tuple(tuple(float(value) for value in row) for row in values))


def _hair_baseline_for(settings):
    global _hair_baseline_matrix
    root = _hair_root(settings)
    if root is None:
        return None
    if _hair_baseline_matrix is None:
        _hair_baseline_matrix = _hair_matrix_from_custom_property(root)
    if _hair_baseline_matrix is None:
        _hair_baseline_matrix = root.matrix_world.copy()
    return _hair_baseline_matrix.copy()


def _hair_capture_accessory_for(settings):
    root = _hair_root(settings)
    if root is None:
        return None
    matrix = _hair_matrix_from_custom_property(root, "kkchara_hair_capture_accessory_matrix")
    return matrix if matrix is not None else Matrix.Identity(4)


def _hair_capture_records(game_root: str | Path, capture_directory=None):
    candidate = (
        Path(capture_directory).expanduser().resolve()
        if capture_directory
        else _latest_capture_directory(game_root)
    )
    if candidate is None or not candidate.is_dir():
        raise FileNotFoundError("no runtime capture directory was found")
    manifest_path = candidate / "renderers.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"runtime renderer manifest is missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = manifest if isinstance(manifest, list) else manifest.get("renderers", ())
    selected = []
    for record in records:
        name = str(record.get("name", ""))
        path = str(record.get("path", ""))
        if not (name.startswith("Afu_Hair_") or "Afu_Hair_" in path):
            continue
        mesh_file = candidate / str(record.get("meshFile", ""))
        if mesh_file.is_file():
            selected.append((mesh_file, record))
    if not selected:
        raise FileNotFoundError("runtime capture contains no Afu_Hair_* renderers")
    bones_path = candidate / "bones.json"
    head_position = None
    if bones_path.is_file():
        bones = json.loads(bones_path.read_text(encoding="utf-8"))
        for bone in bones if isinstance(bones, list) else ():
            if str(bone.get("name", "")) == "cf_j_head":
                head_position = np.asarray(bone.get("position", ()), dtype=np.float64)
                break
    if head_position is None or head_position.shape != (3,) or not np.isfinite(head_position).all():
        raise ValueError("runtime capture does not contain a finite cf_j_head position")
    head_blender = np.asarray(unity_to_blender(head_position.reshape(1, 3))[0], dtype=np.float64)
    return tuple(selected), candidate, head_blender


def _import_hair_capture(settings, payload=None):
    payload = payload or {}
    selected, capture_directory, head_blender = _hair_capture_records(
        settings.game_root,
        payload.get("capture_directory"),
    )
    imported_names = []
    runtime_objects = []
    for mesh_file, record in selected:
        name = "KKChara_Runtime_Hair_" + str(record.get("name", mesh_file.stem))
        old = bpy.data.objects.get(name)
        if old is not None:
            bpy.data.objects.remove(old, do_unlink=True)
        topology = load_obj_topology(mesh_file)
        runtime = _create_mesh_object(
            name,
            unity_to_blender(topology.vertices),
            topology.triangles,
            (0.18, 0.62, 1.0, 0.58),
        )
        runtime["kkchara_role"] = "runtime_hair_capture"
        runtime["kkchara_capture_directory"] = str(capture_directory)
        runtime["kkchara_renderer_path"] = str(record.get("path", ""))
        imported_names.append(runtime.name)
        runtime_objects.append(runtime)

    live_document = load_live_state(state_path(settings.game_root))
    runtime_id = resolved_accessory_runtime_id(
        live_document,
        slot=int(settings.hair_slot),
        expected_type=int(settings.hair_expected_type),
        expected_parent_key=str(settings.hair_expected_parent),
    )
    positions = live_document.get("accessoryPositions") or []
    scales = live_document.get("accessoryScales") or []
    quaternions = live_document.get("accessoryRotationQuaternions") or []
    if len(positions) < 3 or len(scales) < 3 or len(quaternions) < 4:
        raise ValueError("Maker did not publish a complete accessory transform")
    capture_accessory = maker_accessory_to_blender_matrix(
        positions[:3],
        quaternions[:4],
        scales[:3],
    )
    settings.hair_runtime_id = runtime_id

    root_name = str(payload.get("root_name", settings.hair_root_object or "Afu_Hair_CalibrationRoot"))
    root = bpy.data.objects.get(root_name)
    if root is not None and root.type != "EMPTY":
        raise ValueError(f"hair root name is already used by a non-empty object: {root_name}")
    if root is None:
        root = bpy.data.objects.new(root_name, None)
        bpy.context.scene.collection.objects.link(root)
    root.matrix_world = Matrix.Translation(Vector(head_blender))
    selected_source_names = payload.get("source_objects")
    if selected_source_names is None:
        selected_source_names = [
            obj.name
            for obj in bpy.data.objects
            if obj.name.startswith("Afu_Hair_")
            and obj.name != "Afu_Hair_CalibrationRoot"
            or obj.name == "阿芙2.0"
        ]
    if not isinstance(selected_source_names, list) or not selected_source_names:
        raise ValueError("source_objects must contain at least one source hair root")
    source_objects = []
    for raw_name in selected_source_names:
        obj = bpy.data.objects.get(str(raw_name))
        if obj is None:
            raise ValueError(f"source hair object not found: {raw_name}")
        source_objects.append(obj)
    for obj in source_objects:
        if obj.parent is not root:
            continue
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = world
    for obj in runtime_objects:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world
    root["kkchara_hair_baseline_matrix"] = [
        float(root.matrix_world[row][column]) for row in range(4) for column in range(4)
    ]
    root["kkchara_hair_capture_directory"] = str(capture_directory)
    root["kkchara_hair_source_objects"] = [obj.name for obj in source_objects]
    root["kkchara_hair_head_anchor_blender"] = [float(value) for value in head_blender]
    root["kkchara_hair_capture_accessory_matrix"] = [
        float(capture_accessory[row][column]) for row in range(4) for column in range(4)
    ]
    root["kkchara_hair_calibration_mode"] = "move_runtime_preview_to_source"
    settings.hair_root_object = root.name
    settings.hair_capture_directory = str(capture_directory)
    global _hair_baseline_matrix, _hair_last_matrix, _hair_last_maker_matrix
    _hair_baseline_matrix = root.matrix_world.copy()
    _hair_last_matrix = root.matrix_world.copy()
    _hair_last_maker_matrix = np.asarray(capture_accessory, dtype=np.float64).copy()
    for obj in bpy.data.objects:
        if obj.name.startswith("KKChara_Runtime_Hair_"):
            obj.hide_set(False)
            obj.hide_viewport = False
            obj.hide_render = False
    _apply_hair_state(settings, live_document)
    visible_names = imported_names + [obj.name for obj in source_objects if obj.type == "MESH"]
    for name in ("KKChara_BodyPreview", "KKChara_FacePreview"):
        if bpy.data.objects.get(name) is not None:
            visible_names.append(name)
    visible_names = list(dict.fromkeys(visible_names))
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        if obj.name.startswith("KKChara_") or obj.name.startswith("Afu_Hair_"):
            hidden = obj.name not in visible_names
            obj.hide_set(hidden)
            obj.hide_viewport = hidden
            obj.hide_render = hidden
    focus = _focus_workspace_objects(visible_names, 1.35)
    _tag_viewports_redraw()
    return {
        "captureDirectory": str(capture_directory),
        "runtimeObjects": imported_names,
        "sourceObjects": [obj.name for obj in source_objects],
        "root": root.name,
        "headAnchorBlender": head_blender.tolist(),
        "runtimeId": runtime_id,
        "calibrationMode": "move_runtime_preview_to_source",
        "captureAccessoryMatrix": np.asarray(capture_accessory, dtype=np.float64).tolist(),
        "focus": focus,
    }


def _apply_hair_state(settings, document):
    global _hair_applying_state, _hair_last_maker_matrix, _hair_last_matrix
    root = _hair_root(settings)
    if root is None or not bool(document.get("accessoryAvailable", False)):
        return
    try:
        runtime_id = resolved_accessory_runtime_id(
            document,
            slot=int(settings.hair_slot),
            expected_type=int(settings.hair_expected_type),
            expected_parent_key=str(settings.hair_expected_parent),
        )
    except (TypeError, ValueError):
        return
    settings.hair_runtime_id = runtime_id
    positions = document.get("accessoryPositions") or []
    scales = document.get("accessoryScales") or []
    quaternions = document.get("accessoryRotationQuaternions") or []
    if len(positions) < 3 or len(scales) < 3 or len(quaternions) < 4:
        return
    baseline = _hair_baseline_for(settings)
    capture_accessory = _hair_capture_accessory_for(settings)
    if baseline is None or capture_accessory is None:
        return
    current_accessory = maker_accessory_to_blender_matrix(
        positions[:3],
        quaternions[:4],
        scales[:3],
    )
    if _hair_last_maker_matrix is None:
        _hair_last_maker_matrix = np.asarray(capture_accessory, dtype=np.float64).copy()
    if np.allclose(current_accessory, _hair_last_maker_matrix, atol=1e-8):
        return
    _hair_last_maker_matrix = current_accessory.copy()
    delta = current_accessory @ np.linalg.inv(np.asarray(capture_accessory, dtype=np.float64))
    _hair_applying_state = True
    try:
        root.matrix_world = baseline @ Matrix(delta.tolist())
        _hair_last_matrix = root.matrix_world.copy()
    finally:
        _hair_applying_state = False


def _matching_hair_readback(document, command, verification):
    if (
        not bool(document.get("accessoryAvailable", False))
        or int(document.get("accessorySlot", -1)) != int(command["accessorySlot"])
        or int(document.get("accessoryType", -1)) != int(command["expectedAccessoryType"])
        or int(document.get("accessoryId", -1)) != int(command["expectedAccessoryId"])
        or str(document.get("accessoryParentKey", ""))
        != str(command["expectedAccessoryParentKey"])
    ):
        return None
    positions = document.get("accessoryPositions") or []
    rotations = document.get("accessoryRotations") or []
    quaternions = document.get("accessoryRotationQuaternions") or []
    scales = document.get("accessoryScales") or []
    if len(positions) < 3 or len(rotations) < 3 or len(quaternions) < 4 or len(scales) < 3:
        return None
    requested_position = np.asarray(command["accessoryPosition"], dtype=np.float64)
    requested_scale = np.asarray(command["accessoryScale"], dtype=np.float64)
    published_position = np.asarray(positions[:3], dtype=np.float64)
    published_scale = np.asarray(scales[:3], dtype=np.float64)
    requested_quaternion = np.asarray(command["accessoryRotationQuaternion"], dtype=np.float64)
    published_quaternion = np.asarray(quaternions[:4], dtype=np.float64)
    requested_quaternion /= np.linalg.norm(requested_quaternion)
    published_quaternion /= np.linalg.norm(published_quaternion)
    if (
        not np.allclose(published_position, requested_position, atol=0.0025)
        or not np.allclose(published_scale, requested_scale, atol=0.0025)
        or abs(float(np.dot(published_quaternion, requested_quaternion))) < 0.99999
    ):
        return None
    return {
        "position": [float(value) for value in positions[:3]],
        "rotationEulerDegrees": [float(value) for value in rotations[:3]],
        "scale": [float(value) for value in scales[:3]],
        "sequence": int(document.get("sequence", 0)),
        "publishedAtUtc": str(document.get("publishedAtUtc", "")),
        "verification": verification,
    }


def _read_hair_command_readback(settings, command, minimum_sequence):
    """Wait briefly for the bridge to publish the exact Euler values Maker stored."""
    deadline = time.monotonic() + 2.5
    last_read_error = None
    while time.monotonic() < deadline:
        try:
            document = load_live_state(state_path(settings.game_root))
        except (OSError, RuntimeError, ValueError) as exception:
            last_read_error = exception
            time.sleep(0.05)
            continue
        sequence = int(document.get("sequence", 0))
        if sequence <= int(minimum_sequence):
            time.sleep(0.05)
            continue
        published_command_id = str(document.get("lastCommandId", ""))
        if published_command_id and published_command_id != str(command["commandId"]):
            time.sleep(0.05)
            continue
        if str(document.get("lastError", "")):
            raise RuntimeError(f"Maker rejected hair calibration: {document['lastError']}")
        if (
            not bool(document.get("accessoryAvailable", False))
            or int(document.get("accessorySlot", -1)) != int(command["accessorySlot"])
            or int(document.get("accessoryType", -1)) != int(command["expectedAccessoryType"])
            or int(document.get("accessoryId", -1)) != int(command["expectedAccessoryId"])
            or str(document.get("accessoryParentKey", ""))
            != str(command["expectedAccessoryParentKey"])
        ):
            raise RuntimeError("Maker applied the command but the guarded accessory is no longer active")
        readback = _matching_hair_readback(
            document,
            command,
            "command_id" if published_command_id else "sequence_and_transform_match",
        )
        if readback is not None:
            return readback
        time.sleep(0.05)
    if last_read_error is not None:
        return {"pending": True, "reason": str(last_read_error)}
    return {"pending": True, "reason": "Maker did not publish the calibration command before timeout"}


def _send_hair_root(settings, *, apply_to_maker=True, output_path=None, overwrite=False):
    root = _hair_root(settings)
    if root is None:
        raise ValueError("prepare hair calibration before sending a transform")
    baseline = _hair_baseline_for(settings)
    capture_accessory = _hair_capture_accessory_for(settings)
    if baseline is None or capture_accessory is None:
        raise ValueError("hair calibration baseline is missing")
    preview_delta = baseline.inverted() @ root.matrix_world
    correction = compose_hair_calibration_matrix(
        np.asarray(preview_delta, dtype=np.float64),
        np.asarray(capture_accessory, dtype=np.float64),
    )
    maker = blender_matrix_to_maker_accessory(correction)
    live_document = load_live_state(state_path(settings.game_root))
    runtime_id = resolved_accessory_runtime_id(
        live_document,
        slot=int(settings.hair_slot),
        expected_type=int(settings.hair_expected_type),
        expected_parent_key=str(settings.hair_expected_parent),
    )
    settings.hair_runtime_id = runtime_id
    command = make_accessory_live_command(
        slot=int(settings.hair_slot),
        expected_type=int(settings.hair_expected_type),
        expected_id=runtime_id,
        expected_parent_key=str(settings.hair_expected_parent),
        position=maker["position"],
        rotation_quaternion=maker["rotationQuaternion"],
        scale=maker["scale"],
    )
    readback = None
    if apply_to_maker:
        readback = _matching_hair_readback(
            live_document,
            command,
            "preexisting_transform_match",
        )
        if readback is None:
            write_live_command(command_path(settings.game_root), command)
            settings.status = f"Sent hair calibration {command['commandId']}"
            readback = _read_hair_command_readback(
                settings,
                command,
                int(live_document.get("sequence", 0)),
            )
        else:
            settings.status = "Maker already matches the hair calibration transform"
    global _hair_last_matrix
    _hair_last_matrix = root.matrix_world.copy()
    report = {
        "schema": "kkchara.hair-calibration.v1",
        "root": root.name,
        "baselineMatrix": [
            [float(baseline[row][column]) for column in range(4)] for row in range(4)
        ],
        "deltaMatrix": [
            [float(correction[row][column]) for column in range(4)] for row in range(4)
        ],
        "previewDeltaMatrix": [
            [float(preview_delta[row][column]) for column in range(4)] for row in range(4)
        ],
        "captureAccessoryMatrix": [
            [float(capture_accessory[row][column]) for column in range(4)] for row in range(4)
        ],
        "calibrationMode": "move_runtime_preview_to_source",
        "maker": dict(maker, readback=readback),
        "command": command,
        "appliedToMaker": bool(apply_to_maker),
        "captureDirectory": settings.hair_capture_directory,
        "guards": {
            "slot": int(settings.hair_slot),
            "type": int(settings.hair_expected_type),
            "id": int(settings.hair_expected_id),
            "runtimeId": runtime_id,
            "parentKey": str(settings.hair_expected_parent),
        },
    }
    if output_path:
        destination = Path(str(output_path)).expanduser().resolve()
        if destination.suffix.lower() != ".json" or PROJECT_ARTIFACTS_ROOT.resolve() not in destination.parents:
            raise ValueError("hair calibration output must be JSON under project artifacts")
        if destination.exists() and not overwrite:
            raise FileExistsError(f"hair calibration output already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report["outputPath"] = str(destination)
    return report


def _apply_response_baseline(settings, face: ResponseModel, body: ResponseModel):
    global _suspend_updates
    _suspend_updates = True
    try:
        for index, value in enumerate(face.baseline_values):
            setattr(settings, _prop_name("face", index), float(value))
        for index, value in enumerate(body.baseline_values):
            setattr(settings, _prop_name("body", index), float(value))
    finally:
        _suspend_updates = False


def _contract_text(contract) -> str:
    if not contract:
        return "(not found)"
    return str(contract.get("contractKey") or contract.get("rendererName") or "(unknown)")


def _document_contract(document, domain: str):
    nested = document.get(domain + "Renderer")
    if nested:
        return nested
    renderer_name = str(document.get(domain + "RendererName", ""))
    if not renderer_name:
        return None
    prefix = domain
    return {
        "rendererName": renderer_name,
        "rendererPath": str(document.get(prefix + "RendererPath", "")),
        "meshName": str(document.get(prefix + "MeshName", "")),
        "vertexCount": int(document.get(prefix + "VertexCount", 0)),
        "triangleCount": int(document.get(prefix + "TriangleCount", 0)),
        "boneCount": int(document.get(prefix + "BoneCount", 0)),
        "contractKey": str(document.get(prefix + "ContractKey", "")),
    }


def _update_contract_compatibility(document) -> list[str]:
    mismatches = []
    for domain in ("body", "face"):
        model = _response_models.get(domain)
        contract = _document_contract(document, domain)
        if model is None or not contract:
            _contract_ok[domain] = True
            continue
        actual_name = str(contract.get("rendererName", ""))
        actual_vertices = int(contract.get("vertexCount", -1))
        expected_vertices = len(model.baseline_vertices)
        _contract_ok[domain] = actual_name == model.renderer_name and actual_vertices == expected_vertices
        if not _contract_ok[domain]:
            mismatches.append(
                f"{domain} contract {actual_name}/{actual_vertices}, "
                f"expected {model.renderer_name}/{expected_vertices}"
            )
    return mismatches


def _send(settings, abmx=None):
    command = make_live_command(
        _values(settings, "face"),
        _values(settings, "body"),
        type_bone=int(settings.type_bone),
        bust_softness=float(settings.bust_softness),
        bust_weight=float(settings.bust_weight),
        allow_extended=bool(settings.allow_extended),
    )
    if abmx is not None:
        if not isinstance(abmx, list):
            raise ValueError("abmx must be a list")
        command["applyAbmx"] = True
        command["abmx"] = abmx
        command.update(_flatten_abmx(abmx))
    write_live_command(command_path(settings.game_root), command)
    settings.status = f"Sent {command['commandId']}"


def _vector_components(value, default):
    if isinstance(value, dict):
        return [float(value.get(axis, default[index])) for index, axis in enumerate("xyz")]
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return [float(item) for item in value]
    return list(default)


def _flatten_abmx(modifiers):
    bones = []
    scales = []
    lengths = []
    positions = []
    rotations = []
    for modifier in modifiers:
        if not isinstance(modifier, dict):
            raise ValueError("each ABMX modifier must be an object")
        bones.append(str(modifier.get("bone", "")))
        scales.extend(_vector_components(modifier.get("scale"), (1.0, 1.0, 1.0)))
        lengths.append(float(modifier.get("length", 1.0)))
        positions.extend(_vector_components(modifier.get("position"), (0.0, 0.0, 0.0)))
        rotations.extend(_vector_components(modifier.get("rotation"), (0.0, 0.0, 0.0)))
    return {
        "abmxCount": len(modifiers),
        "abmxBones": bones,
        "abmxScales": scales,
        "abmxLengths": lengths,
        "abmxPositions": positions,
        "abmxRotations": rotations,
    }


def _inflate_flat_abmx(document):
    count = int(document.get("abmxCount", 0))
    bones = document.get("abmxBones", [])
    scales = document.get("abmxScales", [])
    lengths = document.get("abmxLengths", [])
    positions = document.get("abmxPositions", [])
    rotations = document.get("abmxRotations", [])
    if count < 0 or (
        len(bones) != count
        or len(lengths) != count
        or len(scales) != count * 3
        or len(positions) != count * 3
        or len(rotations) != count * 3
    ):
        raise ValueError("flattened ABMX state arrays have inconsistent lengths")
    result = []
    for index in range(count):
        offset = index * 3
        result.append(
            {
                "bone": str(bones[index]),
                "scale": {
                    "x": float(scales[offset]),
                    "y": float(scales[offset + 1]),
                    "z": float(scales[offset + 2]),
                },
                "length": float(lengths[index]),
                "position": {
                    "x": float(positions[offset]),
                    "y": float(positions[offset + 1]),
                    "z": float(positions[offset + 2]),
                },
                "rotation": {
                    "x": float(rotations[offset]),
                    "y": float(rotations[offset + 1]),
                    "z": float(rotations[offset + 2]),
                },
            }
        )
    return result


def _create_mesh_object(name: str, vertices, triangles, color):
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(vertices.tolist(), [], triangles)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.color = color
    obj.show_in_front = False
    return obj


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _artifact_input_file(raw_path, default_path: Path, label: str) -> Path:
    source = Path(raw_path or default_path).expanduser().resolve()
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        source.relative_to(artifacts_root)
    except ValueError as exception:
        raise ValueError(f"{label} must remain under the project artifacts directory") from exception
    if not source.is_file():
        raise FileNotFoundError(f"{label} was not found: {source}")
    return source


def _face_asset_resources(settings, payload):
    contracts_path = _artifact_input_file(
        payload.get("contracts_path"),
        Path(settings.face_uv_contracts_path or DEFAULT_FACE_UV_CONTRACTS),
        "face UV contracts",
    )
    audit_path = _artifact_input_file(
        payload.get("audit_path"),
        Path(settings.face_asset_audit_path or DEFAULT_FACE_ASSET_AUDIT),
        "face asset audit",
    )
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if audit.get("schema") != "kkchara.face-asset-audit.v1":
        raise ValueError("face asset audit has an unsupported schema")
    source_path = Path(payload.get("source_blend") or audit.get("sourceBlend", "")).expanduser().resolve()
    if not source_path.is_file():
        raise FileNotFoundError(f"source face blend was not found: {source_path}")
    source_hash = _sha256_file(source_path)
    if source_hash != PROTECTED_SOURCE_BLEND_SHA256 or source_hash != str(audit.get("sourceSha256", "")):
        raise ValueError("protected source face blend hash does not match the audited model")
    source_object = str(payload.get("source_object", "head"))
    audited_objects = {str(record.get("name")) for record in audit.get("objects", ())}
    if source_object not in audited_objects:
        raise ValueError(f"source object is not present in the face audit: {source_object}")

    contracts = load_face_uv_contracts(contracts_path)
    missing = sorted(set(FACE_MATERIAL_RENDERERS) - set(contracts))
    extra = sorted(set(contracts) - set(FACE_MATERIAL_RENDERERS))
    if missing or extra:
        raise ValueError(f"face UV renderer set differs; missing={missing}, extra={extra}")
    selected, capture_directory = capture_renderer_snapshot(
        settings.game_root,
        contracts,
        capture_directory=payload.get("capture_directory"),
    )
    return {
        "contracts_path": contracts_path,
        "contracts_hash": _sha256_file(contracts_path),
        "contracts": contracts,
        "capture_directory": capture_directory,
        "selected": selected,
        "audit_path": audit_path,
        "source_path": source_path,
        "source_hash": source_hash,
        "source_object": source_object,
    }


def _audit_face_assets(settings, payload):
    allowed = {"contracts_path", "audit_path", "capture_directory", "source_blend", "source_object"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown face asset audit fields: {', '.join(unknown)}")
    resources = _face_asset_resources(settings, payload)
    return {
        "contractsPath": str(resources["contracts_path"]),
        "contractsSha256": resources["contracts_hash"],
        "captureDirectory": str(resources["capture_directory"]),
        "sourceBlend": str(resources["source_path"]),
        "sourceSha256": resources["source_hash"],
        "sourceObject": resources["source_object"],
        "meshes": [
            {
                "name": contract.name,
                "vertexCount": contract.vertex_count,
                "triangleCount": len(contract.triangles),
                "uvCount": len(contract.uv),
                "assetPath": contract.asset_path,
                "captureMesh": str(path),
            }
            for path, _record, contract in resources["selected"]
        ],
    }


def _ensure_scene_collection(name: str):
    collection = bpy.data.collections.get(name)
    if collection is None:
        collection = bpy.data.collections.new(name)
    if collection.name not in {child.name for child in bpy.context.scene.collection.children}:
        bpy.context.scene.collection.children.link(collection)
    return collection


def _clear_collection_objects(collection):
    for obj in tuple(collection.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _target_color(renderer_name: str):
    if renderer_name == "cf_O_face":
        return (0.22, 0.72, 1.0, 0.42)
    if "hitomi" in renderer_name.lower():
        return (0.15, 0.75, 0.35, 0.70)
    if renderer_name == "cf_O_mayuge":
        return (0.65, 0.22, 0.12, 0.75)
    return (0.15, 0.15, 0.15, 0.72)


def _create_face_uv_target(path, record, contract, collection):
    topology = load_obj_topology(path)
    if len(topology.vertices) != contract.vertex_count:
        raise ValueError(f"capture vertices differ from UV contract for {contract.name}")
    if topology.triangles != contract.triangles:
        raise ValueError(f"capture triangle topology differs from UV contract for {contract.name}")
    name = "KKChara_BakeTarget_" + contract.name
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    mesh = bpy.data.meshes.new(name + "_Mesh")
    mesh.from_pydata(unity_to_blender(topology.vertices).tolist(), [], contract.triangles)
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.update()
    uv_layer = mesh.uv_layers.new(name="UVMap")
    loop_uv = np.asarray(
        [contract.uv[loop.vertex_index] for loop in mesh.loops],
        dtype=np.float32,
    )
    uv_layer.data.foreach_set("uv", loop_uv.ravel())
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    color = _target_color(contract.name)
    obj.color = color
    obj.display_type = "WIRE"
    obj.show_in_front = True
    material = bpy.data.materials.get(name + "_Material") or bpy.data.materials.new(name + "_Material")
    material.diffuse_color = color
    mesh.materials.append(material)
    obj["kkchara_role"] = "face_material_bake_target"
    obj["kkchara_renderer"] = contract.name
    obj["kkchara_capture_mesh"] = str(path)
    obj["kkchara_capture_path"] = str(record.get("path", ""))
    obj["kkchara_uv_asset"] = contract.asset_path
    return obj


def _load_face_uv_targets(settings, payload, *, resources=None):
    allowed = {"contracts_path", "audit_path", "capture_directory", "source_blend", "source_object"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown face UV load fields: {', '.join(unknown)}")
    resources = resources or _face_asset_resources(settings, payload)
    collection = _ensure_scene_collection("KKChara_Face_Bake_Targets")
    _clear_collection_objects(collection)
    objects = [
        _create_face_uv_target(path, record, contract, collection)
        for path, record, contract in resources["selected"]
    ]
    _tag_viewports_redraw()
    return {
        "objects": [obj.name for obj in objects],
        "captureDirectory": str(resources["capture_directory"]),
        "contractsPath": str(resources["contracts_path"]),
        "contractsSha256": resources["contracts_hash"],
    }


def _source_material_images(mesh):
    paths = set()
    for material in mesh.materials:
        if material is None or not material.use_nodes or material.node_tree is None:
            continue
        for node in material.node_tree.nodes:
            image = getattr(node, "image", None)
            if image is not None and image.filepath:
                paths.add(str(Path(bpy.path.abspath(image.filepath)).resolve()))
    return sorted(paths)


def _first_material_image(material):
    if material is None or not material.use_nodes or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        image = getattr(node, "image", None)
        if image is not None:
            return image
    return None


def _simple_source_material(name: str, image):
    material_name = name + "_ProjectionMaterial"
    material = bpy.data.materials.get(material_name) or bpy.data.materials.new(material_name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Linear"
    material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    if shader.inputs.get("Alpha") is not None:
        material.node_tree.links.new(texture.outputs["Alpha"], shader.inputs["Alpha"])
    material.node_tree.links.new(shader.outputs["BSDF"], output.inputs["Surface"])
    return material


def _mesh_face_components(obj):
    mesh = obj.data
    vertex_faces = [[] for _vertex in mesh.vertices]
    for polygon in mesh.polygons:
        for vertex_index in polygon.vertices:
            vertex_faces[vertex_index].append(polygon.index)
    remaining = set(range(len(mesh.polygons)))
    result = []
    uv_layer = mesh.uv_layers.get("UVMap")
    while remaining:
        seed = remaining.pop()
        stack = [seed]
        faces = {seed}
        vertices = set()
        while stack:
            polygon_index = stack.pop()
            polygon = mesh.polygons[polygon_index]
            for vertex_index in polygon.vertices:
                vertices.add(vertex_index)
                for neighbor in vertex_faces[vertex_index]:
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        faces.add(neighbor)
                        stack.append(neighbor)
        world_points = np.asarray(
            [obj.matrix_world @ mesh.vertices[index].co for index in vertices],
            dtype=np.float64,
        )
        loop_indices = [
            loop_index
            for polygon_index in faces
            for loop_index in mesh.polygons[polygon_index].loop_indices
        ]
        uv = (
            np.asarray([uv_layer.data[index].uv[:] for index in loop_indices], dtype=np.float64)
            if uv_layer is not None
            else np.empty((0, 2), dtype=np.float64)
        )
        result.append(
            {
                "faces": faces,
                "polygonCount": len(faces),
                "center": ((world_points.min(axis=0) + world_points.max(axis=0)) * 0.5),
                "uvMin": uv.min(axis=0) if len(uv) else None,
                "uvMax": uv.max(axis=0) if len(uv) else None,
            }
        )
    return result


def _filtered_projection_source(source, name: str, face_indices, collection):
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    mesh = source.data.copy()
    mesh.name = name + "_Mesh"
    editable = bmesh.new()
    editable.from_mesh(mesh)
    keep = set(int(index) for index in face_indices)
    remove_faces = [face for face in editable.faces if face.index not in keep]
    bmesh.ops.delete(editable, geom=remove_faces, context="FACES")
    editable.to_mesh(mesh)
    editable.free()
    mesh.update()
    if not mesh.polygons:
        bpy.data.meshes.remove(mesh)
        raise ValueError(f"projection source selection is empty: {name}")
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.matrix_world = source.matrix_world.copy()
    obj["kkchara_role"] = "face_material_projection_source"
    obj["kkchara_source_object"] = source.name
    obj["kkchara_source_faces"] = len(mesh.polygons)
    return obj


def _outward_surface_faces(obj):
    mesh = obj.data
    points = np.asarray([obj.matrix_world @ vertex.co for vertex in mesh.vertices], dtype=np.float64)
    center = (points.min(axis=0) + points.max(axis=0)) * 0.5
    normal_matrix = obj.matrix_world.to_3x3().inverted().transposed()
    keep = set()
    for polygon in mesh.polygons:
        polygon_center = np.asarray(obj.matrix_world @ polygon.center, dtype=np.float64)
        world_normal = np.asarray((normal_matrix @ polygon.normal).normalized(), dtype=np.float64)
        direction = polygon_center - center
        if float(np.dot(world_normal, direction)) > 0.0:
            keep.add(polygon.index)
    if len(keep) < len(mesh.polygons) * 0.5:
        raise ValueError("outward skin filtering removed more than half of the face shell")
    return keep


def _build_projection_sources(source_objects, collection):
    source_by_name = {obj.name: obj for obj in source_objects}
    skin = source_by_name["Hoheto_Source_Skin"]
    eyes = source_by_name["Hoheto_Source_Eyes"]
    skin_components = _mesh_face_components(skin)
    skin_shell = max(skin_components, key=lambda component: component["polygonCount"])
    skin_shell_object = _filtered_projection_source(
        skin,
        "Hoheto_Source_SkinShell",
        skin_shell["faces"],
        collection,
    )
    skin_outer_object = _filtered_projection_source(
        skin_shell_object,
        "Hoheto_Source_SkinOuter",
        _outward_surface_faces(skin_shell_object),
        collection,
    )
    projections = [skin_shell_object, skin_outer_object]

    eye_components = _mesh_face_components(eyes)
    eye_discs = [component for component in eye_components if component["polygonCount"] == 224]
    upper_lines = [component for component in eye_components if component["polygonCount"] == 90]
    lower_lines = [
        component
        for component in eye_components
        if component["polygonCount"] == 30
        and component["uvMax"] is not None
        and float(component["uvMax"][1]) < 0.65
    ]
    if len(eye_discs) != 2 or len(upper_lines) != 2 or len(lower_lines) != 2:
        raise ValueError(
            "source eye component contract changed; expected two 224-face eyes, "
            "two 90-face upper lines, and two low-UV 30-face lower lines"
        )
    left_eye = min(eye_discs, key=lambda component: float(component["center"][0]))
    right_eye = max(eye_discs, key=lambda component: float(component["center"][0]))
    projections.extend(
        (
            _filtered_projection_source(eyes, "Hoheto_Source_Eye_L", left_eye["faces"], collection),
            _filtered_projection_source(eyes, "Hoheto_Source_Eye_R", right_eye["faces"], collection),
            _filtered_projection_source(
                eyes,
                "Hoheto_Source_Eyeline",
                set().union(*(component["faces"] for component in upper_lines)),
                collection,
            ),
            _filtered_projection_source(
                eyes,
                "Hoheto_Source_EyelineLow",
                set().union(*(component["faces"] for component in lower_lines)),
                collection,
            ),
        )
    )
    return projections


def _append_source_face_components(resources, alignment_reference: str):
    reference = bpy.data.objects.get(alignment_reference)
    if reference is None or reference.type != "MESH":
        raise ValueError(f"face alignment reference was not found: {alignment_reference}")
    collection = _ensure_scene_collection("Hoheto_Face_Material_Source")
    _clear_collection_objects(collection)
    with bpy.data.libraries.load(str(resources["source_path"]), link=False) as (data_from, data_to):
        if resources["source_object"] not in data_from.objects:
            raise ValueError(f"source blend does not contain object: {resources['source_object']}")
        data_to.objects = [resources["source_object"]]
    loaded = data_to.objects[0]
    if loaded is None or loaded.type != "MESH":
        raise ValueError("appended source face is not a mesh object")
    collection.objects.link(loaded)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = loaded.evaluated_get(depsgraph)
    base_mesh = bpy.data.meshes.new_from_object(
        evaluated,
        preserve_all_data_layers=True,
        depsgraph=depsgraph,
    )
    source_world = loaded.matrix_world.copy()
    for vertex in base_mesh.vertices:
        vertex.co = source_world @ vertex.co
    bpy.data.objects.remove(loaded, do_unlink=True)
    if len(base_mesh.materials) < 4:
        bpy.data.meshes.remove(base_mesh)
        raise ValueError("source face must retain its four audited material slots")

    component_specs = (
        (0, "Hoheto_Source_Skin"),
        (1, "Hoheto_Source_Eyes"),
        (2, "Hoheto_Source_Mouth"),
        (3, "Hoheto_Source_Expressions"),
    )
    objects = []
    for material_index, name in component_specs:
        source_material = base_mesh.materials[material_index]
        source_image = _first_material_image(source_material)
        if source_image is None:
            bpy.data.meshes.remove(base_mesh)
            raise ValueError(f"source material slot {material_index} has no image texture")
        component_mesh = base_mesh.copy()
        component_mesh.name = name + "_Mesh"
        editable = bmesh.new()
        editable.from_mesh(component_mesh)
        remove_faces = [face for face in editable.faces if face.material_index != material_index]
        bmesh.ops.delete(editable, geom=remove_faces, context="FACES")
        editable.to_mesh(component_mesh)
        editable.free()
        component_mesh.update()
        if not component_mesh.polygons:
            bpy.data.meshes.remove(component_mesh)
            raise ValueError(f"source material slot {material_index} produced an empty component")
        component_mesh.materials.clear()
        component_mesh.materials.append(_simple_source_material(name, source_image))
        for polygon in component_mesh.polygons:
            polygon.material_index = 0
        obj = bpy.data.objects.new(name, component_mesh)
        collection.objects.link(obj)
        obj.matrix_world = reference.matrix_world.copy()
        obj["kkchara_role"] = "face_material_source"
        obj["kkchara_source_blend"] = str(resources["source_path"])
        obj["kkchara_source_sha256"] = resources["source_hash"]
        obj["kkchara_material_slot"] = material_index
        objects.append(obj)
    projection_objects = _build_projection_sources(objects, collection)
    images = _source_material_images(base_mesh)
    bpy.data.meshes.remove(base_mesh)
    return objects, projection_objects, images


def _afu_headmod_material_profile(payload):
    allowed = {
        "source_blend",
        "head_blend",
        "workbench_blend",
        "workbench_report",
        "eye_target_report",
        "output_directory",
        "append_workbench",
        "overwrite",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown Afu Head Mod material fields: {', '.join(unknown)}")

    source_blend = _artifact_input_file(
        payload.get("source_blend"), DEFAULT_AFU_SOURCE_BLEND, "Afu source blend"
    )
    head_blend = _artifact_input_file(
        payload.get("head_blend"), DEFAULT_AFU_HEADMOD_BLEND, "accepted Afu Head Mod blend"
    )
    workbench_blend = _artifact_input_file(
        payload.get("workbench_blend"), DEFAULT_AFU_EYE_WORKBENCH_BLEND, "Afu eye workbench blend"
    )
    workbench_report_path = _artifact_input_file(
        payload.get("workbench_report"),
        DEFAULT_AFU_EYE_WORKBENCH_REPORT,
        "Afu eye workbench report",
    )
    eye_target_report_path = _artifact_input_file(
        payload.get("eye_target_report"),
        DEFAULT_AFU_EYE_TARGET_REPORT,
        "Afu visible eye target report",
    )
    if _sha256_file(source_blend) != PROTECTED_AFU_SOURCE_BLEND_SHA256:
        raise ValueError("Afu source blend differs from the audited read-only source")
    if _sha256_file(head_blend) != PROTECTED_AFU_HEADMOD_BLEND_SHA256:
        raise ValueError("accepted Afu Head Mod blend hash changed")
    if _sha256_file(eye_target_report_path) != PROTECTED_AFU_EYE_TARGET_REPORT_SHA256:
        raise ValueError("Afu visible eye target report hash changed")

    workbench_report = json.loads(workbench_report_path.read_text(encoding="utf-8"))
    if workbench_report.get("schema") != "kkchara.afu-eye-blender-workbench.v1":
        raise ValueError("Afu eye workbench report has an unsupported schema")
    if workbench_report.get("frozenHeadUnchanged") is not True:
        raise ValueError("Afu eye workbench does not prove that the accepted head remained frozen")
    if str(workbench_report.get("frozenHeadObject")) != "Afu_HeadMod_Residual_v3":
        raise ValueError("Afu eye workbench references an unexpected frozen head object")

    eye_target = json.loads(eye_target_report_path.read_text(encoding="utf-8"))
    if eye_target.get("schema") != "kkchara.afu-eye-target-workbench.v1":
        raise ValueError("Afu visible eye target report has an unsupported schema")
    if int(eye_target.get("headId", -1)) != AFU_HEADMOD_HEAD_ID:
        raise ValueError("Afu visible eye target does not use Head ID 931000")
    frozen_blend = eye_target.get("frozenHead", {}).get("blend", {})
    if str(frozen_blend.get("sha256", "")) != PROTECTED_AFU_HEADMOD_BLEND_SHA256:
        raise ValueError("Afu visible eye target references a different Head Mod")
    required_renderers = set(eye_target.get("capture", {}).get("requiredRenderers", ()))
    expected_renderers = {
        "cf_O_face",
        "cf_O_eyeline",
        "cf_O_eyeline_low",
        "cf_Ohitomi_L",
        "cf_Ohitomi_R",
        "cf_Ohitomi_L02",
        "cf_Ohitomi_R02",
    }
    if not expected_renderers.issubset(required_renderers):
        raise ValueError("Afu visible eye target lacks the native eye renderer chain")

    reference_images = {}
    for key, raw_path in eye_target.get("artifacts", {}).items():
        path = Path(str(raw_path)).expanduser().resolve()
        try:
            path.relative_to(PROJECT_ARTIFACTS_ROOT.resolve())
        except ValueError as exception:
            raise ValueError(f"Afu reference image leaves the artifacts directory: {key}") from exception
        if not path.is_file() or path.suffix.lower() != ".png":
            raise FileNotFoundError(f"Afu reference image was not found: {path}")
        reference_images[key] = {
            "path": str(path),
            "sha256": _sha256_file(path),
            "bytes": path.stat().st_size,
        }

    return {
        "schema": "kkchara.afu-headmod-material-profile.v1",
        "stage": "step-7-independent-material-details",
        "headId": AFU_HEADMOD_HEAD_ID,
        "geometryLock": {
            "vertexCount": AFU_HEADMOD_VERTEX_COUNT,
            "triangleCount": AFU_HEADMOD_TRIANGLE_COUNT,
            "expressionCount": AFU_HEADMOD_EXPRESSION_COUNT,
            "headBlend": str(head_blend),
            "headBlendSha256": PROTECTED_AFU_HEADMOD_BLEND_SHA256,
            "acceptedHeadScale": AFU_HEADMOD_ACCEPTED_EYE_LAYOUT["head_size"],
            "hair": "accepted Afu hair v8 placement; do not move",
            "policy": "read-only: no vertex, shape-key, head-scale, crown, profile, or hair writes",
        },
        "visibleEyeLayout": {
            "authority": "final composited Afu pixels, not source carrier geometry",
            "acceptedMakerValues": dict(AFU_HEADMOD_ACCEPTED_EYE_LAYOUT),
            "objective": ["eye_spacing", "eye_center_y", "eye_width", "eye_height"],
            "stopCondition": (
                "accept the closest visual layout when stable Maker controls saturate; "
                "do not reopen Head Mod geometry for lid-curve residuals"
            ),
        },
        "materialLayers": [
            {"name": name, "renderer": renderer, "policy": policy}
            for name, renderer, policy in AFU_HEADMOD_MATERIAL_LAYERS
        ],
        "prohibited": [
            "full-face KSOX FaceOver",
            "opaque source-face replacement",
            "eye carrier geometry projection",
            "head or hair geometry refit",
        ],
        "source": {
            "blend": str(source_blend),
            "sha256": PROTECTED_AFU_SOURCE_BLEND_SHA256,
            "policy": "read-only",
        },
        "workbench": {
            "blend": str(workbench_blend),
            "report": str(workbench_report_path),
            "reportSha256": _sha256_file(workbench_report_path),
            "collections": ["42_AFU_HEADMOD_RESIDUAL_V3", "43_AFU_EYE_TARGET_WORKBENCH"],
            "frozenHeadObject": "Afu_HeadMod_Residual_v3",
            "frozenHeadUnchanged": True,
        },
        "eyeTargetReport": str(eye_target_report_path),
        "referenceImages": reference_images,
    }


def _append_afu_headmod_material_workbench(profile):
    collection_names = [str(name) for name in profile["workbench"]["collections"]]
    missing = [name for name in collection_names if bpy.data.collections.get(name) is None]
    appended = bool(missing)
    if missing:
        workbench_path = Path(profile["workbench"]["blend"])
        with bpy.data.libraries.load(str(workbench_path), link=False) as (data_from, data_to):
            absent = [name for name in missing if name not in data_from.collections]
            if absent:
                raise ValueError(f"Afu workbench collections are missing: {', '.join(absent)}")
            data_to.collections = missing
        if any(collection is None for collection in data_to.collections):
            raise RuntimeError("failed to append the complete Afu Head Mod material workbench")
    collections = [bpy.data.collections[name] for name in collection_names]
    scene_children = {child.name for child in bpy.context.scene.collection.children}
    for collection in collections:
        if collection.name not in scene_children:
            bpy.context.scene.collection.children.link(collection)
        collection["kkchara_role"] = "afu_headmod_step7_reference"
        collection["kkchara_head_id"] = AFU_HEADMOD_HEAD_ID
        collection["kkchara_geometry_locked"] = True

    head_name = str(profile["workbench"]["frozenHeadObject"])
    head = bpy.data.objects.get(head_name)
    if head is None or head.type != "MESH":
        raise ValueError(f"frozen Afu Head Mod object was not appended: {head_name}")
    head.data.calc_loop_triangles()
    expression_count = len(head.data.shape_keys.key_blocks) - 1 if head.data.shape_keys else 0
    if len(head.data.vertices) != AFU_HEADMOD_VERTEX_COUNT:
        raise ValueError("frozen Afu Head Mod vertex count changed")
    if len(head.data.loop_triangles) != AFU_HEADMOD_TRIANGLE_COUNT:
        raise ValueError("frozen Afu Head Mod triangle count changed")
    if expression_count != AFU_HEADMOD_EXPRESSION_COUNT:
        raise ValueError("frozen Afu Head Mod expression count changed")
    head["kkchara_geometry_locked"] = True
    head["kkchara_head_id"] = AFU_HEADMOD_HEAD_ID
    head.lock_location = (True, True, True)
    head.lock_rotation = (True, True, True)
    head.lock_scale = (True, True, True)

    marker = bpy.data.objects.get("Afu_HeadMod_Step7_Lock")
    if marker is None:
        marker = bpy.data.objects.new("Afu_HeadMod_Step7_Lock", None)
        collections[-1].objects.link(marker)
    marker.empty_display_type = "PLAIN_AXES"
    marker.empty_display_size = 0.01
    marker["kkchara_role"] = "immutable_headmod_material_contract"
    marker["kkchara_profile"] = json.dumps(profile, ensure_ascii=False, sort_keys=True)
    marker["kkchara_no_geometry_writes"] = True
    return collections, marker, head, appended


def _prepare_afu_headmod_material_workspace(settings, payload):
    profile = _afu_headmod_material_profile(payload)
    raw_output = payload.get("output_directory") or settings.afu_headmod_material_output_path
    output_directory = Path(str(raw_output or DEFAULT_AFU_HEADMOD_MATERIAL_OUTPUT)).expanduser().resolve()
    try:
        output_directory.relative_to(PROJECT_ARTIFACTS_ROOT.resolve())
    except ValueError as exception:
        raise ValueError("Afu material output must remain under project artifacts") from exception
    output_directory.mkdir(parents=True, exist_ok=True)
    report_path = output_directory / "Afu_headmod_step7_profile.json"
    document = json.dumps(profile, ensure_ascii=False, indent=2) + "\n"
    if report_path.exists() and report_path.read_text(encoding="utf-8") != document:
        if not bool(payload.get("overwrite", False)):
            raise FileExistsError(f"Afu Head Mod material profile already differs: {report_path}")
    report_path.write_text(document, encoding="utf-8")

    collections = []
    marker = head = None
    appended = False
    if bool(payload.get("append_workbench", True)):
        collections, marker, head, appended = _append_afu_headmod_material_workbench(profile)
    settings.afu_headmod_eye_workbench_path = profile["workbench"]["blend"]
    settings.afu_headmod_material_output_path = str(output_directory)
    bpy.context.scene["kkchara_afu_headmod_material_profile"] = str(report_path)
    bpy.context.scene["kkchara_afu_headmod_geometry_locked"] = True
    _tag_viewports_redraw()
    return {
        **profile,
        "profilePath": str(report_path),
        "profileSha256": _sha256_file(report_path),
        "collections": [collection.name for collection in collections],
        "marker": marker.name if marker is not None else None,
        "frozenHeadObject": head.name if head is not None else None,
        "appended": appended,
    }


def _prepare_face_material_workspace(settings, payload):
    allowed = {
        "contracts_path",
        "audit_path",
        "capture_directory",
        "source_blend",
        "source_object",
        "alignment_reference",
        "focus",
        "distance_scale",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown face material workspace fields: {', '.join(unknown)}")
    resource_payload = {key: value for key, value in payload.items() if key in {
        "contracts_path", "audit_path", "capture_directory", "source_blend", "source_object"
    }}
    resources = _face_asset_resources(settings, resource_payload)
    targets = _load_face_uv_targets(settings, resource_payload, resources=resources)
    alignment_reference = str(payload.get("alignment_reference", settings.target_face_object))
    source_objects, projection_objects, images = _append_source_face_components(
        resources,
        alignment_reference,
    )
    visible_names = (
        targets["objects"]
        + [obj.name for obj in source_objects]
        + [obj.name for obj in projection_objects]
        + [alignment_reference]
    )
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH" and (
            obj.name.startswith("KKChara_") or obj.name.startswith("Hoheto_Target_")
        ):
            visible = obj.name in visible_names
            obj.hide_set(not visible)
            obj.hide_viewport = not visible
            obj.hide_render = not visible
            obj.select_set(False)
    for name in visible_names:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.hide_set(False)
            obj.hide_viewport = False
            obj.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[alignment_reference]
    distance_scale = float(payload.get("distance_scale", 2.8))
    if not math.isfinite(distance_scale) or not 0.5 <= distance_scale <= 10.0:
        raise ValueError("distance_scale must stay inside 0.5..10")
    focus = _focus_workspace_objects(visible_names, distance_scale) if bool(payload.get("focus", True)) else None
    settings.face_uv_contracts_path = str(resources["contracts_path"])
    settings.face_asset_audit_path = str(resources["audit_path"])
    _tag_viewports_redraw()
    return {
        **targets,
        "sourceObjects": [obj.name for obj in source_objects],
        "projectionObjects": [obj.name for obj in projection_objects],
        "sourceImages": images,
        "sourceBlend": str(resources["source_path"]),
        "sourceSha256": resources["source_hash"],
        "alignmentReference": alignment_reference,
        "focus": focus,
    }


def _bake_target_material(target, image, *, connect=True):
    name = target.name + "_BakedMaterial"
    material = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    image_node = nodes.get("KKChara Baked Face Asset")
    if image_node is None:
        image_node = nodes.new("ShaderNodeTexImage")
        image_node.name = "KKChara Baked Face Asset"
        image_node.label = "KKChara Baked Face Asset"
    image_node.image = image
    nodes.active = image_node
    bsdf = nodes.get("Principled BSDF")
    if bsdf is not None and connect:
        for socket_name in ("Base Color", "Alpha"):
            socket = bsdf.inputs.get(socket_name)
            if socket is not None:
                for link in tuple(socket.links):
                    material.node_tree.links.remove(link)
        if bsdf.inputs.get("Base Color") is not None:
            material.node_tree.links.new(image_node.outputs["Color"], bsdf.inputs["Base Color"])
        if bsdf.inputs.get("Alpha") is not None:
            material.node_tree.links.new(image_node.outputs["Alpha"], bsdf.inputs["Alpha"])
    target.data.materials.clear()
    target.data.materials.append(material)
    return material, image_node


def _projection_bake_target(target, source):
    name = "KKChara_Projection_" + str(target.get("kkchara_renderer", target.name))
    old = bpy.data.objects.get(name)
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    projection = target.copy()
    projection.data = target.data.copy()
    projection.name = name
    bpy.context.scene.collection.objects.link(projection)
    projection.hide_set(False)
    projection.hide_viewport = False
    projection.hide_render = False
    modifier = projection.modifiers.new(name="Nearest source surface", type="SHRINKWRAP")
    modifier.target = source
    modifier.wrap_method = "NEAREST_SURFACEPOINT"
    modifier.wrap_mode = "ON_SURFACE"
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = projection.evaluated_get(depsgraph)
    projected_mesh = bpy.data.meshes.new_from_object(
        evaluated,
        preserve_all_data_layers=True,
        depsgraph=depsgraph,
    )
    original_mesh = projection.data
    projection.modifiers.clear()
    projection.data = projected_mesh
    bpy.data.meshes.remove(original_mesh)
    if projection.data.uv_layers.get("UVMap") is None:
        bpy.data.objects.remove(projection, do_unlink=True)
        raise ValueError(f"nearest-surface projection lost UVMap for {target.name}")
    return projection


def _postprocess_baked_face_asset(image, renderer_name: str):
    pixels = np.asarray(image.pixels[:], dtype=np.float32).reshape(-1, 4)
    mask = pixels[:, 3] > 1e-4
    mode = "projected_color"
    representative = None
    details = {}
    if renderer_name == "cf_O_face":
        width, height = (int(value) for value in image.size)
        grid = pixels.reshape(height, width, 4)
        visible = grid[:, :, 3] > 1e-4
        luminance = grid[:, :, :3] @ np.asarray((0.2126, 0.7152, 0.0722), dtype=np.float32)
        bad = visible & (luminance < 0.78)
        original_bad = int(np.count_nonzero(bad))
        reference = visible & (luminance >= 0.80) & (luminance <= 0.92)
        if not np.any(reference):
            reference = visible & ~bad
        fallback = np.median(grid[:, :, :3][reference], axis=0)
        grid[:, :, :3][bad] = fallback
        pixels = grid.reshape(-1, 4)
        representative = fallback.tolist()
        mode = "skin_outlier_neutralize"
        details = {
            "luminanceThreshold": 0.78,
            "replacedPixels": original_bad,
            "replacedFractionOfVisible": float(original_bad / max(int(np.count_nonzero(visible)), 1)),
        }
    elif renderer_name in {"cf_O_mayuge", "cf_O_eyeline", "cf_O_eyeline_low"}:
        candidates = mask & (np.max(np.abs(pixels[:, :3]), axis=1) > 1e-4)
        colors = pixels[candidates, :3]
        luminance = colors @ np.asarray((0.2126, 0.7152, 0.0722), dtype=np.float32)
        nonblack = luminance > 0.01
        if np.any(nonblack):
            colors = colors[nonblack]
            luminance = luminance[nonblack]
        cutoff = float(np.percentile(luminance, 30.0))
        representative_array = np.median(colors[luminance <= cutoff], axis=0)
        pixels[mask, :3] = representative_array
        representative = representative_array.tolist()
        mode = "source_dark_solid"
    elif renderer_name in {"cf_Ohitomi_L", "cf_Ohitomi_R"}:
        colors = pixels[mask, :3]
        luminance = colors @ np.asarray((0.2126, 0.7152, 0.0722), dtype=np.float32)
        cutoff = float(np.percentile(luminance, 75.0))
        representative_array = np.median(colors[luminance >= cutoff], axis=0)
        pixels[mask, :3] = representative_array
        representative = representative_array.tolist()
        mode = "source_bright_sclera"
    if mode != "projected_color":
        image.pixels.foreach_set(pixels.ravel())
        image.update()
    return {"mode": mode, "representativeColor": representative, **details}


def _build_face_material_residuals(payload):
    allowed = {"output_directory", "assets", "overwrite"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown face residual fields: {', '.join(unknown)}")
    raw_output = payload.get("output_directory")
    if not raw_output:
        raise ValueError("build_face_material_residuals requires output_directory")
    output_directory = Path(str(raw_output)).expanduser().resolve()
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        output_directory.relative_to(artifacts_root)
    except ValueError as exception:
        raise ValueError("face residual output must remain under project artifacts") from exception

    assets = payload.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError("face residual assets must be a non-empty array")
    allowed_asset = {"name", "source", "tint", "alpha_scale", "luminance_max"}
    planned = []
    names = set()
    for raw_asset in assets:
        if not isinstance(raw_asset, dict):
            raise ValueError("each face residual asset must be an object")
        unknown_asset = sorted(set(raw_asset) - allowed_asset)
        if unknown_asset:
            raise ValueError(f"unknown face residual asset fields: {', '.join(unknown_asset)}")
        name = raw_asset.get("name")
        safe = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
        if not isinstance(name, str) or not name or any(character not in safe for character in name):
            raise ValueError("face residual asset name may contain only letters, digits, dash, and underscore")
        if name in names:
            raise ValueError(f"duplicate face residual asset name: {name}")
        names.add(name)
        source = Path(str(raw_asset.get("source", ""))).expanduser().resolve()
        try:
            source.relative_to(artifacts_root)
        except ValueError as exception:
            raise ValueError("face residual source must remain under project artifacts") from exception
        if not source.is_file() or source.suffix.lower() != ".png":
            raise ValueError(f"face residual source is not a PNG file: {source}")
        tint = raw_asset.get("tint", [1.0, 1.0, 1.0, 1.0])
        if not isinstance(tint, list) or len(tint) != 4:
            raise ValueError(f"face residual tint for {name} must contain four RGBA values")
        tint = [float(value) for value in tint]
        if any(not math.isfinite(value) or not 0.0 <= value <= 1.0 for value in tint):
            raise ValueError(f"face residual tint for {name} must stay inside 0..1")
        alpha_scale = float(raw_asset.get("alpha_scale", 1.0))
        if not math.isfinite(alpha_scale) or not 0.0 <= alpha_scale <= 1.0:
            raise ValueError(f"face residual alpha_scale for {name} must stay inside 0..1")
        raw_luminance_max = raw_asset.get("luminance_max")
        luminance_max = None if raw_luminance_max is None else float(raw_luminance_max)
        if luminance_max is not None and (
            not math.isfinite(luminance_max) or not 0.0 <= luminance_max <= 1.0
        ):
            raise ValueError(f"face residual luminance_max for {name} must stay inside 0..1")
        destination = output_directory / f"{name}.png"
        if destination.exists() and not bool(payload.get("overwrite", False)):
            raise FileExistsError(f"face residual output already exists: {destination}")
        planned.append((name, source, destination, tint, alpha_scale, luminance_max))

    output_directory.mkdir(parents=True, exist_ok=True)
    results = []
    for name, source, destination, tint, alpha_scale, luminance_max in planned:
        source_image = bpy.data.images.load(str(source), check_existing=False)
        output_image = None
        try:
            width, height = (int(value) for value in source_image.size)
            pixels = np.asarray(source_image.pixels[:], dtype=np.float32).reshape(height, width, 4)
            output_pixels = np.empty_like(pixels)
            output_pixels[:, :, :3] = np.asarray(tint[:3], dtype=np.float32)
            output_pixels[:, :, 3] = np.clip(pixels[:, :, 3] * alpha_scale * tint[3], 0.0, 1.0)
            if luminance_max is not None:
                luminance = pixels[:, :, :3] @ np.asarray((0.2126, 0.7152, 0.0722), dtype=np.float32)
                output_pixels[:, :, 3][luminance > luminance_max] = 0.0
            output_image = bpy.data.images.new(
                "KKChara_FaceResidual_" + name,
                width=width,
                height=height,
                alpha=True,
                float_buffer=False,
            )
            output_image.colorspace_settings.name = "sRGB"
            output_image.pixels.foreach_set(output_pixels.ravel())
            output_image.file_format = "PNG"
            output_image.filepath_raw = str(destination)
            output_image.save()
            alpha = output_pixels[:, :, 3]
            visible = alpha > (1.0 / 255.0)
            if np.any(visible):
                rows, columns = np.nonzero(visible)
                bbox = [int(columns.min()), int(rows.min()), int(columns.max()), int(rows.max())]
            else:
                bbox = None
            results.append(
                {
                    "name": name,
                    "source": str(source),
                    "sourceSha256": _sha256_file(source),
                    "output": str(destination),
                    "sha256": _sha256_file(destination),
                    "width": width,
                    "height": height,
                    "tint": tint,
                    "alphaScale": alpha_scale,
                    "luminanceMax": luminance_max,
                    "alphaCoverage": float(np.count_nonzero(visible) / alpha.size),
                    "alphaMean": float(np.mean(alpha)),
                    "alphaBbox": bbox,
                }
            )
        finally:
            if output_image is not None:
                bpy.data.images.remove(output_image)
            bpy.data.images.remove(source_image)
    return {
        "schema": "kkchara.face-material-residual-build.v1",
        "outputDirectory": str(output_directory),
        "assets": results,
    }


def _bake_face_assets(settings, payload):
    allowed = {
        "output_directory",
        "targets",
        "resolution",
        "margin",
        "samples",
        "max_ray_distance",
        "cage_extrusion",
        "overwrite",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown face bake fields: {', '.join(unknown)}")
    raw_output = payload.get("output_directory")
    if not raw_output:
        raise ValueError("bake_face_assets requires output_directory")
    output_directory = Path(str(raw_output)).expanduser().resolve()
    artifacts_root = PROJECT_ARTIFACTS_ROOT.resolve()
    try:
        output_directory.relative_to(artifacts_root)
    except ValueError as exception:
        raise ValueError("face bake output must remain under project artifacts") from exception
    requested = payload.get("targets") or list(FACE_MATERIAL_RENDERERS)
    if not isinstance(requested, list) or not requested:
        raise ValueError("face bake targets must be a non-empty array")
    if len(set(requested)) != len(requested) or any(name not in FACE_MATERIAL_RENDERERS for name in requested):
        raise ValueError("face bake targets contain an unknown or duplicate renderer")
    resolution = int(payload.get("resolution", 1024))
    margin = int(payload.get("margin", 8))
    samples = int(payload.get("samples", 16))
    max_ray_distance = float(payload.get("max_ray_distance", 0.06))
    cage_extrusion = float(payload.get("cage_extrusion", 0.002))
    if not 64 <= resolution <= 4096:
        raise ValueError("face bake resolution must stay inside 64..4096")
    if not 0 <= margin <= 64:
        raise ValueError("face bake margin must stay inside 0..64")
    if not 1 <= samples <= 128:
        raise ValueError("face bake samples must stay inside 1..128")
    if not math.isfinite(max_ray_distance) or not 0.001 <= max_ray_distance <= 0.2:
        raise ValueError("max_ray_distance must stay inside 0.001..0.2")
    if not math.isfinite(cage_extrusion) or not 0.0 <= cage_extrusion <= 0.05:
        raise ValueError("cage_extrusion must stay inside 0..0.05")

    source_by_renderer = {
        "cf_O_face": "Hoheto_Source_SkinOuter",
        "cf_O_mayuge": "Hoheto_Source_Eyeline",
        "cf_O_eyeline": "Hoheto_Source_Eyeline",
        "cf_O_eyeline_low": "Hoheto_Source_EyelineLow",
        "cf_Ohitomi_L": "Hoheto_Source_Eye_L",
        "cf_Ohitomi_R": "Hoheto_Source_Eye_R",
        "cf_Ohitomi_L02": "Hoheto_Source_Eye_L",
        "cf_Ohitomi_R02": "Hoheto_Source_Eye_R",
        "cf_O_noseline": "Hoheto_Source_SkinOuter",
    }
    jobs = []
    for renderer_name in requested:
        target = bpy.data.objects.get("KKChara_BakeTarget_" + renderer_name)
        source = bpy.data.objects.get(source_by_renderer[renderer_name])
        if target is None or target.type != "MESH":
            raise ValueError(f"face bake target is missing: {renderer_name}")
        if source is None or source.type != "MESH":
            raise ValueError(f"face bake source is missing: {source_by_renderer[renderer_name]}")
        if target.data.uv_layers.get("UVMap") is None:
            raise ValueError(f"face bake target has no UVMap: {renderer_name}")
        destination = output_directory / ("hoheto_" + renderer_name + ".png")
        if destination.exists() and not bool(payload.get("overwrite", False)):
            raise FileExistsError(f"face bake output already exists: {destination}")
        jobs.append((renderer_name, source, target, destination))

    output_directory.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    original_engine = scene.render.engine
    original_samples = int(scene.cycles.samples)
    results = []
    try:
        scene.render.engine = "CYCLES"
        scene.cycles.samples = samples
        for renderer_name, source, target, destination in jobs:
            image_name = "KKChara_Bake_" + renderer_name
            old_image = bpy.data.images.get(image_name)
            if old_image is not None:
                bpy.data.images.remove(old_image)
            image = bpy.data.images.new(
                image_name,
                width=resolution,
                height=resolution,
                alpha=True,
                float_buffer=False,
            )
            image.generated_color = (0.0, 0.0, 0.0, 0.0)
            image.colorspace_settings.name = "sRGB"
            image.file_format = "PNG"
            image.filepath_raw = str(destination)
            projection = _projection_bake_target(target, source)
            projection_mesh = projection.data
            try:
                _material, image_node = _bake_target_material(projection, image, connect=False)
                projection.data.uv_layers.active = projection.data.uv_layers["UVMap"]
                bpy.ops.object.select_all(action="DESELECT")
                source.hide_render = False
                projection.hide_render = False
                source.select_set(True)
                projection.select_set(True)
                bpy.context.view_layer.objects.active = projection
                image_node.select = True
                bpy.ops.object.bake(
                    type="DIFFUSE",
                    pass_filter={"COLOR"},
                    use_selected_to_active=True,
                    use_clear=True,
                    margin=margin,
                    cage_extrusion=cage_extrusion,
                    max_ray_distance=max_ray_distance,
                )
            finally:
                bpy.data.objects.remove(projection, do_unlink=True)
                if projection_mesh.users == 0:
                    bpy.data.meshes.remove(projection_mesh)
            postprocess = _postprocess_baked_face_asset(image, renderer_name)
            pixels = np.asarray(image.pixels[:], dtype=np.float32).reshape(-1, 4)
            alpha_coverage = float(np.mean(pixels[:, 3] > 1e-4))
            color_coverage = float(np.mean(np.max(np.abs(pixels[:, :3]), axis=1) > 1e-4))
            if alpha_coverage <= 0.0 and color_coverage <= 0.0:
                raise RuntimeError(f"face bake produced an empty image: {renderer_name}")
            image.save()
            _bake_target_material(target, image, connect=True)
            target.display_type = "TEXTURED"
            target.show_in_front = False
            results.append(
                {
                    "renderer": renderer_name,
                    "sourceObject": source.name,
                    "targetObject": target.name,
                    "path": str(destination),
                    "sha256": _sha256_file(destination),
                    "bytes": destination.stat().st_size,
                    "resolution": resolution,
                    "alphaCoverage": alpha_coverage,
                    "colorCoverage": color_coverage,
                    "postProcess": postprocess,
                }
            )
    finally:
        scene.render.engine = original_engine
        scene.cycles.samples = original_samples
        bpy.ops.object.select_all(action="DESELECT")
    return {
        "outputDirectory": str(output_directory),
        "resolution": resolution,
        "margin": margin,
        "samples": samples,
        "maxRayDistance": max_ray_distance,
        "cageExtrusion": cage_extrusion,
        "assets": results,
    }


def _response_directory(settings) -> Path:
    configured = (
        Path(settings.response_directory).expanduser().resolve()
        if settings.response_directory
        else newest_response_directory(settings.game_root)
    )
    live_state = state_path(settings.game_root)
    if not live_state.is_file():
        return configured
    document = load_live_state(live_state)
    body_contract = _document_contract(document, "body")
    face_contract = _document_contract(document, "face")
    if not body_contract or not face_contract:
        return configured
    matching_arguments = {
        "body_renderer_name": str(body_contract["rendererName"]),
        "body_vertex_count": int(body_contract["vertexCount"]),
        "face_renderer_name": str(face_contract["rendererName"]),
        "face_vertex_count": int(face_contract["vertexCount"]),
    }
    if response_directory_matches(configured, **matching_arguments):
        return configured
    return newest_compatible_response_directory(
        settings.game_root,
        **matching_arguments,
    )


def _load_response_resources(settings, *, recreate_objects: bool) -> Path:
    global _loaded_response_directory
    response_directory = _response_directory(settings)
    body = ResponseModel.load(response_directory / "body-response.json")
    face = ResponseModel.load(response_directory / "face-response.json")
    body_obj, _ = find_capture_mesh(
        settings.game_root,
        body.renderer_name,
        len(body.baseline_vertices),
    )
    face_obj, _ = find_capture_mesh(
        settings.game_root,
        face.renderer_name,
        len(face.baseline_vertices),
    )
    body_topology = load_obj_topology(body_obj)
    face_topology = load_obj_topology(face_obj)
    if len(body_topology.vertices) != len(body.baseline_vertices):
        raise ValueError("body topology and response vertex counts differ")
    if len(face_topology.vertices) != len(face.baseline_vertices):
        raise ValueError("face topology and response vertex counts differ")

    _response_models.clear()
    _response_models.update({"body": body, "face": face})
    _contract_ok.update({"body": True, "face": True})
    for domain, model in (("body", body), ("face", face)):
        anchor = _capture_anchors.get(domain)
        if anchor is not None and len(anchor["vertices"]) != len(model.baseline_vertices):
            _capture_anchors.pop(domain, None)
    body_face_path = response_directory / "body-face-response.json"
    if body_face_path.is_file():
        body_face = ResponseModel.load(body_face_path)
        if len(body_face.baseline_vertices) == len(face.baseline_vertices):
            _response_models["body_face"] = body_face
    _topologies.clear()
    _topologies.update({"body": body_topology, "face": face_topology})

    previews = (
        (
            "KKChara_BodyPreview",
            body,
            body_topology,
            (1.0, 0.32, 0.22, 0.55),
        ),
        (
            "KKChara_FacePreview",
            face,
            face_topology,
            (1.0, 0.52, 0.32, 0.55),
        ),
    )
    for name, model, topology, color in previews:
        existing = bpy.data.objects.get(name)
        incompatible = (
            existing is None
            or existing.type != "MESH"
            or len(existing.data.vertices) != len(model.baseline_vertices)
        )
        if recreate_objects or incompatible:
            _create_mesh_object(
                name,
                unity_to_blender(model.baseline_vertices),
                topology.triangles,
                color,
            )

    settings.response_directory = str(response_directory)
    _loaded_response_directory = str(response_directory)
    return response_directory


def _ensure_response_resources(settings):
    expected = str(_response_directory(settings))
    if (
        "body" not in _response_models
        or "face" not in _response_models
        or _loaded_response_directory != expected
    ):
        _load_response_resources(settings, recreate_objects=False)


def _update_mesh(name: str, vertices):
    obj = bpy.data.objects.get(name)
    if obj is None or len(obj.data.vertices) != len(vertices):
        return False
    converted = unity_to_blender(vertices)
    obj.data.vertices.foreach_set("co", converted.ravel())
    obj.data.update()
    try:
        obj.update_tag(refresh={"DATA"})
    except TypeError:
        obj.update_tag()
    return True


def _update_preview(settings, domains=None):
    requested = {"body", "face"} if domains is None else set(domains)
    updated = False
    if "body" in requested and "body" in _response_models and _contract_ok["body"]:
        body_model = _response_models["body"]
        body_anchor = _capture_anchors.get("body")
        if body_anchor is None:
            body_vertices = body_model.predict(_values(settings, "body"))
        else:
            body_vertices = body_anchor["vertices"] + body_model.displacement(
                _values(settings, "body"),
                body_anchor["body"],
            )
        updated = _update_mesh("KKChara_BodyPreview", body_vertices) or updated
    update_face = "face" in requested or (
        "body" in requested and "body_face" in _response_models
    )
    if update_face and "face" in _response_models and _contract_ok["face"]:
        face_model = _response_models["face"]
        face_anchor = _capture_anchors.get("face")
        body_face = _response_models.get("body_face")
        if face_anchor is None:
            vertices = face_model.predict(_values(settings, "face"))
            if body_face is not None and _contract_ok["body"]:
                vertices = vertices + (
                    body_face.predict(_values(settings, "body")) - body_face.baseline_vertices
                )
        else:
            vertices = face_anchor["vertices"] + face_model.displacement(
                _values(settings, "face"),
                face_anchor["face"],
            )
            if body_face is not None and _contract_ok["body"]:
                vertices = vertices + body_face.displacement(
                    _values(settings, "body"),
                    face_anchor["body"],
                )
        updated = _update_mesh("KKChara_FacePreview", vertices) or updated
    _apply_preview_visibility(settings)
    if updated:
        try:
            bpy.context.view_layer.update()
        except AttributeError:
            pass
    _tag_viewports_redraw()


def _latest_capture_directory(game_root: str | Path) -> Path | None:
    root = Path(game_root) / "UserData" / "KKChara" / "captures"
    if not root.is_dir():
        return None
    return next(iter(sorted((path for path in root.iterdir() if path.is_dir()), reverse=True)), None)


def _latest_head_hair_capture_directory(game_root: str | Path) -> Path | None:
    root = Path(game_root) / "UserData" / "KKChara" / "head-hair-captures"
    if not root.is_dir():
        return None
    candidates = sorted(
        (
            path
            for path in root.iterdir()
            if path.is_dir()
            and (path / "complete.marker").is_file()
            and (path / "head-hair-capture.json").is_file()
            and (path / "head-hair-renderers.json").is_file()
        ),
        reverse=True,
    )
    return candidates[0] if candidates else None


def _verified_head_hair_capture(capture_directory: str | Path):
    directory = Path(capture_directory).expanduser().resolve()
    if not directory.is_dir():
        raise FileNotFoundError(f"Maker head/hair capture directory was not found: {directory}")
    marker = directory / "complete.marker"
    summary_path = directory / "head-hair-capture.json"
    manifest_path = directory / "head-hair-renderers.json"
    hashes_path = directory / "files.sha256.json"
    for path in (marker, summary_path, manifest_path, hashes_path):
        if not path.is_file():
            raise FileNotFoundError(f"Maker head/hair capture is incomplete: {path}")

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary.get("schema") != "kkchara.maker-head-hair-capture.v1":
        raise ValueError("Maker head/hair capture schema is not supported")
    if summary.get("coordinateSpace") != "ChaControlRootLocal":
        raise ValueError("Maker head/hair capture must use ChaControlRootLocal coordinates")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "kkchara.maker-head-hair-renderers.v1":
        raise ValueError("Maker head/hair renderer manifest schema is not supported")
    records = manifest.get("renderers")
    if not isinstance(records, list) or not records:
        raise ValueError("Maker head/hair renderer manifest contains no renderers")

    hash_document = json.loads(hashes_path.read_text(encoding="utf-8"))
    if hash_document.get("schema") != "kkchara.capture-file-hashes.v1":
        raise ValueError("Maker head/hair file-hash manifest schema is not supported")
    verified_files = []
    for record in hash_document.get("files") or ():
        relative = Path(str(record.get("path", "")))
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Unsafe capture file path: {relative}")
        path = (directory / relative).resolve()
        try:
            path.relative_to(directory)
        except ValueError as exception:
            raise ValueError(f"Capture file escapes its directory: {relative}") from exception
        if not path.is_file():
            raise FileNotFoundError(f"Hashed capture file is missing: {path}")
        expected_bytes = int(record.get("bytes", -1))
        if path.stat().st_size != expected_bytes:
            raise ValueError(f"Capture file size mismatch: {relative}")
        expected_hash = str(record.get("sha256", "")).upper()
        actual_hash = _sha256_file(path)
        if actual_hash != expected_hash:
            raise ValueError(f"Capture file SHA-256 mismatch: {relative}")
        verified_files.append(str(relative).replace("\\", "/"))

    categories = {str(record.get("category", "")) for record in records}
    if not {"head", "hair"} <= categories:
        raise ValueError("Maker capture must contain both head and hair renderers")
    return directory, summary, records, verified_files


def _import_head_hair_capture(settings, payload=None):
    payload = payload or {}
    allowed = {"capture_directory", "wireframe", "replace_same_capture"}
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown Maker head/hair import fields: {', '.join(unknown)}")
    capture_directory = payload.get("capture_directory") or _latest_head_hair_capture_directory(
        settings.game_root
    )
    if capture_directory is None:
        raise FileNotFoundError("no complete Maker head/hair capture was found")
    directory, summary, records, verified_files = _verified_head_hair_capture(capture_directory)
    suffix = directory.name[-18:]
    collection_name = "KKChara_Maker_HeadHair_" + suffix
    collection = bpy.data.collections.get(collection_name)
    if collection is not None and bool(payload.get("replace_same_capture", True)):
        for obj in list(collection.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(collection)
        collection = None
    if collection is None:
        collection = bpy.data.collections.new(collection_name)
        bpy.context.scene.collection.children.link(collection)

    imported_names = []
    counts = {"head": 0, "hair": 0}
    wireframe = bool(payload.get("wireframe", True))
    for record in records:
        category = str(record.get("category", ""))
        if category not in counts:
            continue
        mesh_file = directory / str(record.get("meshFile", ""))
        if not mesh_file.is_file():
            raise FileNotFoundError(f"Maker renderer mesh is missing: {mesh_file}")
        expected_mesh_hash = str(record.get("meshSha256", "")).upper()
        if expected_mesh_hash and _sha256_file(mesh_file) != expected_mesh_hash:
            raise ValueError(f"Maker renderer mesh hash mismatch: {mesh_file.name}")
        topology = load_obj_topology(mesh_file)
        index = int(record.get("index", counts[category]))
        role = str(record.get("role", "layer"))
        renderer_name = str(record.get("name", mesh_file.stem))
        safe_role = "".join(character if character.isalnum() else "_" for character in role)
        object_name = (
            f"KKChara_Maker_{suffix}_{index:03d}_{category.upper()}_{safe_role}"
        )
        color = (0.12, 0.72, 1.0, 0.48) if category == "head" else (0.95, 0.24, 0.68, 0.48)
        obj = _create_mesh_object(
            object_name,
            unity_to_blender(topology.vertices),
            topology.triangles,
            color,
        )
        for owner in list(obj.users_collection):
            owner.objects.unlink(obj)
        collection.objects.link(obj)
        obj.display_type = "WIRE" if wireframe else "SOLID"
        obj.show_in_front = wireframe
        obj["kkchara_role"] = "maker_head_hair_capture"
        obj["kkchara_capture_category"] = category
        obj["kkchara_capture_layer_role"] = role
        obj["kkchara_capture_directory"] = str(directory)
        obj["kkchara_renderer_name"] = renderer_name
        obj["kkchara_renderer_path"] = str(record.get("path", ""))
        obj["kkchara_mesh_file"] = str(mesh_file)
        obj["kkchara_mesh_sha256"] = expected_mesh_hash
        obj["kkchara_root_bone_path"] = str(record.get("rootBonePath", ""))
        obj["kkchara_bindpose_sha256"] = str(record.get("bindposeSha256", ""))
        obj["kkchara_bone_weight_sha256"] = str(record.get("boneWeightSha256", ""))
        obj["kkchara_head_id"] = int(summary.get("headId", -1))
        obj["kkchara_coordinate_space"] = str(summary.get("coordinateSpace", ""))
        imported_names.append(obj.name)
        counts[category] += 1

    if not imported_names:
        raise ValueError("Maker head/hair capture produced no Blender mesh objects")
    collection["kkchara_role"] = "maker_head_hair_capture_collection"
    collection["kkchara_capture_directory"] = str(directory)
    collection["kkchara_capture_schema"] = str(summary.get("schema", ""))
    collection["kkchara_plugin_version"] = str(summary.get("pluginVersion", ""))
    collection["kkchara_head_id"] = int(summary.get("headId", -1))
    focus = _focus_workspace_objects(imported_names, 1.25)
    _tag_viewports_redraw()
    return {
        "captureDirectory": str(directory),
        "collection": collection.name,
        "objects": imported_names,
        "headObjects": counts["head"],
        "hairObjects": counts["hair"],
        "headId": int(summary.get("headId", -1)),
        "pluginVersion": str(summary.get("pluginVersion", "")),
        "coordinateSpace": str(summary.get("coordinateSpace", "")),
        "verifiedFiles": verified_files,
        "wireframe": wireframe,
        "focus": focus,
    }


def _audit_afu_v020_neutral_runtime_scale(settings, payload=None):
    payload = payload or {}
    allowed = {
        "capture_directory",
        "expected_renderer_name",
        "expected_bounds_size",
        "neutral_value",
        "parameter_tolerance",
        "root_scale_tolerance",
        "bounds_relative_tolerance",
        "expected_head_id",
        "expected_hair_id",
        "source_object",
        "runtime_obj_path",
        "affine_scale_tolerance",
        "accepted_runtime_singular_values",
        "runtime_fingerprint_tolerance",
        "output_path",
        "overwrite",
        "metadata",
    }
    unknown = sorted(set(payload) - allowed)
    if unknown:
        raise ValueError(f"unknown Afu neutral runtime scale audit fields: {', '.join(unknown)}")
    capture_directory = payload.get("capture_directory") or _latest_head_hair_capture_directory(
        settings.game_root
    )
    if capture_directory is None:
        raise FileNotFoundError("no complete Maker head/hair capture was found")
    directory, summary, records, verified_files = _verified_head_hair_capture(capture_directory)
    source_vertices = None
    runtime_vertices = None
    source_name = str(payload.get("source_object", "")).strip()
    runtime_obj_path = str(payload.get("runtime_obj_path", "")).strip()
    if source_name or runtime_obj_path:
        if not source_name or not runtime_obj_path:
            raise ValueError("source_object and runtime_obj_path must be supplied together")
        source_object = bpy.data.objects.get(source_name)
        if source_object is None or source_object.type != "MESH":
            raise ValueError(f"frozen Afu source mesh object not found: {source_name}")
        source_vertices = np.asarray(
            [tuple(source_object.matrix_world @ vertex.co) for vertex in source_object.data.vertices],
            dtype=np.float64,
        )
        runtime_vertices = unity_to_blender(load_obj_topology(runtime_obj_path).vertices)
    result = audit_afu_neutral_runtime_scale(
        summary,
        records,
        expected_renderer_name=str(payload.get("expected_renderer_name", "AFU_V011_FACE")),
        expected_bounds_size=payload.get("expected_bounds_size")
        or (0.236750856, 0.240470529, 0.153908730),
        neutral_value=float(payload.get("neutral_value", 0.5)),
        parameter_tolerance=float(payload.get("parameter_tolerance", 1.0e-4)),
        root_scale_tolerance=float(payload.get("root_scale_tolerance", 5.0e-3)),
        bounds_relative_tolerance=float(payload.get("bounds_relative_tolerance", 1.0e-2)),
        expected_head_id=(
            int(payload["expected_head_id"]) if payload.get("expected_head_id") is not None else None
        ),
        expected_hair_id=(
            int(payload["expected_hair_id"]) if payload.get("expected_hair_id") is not None else None
        ),
        source_vertices=source_vertices,
        runtime_vertices=runtime_vertices,
        affine_scale_tolerance=float(payload.get("affine_scale_tolerance", 5.0e-3)),
        accepted_runtime_singular_values=payload.get("accepted_runtime_singular_values"),
        runtime_fingerprint_tolerance=float(payload.get("runtime_fingerprint_tolerance", 5.0e-4)),
    )
    result["captureDirectory"] = str(directory)
    result["verifiedFiles"] = verified_files
    result["metadata"] = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    output = str(payload.get("output_path", "")).strip()
    if output:
        output_path = Path(output).expanduser().resolve()
        if output_path.exists() and not bool(payload.get("overwrite", False)):
            raise FileExistsError(f"Afu neutral runtime audit already exists: {output_path}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        result["outputPath"] = str(output_path)
    return result


def _import_latest_capture(settings, *, capture_directory=None, snapshot=None) -> tuple[int, bool]:
    imported = 0
    anchored = False
    meshes, capture = (snapshot if snapshot is not None else
                       completed_capture_snapshot(capture_directory) if capture_directory is not None else
                       latest_capture_snapshot(settings.game_root))
    _capture_anchors.pop("body", None)
    _capture_anchors.pop("face", None)
    face_values = capture.get("face")
    body_values = capture.get("body")
    valid_values = (
        isinstance(face_values, list)
        and len(face_values) == 52
        and isinstance(body_values, list)
        and len(body_values) == 44
    )
    for path, record in meshes:
        topology = load_obj_topology(path)
        suffix = "Body" if record.get("name") == "o_body_a" else "Face"
        domain = suffix.lower()
        _create_mesh_object(
            "KKChara_Runtime_" + suffix,
            unity_to_blender(topology.vertices),
            topology.triangles,
            (0.22, 0.72, 1.0, 0.6),
        )
        model = _response_models.get(domain)
        topology_matches = (
            model is not None
            and len(topology.vertices) == len(model.baseline_vertices)
        )
        runtime_pose = str(capture.get("poseMode", "runtime")) == "runtime"
        if valid_values and topology_matches and runtime_pose:
            _capture_anchors[domain] = {
                "vertices": topology.vertices.copy(),
                "face": tuple(float(value) for value in face_values),
                "body": tuple(float(value) for value in body_values),
            }
            anchored = True
        else:
            _capture_anchors.pop(domain, None)
        imported += 1
    _update_preview(settings)
    _apply_preview_visibility(settings)
    return imported, anchored


def _import_hoheto_tpose_target(settings, path=None):
    source = Path(path or settings.tpose_target_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Hoheto T-pose target was not found: {source}")

    old = bpy.data.objects.get("Hoheto_Target_Body_TPose")
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    before = set(bpy.data.objects)
    result = bpy.ops.wm.ply_import(filepath=str(source))
    if "FINISHED" not in result:
        raise RuntimeError(f"Could not import T-pose target PLY: {result}")
    imported = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH"]
    if len(imported) != 1:
        raise RuntimeError(f"Expected one T-pose target mesh, got {len(imported)}")

    target = imported[0]
    target.name = "Hoheto_Target_Body_TPose"
    target.data.name = "Hoheto_Target_Body_TPose_Mesh"
    target.matrix_world = Matrix(
        (
            (-HOHETO_TARGET_SCALE, 0.0, 0.0, 0.0),
            (0.0, HOHETO_TARGET_SCALE, 0.0, HOHETO_TARGET_Y_OFFSET),
            (0.0, 0.0, HOHETO_TARGET_SCALE, HOHETO_TARGET_Z_OFFSET),
            (0.0, 0.0, 0.0, 1.0),
        )
    )
    reference = bpy.data.objects.get("Hoheto_Target_Body_Aligned")
    if reference is not None and reference.type == "MESH":
        _target_object, target_vertices, _target_triangles = _evaluated_mesh_geometry(target.name)
        _reference_object, reference_vertices, _reference_triangles = _evaluated_mesh_geometry(reference.name)
        target_lower = target_vertices.min(axis=0)
        target_upper = target_vertices.max(axis=0)
        reference_lower = reference_vertices.min(axis=0)
        reference_upper = reference_vertices.max(axis=0)
        target_center = (target_lower + target_upper) * 0.5
        reference_center = (reference_lower + reference_upper) * 0.5
        target.location.x += float(reference_center[0] - target_center[0])
        target.location.y += float(reference_center[1] - target_center[1])
        target.location.z += float(reference_lower[2] - target_lower[2])
        target["kkchara_alignment_reference"] = reference.name
    target.color = (0.05, 0.80, 1.0, 0.28)
    target.display_type = "WIRE"
    target.show_in_front = True
    target["kkchara_role"] = "target_body_tpose"
    target["kkchara_source"] = str(source)
    target["kkchara_alignment_scale"] = HOHETO_TARGET_SCALE
    for standing_name in ("Hoheto_Target_Body", "Hoheto_Target_Body_Aligned"):
        standing_target = bpy.data.objects.get(standing_name)
        if standing_target is not None:
            standing_target.hide_set(True)
            standing_target.hide_render = True
    settings.target_object = target.name
    settings.pose_mode = "MATCHED"
    _tag_viewports_redraw()
    return target


def _import_hoheto_face_target(settings, path=None):
    source = Path(path or settings.face_target_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Hoheto face target was not found: {source}")

    old = bpy.data.objects.get("Hoheto_Target_Face_Aligned")
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)
    before = set(bpy.data.objects)
    result = bpy.ops.wm.ply_import(filepath=str(source))
    if "FINISHED" not in result:
        raise RuntimeError(f"Could not import face target PLY: {result}")
    imported = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH"]
    if len(imported) != 1:
        raise RuntimeError(f"Expected one face target mesh, got {len(imported)}")

    raw = imported[0]
    _raw_object, raw_vertices, raw_triangles = _evaluated_mesh_geometry(raw.name)
    skin_vertices, skin_triangles, source_indices = _largest_component_geometry(
        raw_vertices, raw_triangles
    )
    bpy.data.objects.remove(raw, do_unlink=True)
    target = _create_mesh_object(
        "Hoheto_Target_Face_Aligned",
        skin_vertices,
        skin_triangles,
        (0.08, 0.92, 0.72, 0.32),
    )
    target.data.name = "Hoheto_Target_Face_Aligned_Mesh"
    target.matrix_world = Matrix(
        (
            (-HOHETO_TARGET_SCALE, 0.0, 0.0, 0.0),
            (0.0, HOHETO_TARGET_SCALE, 0.0, HOHETO_TARGET_Y_OFFSET),
            (0.0, 0.0, HOHETO_TARGET_SCALE, HOHETO_TARGET_Z_OFFSET),
            (0.0, 0.0, 0.0, 1.0),
        )
    )
    reference = bpy.data.objects.get("KKChara_FacePreview")
    if reference is not None and reference.type == "MESH":
        _target_object, target_vertices, _target_triangles = _evaluated_mesh_geometry(target.name)
        _reference_object, reference_vertices, _reference_triangles = _evaluated_mesh_geometry(
            reference.name
        )
        target_center = (target_vertices.min(axis=0) + target_vertices.max(axis=0)) * 0.5
        reference_center = (reference_vertices.min(axis=0) + reference_vertices.max(axis=0)) * 0.5
        target.location += Vector(reference_center - target_center)
        target["kkchara_alignment_reference"] = reference.name
        target["kkchara_alignment_translation"] = tuple(
            float(value) for value in reference_center - target_center
        )
    target.display_type = "WIRE"
    target.show_in_front = True
    target["kkchara_role"] = "target_face_skin"
    target["kkchara_source"] = str(source)
    target["kkchara_source_skin_vertices"] = int(len(source_indices))
    target["kkchara_alignment_scale"] = HOHETO_TARGET_SCALE
    settings.target_face_object = target.name
    _tag_viewports_redraw()
    return target


class KKCHARA_PG_Settings(PropertyGroup):
    interface_language: EnumProperty(
        name="界面语言 / Language",
        items=(
            ("ZH_CN", "中文", "使用中文界面"),
            ("EN", "English", "Use the English interface"),
        ),
        default="ZH_CN",
    )
    game_root: StringProperty(name="Game root", subtype="DIR_PATH", default=os.environ.get("KK_GAME_ROOT", ""))
    mmd_validation_job_path: StringProperty(
        name="MMD validation job",
        description="Versioned kkchara.mmd-validation-job.v1 JSON file",
        subtype="FILE_PATH",
        default="",
    )
    p4_sb3_job_path: StringProperty(
        name="Legacy P4 direct-replacement job",
        description=(
            "Versioned kkchara.kklive.p4-sb3-job.v1/v2/v3/v4/v5 JSON. V3 generates the deterministic "
            "all-category SB3 structure script; V4 additionally replays target-owned appearance "
            "materials instead of structural-template appearance. V5 uses exact Material PathIDs "
            "and the tutorial copy/save/reopen/bind/cleanup/fresh sequence. This route requires "
            "canonical T-pose FBXs, "
            "bake_space_transform=True, and SB3UtilityScript.exe; Unity is not a P4 producer"
        ),
        subtype="FILE_PATH",
        default="",
    )
    p4_tutorial_job_path: StringProperty(
        name="P4 tutorial-template job",
        description=(
            "kkchara.kklive.p4-tutorial-job.v3 (V1/V2 historical compatibility): clone the complete "
            "same-category template, import one normal rig, bind normal/half-off Renderer arrays, and "
            "produce a structural candidate that still requires ExactMaterialClosureV003"
        ),
        subtype="FILE_PATH",
        default="",
    )
    p5_tutorial_job_path: StringProperty(
        name="P5 tutorial implant/dynamic job",
        description=(
            "kkchara.kklive.p5-tutorial-job.v1: build one BoneImplantProcess per independent "
            "auxiliary root, audit implant-only, then optionally build source-derived DynamicBone"
        ),
        subtype="FILE_PATH",
        default="",
    )
    p4_accessory_job_path: StringProperty(
        name="P4 native accessory job",
        description=(
            "kkchara.kklive.p4-accessory-job.v3 (V1/V2 historical compatibility): build one or more "
            "native-template accessory roots, rebase payloads below the declared runtime parent under "
            "N_move, bind Cha lifecycle, and emit a structural candidate requiring exact appearance closure"
        ),
        subtype="FILE_PATH",
        default="",
    )
    p5_accessory_job_path: StringProperty(
        name="P5 accessory dynamics job",
        description=(
            "kkchara.kklive.p5-accessory-job.v1: keep static accessories component-free, build "
            "self-contained DynamicBone for ordinary accessories, and reserve implants for AccessoryClothes"
        ),
        subtype="FILE_PATH",
        default="",
    )
    workflow_catalog_output_path: StringProperty(
        name="Workflow catalog output",
        description="New JSON destination for the three-domain P0-P5 capability catalog",
        subtype="FILE_PATH",
        default="",
    )
    show_legacy_compatibility: BoolProperty(
        name="Show compatibility tools",
        description="Show the former mixed panel for legacy projects; it is not a stage authority",
        default=False,
    )
    body_preset_path: StringProperty(
        name="Body preset",
        description="Local kkchara.body-preset.v1 JSON file",
        subtype="FILE_PATH",
        default="",
    )
    body_preset_name: StringProperty(name="Body preset name", default="Body preset")
    body_preset_overwrite: BoolProperty(
        name="Overwrite body preset",
        description="Allow Save body preset to replace the selected JSON file",
        default=False,
    )
    auto_pull: BoolProperty(name="Auto pull Maker", default=True)
    auto_push: BoolProperty(name="Auto push Blender", default=False)
    allow_extended: BoolProperty(
        name="Extended -1..2 (SliderUnlocker)",
        description="Allows values outside vanilla 0..1; saved cards require SliderUnlocker",
        default=False,
    )
    slider_group: EnumProperty(
        name="Slider group",
        items=[
            (key, GROUP_LABELS_ZH[key] + " / " + label, "")
            for key, (label, _domain, _indices) in GROUPS.items()
        ],
        default="BODY_TORSO",
    )
    type_bone: IntProperty(name="Body bone type", min=0, max=1, update=_non_geometry_changed)
    bust_softness: FloatProperty(
        name="Bust softness",
        min=0.0,
        max=1.0,
        update=_non_geometry_changed,
    )
    bust_weight: FloatProperty(
        name="Bust weight / gravity",
        min=0.0,
        max=1.0,
        update=_non_geometry_changed,
    )
    character: StringProperty(name="Character", default="")
    head_id: IntProperty(name="Head ID", default=-1)
    uncensor_guid: StringProperty(name="Uncensor Body GUID", default="")
    body_contract: StringProperty(name="Body mesh contract", default="")
    face_contract: StringProperty(name="Face mesh contract", default="")
    response_directory: StringProperty(name="Response directory", subtype="DIR_PATH", default="")
    target_object: StringProperty(
        name="Target body",
        description="Blender mesh object used as the fitting target",
        default="Hoheto_Target_Body_Aligned",
    )
    completion_template_object: StringProperty(
        name="Completion template",
        description="Continuous Koikatu body mesh used as the hidden-anatomy topology prior",
        default="KKChara_BodyPreview",
    )
    completion_observation_object: StringProperty(
        name="Visible body observation",
        description="Partial source skin/stocking mesh; clothing and hair must be excluded",
        default="Afu_Target_BodyObserved",
    )
    completion_output_object: StringProperty(
        name="Completed body target",
        description="Derivative continuous body target created from visible source surfaces and the template",
        default="KKChara_CompletedBodyTarget",
    )
    completion_observed_distance: FloatProperty(
        name="Observed distance",
        description="Distance in meters below which visible source geometry strongly constrains the template",
        min=0.001,
        max=0.05,
        default=0.012,
        precision=4,
    )
    completion_hidden_distance: FloatProperty(
        name="Hidden distance",
        description="Distance in meters beyond which the result remains the low-confidence template prior",
        min=0.005,
        max=0.15,
        default=0.04,
        precision=4,
    )
    completion_maximum_displacement: FloatProperty(
        name="Maximum completion displacement",
        description="Safety cap in meters for visible-surface displacement during completion",
        min=0.001,
        max=0.10,
        default=0.035,
        precision=4,
    )
    clothing_object: StringProperty(
        name="Source clothing",
        description="Source PMX clothing already reposed and aligned to the Maker T-pose",
        default="Afu_TPose_RawOutfit",
    )
    clothing_body_object: StringProperty(
        name="T-pose body",
        description="Exact accepted Maker body captured in the same T-pose",
        default="Afu_Maker_TPose_Body",
    )
    clothing_output_object: StringProperty(
        name="Fitted clothing",
        description="Non-destructive fitted clothing preview",
        default="KKChara_FittedClothingPreview",
    )
    clothing_skinning_path: StringProperty(
        name="Body skinning",
        description="Maker T-pose body-skinning.json; empty selects the latest capture",
        subtype="FILE_PATH",
        default="",
    )
    clothing_clearance: FloatProperty(
        name="Cloth clearance",
        description="Default outward clearance from the body in meters",
        min=0.0,
        max=0.05,
        default=0.007,
        precision=4,
    )
    clothing_contact_distance: FloatProperty(
        name="Contact distance",
        description="Only garment vertices within this distance may be pushed outward",
        min=0.001,
        max=0.5,
        default=0.12,
        precision=4,
    )
    clothing_maximum_displacement: FloatProperty(
        name="Maximum cloth correction",
        description="Safety cap for clothing displacement in meters",
        min=0.001,
        max=0.25,
        default=0.08,
        precision=4,
    )
    clothing_safety_displacement: FloatProperty(
        name="Residual safety correction",
        description="Final bounded outward pass after smoothing",
        min=0.0,
        max=0.08,
        default=0.02,
        precision=4,
    )
    clothing_smoothing_iterations: IntProperty(
        name="Cloth smoothing iterations",
        description="Adjacency smoothing iterations for contact displacement",
        min=0,
        max=100,
        default=10,
    )
    clothing_weight_neighbors: IntProperty(
        name="Weight donor neighbors",
        description="Number of nearby Maker body vertices used for weight interpolation",
        min=1,
        max=16,
        default=4,
    )
    clothing_weight_maximum_distance: FloatProperty(
        name="Weight transfer limit",
        description="Vertices farther away require PMX semantic bone mapping",
        min=0.001,
        max=1.0,
        default=0.12,
        precision=4,
    )
    layered_driver_object: StringProperty(
        name="Loose garment driver",
        description="Accepted non-tight garment whose envelope must remain frozen",
        default="30_Sleeves",
    )
    layered_wrapper_object: StringProperty(
        name="Wrapping accessory",
        description="Accessory that must expand around the loose garment",
        default="31_SleeveEdges_PosX_UpperArm_EDIT",
    )
    layered_decor_object: StringProperty(
        name="Contact decoration",
        description="Non-wrapping decoration moved rigidly onto the wrapping accessory",
        default="32_SleeveDecor_PosX_UpperArm_EDIT",
    )
    layered_clearance: FloatProperty(
        name="Wrapper clearance",
        min=0.0,
        max=0.05,
        default=0.0015,
        precision=4,
    )
    layered_movement_cap: FloatProperty(
        name="Wrapper movement cap",
        min=0.0,
        max=0.10,
        default=0.009,
        precision=4,
    )
    layered_decor_contact_offset: FloatProperty(
        name="Decor contact offset",
        min=0.0,
        max=0.01,
        default=0.0002,
        precision=4,
    )
    layered_decor_translation_cap: FloatProperty(
        name="Decor translation cap",
        min=0.0,
        max=0.05,
        default=0.005,
        precision=4,
    )
    layered_output_suffix: StringProperty(
        name="Layered output suffix",
        description="New-object suffix; sources are never edited",
        default="_LayeredFit",
    )
    target_face_object: StringProperty(
        name="Target face",
        description="Clean Blender face skin mesh used as the fitting target",
        default="Hoheto_Target_Face_Aligned",
    )
    headmod_head_object: StringProperty(
        name="Accepted Head Mod",
        description="Neutral Head Type mesh whose size, interfaces, and expressions are already accepted",
        default="Afu_HeadMod_Experimental",
    )
    headmod_source_object: StringProperty(
        name="Aligned source face",
        description="Clean aligned source skin surface; exclude eyes, lashes, mouth internals, hair, and accessories",
        default="HeadMod_Aligned_Face",
    )
    headmod_output_object: StringProperty(
        name="Residual preview",
        description="New Blender-only Head Mod derivative created by the bounded residual step",
        default="Afu_HeadMod_ResidualPreview",
    )
    headmod_interface_mask_path: StringProperty(
        name="Interface protection mask",
        description="Per-vertex eye, nose, and mouth interface lock under project artifacts",
        subtype="FILE_PATH",
        default=str(DEFAULT_AFU_HEADMOD_INTERFACE_MASK),
    )
    headmod_maximum_displacement: FloatProperty(
        name="Maximum residual displacement",
        description="Hard per-vertex cap in meters; this stage must remain sub-millimeter",
        min=0.00005,
        max=0.003,
        default=0.00035,
        precision=5,
    )
    headmod_residual_strength: FloatProperty(
        name="Residual step strength",
        description="Fraction of the protected normal-direction residual applied in one pass",
        min=0.01,
        max=1.0,
        default=0.28,
        precision=3,
    )
    headmod_smoothing_iterations: IntProperty(
        name="Residual smoothing",
        description="Adjacency smoothing passes performed without crossing protected interfaces",
        min=0,
        max=50,
        default=8,
    )
    tpose_target_path: StringProperty(
        name="T-pose target",
        description="Derived Hoheto body mesh with both arm chains straightened",
        subtype="FILE_PATH",
        default=DEFAULT_HOHETO_TPOSE_TARGET,
    )
    face_target_path: StringProperty(
        name="Face target",
        description="Hoheto source head mesh; the importer keeps only its largest skin component",
        subtype="FILE_PATH",
        default=DEFAULT_HOHETO_FACE_TARGET,
    )
    face_uv_contracts_path: StringProperty(
        name="Face UV contracts",
        description="Validated native Head ID 0 face and companion UV topology contracts",
        subtype="FILE_PATH",
        default=str(DEFAULT_FACE_UV_CONTRACTS),
    )
    face_asset_audit_path: StringProperty(
        name="Face asset audit",
        description="Read-only Hoheto source face material and texture audit",
        subtype="FILE_PATH",
        default=str(DEFAULT_FACE_ASSET_AUDIT),
    )
    face_bake_output_path: StringProperty(
        name="Face bake output",
        description="Artifact directory for projected face, brow, eyeline and iris textures",
        subtype="DIR_PATH",
        default=str(DEFAULT_FACE_BAKE_OUTPUT),
    )
    afu_headmod_eye_workbench_path: StringProperty(
        name="Afu eye workbench",
        description="Read-only visible-layout workbench for accepted Head ID 931000",
        subtype="FILE_PATH",
        default=str(DEFAULT_AFU_EYE_WORKBENCH_BLEND),
    )
    afu_headmod_material_output_path: StringProperty(
        name="Afu Step 7 output",
        description="Artifact directory for independent iris, eyeline, brow, nose and lip detail layers",
        subtype="DIR_PATH",
        default=str(DEFAULT_AFU_HEADMOD_MATERIAL_OUTPUT),
    )
    pose_mode: EnumProperty(
        name="Pose handling",
        description=(
            "Pose-safe standing trims arm/hand outliers from torso sections. "
            "Matched pose keeps full silhouettes and should only be used when both meshes share a pose"
        ),
        items=(
            (
                "POSE_SAFE",
                "站姿安全模式 / Pose-safe standing",
                "忽略手臂和手部姿态造成的躯干轮廓离群点",
            ),
            (
                "MATCHED",
                "同姿态完整表面 / Matched full surface",
                "仅在目标和 Maker 明确处于相同姿态时使用",
            ),
        ),
        default="POSE_SAFE",
        update=_preview_visibility_changed,
    )
    native_fit_strategy: EnumProperty(
        name="Native solver",
        items=(
            ("profile", "稳健截面 / Robust profile", "不依赖拓扑的身体截面拟合"),
            ("surface", "表面 Gauss-Newton", "最近表面拟合；需要相同姿态"),
        ),
        default="profile",
    )
    face_fit_strategy: EnumProperty(
        name="Face solver",
        items=(
            (
                "hybrid",
                "半脸语义 + 表面 / Half-face semantic + surface",
                "在 +X 半脸拟合分层轮廓与五官投影，再精修皮肤表面",
            ),
            ("profile", "半脸语义轮廓 / Half-face profile", "拟合 +X 半脸的脸型和五官层级"),
            ("surface", "半脸稳健表面 / Half-face surface", "拟合 +X 半脸皮肤表面"),
        ),
        default="hybrid",
    )
    face_allow_extended: BoolProperty(
        name="Extended face range",
        description="Allow face sliders outside vanilla 0..1; requires SliderUnlocker and explicit validation",
        default=False,
    )
    abmx_fit_strategy: EnumProperty(
        name="ABMX solver",
        items=(
            ("profile", "稳健截面 / Robust profile", "拟合截面上的剩余误差"),
            ("surface", "点到平面表面 / Point-to-plane", "需要高度一致的姿态"),
        ),
        default="profile",
    )
    evaluate_base_candidates: BoolProperty(
        name="Evaluate four native starts",
        description=(
            "Test bone types 0/1 from the current card and neutral 0.5 seeds. "
            "Maker is temporarily changed and restored after comparison"
        ),
        default=True,
    )
    evaluate_face_candidates: BoolProperty(
        name="Evaluate face starts",
        description=(
            "Test the current card and neutral 0.5 face seeds using real Maker captures. "
            "The current Head ID and body values remain fixed"
        ),
        default=True,
    )
    show_frozen_capture: BoolProperty(
        name="Show frozen exact capture",
        description=(
            "Show the last exact Maker capture together with the editable local preview; "
            "disable it while tracing so the frozen mesh cannot hide slider changes"
        ),
        default=False,
        update=_preview_visibility_changed,
    )
    hair_root_object: StringProperty(
        name="Hair calibration root",
        description="Single Blender Empty carrying the source hair and armature calibration delta",
        default="Afu_Hair_CalibrationRoot",
    )
    hair_capture_directory: StringProperty(
        name="Hair runtime capture",
        description="Latest capture used as the runtime hair comparison",
        subtype="DIR_PATH",
        default="",
    )
    hair_slot: IntProperty(name="Hair accessory slot", min=0, max=19, default=0)
    hair_expected_type: IntProperty(name="Expected hair type", min=0, max=1000, default=123)
    hair_expected_id: IntProperty(name="Expected hair ID", min=0, max=2000000000, default=931100)
    hair_runtime_id: IntProperty(
        name="Resolved runtime hair ID",
        min=-1,
        max=2000000000,
        default=-1,
    )
    hair_expected_parent: StringProperty(
        name="Expected hair parent",
        default="cf_j_head",
    )
    hair_auto_push: BoolProperty(
        name="Auto push hair root",
        description="Send root changes after Blender manipulation; guarded by slot/type/ID/parent",
        default=False,
    )
    status: StringProperty(name="Status", default="Waiting for Maker state")




for _domain, _names in (("face", FACE_SLIDERS), ("body", BODY_SLIDERS)):
    for _index, _name in enumerate(_names):
        KKCHARA_PG_Settings.__annotations__[_prop_name(_domain, _index)] = FloatProperty(
            name=_name.replace("_", " "),
            min=-1.0,
            max=2.0,
            soft_min=0.0,
            soft_max=1.0,
            precision=4,
            update=_make_slider_changed(_domain),
        )


def _set_body_solution(settings, values, *, type_bone=None):
    global _suspend_updates
    numbers = tuple(float(value) for value in values)
    if len(numbers) != len(BODY_SLIDERS):
        raise ValueError("body solution must contain exactly 44 values")
    _suspend_updates = True
    try:
        if type_bone is not None:
            settings.type_bone = int(type_bone)
        for index, value in enumerate(numbers):
            setattr(settings, _prop_name("body", index), value)
    finally:
        _suspend_updates = False
    _update_preview(settings, {"body"})


def _native_fit_payload(settings, *, send_to_maker=False):
    strategy = settings.native_fit_strategy
    if settings.pose_mode == "POSE_SAFE":
        strategy = "profile"
    return {
        "target": settings.target_object,
        "strategy": strategy,
        "pose_mode": settings.pose_mode,
        "alignment": "feet_center",
        "allow_extended": bool(settings.allow_extended),
        "send_to_maker": bool(send_to_maker),
    }


def _face_fit_payload(settings, *, send_to_maker=False):
    return {
        "target": settings.target_face_object,
        "strategy": settings.face_fit_strategy,
        "alignment": "bounds_center",
        "allow_extended": bool(settings.face_allow_extended),
        "send_to_maker": bool(send_to_maker),
    }


def _abmx_fit_payload(settings, *, send_to_maker=False, use_runtime_baseline=True):
    response, plan = newest_abmx_fit_resources(settings.game_root)
    payload = {
        "target": settings.target_object,
        "strategy": settings.abmx_fit_strategy,
        "pose_mode": settings.pose_mode,
        "alignment": "feet_center",
        "response": str(response),
        "plan": str(plan),
        "send_to_maker": bool(send_to_maker),
    }
    preview = bpy.data.objects.get("KKChara_BodyPreview")
    runtime = bpy.data.objects.get("KKChara_Runtime_Body")
    if use_runtime_baseline and preview is not None:
        payload["baseline_object"] = preview.name
    elif use_runtime_baseline and runtime is not None:
        payload["baseline_object"] = runtime.name
    return payload


def _write_solver_report(settings, name, document):
    directory = _control_root(settings) / "solver-reports"
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    path = directory / f"{timestamp}-{name}.json"
    path.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _request_capture_after_settle(settings, callback, *, settle_seconds=0.8, timeout=35.0):
    request = Path(settings.game_root) / "UserData" / "KKChara" / "capture.request"
    before = _latest_capture_directory(settings.game_root)
    started = time.monotonic()
    phase = {"requested": False, "pending": "no new capture"}

    def poll():
        try:
            elapsed = time.monotonic() - started
            if not phase["requested"]:
                if elapsed < settle_seconds:
                    return 0.1
                request.parent.mkdir(parents=True, exist_ok=True)
                request.touch(exist_ok=False)
                phase["requested"] = True
                settings.status = "Waiting for Maker capture..."
                return 0.25
            latest = _latest_capture_directory(settings.game_root)
            completed = (
                latest is not None
                and latest != before
                and (latest / "renderers.json").is_file()
                and not request.exists()
            )
            if completed:
                try:
                    snapshot = completed_capture_snapshot(latest)
                except (OSError, ValueError) as exception:
                    phase["pending"] = f"{latest.name}: {exception}"
                else:
                    imported, anchored = _import_latest_capture(
                        settings, capture_directory=latest, snapshot=snapshot)
                    callback(None, latest, imported, anchored)
                    return None
            if elapsed >= timeout:
                callback(RuntimeError(f"Maker capture timed out waiting for complete metadata: {phase['pending']}"), None, 0, False)
                return None
            return 0.25
        except Exception as exception:
            callback(exception, None, 0, False)
            return None

    bpy.app.timers.register(poll, first_interval=0.1)


def _restore_solver_flags(settings, flags):
    settings.auto_pull = bool(flags["auto_pull"])
    settings.auto_push = bool(flags["auto_push"])


class KKCHARA_OT_PullState(Operator):
    bl_idname = "kkchara.pull_state"
    bl_label = "Pull from Maker"

    def execute(self, context):
        settings = _settings(context)
        try:
            _apply_state(settings, load_live_state(state_path(settings.game_root)))
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_SendState(Operator):
    bl_idname = "kkchara.send_state"
    bl_label = "Send to Maker"

    def execute(self, context):
        try:
            _send(_settings(context))
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_SaveBodyPreset(Operator):
    bl_idname = "kkchara.save_body_preset"
    bl_label = "Save body preset"
    bl_description = "Save the current 44 native Maker body sliders to a local JSON preset"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _save_body_preset(settings)
            self.report({"INFO"}, f"Saved {result['name']}")
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Save body preset failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_LoadBodyPreset(Operator):
    bl_idname = "kkchara.load_body_preset"
    bl_label = "Load body preset"
    bl_description = "Load a local body preset and refresh the Blender preview without changing Maker"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _load_body_preset(settings, {"sendToMaker": False})
            self.report({"INFO"}, f"Loaded {result['name']}")
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Load body preset failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_LoadSendBodyPreset(Operator):
    bl_idname = "kkchara.load_send_body_preset"
    bl_label = "Load and send body preset"
    bl_description = "Load a local body preset, refresh Blender, and send the body sliders to Maker"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _load_body_preset(settings, {"sendToMaker": True})
            self.report({"INFO"}, f"Loaded and sent {result['name']}")
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Load/send body preset failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_RefreshPreview(Operator):
    bl_idname = "kkchara.refresh_preview"
    bl_label = "Refresh local preview"

    def execute(self, context):
        settings = _settings(context)
        try:
            _ensure_response_resources(settings)
            _update_preview(settings)
            settings.status = "Local Blender preview refreshed"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Preview refresh failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_LoadResponsePreview(Operator):
    bl_idname = "kkchara.load_response_preview"
    bl_label = "Load approximate live preview"

    def execute(self, context):
        settings = _settings(context)
        try:
            _load_response_resources(settings, recreate_objects=True)
            body = _response_models["body"]
            face = _response_models["face"]
            live_state = state_path(settings.game_root)
            if live_state.is_file():
                _apply_state(settings, load_live_state(live_state))
            else:
                _apply_response_baseline(settings, face, body)
            _update_preview(settings)
            settings.status = "Approximate response preview loaded"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Preview load failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_RequestCapture(Operator):
    bl_idname = "kkchara.request_capture"
    bl_label = "Request real Maker capture"

    def execute(self, context):
        settings = _settings(context)
        try:
            request = Path(settings.game_root) / "UserData" / "KKChara" / "capture.request"
            request.parent.mkdir(parents=True, exist_ok=True)
            request.touch(exist_ok=False)
            settings.status = "Capture requested; import after Maker finishes"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ImportCapture(Operator):
    bl_idname = "kkchara.import_capture"
    bl_label = "Import latest real capture"

    def execute(self, context):
        settings = _settings(context)
        try:
            imported, anchored = _import_latest_capture(settings)
            anchor_text = " with response anchor" if anchored else ""
            settings.status = f"Imported {imported} real runtime meshes{anchor_text}"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Capture import failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_CaptureHeadHair(Operator):
    bl_idname = "kkchara.capture_head_hair"
    bl_label = "Capture Maker head + hair"
    bl_description = (
        "Ask the 0.9.2+ runtime bridge to export the active visible head and hair, "
        "verify every emitted file, and import both into one Blender comparison collection"
    )

    def execute(self, context):
        settings = _settings(context)
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture-head-hair.request"
        try:
            live = load_live_state(state_path(settings.game_root))
            if not str(live.get("character", "")).strip():
                raise RuntimeError("Maker has no active character; load the validation card first")
            before = _latest_head_hair_capture_directory(settings.game_root)
            request.parent.mkdir(parents=True, exist_ok=True)
            request.touch(exist_ok=False)
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Head/hair capture request failed: {exception}"
            return {"CANCELLED"}

        deadline = time.monotonic() + 60.0

        def poll_capture():
            try:
                latest = _latest_head_hair_capture_directory(settings.game_root)
                completed = latest is not None and latest != before and not request.exists()
                if completed:
                    result = _import_head_hair_capture(
                        settings,
                        {"capture_directory": str(latest), "wireframe": True},
                    )
                    settings.status = (
                        f"Imported verified Maker head/hair: {result['headObjects']} head layers, "
                        f"{result['hairObjects']} hair layers; Head ID {result['headId']}"
                    )
                    return None
                if time.monotonic() >= deadline:
                    settings.status = (
                        "Head/hair capture timed out; Maker must remain open and runtime bridge 0.9.2+ "
                        "must be installed"
                    )
                    return None
                return 0.25
            except Exception as exception:
                settings.status = f"Head/hair capture import failed: {exception}"
                return None

        bpy.app.timers.register(poll_capture, first_interval=0.25)
        settings.status = "Waiting for verified Maker head/hair capture..."
        return {"FINISHED"}


class KKCHARA_OT_ImportHeadHairCapture(Operator):
    bl_idname = "kkchara.import_head_hair_capture"
    bl_label = "Import latest head + hair"
    bl_description = "Import the latest complete, SHA-256-verified Maker head/hair capture"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _import_head_hair_capture(settings, {"wireframe": True})
            settings.status = (
                f"Imported existing Maker head/hair: {result['headObjects']} head layers, "
                f"{result['hairObjects']} hair layers; Head ID {result['headId']}"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Head/hair import failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_AuditAfuNeutralScale(Operator):
    bl_idname = "kkchara.audit_afu_neutral_scale"
    bl_label = "Audit Afu neutral 1:1 scale"
    bl_description = (
        "Read the latest verified Maker capture and enforce neutral root parameters, "
        "near-unit combined head-root scale, and frozen V020 face bounds without inverse compensation"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _audit_afu_v020_neutral_runtime_scale(settings, {})
            root = result["rootScale"]
            bounds = result["faceBounds"]
            settings.status = (
                f"Afu neutral scale {result['status']}: root {root['combined']}; "
                f"bounds ratio {bounds['ratio']}"
            )
            if result["status"] != "PASS":
                self.report({"WARNING"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Afu neutral scale audit failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_PrepareHairCalibration(Operator):
    bl_idname = "kkchara.prepare_hair_calibration"
    bl_label = "Prepare hair calibration"
    bl_description = (
        "Import the latest Afu hair renderers, create one head-pivot calibration root, "
        "and keep the blue runtime capture under that root"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _import_hair_capture(settings)
            settings.status = (
                f"Hair calibration ready: {len(result['runtimeObjects'])} runtime renderers; "
                f"move the blue runtime hair with {result['root']} onto the fixed source, then send it"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Hair calibration preparation failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_SendHairCalibration(Operator):
    bl_idname = "kkchara.send_hair_calibration"
    bl_label = "Send hair calibration"
    bl_description = (
        "Convert the blue-runtime correction into Unity local position/quaternion/scale, "
        "guard the Afu accessory slot, and write it to Maker"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            report_path = PROJECT_ARTIFACTS_ROOT / "afu-hair" / "hair-calibration-latest.json"
            result = _send_hair_root(
                settings,
                apply_to_maker=True,
                output_path=report_path,
                overwrite=True,
            )
            readback = result["maker"].get("readback")
            settings.status = (
                "Hair calibration verified by Maker; ready to derive a card. "
                if isinstance(readback, dict) and not readback.get("pending")
                else "Hair calibration was sent but Maker readback is pending. "
            ) + f"report {Path(result['outputPath']).name}"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Hair calibration send failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_PrepareFaceMaterials(Operator):
    bl_idname = "kkchara.prepare_face_materials"
    bl_label = "Prepare face material workspace"
    bl_description = (
        "Create UV-enabled native face, brow, eyeline and iris bake targets, "
        "then append the audited source head materials"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _prepare_face_material_workspace(settings, {})
            settings.status = (
                f"Prepared {len(result['objects'])} face UV targets and "
                f"{len(result['sourceObjects'])} source material components"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Face material workspace failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_BakeFaceAssets(Operator):
    bl_idname = "kkchara.bake_face_assets"
    bl_label = "Bake face assets"
    bl_description = "Project the audited source skin and eye materials onto the native Koikatu UV targets"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _bake_face_assets(
                settings,
                {
                    "output_directory": settings.face_bake_output_path,
                    "resolution": 1024,
                },
            )
            settings.status = f"Baked {len(result['assets'])} face assets to {result['outputDirectory']}"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Face asset bake failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_PrepareAfuHeadModMaterials(Operator):
    bl_idname = "kkchara.prepare_afu_headmod_materials"
    bl_label = "Prepare Afu Head Mod Step 7"
    bl_description = (
        "Lock Head ID 931000 geometry and append the accepted visible-eye reference workbench; "
        "this action creates no full-face overlay and never moves the head or hair"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _prepare_afu_headmod_material_workspace(
                settings,
                {
                    "workbench_blend": settings.afu_headmod_eye_workbench_path,
                    "output_directory": settings.afu_headmod_material_output_path,
                    "append_workbench": True,
                    "overwrite": True,
                },
            )
            settings.status = (
                "Afu Head Mod Step 7 prepared: geometry and hair are locked; "
                f"{len(result['materialLayers'])} independent material layers are routed"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Afu Head Mod Step 7 preparation failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_CaptureCurrent(Operator):
    bl_idname = "kkchara.capture_current"
    bl_label = "Capture current Maker into Blender"

    def execute(self, context):
        settings = _settings(context)
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture.request"
        try:
            before = _latest_capture_directory(settings.game_root)
            request.parent.mkdir(parents=True, exist_ok=True)
            request.touch(exist_ok=False)
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Capture request failed: {exception}"
            return {"CANCELLED"}

        deadline = time.monotonic() + 30.0

        def poll_capture():
            try:
                latest = _latest_capture_directory(settings.game_root)
                completed = (
                    latest is not None
                    and latest != before
                    and (latest / "renderers.json").is_file()
                    and not request.exists()
                )
                if completed:
                    imported, anchored = _import_latest_capture(settings)
                    anchor_text = " and anchored" if anchored else ""
                    settings.status = f"Captured {imported} Maker meshes{anchor_text}"
                    return None
                if time.monotonic() >= deadline:
                    settings.status = "Capture timed out; Maker must remain open in character maker"
                    return None
                return 0.25
            except Exception as exception:
                settings.status = f"Capture import failed: {exception}"
                return None

        bpy.app.timers.register(poll_capture, first_interval=0.25)
        settings.status = "Waiting for Maker capture..."
        return {"FINISHED"}


class KKCHARA_OT_CaptureTpose(Operator):
    bl_idname = "kkchara.capture_tpose"
    bl_label = "Capture Maker T-pose"
    bl_description = (
        "Temporarily spread the Maker character's animation joints, bake the real meshes, "
        "restore the Maker pose, and import the matched T-pose capture"
    )

    def execute(self, context):
        settings = _settings(context)
        request = Path(settings.game_root) / "UserData" / "KKChara" / "capture-tpose.request"
        try:
            before = _latest_capture_directory(settings.game_root)
            request.parent.mkdir(parents=True, exist_ok=True)
            request.touch(exist_ok=False)
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"T-pose capture request failed: {exception}"
            return {"CANCELLED"}

        deadline = time.monotonic() + 60.0

        def poll_capture():
            try:
                latest = _latest_capture_directory(settings.game_root)
                completed = (
                    latest is not None
                    and latest != before
                    and (latest / "renderers.json").is_file()
                    and not request.exists()
                )
                if completed:
                    imported, _anchored = _import_latest_capture(settings)
                    settings.pose_mode = "MATCHED"
                    settings.status = f"Captured {imported} Maker meshes in matched T-pose"
                    return None
                if time.monotonic() >= deadline:
                    settings.status = "T-pose capture timed out; Maker must remain open"
                    return None
                return 0.25
            except Exception as exception:
                settings.status = f"T-pose capture import failed: {exception}"
                return None

        bpy.app.timers.register(poll_capture, first_interval=0.25)
        settings.status = "Waiting for temporary Maker T-pose capture..."
        return {"FINISHED"}


class KKCHARA_OT_ImportTposeTarget(Operator):
    bl_idname = "kkchara.import_tpose_target"
    bl_label = "Load Hoheto T-pose target"

    def execute(self, context):
        settings = _settings(context)
        try:
            target = _import_hoheto_tpose_target(settings)
            settings.status = f"Loaded matched T-pose target: {target.name}"
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"T-pose target import failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_ImportFaceTarget(Operator):
    bl_idname = "kkchara.import_face_target"
    bl_label = "Load Hoheto face target"
    bl_description = "Load only the largest connected skin component from the protected Hoheto head derivative"

    def execute(self, context):
        settings = _settings(context)
        try:
            target = _import_hoheto_face_target(settings)
            settings.status = (
                f"Loaded face target: {target.name} "
                f"({int(target.get('kkchara_source_skin_vertices', 0))} skin vertices)"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Face target import failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_CompleteAnatomyTarget(Operator):
    bl_idname = "kkchara.complete_anatomy_target"
    bl_label = "Complete occluded anatomy"
    bl_description = (
        "Create a continuous body target from visible source skin and a Koikatu topology prior; "
        "hidden regions remain explicitly low confidence"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _complete_anatomy_target(
                settings,
                {
                    "template_object": settings.completion_template_object,
                    "observation_object": settings.completion_observation_object,
                    "output_object": settings.completion_output_object,
                    "observed_distance": settings.completion_observed_distance,
                    "hidden_distance": settings.completion_hidden_distance,
                    "maximum_displacement": settings.completion_maximum_displacement,
                    "use_as_target": True,
                },
            )
            metrics = result["metrics"]
            settings.status = (
                f"Completed anatomy target: {result['outputObject']}; "
                f"high-confidence {metrics['highConfidenceVertices']}/"
                f"{metrics['templateVertices']}"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Anatomy completion failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_FitHeadModResidual(Operator):
    bl_idname = "kkchara.fit_headmod_residual"
    bl_label = "Fit protected Head Mod residual"
    bl_description = (
        "Create a Blender-only sub-millimeter residual preview while preserving native eye/nose/mouth "
        "interfaces, accepted profile depth, crown/back, silhouette bounds, symmetry, and shape-key deltas"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _fit_headmod_residual(
                settings,
                {
                    "head_object": settings.headmod_head_object,
                    "source_object": settings.headmod_source_object,
                    "output_object": settings.headmod_output_object,
                    "interface_mask_path": settings.headmod_interface_mask_path,
                    "maximum_displacement": settings.headmod_maximum_displacement,
                    "strength": settings.headmod_residual_strength,
                    "smoothing_iterations": settings.headmod_smoothing_iterations,
                    "enforce_symmetry": True,
                    "overwrite": True,
                    "metadata": {"ui": "KKChara protected Head Mod residual"},
                },
            )
            metrics = result["metrics"]
            settings.status = (
                f"Head Mod residual preview: max {metrics['maximumAppliedDisplacementMeters'] * 1000.0:.3f} mm; "
                f"active {metrics['activeVertices']} vertices"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Head Mod residual fit failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_FitClothingToBody(Operator):
    bl_idname = "kkchara.fit_clothing_to_body"
    bl_label = "Fit clothing to T-pose body"
    bl_description = (
        "Duplicate the evaluated source garment and push only body-contact vertices outward; "
        "source clothing and loose garment volume remain unchanged"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _fit_clothing_to_body(
                settings,
                {
                    "clothing_object": settings.clothing_object,
                    "body_object": settings.clothing_body_object,
                    "output_object": settings.clothing_output_object,
                    "clearance": settings.clothing_clearance,
                    "contact_distance": settings.clothing_contact_distance,
                    "maximum_displacement": settings.clothing_maximum_displacement,
                    "smoothing_iterations": settings.clothing_smoothing_iterations,
                    "safety_displacement": settings.clothing_safety_displacement,
                },
            )
            metrics = result["metrics"]
            settings.status = (
                f"Fitted clothing: {result['outputObject']}; approximate penetration "
                f"{metrics['approximatePenetratingBefore']} -> "
                f"{metrics['approximatePenetratingAfter']}"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Clothing fit failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_TransferClothingWeights(Operator):
    bl_idname = "kkchara.transfer_clothing_weights"
    bl_label = "Transfer near-body KK weights"
    bl_description = (
        "Transfer four-influence weights from Maker body-skinning.json and mark loose vertices "
        "that still require PMX semantic bone mapping"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _transfer_clothing_weights(
                settings,
                {
                    "clothing_object": settings.clothing_output_object,
                    "skinning_path": settings.clothing_skinning_path,
                    "neighbors": settings.clothing_weight_neighbors,
                    "maximum_influences": 4,
                    "maximum_distance": settings.clothing_weight_maximum_distance,
                    "clear_existing": True,
                },
            )
            metrics = result["metrics"]
            settings.status = (
                f"Transferred {result['boneGroupCount']} KK bone groups; "
                f"{metrics['unresolvedLooseVertices']} loose vertices need semantic mapping"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Clothing weight transfer failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_FitLayeredClothingAccessories(Operator):
    bl_idname = "kkchara.fit_layered_clothing_accessories"
    bl_label = "Fit layered clothing accessories"
    bl_description = (
        "Create new wrapper/decor preview objects using the accepted v018 layered-fit policy; "
        "source garment geometry is preserved"
    )

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _fit_layered_clothing_accessories(
                settings,
                {
                    "driver_object": settings.layered_driver_object,
                    "wrapper_objects": [
                        {
                            "object": settings.layered_wrapper_object,
                            "clearance": settings.layered_clearance,
                            "movement_cap": settings.layered_movement_cap,
                        }
                    ],
                    "decor_objects": [
                        {
                            "object": settings.layered_decor_object,
                            "support_wrapper": settings.layered_wrapper_object,
                        }
                    ],
                    "decor_contact_offset": settings.layered_decor_contact_offset,
                    "decor_translation_cap": settings.layered_decor_translation_cap,
                    "mode": "APPLY_PREVIEW",
                    "output_suffix": settings.layered_output_suffix,
                },
            )
            wrapper = result["wrapperObjects"][settings.layered_wrapper_object]
            settings.status = (
                f"Layered preview created: {wrapper['outputObject']}; "
                f"samples {wrapper['before']['insideDriverSamples']} -> "
                f"{wrapper['after']['insideDriverSamples']}; manual review required"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Layered clothing fit failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_SolveNativePreview(Operator):
    bl_idname = "kkchara.solve_native_preview"
    bl_label = "Solve native candidates"
    bl_description = (
        "Fit native body sliders. Optionally evaluate current/neutral seeds for both bone types "
        "using real Maker captures, then keep the best result in Blender"
    )

    def execute(self, context):
        settings = _settings(context)
        if bpy.data.objects.get(settings.target_object) is None:
            self.report({"ERROR"}, f"Target object not found: {settings.target_object}")
            return {"CANCELLED"}
        try:
            if settings.evaluate_base_candidates:
                # A saved .blend can contain preview meshes while the in-memory
                # response matrix and current Maker/ABMX state are still empty
                # after an add-on reload. Pull explicitly so candidate capture
                # is compatible and rollback preserves the real Maker state.
                _apply_state(
                    settings,
                    load_live_state(state_path(settings.game_root)),
                )
            _ensure_response_resources(settings)
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Native solver initialization failed: {exception}"
            return {"CANCELLED"}
        if not settings.evaluate_base_candidates:
            try:
                result = _fit_native_body(settings, _native_fit_payload(settings))
                report = _write_solver_report(settings, "native-preview", result)
                settings.status = (
                    f"Native preview solved; profile RMS {result.get('finalProfileRms', 0.0):.6f}; "
                    f"report {report.name}"
                )
                return {"FINISHED"}
            except Exception as exception:
                self.report({"ERROR"}, str(exception))
                settings.status = f"Native solve failed: {exception}"
                return {"CANCELLED"}

        original = {
            "body": tuple(_values(settings, "body")),
            "type_bone": int(settings.type_bone),
            "abmx": list(_abmx_modifiers),
            "auto_pull": bool(settings.auto_pull),
            "auto_push": bool(settings.auto_push),
        }
        candidates = body_candidate_seeds(original["body"])
        records = []
        state = {"index": 0, "finished": False}
        settings.auto_pull = False
        settings.auto_push = False

        def restore_original_maker():
            _set_body_solution(
                settings,
                original["body"],
                type_bone=original["type_bone"],
            )
            _send(settings, abmx=original["abmx"])

        def fail(exception):
            if state["finished"]:
                return
            state["finished"] = True
            try:
                restore_original_maker()
            finally:
                _restore_solver_flags(settings, original)
            settings.status = f"Native candidate sweep failed: {exception}"

        def finish():
            if state["finished"]:
                return
            state["finished"] = True
            best = min(records, key=lambda record: record["score"])
            try:
                restore_original_maker()
                global _capture_anchors
                _capture_anchors["body"] = best["anchor"]
                _set_body_solution(
                    settings,
                    best["body"],
                    type_bone=best["typeBone"],
                )
                report_document = {
                    "schema": "kkchara.body-candidate-fit.v1",
                    "target": settings.target_object,
                    "poseMode": settings.pose_mode,
                    "best": best["key"],
                    "candidates": [
                        {key: value for key, value in record.items() if key != "anchor"}
                        for record in records
                    ],
                }
                report = _write_solver_report(
                    settings,
                    "native-candidates",
                    report_document,
                )
                settings.status = (
                    f"Best native candidate: {best['label']} "
                    f"(profile RMS {best['score']:.6f}); report {report.name}"
                )
            except Exception as exception:
                settings.status = f"Native candidate finalization failed: {exception}"
            finally:
                _restore_solver_flags(settings, original)

        def run_next():
            if state["index"] >= len(candidates):
                finish()
                return
            candidate = candidates[state["index"]]
            try:
                _set_body_solution(
                    settings,
                    candidate.body,
                    type_bone=candidate.type_bone,
                )
                _send(settings, abmx=[])
                settings.status = f"Capturing base candidate {state['index'] + 1}/{len(candidates)}..."
            except Exception as exception:
                fail(exception)
                return

            def captured(error, capture, imported, anchored):
                if error is not None:
                    fail(error)
                    return
                if not anchored or "body" not in _capture_anchors:
                    fail(RuntimeError("Maker candidate capture did not produce a compatible body anchor"))
                    return
                try:
                    result = _fit_native_body(settings, _native_fit_payload(settings))
                    anchor = {
                        "vertices": _capture_anchors["body"]["vertices"].copy(),
                        "face": tuple(_capture_anchors["body"]["face"]),
                        "body": tuple(_capture_anchors["body"]["body"]),
                    }
                    records.append(
                        {
                            "key": candidate.key,
                            "label": candidate.label,
                            "typeBone": candidate.type_bone,
                            "body": list(result["body"]),
                            "score": float(result["finalProfileRms"]),
                            "surfaceRms": float(
                                result["comparison"]["symmetric"]["rms"]
                            ),
                            "capture": str(capture),
                            "importedMeshes": int(imported),
                            "anchor": anchor,
                        }
                    )
                    state["index"] += 1
                    run_next()
                except Exception as exception:
                    fail(exception)

            _request_capture_after_settle(settings, captured)

        run_next()
        return {"FINISHED"}


class KKCHARA_OT_SolveFacePreview(Operator):
    bl_idname = "kkchara.solve_face_preview"
    bl_label = "Solve face candidates"
    bl_description = (
        "Fit the 52 native face sliders. Optionally compare current and neutral seeds using exact Maker captures"
    )

    def execute(self, context):
        settings = _settings(context)
        if bpy.data.objects.get(settings.target_face_object) is None:
            self.report({"ERROR"}, f"Face target object not found: {settings.target_face_object}")
            return {"CANCELLED"}
        try:
            if settings.evaluate_face_candidates:
                _apply_state(settings, load_live_state(state_path(settings.game_root)))
            _ensure_response_resources(settings)
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"Face solver initialization failed: {exception}"
            return {"CANCELLED"}
        if not settings.evaluate_face_candidates:
            try:
                result = _fit_native_face(settings, _face_fit_payload(settings))
                report = _write_solver_report(settings, "face-preview", result)
                settings.status = (
                    f"Face preview solved; score {result['score']:.6f}; report {report.name}"
                )
                return {"FINISHED"}
            except Exception as exception:
                self.report({"ERROR"}, str(exception))
                settings.status = f"Face solve failed: {exception}"
                return {"CANCELLED"}

        original = {
            "face": tuple(_values(settings, "face")),
            "body": tuple(_values(settings, "body")),
            "type_bone": int(settings.type_bone),
            "abmx": list(_abmx_modifiers),
            "auto_pull": bool(settings.auto_pull),
            "auto_push": bool(settings.auto_push),
        }
        candidates = face_candidate_seeds(original["face"])
        records = []
        state = {"index": 0, "finished": False}
        settings.auto_pull = False
        settings.auto_push = False

        def restore_original_maker():
            _assign_face_solution(settings, original["face"])
            _set_body_solution(settings, original["body"], type_bone=original["type_bone"])
            _send(settings, abmx=original["abmx"])

        def fail(exception):
            if state["finished"]:
                return
            state["finished"] = True
            try:
                restore_original_maker()
            finally:
                _restore_solver_flags(settings, original)
            settings.status = f"Face candidate sweep failed: {exception}"

        def finish():
            if state["finished"]:
                return
            state["finished"] = True
            best = min(records, key=lambda record: record["score"])
            try:
                restore_original_maker()
                _capture_anchors["face"] = best["anchor"]
                _assign_face_solution(settings, best["face"])
                report = _write_solver_report(
                    settings,
                    "face-candidates",
                    {
                        "schema": "kkchara.face-candidate-fit.v1",
                        "target": settings.target_face_object,
                        "headId": int(settings.head_id),
                        "best": best["key"],
                        "candidates": [
                            {key: value for key, value in record.items() if key != "anchor"}
                            for record in records
                        ],
                    },
                )
                settings.status = (
                    f"Best face candidate: {best['label']} "
                    f"(score {best['score']:.6f}); report {report.name}"
                )
            except Exception as exception:
                settings.status = f"Face candidate finalization failed: {exception}"
            finally:
                _restore_solver_flags(settings, original)

        def run_next():
            if state["index"] >= len(candidates):
                finish()
                return
            candidate = candidates[state["index"]]
            try:
                _assign_face_solution(settings, candidate.face)
                _send(settings, abmx=original["abmx"])
                settings.status = f"Capturing face candidate {state['index'] + 1}/{len(candidates)}..."
            except Exception as exception:
                fail(exception)
                return

            def captured(error, capture, imported, anchored):
                if error is not None:
                    fail(error)
                    return
                if not anchored or "face" not in _capture_anchors:
                    fail(RuntimeError("Maker candidate capture did not produce a compatible face anchor"))
                    return
                try:
                    result = _fit_native_face(settings, _face_fit_payload(settings))
                    anchor = {
                        "vertices": _capture_anchors["face"]["vertices"].copy(),
                        "face": tuple(_capture_anchors["face"]["face"]),
                        "body": tuple(_capture_anchors["face"]["body"]),
                    }
                    records.append(
                        {
                            "key": candidate.key,
                            "label": candidate.label,
                            "face": list(result["face"]),
                            "score": float(result["score"]),
                            "profileRms": float(result["finalProfileRms"]),
                            "normalizedSurfaceRms": float(
                                result["comparison"]["normalizedSymmetricRms"]
                            ),
                            "capture": str(capture),
                            "importedMeshes": int(imported),
                            "anchor": anchor,
                        }
                    )
                    state["index"] += 1
                    run_next()
                except Exception as exception:
                    fail(exception)

            _request_capture_after_settle(settings, captured)

        run_next()
        return {"FINISHED"}


class KKCHARA_OT_SolveFaceSendRecapture(Operator):
    bl_idname = "kkchara.solve_face_send_recapture"
    bl_label = "Solve face + send + recapture"
    bl_description = "Solve native face sliders, send them to Maker, and import an exact validation capture"

    def execute(self, context):
        settings = _settings(context)
        original = {
            "face": tuple(_values(settings, "face")),
            "abmx": list(_abmx_modifiers),
            "auto_pull": bool(settings.auto_pull),
            "auto_push": bool(settings.auto_push),
        }
        settings.auto_pull = False
        settings.auto_push = False
        state = {"finished": False, "result": None}

        def fail(exception):
            if state["finished"]:
                return
            state["finished"] = True
            try:
                _assign_face_solution(settings, original["face"])
                _send(settings, abmx=original["abmx"])
            finally:
                _restore_solver_flags(settings, original)
            settings.status = f"Face solve rolled back: {exception}"

        def captured(error, capture, imported, anchored):
            if error is not None:
                fail(error)
                return
            try:
                document = json.loads((Path(capture) / "capture.json").read_text(encoding="utf-8"))
                actual = np.asarray(document.get("face", ()), dtype=np.float64)
                requested = np.asarray(state["result"]["face"], dtype=np.float64)
                if actual.shape != requested.shape:
                    raise ValueError("validation capture does not contain 52 face values")
                maximum_error = float(np.max(np.abs(actual - requested)))
                report = _write_solver_report(
                    settings,
                    "face-maker-validation",
                    {
                        "schema": "kkchara.face-maker-validation.v1",
                        "target": settings.target_face_object,
                        "headId": int(settings.head_id),
                        "fit": state["result"],
                        "finalCapture": str(capture),
                        "importedMeshes": int(imported),
                        "anchored": bool(anchored),
                        "maximumFaceReadbackError": maximum_error,
                    },
                )
                state["finished"] = True
                _restore_solver_flags(settings, original)
                settings.status = (
                    f"Face solve applied and recaptured; max readback error {maximum_error:.3g}; "
                    f"report {report.name}"
                )
            except Exception as exception:
                fail(exception)

        try:
            state["result"] = _fit_native_face(settings, _face_fit_payload(settings))
            _send(settings, abmx=original["abmx"])
            settings.status = "Face solution sent; waiting for exact Maker capture..."
            _request_capture_after_settle(settings, captured)
            return {"FINISHED"}
        except Exception as exception:
            fail(exception)
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_SolveAbmxPreview(Operator):
    bl_idname = "kkchara.solve_abmx_preview"
    bl_label = "Solve ABMX residual"
    bl_description = "Fit the runtime-sampled ABMX residual and update the Blender preview only"

    def execute(self, context):
        settings = _settings(context)
        try:
            result = _fit_abmx_body(settings, _abmx_fit_payload(settings))
            report = _write_solver_report(settings, "abmx-preview", result)
            settings.status = (
                f"ABMX preview solved; profile RMS {result['finalProfileRms']:.6f}; "
                f"report {report.name}"
            )
            return {"FINISHED"}
        except Exception as exception:
            self.report({"ERROR"}, str(exception))
            settings.status = f"ABMX solve failed: {exception}"
            return {"CANCELLED"}


class KKCHARA_OT_SolveSendRecapture(Operator):
    bl_idname = "kkchara.solve_send_recapture"
    bl_label = "Solve both + send + recapture"
    bl_description = (
        "Solve native sliders, capture the real Maker baseline, solve ABMX residual, "
        "send both layers, and import a final validation capture"
    )

    def execute(self, context):
        settings = _settings(context)
        original = {
            "body": tuple(_values(settings, "body")),
            "type_bone": int(settings.type_bone),
            "abmx": list(_abmx_modifiers),
            "auto_pull": bool(settings.auto_pull),
            "auto_push": bool(settings.auto_push),
        }
        settings.auto_pull = False
        settings.auto_push = False
        state = {"finished": False, "native": None, "abmx": None}

        def restore_original():
            _set_body_solution(
                settings,
                original["body"],
                type_bone=original["type_bone"],
            )
            _send(settings, abmx=original["abmx"])

        def fail(exception):
            if state["finished"]:
                return
            state["finished"] = True
            try:
                restore_original()
            finally:
                _restore_solver_flags(settings, original)
            settings.status = f"Two-stage solve rolled back: {exception}"

        def final_capture(error, capture, imported, anchored):
            if error is not None:
                fail(error)
                return
            state["finished"] = True
            _restore_solver_flags(settings, original)
            live_document = load_live_state(state_path(settings.game_root))
            applied_abmx = live_document.get("abmx")
            if not isinstance(applied_abmx, list) or (
                not applied_abmx and int(live_document.get("abmxCount", 0)) > 0
            ):
                applied_abmx = _inflate_flat_abmx(live_document)
            requested_bones = {
                str(modifier.get("bone", ""))
                for modifier in state["abmx"]["modifiers"]
            }
            applied_bones = {
                str(modifier.get("bone", ""))
                for modifier in applied_abmx
            }
            missing_bones = sorted(requested_bones - applied_bones)
            report = _write_solver_report(
                settings,
                "two-stage-maker-validation",
                {
                    "schema": "kkchara.two-stage-fit.v1",
                    "target": settings.target_object,
                    "poseMode": settings.pose_mode,
                    "native": state["native"],
                    "abmx": state["abmx"],
                    "requestedAbmxCount": len(requested_bones),
                    "appliedAbmxCount": len(applied_bones),
                    "missingAbmxBones": missing_bones,
                    "finalCapture": str(capture),
                    "importedMeshes": int(imported),
                    "anchored": bool(anchored),
                },
            )
            if missing_bones:
                settings.status = (
                    f"Two-stage recaptured, but Maker accepted {len(applied_bones)}/"
                    f"{len(requested_bones)} ABMX modifiers; report {report.name}"
                )
            else:
                settings.status = f"Two-stage solve applied and recaptured; report {report.name}"

        def native_capture(error, _capture, _imported, anchored):
            if error is not None:
                fail(error)
                return
            if not anchored or "body" not in _capture_anchors:
                fail(RuntimeError("native Maker body capture could not anchor to the active response model; check body vertex count, loaded model and poseMode"))
                return
            try:
                payload = _abmx_fit_payload(settings)
                payload["baseline_object"] = "KKChara_Runtime_Body"
                state["abmx"] = _fit_abmx_body(settings, payload)
                _send(settings, abmx=state["abmx"]["modifiers"])
                settings.status = "ABMX residual sent; waiting for validation capture..."
                _request_capture_after_settle(settings, final_capture)
            except Exception as exception:
                fail(exception)

        try:
            state["native"] = _fit_native_body(
                settings,
                _native_fit_payload(settings),
            )
            _send(settings, abmx=[])
            settings.status = "Native solution sent; waiting for exact Maker capture..."
            _request_capture_after_settle(settings, native_capture)
            return {"FINISHED"}
        except Exception as exception:
            fail(exception)
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}



class KKCHARA_OT_TargetOverlay(Operator):
    bl_idname = "kkchara.target_overlay"
    bl_label = "Make selected target traceable"

    def execute(self, context):
        meshes = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not meshes:
            self.report({"ERROR"}, "Select one or more target mesh objects")
            return {"CANCELLED"}
        active = context.view_layer.objects.active
        target = active if active in meshes else meshes[0]
        for obj in meshes:
            obj.display_type = "WIRE"
            obj.show_in_front = True
            obj.color = (0.12, 0.8, 1.0, 0.35)
        settings = _settings(context)
        settings.target_object = target.name
        settings.status = (
            f"Prepared {len(meshes)} target meshes for tracing; "
            f"active target: {target.name}"
        )
        return {"FINISHED"}


class KKCHARA_OT_FaceTargetOverlay(Operator):
    bl_idname = "kkchara.face_target_overlay"
    bl_label = "Make selected face target traceable"

    def execute(self, context):
        meshes = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not meshes:
            self.report({"ERROR"}, "Select a target face mesh object")
            return {"CANCELLED"}
        active = context.view_layer.objects.active
        target = active if active in meshes else meshes[0]
        target.display_type = "WIRE"
        target.show_in_front = True
        target.color = (0.08, 0.92, 0.72, 0.32)
        settings = _settings(context)
        settings.target_face_object = target.name
        settings.status = f"Prepared face target for tracing: {target.name}"
        return {"FINISHED"}


class KKCHARA_OT_ExportWorkflowCatalog(Operator):
    bl_idname = "kkchara.export_workflow_catalog"
    bl_label = "Export workflow catalog"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.workflow_catalog_output_path.strip()
            if not raw:
                raise ValueError("Choose a new workflow catalog JSON path")
            path = Path(bpy.path.abspath(raw)).resolve()
            if path.exists():
                raise FileExistsError(f"Refusing to overwrite workflow catalog: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(catalog_document(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            settings.status = f"Exported workflow catalog: {path}"
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Workflow catalog export failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateMmdJob(Operator):
    bl_idname = "kkchara.validate_mmd_job"
    bl_label = "Validate MMD render job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.mmd_validation_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.mmd-validation-job.v1 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            audit = validate_mmd_validation_job_path(path, require_output_absent=True)
            settings.status = (
                f"MMD job PASS: {audit['frameCount']} frames, "
                f"{audit['clothingRendererCount']} clothing renderers, {audit['cameraAuthority']} camera"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"MMD job validation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunMmdJob(Operator):
    bl_idname = "kkchara.run_mmd_job"
    bl_label = "Render complete MMD review video"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.mmd_validation_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.mmd-validation-job.v1 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            settings.status = "Running complete MMD render; Blender remains busy until every frame is encoded"
            report = run_mmd_validation_job(path)
            settings.status = f"MMD video ready for manual review: {report['video']['path']}"
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"MMD rendering failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateP4TutorialJob(Operator):
    bl_idname = "kkchara.validate_p4_tutorial_job"
    bl_label = "Preflight tutorial-template P4 job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-tutorial-job.v3 JSON file (V1/V2 are historical compatibility only)")
            audit = validate_p4_tutorial_job_path(
                Path(bpy.path.abspath(raw)).resolve(),
                verify_files=True,
                require_output_absent=True,
            )
            settings.status = (
                f"Tutorial P4 preflight PASS: {audit['category']}, "
                f"{audit['rendererCount']} Renderers from {audit['fbxInputCount']} FBX inputs, "
                f"{audit['submeshCount']} submeshes, {audit['textureCount']} textures, "
                f"lifecycle={audit['lifecycleMode']}"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P4 preflight failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_PrepareP4TutorialJob(Operator):
    bl_idname = "kkchara.prepare_p4_tutorial_job"
    bl_label = "Prepare tutorial-template P4 scripts"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-tutorial-job.v3 JSON file (V1/V2 are historical compatibility only)")
            result = prepare_p4_tutorial_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = (
                f"Tutorial P4 scripts ready: {result['scriptCount']} fresh-process stages; "
                "same-category template clone and P4.2 lifecycle included"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P4 preparation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunP4TutorialJob(Operator):
    bl_idname = "kkchara.run_p4_tutorial_job"
    bl_label = "Run tutorial-template P4"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-tutorial-job.v3 JSON file (V1/V2 are historical compatibility only)")
            settings.status = "Running tutorial P4 stages in separate SB3UtilityScript processes"
            result = run_p4_tutorial_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = f"Tutorial P4 result={result['status']}: {result['finalBundle']}"
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P4 build failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateP5TutorialJob(Operator):
    bl_idname = "kkchara.validate_p5_tutorial_job"
    bl_label = "Preflight tutorial P5 job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-tutorial-job.v1 JSON file")
            audit = validate_p5_tutorial_job_path(
                Path(bpy.path.abspath(raw)).resolve(),
                verify_files=True,
                require_output_absent=True,
            )
            settings.status = (
                f"Tutorial P5 preflight PASS: {audit['implantCount']} implants, "
                f"{audit['dynamicCount']} DynamicBones, "
                f"{audit['implantNotDynamicCount']} implant-only roots"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P5 preflight failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_PrepareP5TutorialJob(Operator):
    bl_idname = "kkchara.prepare_p5_tutorial_job"
    bl_label = "Prepare tutorial P5 scripts"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-tutorial-job.v1 JSON file")
            result = prepare_p5_tutorial_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = (
                f"Tutorial P5 scripts ready: {result['implantCount']} implants, "
                f"{result['dynamicCount']} DynamicBones, {result['scriptCount']} stages"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P5 preparation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunP5TutorialJob(Operator):
    bl_idname = "kkchara.run_p5_tutorial_job"
    bl_label = "Run tutorial P5"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_tutorial_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-tutorial-job.v1 JSON file")
            settings.status = "Running tutorial P5 implant and optional DynamicBone stages"
            result = run_p5_tutorial_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = (
                f"Tutorial P5 offline PASS: {result['implantCount']} implants, "
                f"{result['dynamicCount']} DynamicBones"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Tutorial P5 build failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateP4AccessoryJob(Operator):
    bl_idname = "kkchara.validate_p4_accessory_job"
    bl_label = "Preflight native-template accessory P4 job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-accessory-job.v3 JSON file (V1/V2 are historical compatibility only)")
            audit = validate_p4_accessory_job_path(
                Path(bpy.path.abspath(raw)).resolve(),
                verify_files=True,
                require_output_absent=True,
            )
            settings.status = (
                f"Accessory P4 preflight PASS: {audit['itemCount']} roots, "
                f"{audit['rendererCount']} renderers, {audit['materialCount']} materials"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P4 preflight failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_PrepareP4AccessoryJob(Operator):
    bl_idname = "kkchara.prepare_p4_accessory_job"
    bl_label = "Prepare native-template accessory P4 scripts"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-accessory-job.v3 JSON file (V1/V2 are historical compatibility only)")
            result = prepare_p4_accessory_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = (
                f"Accessory P4 scripts ready: {result['itemCount']} prefab roots, "
                f"{result['scriptCount']} fresh-process stages"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P4 preparation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunP4AccessoryJob(Operator):
    bl_idname = "kkchara.run_p4_accessory_job"
    bl_label = "Run native-template accessory P4"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-accessory-job.v3 JSON file (V1/V2 are historical compatibility only)")
            settings.status = "Running native-template accessory P4 in separate SB3UtilityScript processes"
            result = run_p4_accessory_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = f"Accessory P4 result={result['status']}: {result['finalBundle']}"
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P4 build failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateP5AccessoryJob(Operator):
    bl_idname = "kkchara.validate_p5_accessory_job"
    bl_label = "Preflight accessory P5 job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-accessory-job.v1 JSON file")
            audit = validate_p5_accessory_job_path(
                Path(bpy.path.abspath(raw)).resolve(),
                verify_files=True,
                require_output_absent=True,
            )
            settings.status = (
                f"Accessory P5 preflight PASS: {audit['staticCount']} static, "
                f"{audit['dynamicCount']} DynamicBones, {audit['implantCount']} advanced implants"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P5 preflight failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_PrepareP5AccessoryJob(Operator):
    bl_idname = "kkchara.prepare_p5_accessory_job"
    bl_label = "Prepare accessory P5 scripts"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-accessory-job.v1 JSON file")
            result = prepare_p5_accessory_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = (
                f"Accessory P5 scripts ready: {result['staticCount']} static roots, "
                f"{result['dynamicCount']} DynamicBones, {result['scriptCount']} stages"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P5 preparation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunP5AccessoryJob(Operator):
    bl_idname = "kkchara.run_p5_accessory_job"
    bl_label = "Run accessory P5"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p5_accessory_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p5-accessory-job.v1 JSON file")
            settings.status = "Running accessory P5 static/dynamic/advanced routes"
            result = run_p5_accessory_job(Path(bpy.path.abspath(raw)).resolve())
            settings.status = f"Accessory P5 offline PASS: {result['finalBundle']}"
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"Accessory P5 build failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_PrepareP4ClothingStructure(Operator):
    bl_idname = "kkchara.prepare_p4_clothing_structure"
    bl_label = "Generate P4 SB3 structure and staged material scripts"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_sb3_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-sb3-job.v3/v4/v5 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            result = prepare_p4_clothing_structure_job(path)
            settings.status = (
                f"P4 script ready: {result['slotOwnerCount']} clothing slots, "
                f"{result['rendererReplacementCount']} exact Renderer replacements, "
                f"target appearance={result['targetAppearanceMaterialAuthority']}, "
                f"staged tutorial paste={result['tutorialMaterialPastePipeline']}"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"P4 structure script generation failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_ValidateP4Sb3Job(Operator):
    bl_idname = "kkchara.validate_p4_sb3_job"
    bl_label = "Preflight P4 SB3 job"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_sb3_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-sb3-job.v1/v2/v3/v4/v5 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            audit = validate_p4_sb3_job_path(path, verify_files=True, require_outputs_absent=True)
            settings.status = (
                f"P4 SB3 preflight PASS: {audit['fbxCount']} axis-baked T-pose FBXs, "
                f"{audit['expectedRendererCount']} Renderers, "
                f"{audit['slotOwnerCount']} semantic slot owners"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"P4 SB3 preflight failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_RunP4Sb3Job(Operator):
    bl_idname = "kkchara.run_p4_sb3_job"
    bl_label = "Build P4 unity3d with SB3"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_sb3_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-sb3-job.v1/v2/v3/v4/v5 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            settings.status = "Running SB3-only P4 build and Renderer quick check"
            result = run_p4_sb3_job(path)
            quick = result["rendererQuickCheck"]
            settings.status = (
                f"P4 SB3 PASS: {quick['totalRenderers']} Renderers; "
                "0 missing/Afu bones/root mismatches; horizontal-placement risk=false"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"P4 SB3 build failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


class KKCHARA_OT_CheckP4Sb3RendererReport(Operator):
    bl_idname = "kkchara.check_p4_sb3_renderer_report"
    bl_label = "Quick-check existing SB3 Renderer report"

    def execute(self, context):
        settings = _settings(context)
        try:
            raw = settings.p4_sb3_job_path.strip()
            if not raw:
                raise ValueError("Choose a kkchara.kklive.p4-sb3-job.v1/v2/v3/v4/v5 JSON file")
            path = Path(bpy.path.abspath(raw)).resolve()
            document = json.loads(path.read_text(encoding="utf-8-sig"))
            report_path = Path(document["output"]["rendererReport"]).resolve()
            if not report_path.is_file():
                raise FileNotFoundError(f"Renderer report is missing: {report_path}")
            result = parse_p4_sb3_renderer_report(
                report_path.read_text(encoding="utf-8-sig"), document["expected"]
            )
            settings.status = (
                f"SB3 Renderer quick check PASS: {result['totalRenderers']} Renderers; "
                f"max rotation delta {result['maximumFrameRotationDeviation']:.6g}"
            )
            self.report({"INFO"}, settings.status)
            return {"FINISHED"}
        except Exception as exception:
            settings.status = f"SB3 Renderer quick check failed: {exception}"
            self.report({"ERROR"}, str(exception))
            return {"CANCELLED"}


def _draw_workflow_domain(layout, settings, domain: str) -> None:
    for feature in features_for_domain(domain):
        row = layout.row(align=True)
        label = feature.label_zh if _is_zh(settings) else feature.label_en
        row.label(text=feature.stage, icon="BOOKMARKS")
        if feature.operator_id:
            row.operator(feature.operator_id, text=label)
        else:
            row.label(text=label, icon="LOCKED")
        detail = layout.row()
        detail.scale_y = 0.75
        detail.label(text=feature.description, icon="DOT")
        if domain == "CLOTHING" and feature.stage == "P0":
            fit = layout.box()
            fit.label(text="P0 最优素体求解")
            fit.prop(settings, "target_object", text="目标素体")
            fit.prop(settings, "pose_mode", text="姿态处理")
            fit.operator("kkchara.solve_send_recapture", text="原生＋ABMX 求解、发送与回捕")



class KKCHARA_PT_LivePanel(Panel):
    bl_label = "KKChara Live"
    bl_idname = "KKCHARA_PT_live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"

    def draw(self, context):
        settings = _settings(context)
        layout = self.layout
        layout.prop(settings, "interface_language")
        layout.prop(settings, "game_root", text=_tr(settings, "Game root", "游戏根目录"))
        row = layout.row(align=True)
        row.operator("kkchara.pull_state", text=_tr(settings, "Pull", "从 Maker 读取"), icon="IMPORT")
        row.operator("kkchara.send_state", text=_tr(settings, "Send", "发送到 Maker"), icon="EXPORT")
        layout.label(text=_localized_status(settings), icon="INFO")
        layout.prop(
            settings,
            "show_legacy_compatibility",
            text=_tr(settings, "Show compatibility panel", "显示旧版兼容面板"),
        )
        catalog = layout.box()
        catalog.label(text=_tr(settings, "Reproducible workflow catalog", "可复现功能目录"), icon="FILE_SCRIPT")
        catalog.prop(settings, "workflow_catalog_output_path", text=_tr(settings, "New JSON", "新 JSON 路径"))
        catalog.operator(
            "kkchara.export_workflow_catalog",
            text=_tr(settings, "Export three-domain catalog", "导出三大功能域目录"),
            icon="EXPORT",
        )
        preset = layout.box()
        preset.label(text=_tr(settings, "Accepted body preset", "验收身体预设"), icon="PRESET")
        preset.prop(settings, "body_preset_path", text=_tr(settings, "Preset JSON", "预设 JSON"))
        row = preset.row(align=True)
        row.operator("kkchara.load_body_preset", text=_tr(settings, "Preview", "载入预览"))
        row.operator("kkchara.load_send_body_preset", text=_tr(settings, "Apply to Maker", "写入 Maker"))
        preset.label(
            text=_tr(
                settings,
                "P0 selects either OptimalBody-exclusive or standard-KK authority; never mix routes.",
                "P0 必须唯一选择最优素体专用路线或 KK 标准素体路线；禁止混用。",
            ),
            icon="ERROR",
        )


class KKCHARA_PT_HeadDomainPanel(Panel):
    bl_label = "1. Head Model / 头模"
    bl_idname = "KKCHARA_PT_head_domain"
    bl_parent_id = "KKCHARA_PT_live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        _draw_workflow_domain(self.layout, _settings(context), "HEAD")


class KKCHARA_PT_ClothingDomainPanel(Panel):
    bl_label = "2. Clothing P0-P5 / 衣服移植"
    bl_idname = "KKCHARA_PT_clothing_domain"
    bl_parent_id = "KKCHARA_PT_live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = _settings(context)
        _draw_workflow_domain(self.layout, settings, "CLOTHING")
        p4 = self.layout.box()
        p4.label(text=_tr(settings, "P4 tutorial-template producer", "P4 教程模板生产"), icon="MODIFIER")
        p4.prop(settings, "p4_tutorial_job_path", text=_tr(settings, "P4 tutorial job", "P4 教程作业"))
        row = p4.row(align=True)
        row.operator("kkchara.validate_p4_tutorial_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
        row.operator("kkchara.prepare_p4_tutorial_job", text=_tr(settings, "Prepare scripts", "准备脚本"), icon="FILE_SCRIPT")
        p4.operator("kkchara.run_p4_tutorial_job", text=_tr(settings, "Run P4.1 + P4.2", "执行 P4.1 + P4.2"), icon="PLAY")
        p4.label(
            text=_tr(
                settings,
                "Complete same-category template clone, current cf_j_root/M_Body, fresh textures/materials, normals and Cha lifecycle.",
                "完整同槽位模板克隆、当前 cf_j_root/M_Body、贴图材质重开、法向及 Cha 生命周期。",
            ),
            icon="ERROR",
        )
        p4.label(
            text=_tr(
                settings,
                "P4.2 is Cha lifecycle binding; BoneImplantProcess and DynamicBone belong to P5.",
                "P4.2 只绑定 Cha 生命周期；BoneImplantProcess 与 DynamicBone 属于 P5。",
            ),
            icon="MATERIAL",
        )
        p5 = self.layout.box()
        p5.label(text=_tr(settings, "P5 tutorial implant and dynamics", "P5 教程接骨与动骨"), icon="CONSTRAINT_BONE")
        p5.prop(settings, "p5_tutorial_job_path", text=_tr(settings, "P5 tutorial job", "P5 教程作业"))
        row = p5.row(align=True)
        row.operator("kkchara.validate_p5_tutorial_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
        row.operator("kkchara.prepare_p5_tutorial_job", text=_tr(settings, "Prepare scripts", "准备脚本"), icon="FILE_SCRIPT")
        p5.operator("kkchara.run_p5_tutorial_job", text=_tr(settings, "Run implant + optional dynamic", "执行接骨及可选动骨"), icon="PLAY")
        p5.label(
            text=_tr(
                settings,
                "One Implant per independent auxiliary root; Dynamic is a source-derived subset.",
                "每根独立辅助根一个 Implant；Dynamic 是由源行为推导的子集。",
            ),
            icon="LOCKED",
        )
        accessory_p4 = self.layout.box()
        accessory_p4.label(
            text=_tr(settings, "Accessory P4 native-template producer", "饰品 P4 原生模板生产"),
            icon="OUTLINER_OB_EMPTY",
        )
        accessory_p4.prop(
            settings,
            "p4_accessory_job_path",
            text=_tr(settings, "Accessory P4 job", "饰品 P4 作业"),
        )
        row = accessory_p4.row(align=True)
        row.operator("kkchara.validate_p4_accessory_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
        row.operator("kkchara.prepare_p4_accessory_job", text=_tr(settings, "Prepare scripts", "准备脚本"), icon="FILE_SCRIPT")
        accessory_p4.operator(
            "kkchara.run_p4_accessory_job",
            text=_tr(settings, "Run accessory P4.1 + P4.2", "执行饰品 P4.1 + P4.2"),
            icon="PLAY",
        )
        accessory_p4.label(
            text=_tr(
                settings,
                "One bundle may contain multiple roots; every ordinary accessory preserves exact N_move and starts P4 without DynamicBone.",
                "一个包可包含多个根；普通饰品必须保留精确 N_move，并以无 DynamicBone 的 P4 起步。",
            ),
            icon="LOCKED",
        )
        accessory_p5 = self.layout.box()
        accessory_p5.label(
            text=_tr(settings, "Accessory P5 route", "饰品 P5 路线"),
            icon="CONSTRAINT_BONE",
        )
        accessory_p5.prop(
            settings,
            "p5_accessory_job_path",
            text=_tr(settings, "Accessory P5 job", "饰品 P5 作业"),
        )
        row = accessory_p5.row(align=True)
        row.operator("kkchara.validate_p5_accessory_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
        row.operator("kkchara.prepare_p5_accessory_job", text=_tr(settings, "Prepare scripts", "准备脚本"), icon="FILE_SCRIPT")
        accessory_p5.operator(
            "kkchara.run_p5_accessory_job",
            text=_tr(settings, "Run accessory P5", "执行饰品 P5"),
            icon="PLAY",
        )
        accessory_p5.label(
            text=_tr(
                settings,
                "Static: no P5 component; ordinary moving accessories: self-contained N_move DynamicBone; only AccessoryClothes may implant.",
                "静态饰品不写 P5；普通摆动饰品使用 N_move 内自包含动骨；仅 AccessoryClothes 可接骨。",
            ),
            icon="INFO",
        )
        if settings.show_legacy_compatibility:
            legacy = self.layout.box()
            legacy.label(text=_tr(settings, "Legacy direct-replacement P4 (compatibility only)", "旧版直接替换 P4（仅兼容）"), icon="ERROR")
            legacy.prop(settings, "p4_sb3_job_path", text=_tr(settings, "Legacy job JSON", "旧版作业 JSON"))
            legacy.operator("kkchara.prepare_p4_clothing_structure", text=_tr(settings, "Generate legacy scripts", "生成旧版脚本"), icon="FILE_SCRIPT")
            row = legacy.row(align=True)
            row.operator("kkchara.validate_p4_sb3_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
            row.operator("kkchara.run_p4_sb3_job", text=_tr(settings, "Run", "执行"), icon="PLAY")
            legacy.operator("kkchara.check_p4_sb3_renderer_report", text=_tr(settings, "Read Renderer report", "读取 Renderer 报告"), icon="VIEWZOOM")


class KKCHARA_PT_RenderingDomainPanel(Panel):
    bl_label = "3. Rendering & MMD / 渲染验收"
    bl_idname = "KKCHARA_PT_rendering_domain"
    bl_parent_id = "KKCHARA_PT_live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = _settings(context)
        layout = self.layout
        layout.prop(settings, "mmd_validation_job_path", text=_tr(settings, "MMD job JSON", "MMD 作业 JSON"))
        row = layout.row(align=True)
        row.operator("kkchara.validate_mmd_job", text=_tr(settings, "Preflight", "预检"), icon="CHECKMARK")
        row.operator("kkchara.run_mmd_job", text=_tr(settings, "Render full video", "渲染完整视频"), icon="RENDER_ANIMATION")
        layout.label(
            text=_tr(
                settings,
                "Original garment materials + visible body + normal depth occlusion + physics OFF.",
                "原衣物材质 + 素体可见 + 正常深度遮挡 + 关闭物理。",
            ),
            icon="MATERIAL",
        )
        _draw_workflow_domain(layout, settings, "RENDERING")


class KKCHARA_PT_ClothesBridgePanel(Panel):
    bl_label = "Clothes Pipeline Bridge"
    bl_idname = "KKCHARA_PT_clothes_bridge"
    bl_parent_id = "KKCHARA_PT_clothing_domain"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = _settings(context)
        if not hasattr(context.scene, "kkclothes_settings"):
            layout.label(text=_tr(settings, "Enable KK Clothes Pipeline add-on first.", "请先启用 KK Clothes Pipeline 插件。"), icon="INFO")
            return
        clothes = context.scene.kkclothes_settings
        layout.prop(clothes, "semantic_manifest")
        layout.prop(clothes, "accepted_line_snapshot")
        row = layout.row(align=True)
        row.operator("kkclothes.verify_accepted_line", text=_tr(settings, "Verify line", "校验验收线"))
        row.operator("kkclothes.audit_name_contract", text=_tr(settings, "Audit names", "校验名称"))
        layout.prop(clothes, "incremental_pipeline_config")
        layout.operator("kkclothes.run_incremental_pipeline", text=_tr(settings, "Run cached pipeline", "运行缓存流水线"), icon="PLAY")
        layout.label(
            text=_tr(settings, "Subset edits reuse accepted weights; new topology fails closed.", "删面/删部件复用验收权重；新增拓扑会熔断。"),
            icon="LOCKED",
        )


class KKCHARA_PT_LegacyPanel(Panel):
    bl_label = "Compatibility Only / 旧版兼容"
    bl_idname = "KKCHARA_PT_live_legacy"
    bl_parent_id = "KKCHARA_PT_live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KKChara"
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        scene = getattr(context, "scene", None)
        settings = getattr(scene, "kkchara_live", None) if scene is not None else None
        return settings is not None and bool(settings.show_legacy_compatibility)

    def draw(self, context):
        settings = _settings(context)
        layout = self.layout
        layout.prop(settings, "interface_language")
        layout.prop(settings, "game_root", text=_tr(settings, "Game root", "游戏根目录"))
        row = layout.row(align=True)
        row.operator("kkchara.pull_state", text=_tr(settings, "Pull from Maker", "从 Maker 拉取"))
        row.operator("kkchara.send_state", text=_tr(settings, "Send to Maker", "发送到 Maker"))
        row = layout.row(align=True)
        row.prop(settings, "auto_pull", text=_tr(settings, "Auto pull Maker", "自动拉取 Maker"))
        row.prop(settings, "auto_push", text=_tr(settings, "Auto push Blender", "自动发送 Blender"))
        layout.prop(
            settings,
            "allow_extended",
            text=_tr(settings, "Extended -1..2 (SliderUnlocker)", "扩展范围 -1..2（需 SliderUnlocker）"),
        )
        layout.label(text=_localized_status(settings), icon="INFO")

        presets = layout.box()
        presets.label(text=_tr(settings, "Local body presets", "本地身体预设"), icon="PRESET")
        presets.prop(
            settings,
            "body_preset_path",
            text=_tr(settings, "Preset JSON", "预设 JSON"),
        )
        presets.prop(
            settings,
            "body_preset_name",
            text=_tr(settings, "Preset name", "预设名称"),
        )
        row = presets.row(align=True)
        row.operator(
            "kkchara.save_body_preset",
            text=_tr(settings, "Save current body", "保存当前身体"),
            icon="FILE_TICK",
        )
        row.operator(
            "kkchara.load_body_preset",
            text=_tr(settings, "Load to Blender", "载入到 Blender"),
            icon="IMPORT",
        )
        presets.operator(
            "kkchara.load_send_body_preset",
            text=_tr(settings, "Load and send to Maker", "载入并发送到 Maker"),
            icon="EXPORT",
        )
        presets.prop(
            settings,
            "body_preset_overwrite",
            text=_tr(settings, "Allow preset overwrite", "允许覆盖预设"),
        )
        presets.label(
            text=_tr(
                settings,
                "Presets store the ordered 44 native body sliders only.",
                "预设仅保存按固定顺序排列的 44 项原生身体滑条。",
            ),
            icon="INFO",
        )

        contract = layout.box()
        contract.label(text=_tr(settings, "Discrete model contract", "离散模型配置"))
        contract.label(
            text=_tr(settings, "Character: ", "角色：") + (settings.character or _tr(settings, "(none)", "（无）"))
        )
        contract.label(
            text=_tr(settings, "Head ID: ", "头部 ID：")
            + f"{settings.head_id}  "
            + _tr(settings, "Bone type: ", "骨型：")
            + str(settings.type_bone)
        )
        contract.label(
            text=_tr(settings, "Uncensor: ", "身体替换：")
            + (settings.uncensor_guid or _tr(settings, "(default)", "（默认）"))
        )
        contract.label(
            text=_tr(settings, "Body: ", "身体：")
            + (settings.body_contract or _tr(settings, "(waiting)", "（等待中）"))
        )
        contract.label(
            text=_tr(settings, "Face: ", "脸部：")
            + (settings.face_contract or _tr(settings, "(waiting)", "（等待中）"))
        )
        contract.label(
            text="ABMX: "
            + (
                _tr(
                    settings,
                    "connected (" + str(len(_abmx_modifiers)) + " active)",
                    "已连接（" + str(len(_abmx_modifiers)) + " 个生效）",
                )
                if _abmx_available
                else _tr(settings, "not connected", "未连接")
            )
        )
        contract.prop(settings, "type_bone", text=_tr(settings, "Body bone type", "身体骨型"))
        contract.prop(settings, "bust_softness", text=_tr(settings, "Bust softness", "胸部柔软度"))
        contract.prop(settings, "bust_weight", text=_tr(settings, "Bust weight / gravity", "胸部重量 / 重力"))

        geometry = layout.box()
        geometry.label(text=_tr(settings, "Geometry comparison", "几何对照"))
        geometry.prop(settings, "response_directory", text=_tr(settings, "Response directory", "响应数据目录"))
        geometry.operator(
            "kkchara.load_response_preview",
            text=_tr(settings, "Load approximate live preview", "载入近似实时预览"),
        )
        geometry.operator(
            "kkchara.capture_current",
            text=_tr(settings, "Capture current Maker into Blender", "捕获当前 Maker 到 Blender"),
        )
        row = geometry.row(align=True)
        row.operator(
            "kkchara.capture_head_hair",
            text=_tr(settings, "Capture Maker head + hair", "捕获 Maker 头模与头发"),
            icon="OUTLINER_OB_GROUP_INSTANCE",
        )
        row.operator(
            "kkchara.import_head_hair_capture",
            text=_tr(settings, "Import latest", "导入最近捕获"),
            icon="IMPORT",
        )
        geometry.operator(
            "kkchara.audit_afu_neutral_scale",
            text=_tr(settings, "Audit Afu neutral 1:1 scale", "审计阿芙中性 1:1 缩放"),
            icon="DRIVER_DISTANCE",
        )
        geometry.label(
            text=_tr(
                settings,
                "Cyan = runtime head; magenta = runtime hair; both are ChaControl-root-local",
                "青色 = 游戏头模；洋红 = 游戏头发；二者均为角色根节点局部坐标",
            ),
            icon="INFO",
        )
        row = geometry.row(align=True)
        row.operator(
            "kkchara.capture_tpose",
            text=_tr(settings, "Capture Maker T-pose", "捕获 Maker T 字姿态"),
            icon="ARMATURE_DATA",
        )
        row.operator(
            "kkchara.import_tpose_target",
            text=_tr(settings, "Load Hoheto T-pose target", "载入ほへと T 字目标"),
            icon="IMPORT",
        )
        geometry.prop(settings, "tpose_target_path", text=_tr(settings, "T-pose target", "T 字目标文件"))
        row = geometry.row(align=True)
        row.operator("kkchara.request_capture", text=_tr(settings, "Request capture", "请求捕获"))
        row.operator("kkchara.import_capture", text=_tr(settings, "Import capture", "导入捕获"))
        geometry.operator(
            "kkchara.target_overlay",
            text=_tr(settings, "Make selected target traceable", "将选中目标设为临摹线框"),
        )
        geometry.operator(
            "kkchara.refresh_preview",
            text=_tr(settings, "Refresh local preview", "刷新本地预览"),
        )
        geometry.prop(
            settings,
            "show_frozen_capture",
            text=_tr(settings, "Show frozen exact capture", "显示冻结的精确捕获"),
        )
        geometry.label(
            text=_tr(
                settings,
                "Orange = editable preview; blue = frozen exact capture",
                "橙色 = 可编辑预览；蓝色 = 冻结的精确捕获",
            )
        )

        hair = layout.box()
        hair.label(text=_tr(settings, "Hair runtime calibration", "头发运行时校准"))
        hair.prop(settings, "hair_root_object", text=_tr(settings, "Calibration root", "校准根节点"))
        hair.prop(settings, "hair_capture_directory", text=_tr(settings, "Capture", "运行时捕获"))
        row = hair.row(align=True)
        row.operator(
            "kkchara.prepare_hair_calibration",
            text=_tr(settings, "Prepare hair root", "准备头发校准根"),
            icon="OUTLINER_OB_EMPTY",
        )
        row.operator(
            "kkchara.send_hair_calibration",
            text=_tr(settings, "Send hair transform", "发送头发变换"),
            icon="EXPORT",
        )
        hair.prop(settings, "hair_auto_push", text=_tr(settings, "Auto push root", "自动发送根节点"))
        hair.prop(settings, "hair_slot", text=_tr(settings, "Slot", "槽位"))
        hair.prop(settings, "hair_expected_type", text=_tr(settings, "Type guard", "类型保护"))
        hair.prop(settings, "hair_expected_id", text=_tr(settings, "ID guard", "ID 保护"))
        hair.prop(settings, "hair_expected_parent", text=_tr(settings, "Parent guard", "父节点保护"))
        hair.label(
            text=_tr(
                settings,
                "Move the single root until blue runtime hair overlaps the fixed source hair.",
                "只移动一个根节点，让蓝色 Maker 头发与固定的源头发重合。",
            ),
            icon="INFO",
        )

        completion = layout.box()
        completion.label(text=_tr(settings, "Occluded anatomy completion", "遮挡素体补全"))
        completion.prop(
            settings,
            "completion_template_object",
            text=_tr(settings, "Continuous template", "连续素体模板"),
        )
        completion.prop(
            settings,
            "completion_observation_object",
            text=_tr(settings, "Visible observation", "可见身体观测"),
        )
        completion.prop(
            settings,
            "completion_output_object",
            text=_tr(settings, "Completed target", "补全后的目标"),
        )
        row = completion.row(align=True)
        row.prop(
            settings,
            "completion_observed_distance",
            text=_tr(settings, "Observed", "观测阈值"),
        )
        row.prop(
            settings,
            "completion_hidden_distance",
            text=_tr(settings, "Hidden", "隐藏阈值"),
        )
        completion.prop(
            settings,
            "completion_maximum_displacement",
            text=_tr(settings, "Max displacement", "最大位移"),
        )
        completion.operator(
            "kkchara.complete_anatomy_target",
            text=_tr(settings, "Complete anatomy target", "生成补全素体目标"),
            icon="MOD_SMOOTH",
        )
        completion.label(
            text=_tr(
                settings,
                "Hidden regions remain a low-confidence Koikatu prior",
                "衣服遮挡区域仍是低置信度恋活模板先验",
            ),
            icon="INFO",
        )

        clothing = layout.box()
        clothing.label(text=_tr(settings, "PMX clothing reconstruction", "PMX 服装重建"))
        clothing.prop(
            settings,
            "clothing_object",
            text=_tr(settings, "Reposed source clothing", "已统一姿态的源服装"),
        )
        clothing.prop(
            settings,
            "clothing_body_object",
            text=_tr(settings, "Exact Maker T-pose body", "精确 Maker T Pose 素体"),
        )
        clothing.prop(
            settings,
            "clothing_output_object",
            text=_tr(settings, "Fitted clothing output", "贴体服装输出"),
        )
        row = clothing.row(align=True)
        row.prop(
            settings,
            "clothing_clearance",
            text=_tr(settings, "Clearance", "衣身间距"),
        )
        row.prop(
            settings,
            "clothing_contact_distance",
            text=_tr(settings, "Contact", "接触阈值"),
        )
        row = clothing.row(align=True)
        row.prop(
            settings,
            "clothing_maximum_displacement",
            text=_tr(settings, "Max correction", "最大修正"),
        )
        row.prop(
            settings,
            "clothing_safety_displacement",
            text=_tr(settings, "Safety pass", "安全修正"),
        )
        clothing.prop(
            settings,
            "clothing_smoothing_iterations",
            text=_tr(settings, "Smoothing iterations", "平滑迭代"),
        )
        clothing.operator(
            "kkchara.fit_clothing_to_body",
            text=_tr(settings, "Fit clothing to body", "将服装贴合素体"),
            icon="MOD_SHRINKWRAP",
        )
        layered = clothing.box()
        layered.label(
            text=_tr(
                settings,
                "Layered loose-clothing accessories (v018 policy)",
                "宽松衣物分层饰品（v018 规则）",
            )
        )
        layered.prop(settings, "layered_driver_object", text="Driver")
        layered.prop(settings, "layered_wrapper_object", text="Wrapper")
        layered.prop(settings, "layered_decor_object", text="Contact decor")
        row = layered.row(align=True)
        row.prop(settings, "layered_clearance", text="Clearance")
        row.prop(settings, "layered_movement_cap", text="Move cap")
        row = layered.row(align=True)
        row.prop(settings, "layered_decor_contact_offset", text="Decor offset")
        row.prop(settings, "layered_decor_translation_cap", text="Decor cap")
        layered.prop(settings, "layered_output_suffix", text="New-object suffix")
        layered.operator(
            "kkchara.fit_layered_clothing_accessories",
            text=_tr(settings, "Create layered preview", "生成分层贴合预览"),
            icon="MOD_SHRINKWRAP",
        )
        layered.label(
            text=_tr(
                settings,
                "Sources stay unchanged; open folds always need manual review",
                "源物体保持不变；开放褶皱必须人工复核",
            ),
            icon="INFO",
        )
        clothing.separator()
        clothing.prop(
            settings,
            "clothing_skinning_path",
            text=_tr(settings, "Maker body skinning", "Maker 素体蒙皮数据"),
        )
        row = clothing.row(align=True)
        row.prop(
            settings,
            "clothing_weight_neighbors",
            text=_tr(settings, "Weight neighbors", "权重邻点"),
        )
        row.prop(
            settings,
            "clothing_weight_maximum_distance",
            text=_tr(settings, "Near-body limit", "贴身范围"),
        )
        clothing.operator(
            "kkchara.transfer_clothing_weights",
            text=_tr(settings, "Transfer near-body KK weights", "转移贴身区域恋活骨权重"),
            icon="GROUP_VERTEX",
        )
        clothing.label(
            text=_tr(
                settings,
                "Loose PMX parts still require semantic bone mapping",
                "宽裙、宽袖等仍需 PMX 语义骨骼映射",
            ),
            icon="INFO",
        )

        fitting = layout.box()
        fitting.label(text=_tr(settings, "Automatic body fitting", "自动素体拟合"))
        fitting.prop(settings, "target_object", text=_tr(settings, "Target body", "目标素体"))
        fitting.prop(settings, "pose_mode", text=_tr(settings, "Pose handling", "姿态处理"))
        fitting.prop(settings, "native_fit_strategy", text=_tr(settings, "Native solver", "原生参数求解器"))
        fitting.prop(settings, "abmx_fit_strategy", text=_tr(settings, "ABMX solver", "ABMX 求解器"))
        fitting.prop(
            settings,
            "evaluate_base_candidates",
            text=_tr(settings, "Evaluate four native starts", "评估四种原生起点"),
        )
        fitting.operator(
            "kkchara.solve_native_preview",
            text=_tr(settings, "Solve native candidates", "求解原生参数候选"),
            icon="MOD_DATA_TRANSFER",
        )
        fitting.operator(
            "kkchara.solve_abmx_preview",
            text=_tr(settings, "Solve ABMX residual", "求解 ABMX 残差"),
            icon="MESH_DATA",
        )
        fitting.operator(
            "kkchara.solve_send_recapture",
            text=_tr(settings, "Solve both + send + recapture", "两阶段求解 + 发送 + 回捕"),
            icon="FILE_REFRESH",
        )
        if settings.pose_mode == "POSE_SAFE":
            fitting.label(
                text=_tr(
                    settings,
                    "Standing-safe mode ignores arm/hand silhouette outliers",
                    "站姿安全模式会忽略手臂 / 手部轮廓离群点",
                ),
                icon="INFO",
            )
        else:
            fitting.label(
                text=_tr(
                    settings,
                    "Matched T-pose enables full arm and surface comparison",
                    "同姿态 T 字模式会启用完整手臂和表面对照",
                ),
                icon="ARMATURE_DATA",
            )

        face_fitting = layout.box()
        face_fitting.label(text=_tr(settings, "Automatic face fitting", "自动面部拟合"))
        face_fitting.prop(settings, "target_face_object", text=_tr(settings, "Target face", "目标脸部"))
        face_fitting.prop(settings, "face_target_path", text=_tr(settings, "Face target file", "脸部目标文件"))
        row = face_fitting.row(align=True)
        row.operator(
            "kkchara.import_face_target",
            text=_tr(settings, "Load Hoheto face target", "载入ほへと脸部目标"),
            icon="IMPORT",
        )
        row.operator(
            "kkchara.face_target_overlay",
            text=_tr(settings, "Use selected face", "使用选中脸部"),
            icon="EYEDROPPER",
        )
        face_fitting.prop(settings, "face_fit_strategy", text=_tr(settings, "Face solver", "面部求解器"))
        face_fitting.label(text=_tr(settings, "Observation: +X half-face", "观测域：+X 半脸"))
        face_fitting.prop(
            settings,
            "face_allow_extended",
            text=_tr(
                settings,
                "Extended face -1..2 (SliderUnlocker)",
                "面部扩展范围 -1..2（需 SliderUnlocker）",
            ),
        )
        face_fitting.prop(
            settings,
            "evaluate_face_candidates",
            text=_tr(settings, "Evaluate current + neutral starts", "评估当前 + 中性起点"),
        )
        face_fitting.operator(
            "kkchara.solve_face_preview",
            text=_tr(settings, "Solve face candidates", "求解面部参数候选"),
            icon="OUTLINER_OB_MESH",
        )
        face_fitting.operator(
            "kkchara.solve_face_send_recapture",
            text=_tr(settings, "Solve face + send + recapture", "求解面部 + 发送 + 回捕"),
            icon="FILE_REFRESH",
        )
        face_fitting.label(
            text=_tr(
                settings,
                f"Locked to Head ID {settings.head_id}; resample after changing head topology",
                f"当前锁定头型 ID {settings.head_id}；更换头部拓扑后必须重新采样",
            ),
            icon="LOCKED",
        )

        headmod = layout.box()
        headmod.label(text=_tr(settings, "Protected Head Mod residual", "Head Mod 保护式小残差"))
        headmod.prop(
            settings,
            "headmod_head_object",
            text=_tr(settings, "Accepted Head Mod", "已接受 Head Mod"),
        )
        headmod.prop(
            settings,
            "headmod_source_object",
            text=_tr(settings, "Aligned source face", "已对齐源脸"),
        )
        headmod.prop(
            settings,
            "headmod_output_object",
            text=_tr(settings, "Residual preview", "残差预览"),
        )
        headmod.prop(
            settings,
            "headmod_interface_mask_path",
            text=_tr(settings, "Interface mask", "五官接口保护"),
        )
        row = headmod.row(align=True)
        row.prop(
            settings,
            "headmod_maximum_displacement",
            text=_tr(settings, "Max meters", "最大米制位移"),
        )
        row.prop(
            settings,
            "headmod_residual_strength",
            text=_tr(settings, "Strength", "步长"),
        )
        headmod.prop(
            settings,
            "headmod_smoothing_iterations",
            text=_tr(settings, "Smoothing passes", "平滑次数"),
        )
        headmod.operator(
            "kkchara.fit_headmod_residual",
            text=_tr(settings, "Fit protected residual preview", "生成保护式残差预览"),
            icon="MOD_SMOOTH",
        )
        headmod.label(
            text=_tr(
                settings,
                "No Maker write; shape-key deltas remain native",
                "不写入 Maker；保持原生表情 Shape Key 增量",
            ),
            icon="LOCKED",
        )

        afu_materials = layout.box()
        afu_materials.label(
            text=_tr(settings, "Afu Head Mod Step 7", "阿芙 Head Mod 第七步材质"),
            icon="SHADING_TEXTURE",
        )
        afu_materials.label(
            text=_tr(
                settings,
                "Head ID 931000 | 2695 verts | 5062 tris | 81 expressions",
                "Head ID 931000｜2695 顶点｜5062 三角形｜81 表情",
            ),
            icon="LOCKED",
        )
        afu_materials.label(
            text=_tr(
                settings,
                "Accepted eye layout: size 1/1, spacing 0.440938, height 1",
                "已验收眼部布局：大小 1/1、间距 0.440938、高度 1",
            )
        )
        afu_materials.prop(
            settings,
            "afu_headmod_eye_workbench_path",
            text=_tr(settings, "Visible-eye workbench", "二维可见眼部工作区"),
        )
        afu_materials.prop(
            settings,
            "afu_headmod_material_output_path",
            text=_tr(settings, "Step 7 output", "第七步输出"),
        )
        afu_materials.operator(
            "kkchara.prepare_afu_headmod_materials",
            text=_tr(settings, "Prepare locked material workspace", "准备锁定材质工作区"),
            icon="MATERIAL",
        )
        afu_materials.label(
            text=_tr(
                settings,
                "Independent layers only; full-face overlay is prohibited",
                "只处理独立窄图层；禁止整脸覆盖",
            ),
            icon="ERROR",
        )
        afu_materials.label(
            text=_tr(
                settings,
                "Accepted hair v8 remains fixed",
                "已验收头发 v8 保持不动",
            ),
            icon="LOCKED",
        )

        face_materials = layout.box()
        face_materials.label(text=_tr(settings, "Face materials and features", "面部贴图与五官素材"))
        face_materials.prop(
            settings,
            "face_uv_contracts_path",
            text=_tr(settings, "Native UV contracts", "原生 UV 合约"),
        )
        face_materials.prop(
            settings,
            "face_asset_audit_path",
            text=_tr(settings, "Source face audit", "源脸素材审计"),
        )
        face_materials.operator(
            "kkchara.prepare_face_materials",
            text=_tr(settings, "Prepare material workspace", "准备面部素材工作区"),
            icon="MATERIAL",
        )
        face_materials.prop(
            settings,
            "face_bake_output_path",
            text=_tr(settings, "Bake output", "烘焙输出"),
        )
        face_materials.operator(
            "kkchara.bake_face_assets",
            text=_tr(settings, "Bake face assets", "烘焙面部素材"),
            icon="RENDER_STILL",
        )
        face_materials.label(
            text=_tr(
                settings,
                "Head ID 0 UV; source model remains read-only",
                "使用 Head ID 0 UV；源模型保持只读",
            ),
            icon="LOCKED",
        )

        layout.prop(settings, "slider_group", text=_tr(settings, "Slider group", "滑条分组"))
        _label, domain, indices = GROUPS[settings.slider_group]
        for index in indices:
            slider_name = (FACE_SLIDERS if domain == "face" else BODY_SLIDERS)[index]
            slider_label = (
                SLIDER_LABELS_ZH.get(slider_name, slider_name.replace("_", " "))
                if _is_zh(settings)
                else slider_name.replace("_", " ")
            )
            layout.prop(settings, _prop_name(domain, index), text=slider_label)


CLASSES = head_cut_fit_classes() + (
    KKCHARA_PG_Settings,
    KKCHARA_OT_PullState,
    KKCHARA_OT_SendState,
    KKCHARA_OT_SaveBodyPreset,
    KKCHARA_OT_LoadBodyPreset,
    KKCHARA_OT_LoadSendBodyPreset,
    KKCHARA_OT_RefreshPreview,
    KKCHARA_OT_LoadResponsePreview,
    KKCHARA_OT_RequestCapture,
    KKCHARA_OT_ImportCapture,
    KKCHARA_OT_CaptureHeadHair,
    KKCHARA_OT_ImportHeadHairCapture,
    KKCHARA_OT_AuditAfuNeutralScale,
    KKCHARA_OT_PrepareHairCalibration,
    KKCHARA_OT_SendHairCalibration,
    KKCHARA_OT_PrepareFaceMaterials,
    KKCHARA_OT_BakeFaceAssets,
    KKCHARA_OT_PrepareAfuHeadModMaterials,
    KKCHARA_OT_CaptureCurrent,
    KKCHARA_OT_CaptureTpose,
    KKCHARA_OT_ImportTposeTarget,
    KKCHARA_OT_ImportFaceTarget,
    KKCHARA_OT_CompleteAnatomyTarget,
    KKCHARA_OT_FitHeadModResidual,
    KKCHARA_OT_FitClothingToBody,
    KKCHARA_OT_FitLayeredClothingAccessories,
    KKCHARA_OT_TransferClothingWeights,
    KKCHARA_OT_SolveNativePreview,
    KKCHARA_OT_SolveFacePreview,
    KKCHARA_OT_SolveFaceSendRecapture,
    KKCHARA_OT_SolveAbmxPreview,
    KKCHARA_OT_SolveSendRecapture,
    KKCHARA_OT_TargetOverlay,
    KKCHARA_OT_FaceTargetOverlay,
    KKCHARA_OT_ExportWorkflowCatalog,
    KKCHARA_OT_ValidateMmdJob,
    KKCHARA_OT_RunMmdJob,
    KKCHARA_OT_ValidateP4TutorialJob,
    KKCHARA_OT_PrepareP4TutorialJob,
    KKCHARA_OT_RunP4TutorialJob,
    KKCHARA_OT_ValidateP5TutorialJob,
    KKCHARA_OT_PrepareP5TutorialJob,
    KKCHARA_OT_RunP5TutorialJob,
    KKCHARA_OT_ValidateP4AccessoryJob,
    KKCHARA_OT_PrepareP4AccessoryJob,
    KKCHARA_OT_RunP4AccessoryJob,
    KKCHARA_OT_ValidateP5AccessoryJob,
    KKCHARA_OT_PrepareP5AccessoryJob,
    KKCHARA_OT_RunP5AccessoryJob,
    KKCHARA_OT_PrepareP4ClothingStructure,
    KKCHARA_OT_ValidateP4Sb3Job,
    KKCHARA_OT_RunP4Sb3Job,
    KKCHARA_OT_CheckP4Sb3RendererReport,
    KKCHARA_PT_LivePanel,
    KKCHARA_PT_HeadDomainPanel,
    KKCHARA_PT_ClothingDomainPanel,
    KKCHARA_PT_ClothesBridgePanel,
    KKCHARA_PT_RenderingDomainPanel,
    KKCHARA_PT_LegacyPanel,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.kkchara_live = PointerProperty(type=KKCHARA_PG_Settings)
    if not bpy.app.timers.is_registered(_timer):
        bpy.app.timers.register(_timer, first_interval=0.2, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_timer):
        bpy.app.timers.unregister(_timer)
    del bpy.types.Scene.kkchara_live
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
