from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import struct
from pathlib import Path
from typing import Any

from kkloader import KoikatuCharaData

from .abmx import get_abmx_modifiers, load_abmx_preset, set_abmx_modifiers
from .constants import BODY_SLIDERS, FACE_SLIDERS
from .fit import FitResult

PUSHUP_PLUGIN_GUID = "com.deathweasel.bepinex.pushup"
PUSHUP_BODY_FIELDS = (
    ("Size", 4),
    ("VerticalPosition", 5),
    ("HorizontalAngle", 6),
    ("HorizontalPosition", 7),
    ("VerticalAngle", 8),
    ("Depth", 9),
    ("Roundness", 10),
    ("AreolaDepth", 11),
    ("NippleWidth", 12),
    ("NippleDepth", 13),
)

AFU_HEADMOD_ID = 931000
HOHETO_HEAD_ID = 930000
HOHETO_CLOTHES_IDS = (930200, 0, 0, 0, 0, 930201, 0, 930202, 930202)
HOHETO_ACCESSORIES = (
    (123, 930100, "cf_j_head"),
    (125, 930101, "a_n_back"),
    (129, 930102, "a_n_ring_L"),
)
HOHETO_NO_HAIR_IDS = (990, 0, 0, 0)
HOHETO_HAIR_ACCESSORY = (123, 930100, "cf_j_head")
HAIR_ACCESSORY_CUSTOMIZER_GUID = "com.deathweasel.bepinex.hairaccessorycustomizer"
HOHETO_HAIR_NEUTRAL_COLOR = [1.0, 1.0, 1.0, 1.0]
# The stock hair shader has a steep color response: 1.0 washes out the atlas and 0.9 renders too dark.
# This neutral value was calibrated in Maker so the source atlas retains its authored warm shading.
HOHETO_HAIR_BASE_COLOR = [0.9800000190734863, 0.9800000190734863, 0.9800000190734863, 1.0]
HOHETO_HAIR_START_COLOR = [0.9800000190734863, 0.9800000190734863, 0.9800000190734863, 1.0]
HOHETO_HAIR_END_COLOR = [0.9800000190734863, 0.9800000190734863, 0.9800000190734863, 1.0]
HOHETO_HAIR_OUTLINE_COLOR = [0.5, 0.5, 0.5, 1.0]
HOHETO_HAIR_COLORS = {
    "baseColor": HOHETO_HAIR_BASE_COLOR,
    "startColor": HOHETO_HAIR_START_COLOR,
    "endColor": HOHETO_HAIR_END_COLOR,
    "outlineColor": HOHETO_HAIR_OUTLINE_COLOR,
}
HOHETO_HAIR_ACCESSORY_ADD_MOVE = [
    2,
    3,
    [
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0],
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 0.0],
        [1.0, 1.0, 1.0],
    ],
]
HOHETO_HAIR_ACCESSORY_COLORS = [list(HOHETO_HAIR_NEUTRAL_COLOR) for _ in range(4)]

HOHETO_NATIVE_HEAD_ID = 0
HOHETO_EYEBROW_ID = 930300
HOHETO_EYE_WHITE_ID = 930301
HOHETO_IRIS_IDS = (930302, 930303)
HOHETO_EYELINE_UP_ID = 930304
HOHETO_EYELINE_DOWN_ID = 930305
HOHETO_NOSE_ID = 930306
KSOX_PLUGIN_GUID = "KSOX"
KSOX_PLUGIN_VERSION = 2
MATERIAL_EDITOR_PLUGIN_GUID = "com.deathweasel.bepinex.materialeditor"
MATERIAL_EDITOR_PLUGIN_VERSION = 0
MATERIAL_EDITOR_FACE_OBJECT_TYPE = 4
FACE_MATERIAL_PRESET_ALLOWLIST = {
    "cf_m_face_00",
    "cf_m_mayuge_00",
    "cf_m_eyeline_00_up",
    "cf_m_eyeline_kage",
    "cf_m_eyeline_down",
    "cf_m_hitomi_00",
    "cf_m_sirome_00",
    "cf_m_noseline_00",
}
FACE_MATERIAL_TEXTURE_PROPERTIES = {
    # Koikatu generates and tints the face MainTex at runtime. Replacing it
    # with a static image breaks the face/body skin-colour contract.
    "cf_m_face_00": {"DetailMask"},
}
FACE_MATERIAL_FLOAT_PROPERTIES = {
    "cf_m_face_00": {
        "1st_ShadeColor_Feather",
        "1st_ShadeColor_Step",
        "2nd_ShadeColor_Feather",
        "2nd_ShadeColor_Step",
        "DetailNormalMapScale",
        "HighColor_Power",
        "Is_BlendAddToHiColor",
        "OutlineAdjust",
        "ShadowExtend",
        "SpeclarHeight",
        "SpecularPower",
        "Tweak_SystemShadowsLevel",
        "linewidth",
        "rimV",
        "rimpower",
    },
}
FACE_MATERIAL_COLOR_PROPERTIES = {
    "cf_m_face_00": {
        "1st_ShadeColor",
        "2nd_ShadeColor",
        "BaseColor",
        "HighColor",
        "ShadowColor",
        "SpecularColor",
        "linecolor",
        "skinshadow",
    },
}
FACE_MATERIAL_SHADER_NAMES = {
    "cf_m_face_00": {"Shader Forge/main_skin", "xukmi/SkinPlus", "KKUTS"},
}
FACE_MATERIAL_PRESET_HEAD_IDS = {HOHETO_NATIVE_HEAD_ID, AFU_HEADMOD_ID}
MAKER_FACE_PRESET_HEAD_IDS = {HOHETO_NATIVE_HEAD_ID, AFU_HEADMOD_ID}
KSOX_FACE_OVER = 2
KSOX_EYE_OVER_LEFT = 8
KSOX_EYE_OVER_RIGHT = 10
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
KSOX_TEXTURE_TYPES = {
    1: "body_over",
    2: "face_over",
    3: "body_under",
    4: "face_under",
    5: "eye_under_both",
    6: "eye_over_both",
    7: "eye_under_left",
    8: "eye_over_left",
    9: "eye_under_right",
    10: "eye_over_right",
    20: "eyebrow_under",
    30: "eyeline_under",
}
MAKER_FACE_ID_FIELDS = {
    "skinId",
    "detailId",
    "eyebrowId",
    "noseId",
    "hlUpId",
    "hlDownId",
    "whiteId",
    "eyelineUpId",
    "eyelineDownId",
    "moleId",
    "lipLineId",
}
MAKER_FACE_COLOR_FIELDS = {
    "eyebrowColor",
    "hlUpColor",
    "hlDownColor",
    "whiteBaseColor",
    "whiteSubColor",
    "eyelineColor",
    "moleColor",
    "lipLineColor",
}
MAKER_FACE_FLOAT_FIELDS = {
    "detailPower",
    "cheekGlossPower",
    "lipGlossPower",
    "pupilWidth",
    "pupilHeight",
    "pupilX",
    "pupilY",
    "hlUpY",
    "hlDownY",
    "eyelineUpWeight",
}
MAKER_FACE_BOOL_FIELDS = {"doubleTooth"}
MAKER_FACE_MAKEUP_ID_FIELDS = {"eyeshadowId", "cheekId", "lipId"}
MAKER_FACE_MAKEUP_COLOR_FIELDS = {"eyeshadowColor", "cheekColor", "lipColor"}
MAKER_FACE_PUPIL_ID_FIELDS = {"id", "gradMaskId"}
MAKER_FACE_PUPIL_COLOR_FIELDS = {"baseColor", "subColor"}
MAKER_FACE_PUPIL_FLOAT_FIELDS = {"gradBlend"}


def load_card(path: str | Path) -> KoikatuCharaData:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)
    return KoikatuCharaData.load(str(source))


def _as_float32(value: float) -> float:
    """Match the float storage used by Koikatu's serialized addMove values."""
    return struct.unpack("<f", struct.pack("<f", float(value)))[0]


def load_maker_face_preset(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != "kkchara.maker-face-preset.v1":
        raise ValueError("unsupported Maker face preset schema")
    return payload


def load_face_material_preset(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != "kkchara.face-material-preset.v1":
        raise ValueError("unsupported face material preset schema")
    return payload


def _material_editor_texture_id(dictionary: dict[int, bytes], png_data: bytes) -> int:
    for texture_id, existing in dictionary.items():
        if isinstance(texture_id, int) and existing == png_data:
            return texture_id
    integer_ids = [texture_id for texture_id in dictionary if isinstance(texture_id, int)]
    return max(integer_ids, default=0) + 1


def apply_face_material_textures(
    kkex: dict[str, Any],
    textures: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Apply allowlisted face texture replacements to Material Editor atomically."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    if not isinstance(textures, list) or not textures:
        raise ValueError("face material preset textures must be a non-empty array")

    normalized = []
    seen = set()
    for item in textures:
        if not isinstance(item, dict):
            raise ValueError("each face material texture must be an object")
        unknown = sorted(set(item) - {"material", "property", "png_data", "path"})
        if unknown:
            raise ValueError(f"unsupported face material texture fields: {', '.join(unknown)}")
        material = item.get("material")
        property_name = item.get("property")
        png_data = item.get("png_data")
        if material not in FACE_MATERIAL_PRESET_ALLOWLIST:
            raise ValueError(f"unsupported face material: {material}")
        allowed_properties = FACE_MATERIAL_TEXTURE_PROPERTIES.get(material, {"MainTex"})
        if property_name not in allowed_properties:
            raise ValueError(f"unsupported face material texture property: {material}.{property_name}")
        mapping_key = (material, property_name)
        if mapping_key in seen:
            raise ValueError(f"duplicate face material mapping: {material}.{property_name}")
        if not isinstance(png_data, bytes) or not png_data.startswith(PNG_SIGNATURE):
            raise ValueError(f"face material texture for {material} is not a PNG byte stream")
        seen.add(mapping_key)
        normalized.append((material, property_name, png_data, item.get("path")))

    updated = copy.deepcopy(kkex)
    existing = updated.get(MATERIAL_EDITOR_PLUGIN_GUID)
    if existing is None:
        data: dict[str, Any] = {
            "TextureDictionary": {},
            "RendererPropertyList": [],
            "MaterialFloatPropertyList": [],
            "MaterialColorPropertyList": [],
            "MaterialTexturePropertyList": [],
            "MaterialShaderList": [],
        }
    else:
        if (
            not isinstance(existing, list)
            or len(existing) != 2
            or existing[0] != MATERIAL_EDITOR_PLUGIN_VERSION
            or not isinstance(existing[1], dict)
        ):
            raise ValueError("Material Editor payload has an unsupported structure or version")
        data = copy.deepcopy(existing[1])
    for key in (
        "RendererPropertyList",
        "MaterialFloatPropertyList",
        "MaterialColorPropertyList",
        "MaterialTexturePropertyList",
        "MaterialShaderList",
    ):
        value = data.setdefault(key, [])
        if not isinstance(value, list):
            raise ValueError(f"Material Editor {key} is not an array")
    dictionary = data.setdefault("TextureDictionary", {})
    if not isinstance(dictionary, dict):
        raise ValueError("Material Editor TextureDictionary is not a map")
    if any(not isinstance(key, int) or not isinstance(value, bytes) for key, value in dictionary.items()):
        raise ValueError("Material Editor TextureDictionary contains an unsupported entry")

    mappings = data["MaterialTexturePropertyList"]
    changes = []
    for material, property_name, png_data, source_path in normalized:
        texture_id = _material_editor_texture_id(dictionary, png_data)
        dictionary[texture_id] = png_data
        matching = [
            entry
            for entry in mappings
            if isinstance(entry, dict)
            and entry.get("ObjectType") == MATERIAL_EDITOR_FACE_OBJECT_TYPE
            and entry.get("CoordinateIndex") == 0
            and entry.get("Slot") == 0
            and entry.get("MaterialName") == material
            and entry.get("Property") == property_name
        ]
        if len(matching) > 1:
            raise ValueError(f"Material Editor contains duplicate mappings for {material}.{property_name}")
        old_texture_id = matching[0].get("TexID") if matching else None
        if matching:
            matching[0]["TexID"] = texture_id
        else:
            mappings.append(
                {
                    "ObjectType": MATERIAL_EDITOR_FACE_OBJECT_TYPE,
                    "CoordinateIndex": 0,
                    "Slot": 0,
                    "MaterialName": material,
                    "Property": property_name,
                    "TexID": texture_id,
                    "Offset": None,
                    "OffsetOriginal": None,
                    "Scale": None,
                    "ScaleOriginal": None,
                }
            )
        changes.append(
            {
                "material": material,
                "property": property_name,
                "texture_id": texture_id,
                "old_texture_id": old_texture_id,
                "texture_sha256": hashlib.sha256(png_data).hexdigest().upper(),
                "texture_bytes": len(png_data),
                "source": str(source_path) if source_path is not None else None,
            }
        )

    updated[MATERIAL_EDITOR_PLUGIN_GUID] = [MATERIAL_EDITOR_PLUGIN_VERSION, data]
    kkex.clear()
    kkex.update(updated)
    return changes


def _material_editor_property_value(value: Any, name: str) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return format(number, ".9g")


def apply_face_material_properties(
    kkex: dict[str, Any],
    *,
    floats: list[dict[str, Any]] | None = None,
    colors: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Apply a restricted stock-face shader style without touching geometry or other KKEx plugins."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    floats = [] if floats is None else floats
    colors = [] if colors is None else colors
    if not isinstance(floats, list) or not isinstance(colors, list) or not (floats or colors):
        raise ValueError("face material properties must include at least one float or color")

    updated = copy.deepcopy(kkex)
    existing = updated.get(MATERIAL_EDITOR_PLUGIN_GUID)
    if existing is None:
        data: dict[str, Any] = {
            "TextureDictionary": {},
            "RendererPropertyList": [],
            "MaterialFloatPropertyList": [],
            "MaterialColorPropertyList": [],
            "MaterialTexturePropertyList": [],
            "MaterialShaderList": [],
        }
    else:
        if (
            not isinstance(existing, list)
            or len(existing) != 2
            or existing[0] != MATERIAL_EDITOR_PLUGIN_VERSION
            or not isinstance(existing[1], dict)
        ):
            raise ValueError("Material Editor payload has an unsupported structure or version")
        data = copy.deepcopy(existing[1])
    for key in (
        "RendererPropertyList",
        "MaterialFloatPropertyList",
        "MaterialColorPropertyList",
        "MaterialTexturePropertyList",
        "MaterialShaderList",
    ):
        value = data.setdefault(key, [])
        if not isinstance(value, list):
            raise ValueError(f"Material Editor {key} is not an array")
    dictionary = data.setdefault("TextureDictionary", {})
    if not isinstance(dictionary, dict):
        raise ValueError("Material Editor TextureDictionary is not a map")

    changes: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for kind, requested, list_name, allowlist in (
        ("float", floats, "MaterialFloatPropertyList", FACE_MATERIAL_FLOAT_PROPERTIES),
        ("color", colors, "MaterialColorPropertyList", FACE_MATERIAL_COLOR_PROPERTIES),
    ):
        mappings = data[list_name]
        for item in requested:
            if not isinstance(item, dict):
                raise ValueError(f"each face material {kind} must be an object")
            unknown = sorted(set(item) - {"material", "property", "value", "original"})
            if unknown:
                raise ValueError(f"unsupported face material {kind} fields: {', '.join(unknown)}")
            material = item.get("material")
            property_name = item.get("property")
            if material not in allowlist or property_name not in allowlist[material]:
                raise ValueError(f"unsupported face material {kind}: {material}.{property_name}")
            key = (kind, material, property_name)
            if key in seen:
                raise ValueError(f"duplicate face material {kind}: {material}.{property_name}")
            seen.add(key)
            if kind == "float":
                value = _material_editor_property_value(item.get("value"), f"{material}.{property_name}.value")
                original = _material_editor_property_value(item.get("original"), f"{material}.{property_name}.original")
            else:
                value = _validate_color(f"{material}.{property_name}.value", item.get("value"))
                original = _validate_color(f"{material}.{property_name}.original", item.get("original"))
            matching = [
                entry
                for entry in mappings
                if isinstance(entry, dict)
                and entry.get("ObjectType") == MATERIAL_EDITOR_FACE_OBJECT_TYPE
                and entry.get("CoordinateIndex") == 0
                and entry.get("Slot") == 0
                and entry.get("MaterialName") == material
                and entry.get("Property") == property_name
            ]
            if len(matching) > 1:
                raise ValueError(f"Material Editor contains duplicate mappings for {material}.{property_name}")
            old_value = matching[0].get("Value") if matching else None
            if matching:
                matching[0]["Value"] = value
            else:
                mappings.append(
                    {
                        "ObjectType": MATERIAL_EDITOR_FACE_OBJECT_TYPE,
                        "CoordinateIndex": 0,
                        "Slot": 0,
                        "MaterialName": material,
                        "Property": property_name,
                        "Value": value,
                        "ValueOriginal": original,
                    }
                )
            changes.append(
                {
                    "kind": kind,
                    "material": material,
                    "property": property_name,
                    "old_value": old_value,
                    "value": value,
                    "original": original,
                }
            )

    updated[MATERIAL_EDITOR_PLUGIN_GUID] = [MATERIAL_EDITOR_PLUGIN_VERSION, data]
    kkex.clear()
    kkex.update(updated)
    return changes


def apply_face_material_shaders(
    kkex: dict[str, Any],
    shaders: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Apply an allowlisted face shader swap while preserving dynamic skin textures."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    if not isinstance(shaders, list) or not shaders:
        raise ValueError("face material shaders must be a non-empty array")

    normalized: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for item in shaders:
        if not isinstance(item, dict):
            raise ValueError("each face material shader must be an object")
        unknown = sorted(set(item) - {"material", "shader", "original"})
        if unknown:
            raise ValueError(f"unsupported face material shader fields: {', '.join(unknown)}")
        material = item.get("material")
        shader = item.get("shader")
        original = item.get("original")
        if material not in FACE_MATERIAL_SHADER_NAMES:
            raise ValueError(f"unsupported face material shader target: {material}")
        if shader not in FACE_MATERIAL_SHADER_NAMES[material]:
            raise ValueError(f"unsupported face material shader: {material}.{shader}")
        if original != "Shader Forge/main_skin":
            raise ValueError("face material shader original must be Shader Forge/main_skin")
        if material in seen:
            raise ValueError(f"duplicate face material shader target: {material}")
        seen.add(material)
        normalized.append((material, shader, original))

    updated = copy.deepcopy(kkex)
    existing = updated.get(MATERIAL_EDITOR_PLUGIN_GUID)
    if existing is None:
        data: dict[str, Any] = {
            "TextureDictionary": {},
            "RendererPropertyList": [],
            "MaterialFloatPropertyList": [],
            "MaterialColorPropertyList": [],
            "MaterialTexturePropertyList": [],
            "MaterialShaderList": [],
        }
    else:
        if (
            not isinstance(existing, list)
            or len(existing) != 2
            or existing[0] != MATERIAL_EDITOR_PLUGIN_VERSION
            or not isinstance(existing[1], dict)
        ):
            raise ValueError("Material Editor payload has an unsupported structure or version")
        data = copy.deepcopy(existing[1])
    for key in (
        "RendererPropertyList",
        "MaterialFloatPropertyList",
        "MaterialColorPropertyList",
        "MaterialTexturePropertyList",
        "MaterialShaderList",
    ):
        value = data.setdefault(key, [])
        if not isinstance(value, list):
            raise ValueError(f"Material Editor {key} is not an array")
    dictionary = data.setdefault("TextureDictionary", {})
    if not isinstance(dictionary, dict):
        raise ValueError("Material Editor TextureDictionary is not a map")

    mappings = data["MaterialShaderList"]
    changes = []
    for material, shader, original in normalized:
        matching = [
            entry
            for entry in mappings
            if isinstance(entry, dict)
            and entry.get("ObjectType") == MATERIAL_EDITOR_FACE_OBJECT_TYPE
            and entry.get("CoordinateIndex") == 0
            and entry.get("Slot") == 0
            and entry.get("MaterialName") == material
        ]
        if len(matching) > 1:
            raise ValueError(f"Material Editor contains duplicate shader mappings for {material}")
        old_shader = matching[0].get("ShaderName") if matching else None
        values = {
            "ShaderName": shader,
            "ShaderNameOriginal": original,
            "RenderQueue": None,
            "RenderQueueOriginal": None,
        }
        if matching:
            matching[0].update(values)
        else:
            mappings.append(
                {
                    "ObjectType": MATERIAL_EDITOR_FACE_OBJECT_TYPE,
                    "CoordinateIndex": 0,
                    "Slot": 0,
                    "MaterialName": material,
                    **values,
                }
            )
        changes.append(
            {
                "kind": "shader",
                "material": material,
                "old_shader": old_shader,
                "shader": shader,
                "original": original,
            }
        )

    updated[MATERIAL_EDITOR_PLUGIN_GUID] = [MATERIAL_EDITOR_PLUGIN_VERSION, data]
    kkex.clear()
    kkex.update(updated)
    return changes


def _validate_color(name: str, value: Any) -> list[float]:
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError(f"{name} must contain four RGBA values")
    result = []
    for component in value:
        number = float(component)
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ValueError(f"{name} RGBA values must be finite and inside 0..1")
        result.append(_float32(number))
    return result


def _float32(value: float) -> float:
    """Normalize a number to the precision used by Koikatu card MessagePack data."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def apply_maker_face_preset(face: dict[str, Any], preset: dict[str, Any]) -> list[dict[str, Any]]:
    """Apply an allowlisted Maker face-material preset atomically."""
    if not isinstance(face, dict):
        raise ValueError("Custom.face is missing")
    if not isinstance(preset, dict) or preset.get("schema") != "kkchara.maker-face-preset.v1":
        raise ValueError("unsupported Maker face preset schema")
    unknown_top = sorted(set(preset) - {"schema", "metadata", "required_head_id", "face", "baseMakeup", "pupils"})
    if unknown_top:
        raise ValueError(f"unsupported Maker face preset fields: {', '.join(unknown_top)}")
    required_head_id = int(preset.get("required_head_id", HOHETO_NATIVE_HEAD_ID))
    if required_head_id not in MAKER_FACE_PRESET_HEAD_IDS:
        raise ValueError("Maker face preset required_head_id must be 0 or 931000")
    if int(face.get("headId", -1)) != required_head_id:
        raise ValueError(f"Maker face preset requires Head ID {required_head_id}")

    requested_face = preset.get("face", {})
    requested_makeup = preset.get("baseMakeup", {})
    requested_pupils = preset.get("pupils")
    if not isinstance(requested_face, dict) or not isinstance(requested_makeup, dict):
        raise ValueError("Maker face preset face and baseMakeup fields must be objects")
    if requested_pupils is not None and (
        not isinstance(requested_pupils, list)
        or len(requested_pupils) != 2
        or any(not isinstance(pupil, dict) for pupil in requested_pupils)
    ):
        raise ValueError("Maker face preset pupils must contain exactly two objects")
    allowed_face = MAKER_FACE_ID_FIELDS | MAKER_FACE_COLOR_FIELDS | MAKER_FACE_FLOAT_FIELDS | MAKER_FACE_BOOL_FIELDS
    unknown_face = sorted(set(requested_face) - allowed_face)
    unknown_makeup = sorted(set(requested_makeup) - MAKER_FACE_MAKEUP_ID_FIELDS - MAKER_FACE_MAKEUP_COLOR_FIELDS)
    if unknown_face:
        raise ValueError(f"unsupported Maker face fields: {', '.join(unknown_face)}")
    if unknown_makeup:
        raise ValueError(f"unsupported Maker makeup fields: {', '.join(unknown_makeup)}")
    if not requested_face and not requested_makeup and requested_pupils is None:
        raise ValueError("Maker face preset contains no changes")
    if not isinstance(face.get("baseMakeup"), dict):
        raise ValueError("Custom.face.baseMakeup is missing")

    updated = copy.deepcopy(face)
    changes = []
    for name, raw_value in requested_face.items():
        if name in MAKER_FACE_ID_FIELDS:
            if isinstance(raw_value, bool) or not isinstance(raw_value, int) or raw_value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
            value: Any = raw_value
        elif name in MAKER_FACE_COLOR_FIELDS:
            value = _validate_color(name, raw_value)
        elif name in MAKER_FACE_FLOAT_FIELDS:
            value = float(raw_value)
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be finite and inside 0..1")
            value = _float32(value)
        else:
            if not isinstance(raw_value, bool):
                raise ValueError(f"{name} must be a boolean")
            value = raw_value
        if name not in updated:
            raise ValueError(f"Custom.face does not contain {name}")
        changes.append({"field": name, "before": copy.deepcopy(updated[name]), "after": copy.deepcopy(value)})
        updated[name] = value

    makeup = updated["baseMakeup"]
    for name, raw_value in requested_makeup.items():
        if name in MAKER_FACE_MAKEUP_ID_FIELDS:
            if isinstance(raw_value, bool) or not isinstance(raw_value, int) or raw_value < 0:
                raise ValueError(f"baseMakeup.{name} must be a non-negative integer")
            value = raw_value
        else:
            value = _validate_color(f"baseMakeup.{name}", raw_value)
        if name not in makeup:
            raise ValueError(f"Custom.face.baseMakeup does not contain {name}")
        changes.append(
            {
                "field": f"baseMakeup.{name}",
                "before": copy.deepcopy(makeup[name]),
                "after": copy.deepcopy(value),
            }
        )
        makeup[name] = value

    if requested_pupils is not None:
        pupils = updated.get("pupil")
        if not isinstance(pupils, list) or len(pupils) != 2:
            raise ValueError("Custom.face.pupil must contain exactly two eyes")
        allowed_pupil = MAKER_FACE_PUPIL_ID_FIELDS | MAKER_FACE_PUPIL_COLOR_FIELDS | MAKER_FACE_PUPIL_FLOAT_FIELDS
        for index, (pupil, requested) in enumerate(zip(pupils, requested_pupils, strict=True)):
            unknown_pupil = sorted(set(requested) - allowed_pupil)
            if unknown_pupil:
                raise ValueError(f"unsupported Maker pupil fields for eye {index}: {', '.join(unknown_pupil)}")
            for name, raw_value in requested.items():
                if name in MAKER_FACE_PUPIL_ID_FIELDS:
                    if isinstance(raw_value, bool) or not isinstance(raw_value, int) or raw_value < 0:
                        raise ValueError(f"pupils[{index}].{name} must be a non-negative integer")
                    value = raw_value
                elif name in MAKER_FACE_PUPIL_COLOR_FIELDS:
                    value = _validate_color(f"pupils[{index}].{name}", raw_value)
                else:
                    value = float(raw_value)
                    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                        raise ValueError(f"pupils[{index}].{name} must be finite and inside 0..1")
                    value = _float32(value)
                if name not in pupil:
                    raise ValueError(f"Custom.face.pupil[{index}] does not contain {name}")
                changes.append(
                    {
                        "field": f"pupils[{index}].{name}",
                        "before": copy.deepcopy(pupil[name]),
                        "after": copy.deepcopy(value),
                    }
                )
                pupil[name] = value

    face.clear()
    face.update(updated)
    return changes


def _named_values(names: tuple[str, ...], values: list[float]) -> list[dict[str, Any]]:
    return [
        {"index": index, "name": name, "value": float(value)}
        for index, (name, value) in enumerate(zip(names, values, strict=True))
    ]


def _pushup_body_data(card: KoikatuCharaData) -> dict[str, Any] | None:
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        return None

    payload = card["KKEx"].data.get(PUSHUP_PLUGIN_GUID)
    if payload is None:
        return None
    if not isinstance(payload, list) or len(payload) <= 1 or not isinstance(payload[1], dict):
        raise ValueError("Pushup KKEx payload has an unsupported structure")

    body_data = payload[1].get("Pushup_BodyData")
    if not isinstance(body_data, dict):
        raise ValueError("Pushup KKEx payload does not contain a valid Pushup_BodyData map")
    return body_data


def sync_pushup_body_data(card: KoikatuCharaData, body_values: list[float]) -> bool:
    if len(body_values) != len(BODY_SLIDERS):
        raise ValueError(f"expected {len(BODY_SLIDERS)} body sliders, got {len(body_values)}")

    body_data = _pushup_body_data(card)
    if body_data is None:
        return False

    missing = [name for name, _index in PUSHUP_BODY_FIELDS if name not in body_data]
    if missing:
        raise ValueError(f"Pushup_BodyData is missing required fields: {', '.join(missing)}")

    for name, index in PUSHUP_BODY_FIELDS:
        body_data[name] = float(body_values[index])
    return True


def apply_hoheto_asset_selection(custom: dict[str, Any], coordinates: list[dict[str, Any]]) -> None:
    """Select the packaged Hoheto assets without touching sliders or extension data."""
    if not isinstance(custom.get("face"), dict) or "headId" not in custom["face"]:
        raise ValueError("Custom.face.headId is missing")
    if not coordinates:
        raise ValueError("card does not contain any clothing coordinates")

    for index, coordinate in enumerate(coordinates):
        clothes = coordinate.get("clothes")
        accessory = coordinate.get("accessory")
        clothes_parts = clothes.get("parts") if isinstance(clothes, dict) else None
        accessory_parts = accessory.get("parts") if isinstance(accessory, dict) else None
        if not isinstance(clothes_parts, list) or len(clothes_parts) < len(HOHETO_CLOTHES_IDS):
            raise ValueError(f"coordinate {index} does not contain nine clothing parts")
        if not isinstance(accessory_parts, list) or len(accessory_parts) < len(HOHETO_ACCESSORIES):
            raise ValueError(f"coordinate {index} does not contain three accessory parts")
        if any(not isinstance(part, dict) or "id" not in part for part in clothes_parts[:9]):
            raise ValueError(f"coordinate {index} has an unsupported clothing-part structure")
        required_accessory_keys = {"type", "id", "parentKey"}
        if any(
            not isinstance(part, dict) or not required_accessory_keys.issubset(part) for part in accessory_parts[:3]
        ):
            raise ValueError(f"coordinate {index} has an unsupported accessory-part structure")

    custom["face"]["headId"] = HOHETO_HEAD_ID
    for coordinate in coordinates:
        for part, item_id in zip(coordinate["clothes"]["parts"], HOHETO_CLOTHES_IDS, strict=False):
            part["id"] = item_id
        for part, (category, item_id, parent_key) in zip(
            coordinate["accessory"]["parts"], HOHETO_ACCESSORIES, strict=False
        ):
            part["type"] = category
            part["id"] = item_id
            part["parentKey"] = parent_key


def apply_afu_headmod_selection(custom: dict[str, Any]) -> None:
    """Select the geometry-only Afu experimental Head Type without changing face parameters."""
    face = custom.get("face")
    if not isinstance(face, dict) or "headId" not in face:
        raise ValueError("Custom.face.headId is missing")
    face["headId"] = AFU_HEADMOD_ID


def apply_hoheto_hair_selection(
    custom: dict[str, Any],
    coordinates: list[dict[str, Any]],
    kkex: dict[str, Any],
) -> None:
    """Select No Hair plus the complete Hoheto Accessory Hair in every coordinate."""
    hair = custom.get("hair")
    hair_parts = hair.get("parts") if isinstance(hair, dict) else None
    if not isinstance(hair_parts, list) or len(hair_parts) < len(HOHETO_NO_HAIR_IDS):
        raise ValueError("Custom.hair does not contain four native hair parts")
    required_hair_keys = {"id", "baseColor", "startColor", "endColor", "outlineColor"}
    if any(not isinstance(part, dict) or not required_hair_keys.issubset(part) for part in hair_parts[:4]):
        raise ValueError("Custom.hair has an unsupported native hair-part structure")
    if not coordinates:
        raise ValueError("card does not contain any clothing coordinates")

    required_accessory_keys = {"type", "id", "parentKey", "addMove", "color"}
    for index, coordinate in enumerate(coordinates):
        accessory = coordinate.get("accessory")
        parts = accessory.get("parts") if isinstance(accessory, dict) else None
        if not isinstance(parts, list) or not parts:
            raise ValueError(f"coordinate {index} does not contain accessory slot 0")
        if not isinstance(parts[0], dict) or not required_accessory_keys.issubset(parts[0]):
            raise ValueError(f"coordinate {index} has an unsupported accessory slot 0 structure")

    plugin = kkex.get(HAIR_ACCESSORY_CUSTOMIZER_GUID) if isinstance(kkex, dict) else None
    if not isinstance(plugin, list) or len(plugin) < 2 or not isinstance(plugin[1], dict):
        raise ValueError("HairAccessoryCustomizer KKEx payload has an unsupported structure")
    hair_accessories = plugin[1].get("HairAccessories")
    if not isinstance(hair_accessories, dict):
        raise ValueError("HairAccessoryCustomizer payload does not contain HairAccessories")
    for index in range(len(coordinates)):
        if index in hair_accessories and not isinstance(hair_accessories[index], dict):
            raise ValueError(f"HairAccessoryCustomizer coordinate {index} has an unsupported structure")

    for part, item_id in zip(hair_parts, HOHETO_NO_HAIR_IDS, strict=False):
        part["id"] = item_id
        for field, color in HOHETO_HAIR_COLORS.items():
            part[field] = list(color)
    category, item_id, parent_key = HOHETO_HAIR_ACCESSORY
    for index, coordinate in enumerate(coordinates):
        part = coordinate["accessory"]["parts"][0]
        part["type"] = category
        part["id"] = item_id
        part["parentKey"] = parent_key
        part["addMove"] = copy.deepcopy(HOHETO_HAIR_ACCESSORY_ADD_MOVE)
        part["color"] = copy.deepcopy(HOHETO_HAIR_ACCESSORY_COLORS)
        coordinate_hair = hair_accessories.setdefault(index, {})
        coordinate_hair[0] = {
            "HairGloss": False,
            "ColorMatch": True,
            "OutlineColor": list(HOHETO_HAIR_OUTLINE_COLOR),
            "AccessoryColor": list(HOHETO_HAIR_NEUTRAL_COLOR),
            "HairLength": 0.0,
        }


def apply_hair_accessory_transform(
    coordinates: list[dict[str, Any]],
    position: list[float],
    rotation: list[float],
    scale: list[float],
    *,
    slot: int = 0,
    expected_type: int | None = None,
    expected_id: int | None = None,
    expected_parent_key: str | None = None,
) -> int:
    """Apply one Maker accessory transform to every clothing coordinate.

    This compatibility helper writes the same transform to both corrections.
    """
    correction = {"position": position, "rotation": rotation, "scale": scale}
    return apply_hair_accessory_corrections(
        coordinates,
        [correction, correction],
        slot=slot,
        expected_type=expected_type,
        expected_id=expected_id,
        expected_parent_key=expected_parent_key,
    )


def apply_hair_accessory_corrections(
    coordinates: list[dict[str, Any]],
    corrections: list[dict[str, list[float]]],
    *,
    slot: int = 0,
    expected_type: int | None = None,
    expected_id: int | None = None,
    expected_parent_key: str | None = None,
) -> int:
    """Apply the two independently measured Maker addMove corrections.

    Full-character accessory prefabs can evaluate the first correction in more
    than one nested ``N_move`` transform.  Keeping correction 0 and 1 separate
    preserves the exact runtime readback instead of silently copying one value
    into both entries.
    """
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("card does not contain any clothing coordinates")
    if not isinstance(corrections, list) or len(corrections) != 2:
        raise ValueError("hair accessory requires exactly two addMove corrections")
    normalized = []
    for index, correction in enumerate(corrections):
        if not isinstance(correction, dict):
            raise ValueError(f"hair accessory correction {index} is invalid")
        values = tuple(correction.get(key) for key in ("position", "rotation", "scale"))
        if any(not isinstance(item, list) or len(item) != 3 for item in values):
            raise ValueError(
                f"hair accessory correction {index} position, rotation, and scale must contain three values"
            )
        if any(not math.isfinite(float(item)) for vector in values for item in vector):
            raise ValueError(f"hair accessory correction {index} contains a non-finite value")
        if any(float(item) < 0.01 for item in values[2]):
            raise ValueError(f"hair accessory correction {index} scale must stay positive")
        normalized.append(values)
    if slot < 0:
        raise ValueError("hair accessory slot must be non-negative")

    prepared: list[dict[str, Any]] = []
    for index, coordinate in enumerate(coordinates):
        accessory = coordinate.get("accessory") if isinstance(coordinate, dict) else None
        parts = accessory.get("parts") if isinstance(accessory, dict) else None
        if not isinstance(parts, list) or slot >= len(parts):
            raise ValueError(f"coordinate {index} does not contain accessory slot {slot}")
        part = parts[slot]
        if not isinstance(part, dict):
            raise ValueError(f"coordinate {index} accessory slot {slot} is invalid")
        if expected_type is not None and int(part.get("type", -1)) != int(expected_type):
            raise ValueError(f"coordinate {index} accessory type does not match the calibration guard")
        if expected_id is not None and int(part.get("id", -1)) != int(expected_id):
            raise ValueError(f"coordinate {index} accessory ID does not match the calibration guard")
        if expected_parent_key is not None and str(part.get("parentKey", "")) != str(expected_parent_key):
            raise ValueError(f"coordinate {index} accessory parent does not match the calibration guard")
        add_move = part.get("addMove")
        if not isinstance(add_move, list) or len(add_move) < 3 or not isinstance(add_move[2], list):
            raise ValueError(f"coordinate {index} accessory slot {slot} has an unsupported addMove")
        entries = add_move[2]
        if len(entries) < 6 or any(not isinstance(entry, list) or len(entry) != 3 for entry in entries[:6]):
            raise ValueError(f"coordinate {index} accessory slot {slot} has an unsupported addMove")
        prepared.append(part)

    replacement = []
    for position, rotation, scale in normalized:
        replacement.extend(
            [
                [_as_float32(item) for item in position],
                [_as_float32(item) for item in rotation],
                [_as_float32(item) for item in scale],
            ]
        )
    for part in prepared:
        part["addMove"][2][:6] = copy.deepcopy(replacement)
    return len(prepared)


def _ksox_texture_id(data: dict[str, Any], png_data: bytes) -> int:
    for key, value in data.items():
        if key.startswith("_TextureID_") and value == png_data:
            try:
                return int(key.removeprefix("_TextureID_"))
            except ValueError:
                continue

    occupied: set[int] = set()
    for key in data:
        if not key.startswith("_TextureID_"):
            continue
        try:
            occupied.add(int(key.removeprefix("_TextureID_")))
        except ValueError:
            continue
    digest = hashlib.sha256(png_data).digest()
    candidate = 1000 + int.from_bytes(digest[:4], "big") % 8990
    while candidate in occupied:
        candidate += 1
        if candidate >= 9990:
            candidate = 1000
    return candidate


def extract_consistent_ksox_texture_layer(
    kkex: dict[str, Any],
    texture_type: int,
) -> dict[str, Any]:
    """Extract one exact PNG layer that is consistently mapped in every source coordinate."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a readable map")
    existing = kkex.get(KSOX_PLUGIN_GUID)
    if (
        not isinstance(existing, list)
        or len(existing) != 2
        or existing[0] != KSOX_PLUGIN_VERSION
        or not isinstance(existing[1], dict)
    ):
        raise ValueError("source KSOX payload has an unsupported structure or version")
    data = existing[1]
    lookup = data.get("Lookup")
    if not isinstance(lookup, dict) or not lookup:
        raise ValueError("source KSOX Lookup is not a non-empty map")

    coordinates = []
    texture_ids: set[int] = set()
    for coordinate, textures in lookup.items():
        if not isinstance(coordinate, int) or not isinstance(textures, dict):
            raise ValueError("source KSOX Lookup contains an unsupported coordinate entry")
        if any(not isinstance(kind, int) or not isinstance(value, int) for kind, value in textures.items()):
            raise ValueError("source KSOX Lookup contains a non-integer texture mapping")
        if texture_type not in textures:
            raise ValueError(f"source KSOX coordinate {coordinate} does not map texture type {texture_type}")
        coordinates.append(coordinate)
        texture_ids.add(int(textures[texture_type]))

    if len(texture_ids) != 1:
        raise ValueError(f"source KSOX texture type {texture_type} maps multiple texture IDs: {sorted(texture_ids)}")
    texture_id = next(iter(texture_ids))
    png_data = data.get(f"_TextureID_{texture_id}")
    if not isinstance(png_data, bytes) or not png_data.startswith(PNG_SIGNATURE):
        raise ValueError(f"source KSOX texture ID {texture_id} is not a valid PNG byte stream")
    return {
        "texture_type": texture_type,
        "texture_name": KSOX_TEXTURE_TYPES.get(texture_type, "unknown"),
        "texture_id": texture_id,
        "coordinates": sorted(coordinates),
        "png_data": png_data,
        "texture_sha256": hashlib.sha256(png_data).hexdigest().upper(),
        "texture_bytes": len(png_data),
    }


def apply_ksox_face_overlay(kkex: dict[str, Any], png_data: bytes, coordinate_count: int) -> dict[str, Any]:
    """Embed a full native-UV face overlay while preserving unrelated KSOX entries."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    if coordinate_count <= 0:
        raise ValueError("card does not contain any clothing coordinates")
    if not isinstance(png_data, bytes) or not png_data.startswith(PNG_SIGNATURE):
        raise ValueError("Hoheto face overlay is not a valid PNG byte stream")

    existing = kkex.get(KSOX_PLUGIN_GUID)
    if existing is None:
        data: dict[str, Any] = {}
    else:
        if (
            not isinstance(existing, list)
            or len(existing) != 2
            or existing[0] != KSOX_PLUGIN_VERSION
            or not isinstance(existing[1], dict)
        ):
            raise ValueError("KSOX payload has an unsupported structure or version")
        data = copy.deepcopy(existing[1])

    lookup = data.get("Lookup", {})
    if not isinstance(lookup, dict):
        raise ValueError("KSOX Lookup is not a map")
    normalized_lookup = copy.deepcopy(lookup)
    for coordinate, textures in normalized_lookup.items():
        if not isinstance(coordinate, int) or not isinstance(textures, dict):
            raise ValueError("KSOX Lookup contains an unsupported coordinate entry")
        if any(not isinstance(kind, int) or not isinstance(value, int) for kind, value in textures.items()):
            raise ValueError("KSOX Lookup contains a non-integer texture mapping")

    texture_id = _ksox_texture_id(data, png_data)
    data[f"_TextureID_{texture_id}"] = png_data
    for coordinate in range(coordinate_count):
        textures = normalized_lookup.setdefault(coordinate, {})
        textures[KSOX_FACE_OVER] = texture_id
    data["Lookup"] = normalized_lookup
    kkex[KSOX_PLUGIN_GUID] = [KSOX_PLUGIN_VERSION, data]
    return {
        "plugin": KSOX_PLUGIN_GUID,
        "version": KSOX_PLUGIN_VERSION,
        "texture_id": texture_id,
        "texture_sha256": hashlib.sha256(png_data).hexdigest().upper(),
        "texture_bytes": len(png_data),
        "coordinates": list(range(coordinate_count)),
        "texture_type": KSOX_FACE_OVER,
    }


def apply_ksox_eye_overlays(
    kkex: dict[str, Any],
    left_png: bytes,
    right_png: bytes,
    coordinate_count: int,
    *,
    remove_face_over: bool = True,
) -> dict[str, Any]:
    """Embed independent KSOX iris overlays without changing any Maker face selection."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    if coordinate_count <= 0:
        raise ValueError("card does not contain any clothing coordinates")
    for label, png_data in (("left", left_png), ("right", right_png)):
        if not isinstance(png_data, bytes) or not png_data.startswith(PNG_SIGNATURE):
            raise ValueError(f"{label} eye overlay is not a valid PNG byte stream")

    updated_kkex = copy.deepcopy(kkex)
    existing = updated_kkex.get(KSOX_PLUGIN_GUID)
    if existing is None:
        data: dict[str, Any] = {}
    else:
        if (
            not isinstance(existing, list)
            or len(existing) != 2
            or existing[0] != KSOX_PLUGIN_VERSION
            or not isinstance(existing[1], dict)
        ):
            raise ValueError("KSOX payload has an unsupported structure or version")
        data = copy.deepcopy(existing[1])

    lookup = data.get("Lookup", {})
    if not isinstance(lookup, dict):
        raise ValueError("KSOX Lookup is not a map")
    normalized_lookup = copy.deepcopy(lookup)
    removed_face_over_ids: set[int] = set()
    replaced_eye_over_ids: set[int] = set()
    for coordinate, textures in normalized_lookup.items():
        if not isinstance(coordinate, int) or not isinstance(textures, dict):
            raise ValueError("KSOX Lookup contains an unsupported coordinate entry")
        if any(not isinstance(kind, int) or not isinstance(value, int) for kind, value in textures.items()):
            raise ValueError("KSOX Lookup contains a non-integer texture mapping")
        if remove_face_over and KSOX_FACE_OVER in textures:
            removed_face_over_ids.add(int(textures.pop(KSOX_FACE_OVER)))
        for texture_type in (KSOX_EYE_OVER_LEFT, KSOX_EYE_OVER_RIGHT):
            if texture_type in textures:
                replaced_eye_over_ids.add(int(textures[texture_type]))

    left_id = _ksox_texture_id(data, left_png)
    data[f"_TextureID_{left_id}"] = left_png
    right_id = _ksox_texture_id(data, right_png)
    data[f"_TextureID_{right_id}"] = right_png
    for coordinate in range(coordinate_count):
        textures = normalized_lookup.setdefault(coordinate, {})
        textures[KSOX_EYE_OVER_LEFT] = left_id
        textures[KSOX_EYE_OVER_RIGHT] = right_id
    data["Lookup"] = normalized_lookup

    referenced_ids = {int(texture_id) for textures in normalized_lookup.values() for texture_id in textures.values()}
    removed_orphans = []
    for texture_id in sorted((removed_face_over_ids | replaced_eye_over_ids) - referenced_ids):
        key = f"_TextureID_{texture_id}"
        if key in data:
            del data[key]
            removed_orphans.append(texture_id)

    updated_kkex[KSOX_PLUGIN_GUID] = [KSOX_PLUGIN_VERSION, data]
    kkex.clear()
    kkex.update(updated_kkex)
    return {
        "plugin": KSOX_PLUGIN_GUID,
        "version": KSOX_PLUGIN_VERSION,
        "coordinates": list(range(coordinate_count)),
        "left": {
            "texture_type": KSOX_EYE_OVER_LEFT,
            "texture_id": left_id,
            "texture_sha256": hashlib.sha256(left_png).hexdigest().upper(),
            "texture_bytes": len(left_png),
        },
        "right": {
            "texture_type": KSOX_EYE_OVER_RIGHT,
            "texture_id": right_id,
            "texture_sha256": hashlib.sha256(right_png).hexdigest().upper(),
            "texture_bytes": len(right_png),
        },
        "removed_face_over": remove_face_over,
        "removed_orphan_texture_ids": removed_orphans,
    }


def strip_ksox_face_overlays(kkex: dict[str, Any]) -> dict[str, Any]:
    """Remove face/eye KSOX texture layers for a geometry-only validation card."""
    if not isinstance(kkex, dict):
        raise ValueError("KKEx block is not a writable map")
    existing = kkex.get(KSOX_PLUGIN_GUID)
    if existing is None:
        return {"plugin_present": False, "removed_mappings": [], "removed_orphan_texture_ids": []}
    if (
        not isinstance(existing, list)
        or len(existing) != 2
        or existing[0] != KSOX_PLUGIN_VERSION
        or not isinstance(existing[1], dict)
    ):
        raise ValueError("KSOX payload has an unsupported structure or version")

    updated_kkex = copy.deepcopy(kkex)
    data = copy.deepcopy(updated_kkex[KSOX_PLUGIN_GUID][1])
    lookup = data.get("Lookup", {})
    if not isinstance(lookup, dict):
        raise ValueError("KSOX Lookup is not a map")
    face_types = {2, 4, 5, 6, 7, 8, 9, 10, 20, 30}
    removed_mappings = []
    removed_ids: set[int] = set()
    for coordinate, textures in lookup.items():
        if not isinstance(coordinate, int) or not isinstance(textures, dict):
            raise ValueError("KSOX Lookup contains an unsupported coordinate entry")
        if any(not isinstance(kind, int) or not isinstance(value, int) for kind, value in textures.items()):
            raise ValueError("KSOX Lookup contains a non-integer texture mapping")
        for texture_type in sorted(face_types & set(textures)):
            texture_id = int(textures.pop(texture_type))
            removed_ids.add(texture_id)
            removed_mappings.append({"coordinate": coordinate, "texture_type": texture_type, "texture_id": texture_id})

    referenced_ids = {int(texture_id) for textures in lookup.values() for texture_id in textures.values()}
    removed_orphans = []
    for texture_id in sorted(removed_ids - referenced_ids):
        key = f"_TextureID_{texture_id}"
        if key in data:
            del data[key]
            removed_orphans.append(texture_id)
    data["Lookup"] = lookup
    updated_kkex[KSOX_PLUGIN_GUID] = [KSOX_PLUGIN_VERSION, data]
    kkex.clear()
    kkex.update(updated_kkex)
    return {
        "plugin_present": True,
        "removed_mappings": removed_mappings,
        "removed_orphan_texture_ids": removed_orphans,
    }


def apply_hoheto_face_asset_selection(
    custom: dict[str, Any],
    kkex: dict[str, Any],
    png_data: bytes,
    coordinate_count: int,
) -> dict[str, Any]:
    """Select native facial textures and embed the full face skin overlay."""
    if not isinstance(custom, dict) or not isinstance(custom.get("face"), dict):
        raise ValueError("Custom.face is missing")
    face = custom["face"]
    required = {
        "headId",
        "eyebrowId",
        "eyebrowColor",
        "noseId",
        "pupil",
        "whiteId",
        "whiteBaseColor",
        "whiteSubColor",
        "hlUpId",
        "hlUpColor",
        "hlDownId",
        "hlDownColor",
        "eyelineUpId",
        "eyelineDownId",
        "eyelineColor",
    }
    missing = sorted(required - set(face))
    if missing:
        raise ValueError(f"Custom.face is missing required fields: {', '.join(missing)}")
    pupils = face["pupil"]
    if not isinstance(pupils, list) or len(pupils) != 2:
        raise ValueError("Custom.face.pupil must contain exactly two eyes")
    pupil_required = {"id", "baseColor", "subColor", "gradMaskId", "gradBlend"}
    if any(not isinstance(pupil, dict) or not pupil_required.issubset(pupil) for pupil in pupils):
        raise ValueError("Custom.face.pupil has an unsupported structure")

    updated_custom = copy.deepcopy(custom)
    updated_kkex = copy.deepcopy(kkex)
    updated_face = updated_custom["face"]
    white = [1.0, 1.0, 1.0, 1.0]
    transparent_white = [1.0, 1.0, 1.0, 0.0]

    updated_face["headId"] = HOHETO_NATIVE_HEAD_ID
    updated_face["eyebrowId"] = HOHETO_EYEBROW_ID
    updated_face["eyebrowColor"] = white.copy()
    updated_face["noseId"] = HOHETO_NOSE_ID
    for pupil, iris_id in zip(updated_face["pupil"], HOHETO_IRIS_IDS, strict=True):
        pupil["id"] = iris_id
        pupil["baseColor"] = white.copy()
        pupil["subColor"] = white.copy()
        pupil["gradMaskId"] = 0
        pupil["gradBlend"] = 0.0
    updated_face["whiteId"] = HOHETO_EYE_WHITE_ID
    updated_face["whiteBaseColor"] = white.copy()
    updated_face["whiteSubColor"] = white.copy()
    updated_face["hlUpId"] = 0
    updated_face["hlUpColor"] = transparent_white.copy()
    updated_face["hlDownId"] = 0
    updated_face["hlDownColor"] = transparent_white.copy()
    updated_face["eyelineUpId"] = HOHETO_EYELINE_UP_ID
    updated_face["eyelineDownId"] = HOHETO_EYELINE_DOWN_ID
    updated_face["eyelineColor"] = white.copy()
    overlay = apply_ksox_face_overlay(updated_kkex, png_data, coordinate_count)

    custom.clear()
    custom.update(updated_custom)
    kkex.clear()
    kkex.update(updated_kkex)
    return overlay


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _asset_selection_summary(card: KoikatuCharaData) -> dict[str, Any]:
    custom = card["Custom"].data
    coordinates = card["Coordinate"].data
    return {
        "head_id": int(custom["face"]["headId"]),
        "coordinates": [
            {
                "index": index,
                "clothes_ids": [int(part["id"]) for part in coordinate["clothes"]["parts"]],
                "accessories": [
                    {
                        "slot": slot,
                        "type": int(part["type"]),
                        "id": int(part["id"]),
                        "parent_key": str(part["parentKey"]),
                    }
                    for slot, part in enumerate(coordinate["accessory"]["parts"])
                    if int(part["id"]) != 0
                ],
            }
            for index, coordinate in enumerate(coordinates)
        ],
    }


def apply_hoheto_assets_to_card(
    template_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    card = load_card(template)
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    apply_hoheto_asset_selection(card["Custom"].data, card["Coordinate"].data)
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified_card = load_card(output)
    verified_blocks = {name: verified_card[name].data for name in verified_card.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Hoheto-only transformation")
    if verified_card.image != source_image or verified_card.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Hoheto asset selection")

    unchanged_blocks = [
        name
        for name in source_blocks
        if name not in {"Custom", "Coordinate"} and source_blocks[name] == verified_blocks[name]
    ]
    expected_unchanged = set(source_blocks) - {"Custom", "Coordinate"}
    if set(unchanged_blocks) != expected_unchanged:
        raise RuntimeError("an unrelated card data block changed during Hoheto asset selection")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.hoheto-card-deployment.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "unchanged_blocks": unchanged_blocks,
        "preview_images_preserved": True,
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified_blocks["Custom"]["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified_blocks["Custom"]["body"]["shapeValueBody"]
        ),
        "kkex_plugin_count": inspection["kkex_plugin_count"],
        "selection": _asset_selection_summary(verified_card),
    }


def apply_afu_headmod_to_card(
    template_path: str | Path,
    output_path: str | Path,
    *,
    strip_face_overlays: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a card selecting only the experimental Afu Head Type."""
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    card = load_card(template)
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    apply_afu_headmod_selection(card["Custom"].data)
    overlay_changes = None
    if strip_face_overlays and "KKEx" in card.blockdata:
        overlay_changes = strip_ksox_face_overlays(card["KKEx"].data)
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified_card = load_card(output)
    verified_blocks = {name: verified_card[name].data for name in verified_card.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Afu Head-only transformation")
    if verified_card.image != source_image or verified_card.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Afu Head selection")

    changed_blocks = {"Custom"}
    if strip_face_overlays and "KKEx" in source_blocks:
        changed_blocks.add("KKEx")
    unchanged_blocks = [
        name for name in source_blocks if name not in changed_blocks and source_blocks[name] == verified_blocks[name]
    ]
    expected_unchanged = set(source_blocks) - changed_blocks
    if set(unchanged_blocks) != expected_unchanged:
        raise RuntimeError("an unrelated card data block changed during Afu Head selection")
    if strip_face_overlays and "KKEx" in source_blocks:
        source_plugins = copy.deepcopy(source_blocks["KKEx"])
        verified_plugins = copy.deepcopy(verified_blocks["KKEx"])
        source_plugins.pop(KSOX_PLUGIN_GUID, None)
        verified_plugins.pop(KSOX_PLUGIN_GUID, None)
        if source_plugins != verified_plugins:
            raise RuntimeError("an unrelated KKEx plugin payload changed during Afu Head selection")

    source_custom = source_blocks["Custom"]
    verified_custom = verified_blocks["Custom"]
    inspection = inspect_card(output)
    return {
        "schema": "kkchara.afu-headmod-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "head_id": int(verified_custom["face"]["headId"]),
        "geometry_only": True,
        "source_face_textures_added": 0,
        "stock_head_materials": True,
        "face_overlays_stripped": strip_face_overlays,
        "overlay_changes": overlay_changes,
        "blocks_preserved": inspection["blocks"],
        "unchanged_blocks": unchanged_blocks,
        "preview_images_preserved": True,
        "face_sliders_preserved": (
            source_custom["face"]["shapeValueFace"] == verified_custom["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_custom["body"]["shapeValueBody"] == verified_custom["body"]["shapeValueBody"]
        ),
        "coordinates_preserved": source_blocks["Coordinate"] == verified_blocks["Coordinate"],
        "kkex_plugin_count": inspection["kkex_plugin_count"],
    }


def _hoheto_hair_selection_summary(card: KoikatuCharaData) -> dict[str, Any]:
    custom = card["Custom"].data
    coordinates = card["Coordinate"].data
    plugin_present = False
    plugin_coordinates: dict[int, Any] = {}
    if "KKEx" in card.blockdata and isinstance(card["KKEx"].data, dict):
        plugin_present = HAIR_ACCESSORY_CUSTOMIZER_GUID in card["KKEx"].data
        if plugin_present:
            plugin_coordinates = card["KKEx"].data[HAIR_ACCESSORY_CUSTOMIZER_GUID][1]["HairAccessories"]
    return {
        "native_hair_ids": [int(part["id"]) for part in custom["hair"]["parts"][:4]],
        "native_hair_colors": [
            {
                field: [float(value) for value in part[field]]
                for field in ("baseColor", "startColor", "endColor", "outlineColor")
            }
            for part in custom["hair"]["parts"][:4]
        ],
        "coordinates": [
            {
                "index": index,
                "slot": 0,
                "type": int(coordinate["accessory"]["parts"][0]["type"]),
                "id": int(coordinate["accessory"]["parts"][0]["id"]),
                "parent_key": str(coordinate["accessory"]["parts"][0]["parentKey"]),
                "add_move": copy.deepcopy(coordinate["accessory"]["parts"][0]["addMove"]),
                "colors": copy.deepcopy(coordinate["accessory"]["parts"][0]["color"]),
            }
            for index, coordinate in enumerate(coordinates)
        ],
        "hair_accessory_customizer_present": plugin_present,
        "hair_accessory_customizer_slot_zero": [
            copy.deepcopy(plugin_coordinates[index][0]) for index in range(len(coordinates))
        ],
    }


def apply_hoheto_hair_to_card(
    template_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a card that changes only native hair IDs and accessory slot 0."""
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    card = load_card(template)
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("card does not contain a valid KKEx block")
    apply_hoheto_hair_selection(
        card["Custom"].data,
        card["Coordinate"].data,
        card["KKEx"].data,
    )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified_card = load_card(output)
    verified_blocks = {name: verified_card[name].data for name in verified_card.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Hoheto hair-only transformation")
    if verified_card.image != source_image or verified_card.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Hoheto hair selection")

    unchanged_blocks = [
        name
        for name in source_blocks
        if name not in {"Custom", "Coordinate", "KKEx"} and source_blocks[name] == verified_blocks[name]
    ]
    expected_unchanged = set(source_blocks) - {"Custom", "Coordinate", "KKEx"}
    if set(unchanged_blocks) != expected_unchanged:
        raise RuntimeError("an unrelated card data block changed during Hoheto hair selection")

    source_custom_without_hair = copy.deepcopy(source_blocks["Custom"])
    verified_custom_without_hair = copy.deepcopy(verified_blocks["Custom"])
    source_custom_without_hair.pop("hair", None)
    verified_custom_without_hair.pop("hair", None)
    if source_custom_without_hair != verified_custom_without_hair:
        raise RuntimeError("non-hair Custom data changed during Hoheto hair selection")
    source_kkex = copy.deepcopy(source_blocks["KKEx"])
    verified_kkex = copy.deepcopy(verified_blocks["KKEx"])
    source_kkex.pop(HAIR_ACCESSORY_CUSTOMIZER_GUID, None)
    verified_kkex.pop(HAIR_ACCESSORY_CUSTOMIZER_GUID, None)
    if source_kkex != verified_kkex:
        raise RuntimeError("an unrelated KKEx plugin changed during Hoheto hair selection")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.hoheto-hair-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "unchanged_blocks": unchanged_blocks,
        "preview_images_preserved": True,
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified_blocks["Custom"]["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified_blocks["Custom"]["body"]["shapeValueBody"]
        ),
        "face_configuration_preserved": (source_blocks["Custom"]["face"] == verified_blocks["Custom"]["face"]),
        "unrelated_kkex_plugins_preserved": True,
        "selection": _hoheto_hair_selection_summary(verified_card),
    }


def load_hair_calibration(path: str | Path) -> dict[str, Any]:
    """Load a Maker-verified Blender hair-calibration report."""
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != "kkchara.hair-calibration.v1":
        raise ValueError("unsupported hair calibration schema")
    if payload.get("calibrationMode") != "move_runtime_preview_to_source":
        raise ValueError("hair calibration uses the obsolete transform direction; prepare and send it again")
    if payload.get("appliedToMaker") is not True:
        raise ValueError("hair calibration was not applied to Maker")
    maker = payload.get("maker")
    guards = payload.get("guards")
    if not isinstance(maker, dict) or not isinstance(guards, dict):
        raise ValueError("hair calibration is missing Maker values or accessory guards")
    readback = maker.get("readback")
    if not isinstance(readback, dict):
        raise ValueError("hair calibration has no Maker readback; send it to a running Maker before deriving a card")
    for key in ("position", "rotationEulerDegrees", "scale"):
        value = readback.get(key)
        if not isinstance(value, list) or len(value) != 3:
            raise ValueError(f"hair calibration Maker readback is missing {key}")
    corrections = readback.get("corrections")
    if corrections is not None:
        if not isinstance(corrections, list) or len(corrections) != 2:
            raise ValueError("hair calibration readback corrections must contain two entries")
        for index, correction in enumerate(corrections):
            if not isinstance(correction, dict):
                raise ValueError(f"hair calibration correction {index} is invalid")
            for key in ("position", "rotationEulerDegrees", "scale"):
                value = correction.get(key)
                if not isinstance(value, list) or len(value) != 3:
                    raise ValueError(f"hair calibration correction {index} is missing {key}")
    for key in ("slot", "type", "id", "runtimeId", "parentKey"):
        if key not in guards:
            raise ValueError(f"hair calibration is missing {key} guard")
    if int(guards["runtimeId"]) < 0:
        raise ValueError("hair calibration has no Sideloader-resolved runtime ID")
    return payload


def apply_hair_calibration_to_card(
    template_path: str | Path,
    calibration_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a card by writing a guarded, Maker-read-back hair transform only."""
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    calibration = load_hair_calibration(calibration_path)
    maker = calibration["maker"]
    readback = maker["readback"]
    guards = calibration["guards"]

    card = load_card(template)
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    if "Coordinate" not in card.blockdata or not isinstance(card["Coordinate"].data, list):
        raise ValueError("card does not contain a writable Coordinate block")
    corrections = readback.get("corrections")
    if corrections is None:
        coordinates_updated = apply_hair_accessory_transform(
            card["Coordinate"].data,
            readback["position"],
            readback["rotationEulerDegrees"],
            readback["scale"],
            slot=int(guards["slot"]),
            expected_type=int(guards["type"]),
            expected_id=int(guards["id"]),
            expected_parent_key=str(guards["parentKey"]),
        )
    else:
        coordinates_updated = apply_hair_accessory_corrections(
            card["Coordinate"].data,
            [
                {
                    "position": correction["position"],
                    "rotation": correction["rotationEulerDegrees"],
                    "scale": correction["scale"],
                }
                for correction in corrections
            ],
            slot=int(guards["slot"]),
            expected_type=int(guards["type"]),
            expected_id=int(guards["id"]),
            expected_parent_key=str(guards["parentKey"]),
        )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified_card = load_card(output)
    verified_blocks = {name: verified_card[name].data for name in verified_card.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the requested hair calibration")
    if verified_card.image != source_image or verified_card.face_image != source_face_image:
        raise RuntimeError("card preview images changed during hair calibration")
    unchanged_blocks = [
        name for name in source_blocks if name != "Coordinate" and source_blocks[name] == verified_blocks[name]
    ]
    if set(unchanged_blocks) != set(source_blocks) - {"Coordinate"}:
        raise RuntimeError("an unrelated card data block changed during hair calibration")
    source_coordinates = source_blocks["Coordinate"]
    verified_coordinates = verified_blocks["Coordinate"]
    slot = int(guards["slot"])
    for index, (source_coordinate, verified_coordinate) in enumerate(
        zip(source_coordinates, verified_coordinates, strict=True)
    ):
        source_part = copy.deepcopy(source_coordinate["accessory"]["parts"][slot])
        verified_part = copy.deepcopy(verified_coordinate["accessory"]["parts"][slot])
        source_part.pop("addMove", None)
        verified_part.pop("addMove", None)
        if source_part != verified_part:
            raise RuntimeError(f"hair calibration changed accessory data outside addMove in coordinate {index}")

    return {
        "schema": "kkchara.hair-calibration-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "calibration": str(Path(calibration_path).resolve()),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "coordinates_updated": coordinates_updated,
        "slot": slot,
        "maker_readback": copy.deepcopy(readback),
        "guards": copy.deepcopy(guards),
        "preview_images_preserved": True,
        "unchanged_blocks": unchanged_blocks,
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified_blocks["Custom"]["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified_blocks["Custom"]["body"]["shapeValueBody"]
        ),
    }


def _hoheto_face_selection_summary(card: KoikatuCharaData) -> dict[str, Any]:
    face = card["Custom"].data["face"]
    ksox = card["KKEx"].data[KSOX_PLUGIN_GUID]
    lookup = ksox[1]["Lookup"]
    texture_ids = sorted({int(textures[KSOX_FACE_OVER]) for textures in lookup.values() if KSOX_FACE_OVER in textures})
    return {
        "head_id": int(face["headId"]),
        "eyebrow_id": int(face["eyebrowId"]),
        "eye_white_id": int(face["whiteId"]),
        "iris_ids": [int(pupil["id"]) for pupil in face["pupil"]],
        "eyeline_up_id": int(face["eyelineUpId"]),
        "eyeline_down_id": int(face["eyelineDownId"]),
        "nose_id": int(face["noseId"]),
        "highlight_ids": [int(face["hlUpId"]), int(face["hlDownId"])],
        "ksox_face_over_texture_ids": texture_ids,
        "ksox_coordinate_count": sum(1 for textures in lookup.values() if KSOX_FACE_OVER in textures),
    }


def _inspect_face_plugins(card: KoikatuCharaData) -> dict[str, Any]:
    result: dict[str, Any] = {"ksox": None, "material_editor": None}
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        return result
    kkex = card["KKEx"].data

    ksox = kkex.get(KSOX_PLUGIN_GUID)
    if isinstance(ksox, list) and len(ksox) == 2 and isinstance(ksox[1], dict):
        data = ksox[1]
        lookup = data.get("Lookup", {})
        uses: dict[int, dict[str, Any]] = {}
        if isinstance(lookup, dict):
            for coordinate, textures in lookup.items():
                if not isinstance(textures, dict):
                    continue
                for kind, texture_id in textures.items():
                    if not isinstance(kind, int) or not isinstance(texture_id, int):
                        continue
                    item = uses.setdefault(
                        kind,
                        {
                            "type": kind,
                            "name": KSOX_TEXTURE_TYPES.get(kind, "unknown"),
                            "texture_ids": set(),
                            "coordinates": [],
                        },
                    )
                    item["texture_ids"].add(texture_id)
                    item["coordinates"].append(int(coordinate))
        normalized_uses = []
        for item in sorted(uses.values(), key=lambda value: value["type"]):
            texture_ids = sorted(item["texture_ids"])
            textures = []
            for texture_id in texture_ids:
                png_data = data.get(f"_TextureID_{texture_id}")
                textures.append(
                    {
                        "texture_id": texture_id,
                        "bytes": len(png_data) if isinstance(png_data, bytes) else None,
                        "sha256": (
                            hashlib.sha256(png_data).hexdigest().upper() if isinstance(png_data, bytes) else None
                        ),
                    }
                )
            normalized_uses.append(
                {
                    "type": item["type"],
                    "name": item["name"],
                    "coordinates": sorted(set(item["coordinates"])),
                    "textures": textures,
                }
            )
        result["ksox"] = {"version": ksox[0], "uses": normalized_uses}

    material_editor = kkex.get("com.deathweasel.bepinex.materialeditor")
    if isinstance(material_editor, list) and len(material_editor) == 2 and isinstance(material_editor[1], dict):
        data = material_editor[1]
        face_entries: dict[str, list[dict[str, Any]]] = {}
        for key in (
            "RendererPropertyList",
            "MaterialFloatPropertyList",
            "MaterialColorPropertyList",
            "MaterialTexturePropertyList",
            "MaterialShaderList",
        ):
            entries = data.get(key, [])
            if isinstance(entries, list):
                face_entries[key] = [
                    copy.deepcopy(entry)
                    for entry in entries
                    if isinstance(entry, dict) and entry.get("ObjectType") == 4
                ]
        texture_ids = sorted(
            {
                int(entry["TexID"])
                for entry in face_entries.get("MaterialTexturePropertyList", [])
                if isinstance(entry, dict) and isinstance(entry.get("TexID"), int)
            }
        )
        dictionary = data.get("TextureDictionary", {})
        face_entries["TextureDictionary"] = [
            {
                "texture_id": texture_id,
                "bytes": len(dictionary[texture_id]) if isinstance(dictionary.get(texture_id), bytes) else None,
                "sha256": (
                    hashlib.sha256(dictionary[texture_id]).hexdigest().upper()
                    if isinstance(dictionary.get(texture_id), bytes)
                    else None
                ),
            }
            for texture_id in texture_ids
        ]
        result["material_editor"] = {"version": material_editor[0], "face": face_entries}
    return result


def apply_hoheto_face_assets_to_card(
    template_path: str | Path,
    face_overlay_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    template = Path(template_path).resolve()
    overlay_path = Path(face_overlay_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    if not overlay_path.is_file():
        raise FileNotFoundError(overlay_path)
    png_data = overlay_path.read_bytes()
    if not png_data.startswith(PNG_SIGNATURE):
        raise ValueError("Hoheto face overlay is not a PNG file")

    card = load_card(template)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    coordinates = card["Coordinate"].data
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("template card does not contain clothing coordinates")

    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    overlay = apply_hoheto_face_asset_selection(
        card["Custom"].data,
        card["KKEx"].data,
        png_data,
        len(coordinates),
    )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Hoheto face transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Hoheto face asset selection")
    for name, source_data in source_blocks.items():
        if name in {"Custom", "KKEx"}:
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during face asset selection")

    source_other_plugins = copy.deepcopy(source_blocks["KKEx"])
    source_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    verified_other_plugins = copy.deepcopy(verified_blocks["KKEx"])
    verified_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    if verified_other_plugins != source_other_plugins:
        raise RuntimeError("an unrelated KKEx plugin payload changed during face asset selection")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.hoheto-face-card-deployment.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "face_overlay": str(overlay_path),
        "face_overlay_sha256": _sha256(overlay_path),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "preview_images_preserved": True,
        "unrelated_kkex_plugins_preserved": True,
        "kkex_plugin_count": inspection["kkex_plugin_count"],
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified_blocks["Custom"]["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified_blocks["Custom"]["body"]["shapeValueBody"]
        ),
        "overlay": overlay,
        "selection": _hoheto_face_selection_summary(verified),
    }


def apply_hoheto_maker_face_to_card(
    template_path: str | Path,
    left_eye_overlay_path: str | Path,
    right_eye_overlay_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a Maker-first face card that adds only KSOX iris overlays."""
    template = Path(template_path).resolve()
    left_path = Path(left_eye_overlay_path).resolve()
    right_path = Path(right_eye_overlay_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    for label, path in (("left", left_path), ("right", right_path)):
        if not path.is_file():
            raise FileNotFoundError(path)
        if not path.read_bytes().startswith(PNG_SIGNATURE):
            raise ValueError(f"{label} eye overlay is not a PNG file")

    card = load_card(template)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    coordinates = card["Coordinate"].data
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("template card does not contain clothing coordinates")
    if int(card["Custom"].data["face"]["headId"]) != HOHETO_NATIVE_HEAD_ID:
        raise ValueError("Maker-first face requires native Head ID 0")

    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    overlay = apply_ksox_eye_overlays(
        card["KKEx"].data,
        left_path.read_bytes(),
        right_path.read_bytes(),
        len(coordinates),
        remove_face_over=True,
    )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Maker-first face transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Maker-first face transformation")
    for name, source_data in source_blocks.items():
        if name == "KKEx":
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during Maker-first face transformation")

    source_other_plugins = copy.deepcopy(source_blocks["KKEx"])
    source_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    verified_other_plugins = copy.deepcopy(verified_blocks["KKEx"])
    verified_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    if verified_other_plugins != source_other_plugins:
        raise RuntimeError("an unrelated KKEx plugin payload changed during Maker-first face transformation")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.hoheto-maker-face-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "left_eye_overlay": str(left_path),
        "right_eye_overlay": str(right_path),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "preview_images_preserved": True,
        "maker_face_configuration_preserved": source_blocks["Custom"]["face"] == verified_blocks["Custom"]["face"],
        "body_configuration_preserved": source_blocks["Custom"]["body"] == verified_blocks["Custom"]["body"],
        "unrelated_kkex_plugins_preserved": True,
        "kkex_plugin_count": inspection["kkex_plugin_count"],
        "overlay": overlay,
    }


def copy_eye_overlay_layers_to_card(
    template_path: str | Path,
    overlay_source_card_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Copy only exact left/right KSOX EyeOver layers from a reference card."""
    template = Path(template_path).resolve()
    overlay_source = Path(overlay_source_card_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if overlay_source == output:
        raise ValueError("output must differ from the overlay source card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    card = load_card(template)
    source_card = load_card(overlay_source)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    if "KKEx" not in source_card.blockdata or not isinstance(source_card["KKEx"].data, dict):
        raise ValueError("overlay source card does not contain a readable KKEx block")
    coordinates = card["Coordinate"].data
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("template card does not contain clothing coordinates")

    left_source = extract_consistent_ksox_texture_layer(
        source_card["KKEx"].data,
        KSOX_EYE_OVER_LEFT,
    )
    right_source = extract_consistent_ksox_texture_layer(
        source_card["KKEx"].data,
        KSOX_EYE_OVER_RIGHT,
    )
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    overlay = apply_ksox_eye_overlays(
        card["KKEx"].data,
        left_source["png_data"],
        right_source["png_data"],
        len(coordinates),
        remove_face_over=True,
    )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended EyeOver-only transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during EyeOver-only transformation")
    for name, source_data in source_blocks.items():
        if name == "KKEx":
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during EyeOver-only transformation")

    source_other_plugins = copy.deepcopy(source_blocks["KKEx"])
    source_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    verified_other_plugins = copy.deepcopy(verified_blocks["KKEx"])
    verified_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    if verified_other_plugins != source_other_plugins:
        raise RuntimeError("an unrelated KKEx plugin payload changed during EyeOver-only transformation")

    verified_left = extract_consistent_ksox_texture_layer(
        verified_blocks["KKEx"],
        KSOX_EYE_OVER_LEFT,
    )
    verified_right = extract_consistent_ksox_texture_layer(
        verified_blocks["KKEx"],
        KSOX_EYE_OVER_RIGHT,
    )
    for label, source_layer, verified_layer in (
        ("left", left_source, verified_left),
        ("right", right_source, verified_right),
    ):
        if verified_layer["png_data"] != source_layer["png_data"]:
            raise RuntimeError(f"reloaded {label} EyeOver bytes differ from the overlay source card")
        if verified_layer["coordinates"] != list(range(len(coordinates))):
            raise RuntimeError(f"reloaded {label} EyeOver does not cover every target coordinate")

    inspection = inspect_card(output)
    ksox = inspection["face_plugin_summary"].get("ksox")
    ksox_types = sorted(use["type"] for use in ksox["uses"]) if isinstance(ksox, dict) else []
    material_editor = inspection["face_plugin_summary"].get("material_editor")
    return {
        "schema": "kkchara.eye-overlay-layer-copy-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "overlay_source_card": str(overlay_source),
        "overlay_source_card_sha256": _sha256(overlay_source),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "head_id": int(verified_blocks["Custom"]["face"]["headId"]),
        "blocks_preserved": inspection["blocks"],
        "preview_images_preserved": True,
        "maker_face_configuration_preserved": (source_blocks["Custom"]["face"] == verified_blocks["Custom"]["face"]),
        "body_configuration_preserved": (source_blocks["Custom"]["body"] == verified_blocks["Custom"]["body"]),
        "unrelated_kkex_plugins_preserved": True,
        "material_editor_preserved": (
            source_blocks["KKEx"].get(MATERIAL_EDITOR_PLUGIN_GUID)
            == verified_blocks["KKEx"].get(MATERIAL_EDITOR_PLUGIN_GUID)
        ),
        "material_editor_face_summary": material_editor,
        "ksox_texture_types": ksox_types,
        "ksox_face_over_absent": KSOX_FACE_OVER not in ksox_types,
        "source_layers": {
            "left": {key: value for key, value in left_source.items() if key != "png_data"},
            "right": {key: value for key, value in right_source.items() if key != "png_data"},
        },
        "overlay": overlay,
    }


def apply_maker_face_preset_to_card(
    template_path: str | Path,
    preset_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a card that changes only allowlisted native Maker face-material fields."""
    template = Path(template_path).resolve()
    preset_path = Path(preset_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    preset = load_maker_face_preset(preset_path)
    card = load_card(template)
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    changes = apply_maker_face_preset(card["Custom"].data["face"], preset)
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended Maker face preset transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Maker face preset transformation")
    for name, source_data in source_blocks.items():
        if name == "Custom":
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during Maker face preset transformation")

    source_custom = source_blocks["Custom"]
    verified_custom = verified_blocks["Custom"]
    if source_custom["body"] != verified_custom["body"]:
        raise RuntimeError("body configuration changed during Maker face preset transformation")
    if source_custom["face"]["shapeValueFace"] != verified_custom["face"]["shapeValueFace"]:
        raise RuntimeError("face sliders changed during Maker face preset transformation")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.maker-face-preset-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "preset": str(preset_path),
        "preset_sha256": _sha256(preset_path),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "preview_images_preserved": True,
        "face_sliders_preserved": True,
        "body_configuration_preserved": True,
        "kkex_preserved": source_blocks.get("KKEx") == verified_blocks.get("KKEx"),
        "changes": changes,
        "face_configuration": inspection["face_configuration"],
        "face_plugin_summary": inspection["face_plugin_summary"],
    }


def apply_afu_pupil_eyeover_to_card(
    template_path: str | Path,
    preset_path: str | Path,
    left_eye_overlay_path: str | Path,
    right_eye_overlay_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Apply only custom Pupil selections and sparse EyeOver layers to an accepted Afu Head card."""
    template = Path(template_path).resolve()
    preset_file = Path(preset_path).resolve()
    left_path = Path(left_eye_overlay_path).resolve()
    right_path = Path(right_eye_overlay_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    preset = load_maker_face_preset(preset_file)
    unknown_preset = sorted(set(preset) - {"schema", "metadata", "required_head_id", "pupils"})
    if unknown_preset:
        raise ValueError("Afu Pupil/EyeOver preset may change only pupils: " + ", ".join(unknown_preset))
    if int(preset.get("required_head_id", -1)) != AFU_HEADMOD_ID:
        raise ValueError(f"Afu Pupil/EyeOver preset must require Head ID {AFU_HEADMOD_ID}")
    pupils = preset.get("pupils")
    if not isinstance(pupils, list) or len(pupils) != 2:
        raise ValueError("Afu Pupil/EyeOver preset must contain exactly two Pupil selections")
    required_pupil_fields = {"id", "baseColor", "subColor", "gradMaskId", "gradBlend"}
    for index, pupil in enumerate(pupils):
        if not isinstance(pupil, dict) or set(pupil) != required_pupil_fields:
            raise ValueError(
                f"Afu Pupil/EyeOver preset eye {index} must contain exactly " + ", ".join(sorted(required_pupil_fields))
            )

    overlays = []
    for label, path in (("left", left_path), ("right", right_path)):
        if not path.is_file():
            raise FileNotFoundError(path)
        png_data = path.read_bytes()
        if not png_data.startswith(PNG_SIGNATURE):
            raise ValueError(f"{label} EyeOver detail is not a PNG file: {path}")
        overlays.append(png_data)

    card = load_card(template)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    coordinates = card["Coordinate"].data
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("template card does not contain clothing coordinates")
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    source_face = source_blocks["Custom"]["face"]
    if int(source_face.get("headId", -1)) != AFU_HEADMOD_ID:
        raise ValueError(f"Afu Pupil/EyeOver workflow requires Head ID {AFU_HEADMOD_ID}")
    native_highlight_before = {
        name: copy.deepcopy(source_face[name])
        for name in ("hlUpId", "hlUpColor", "hlDownId", "hlDownColor", "hlUpY", "hlDownY")
    }

    changes = apply_maker_face_preset(card["Custom"].data["face"], preset)
    overlay = apply_ksox_eye_overlays(
        card["KKEx"].data,
        overlays[0],
        overlays[1],
        len(coordinates),
        remove_face_over=True,
    )
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card differs from the intended Afu Pupil/EyeOver transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during Afu Pupil/EyeOver transformation")
    for name, source_data in source_blocks.items():
        if name in {"Custom", "KKEx"}:
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during Afu Pupil/EyeOver transformation")

    source_custom = copy.deepcopy(source_blocks["Custom"])
    verified_custom = copy.deepcopy(verified_blocks["Custom"])
    source_face_compare = source_custom.pop("face")
    verified_face_compare = verified_custom.pop("face")
    if source_custom != verified_custom:
        raise RuntimeError("non-face Custom data changed during Afu Pupil/EyeOver transformation")
    source_pupils = source_face_compare.pop("pupil")
    verified_pupils = verified_face_compare.pop("pupil")
    if source_face_compare != verified_face_compare:
        raise RuntimeError("a non-Pupil Maker face field changed during Afu Pupil/EyeOver transformation")
    pupil_changed_fields = {"id", "baseColor", "subColor", "gradMaskId", "gradBlend"}
    for index, (source_pupil, verified_pupil) in enumerate(zip(source_pupils, verified_pupils, strict=True)):
        source_rest = {key: value for key, value in source_pupil.items() if key not in pupil_changed_fields}
        verified_rest = {key: value for key, value in verified_pupil.items() if key not in pupil_changed_fields}
        if source_rest != verified_rest:
            raise RuntimeError(f"unrelated Pupil fields changed for eye {index}")

    verified_face = verified_blocks["Custom"]["face"]
    native_highlight_after = {name: copy.deepcopy(verified_face[name]) for name in native_highlight_before}
    if native_highlight_before != native_highlight_after:
        raise RuntimeError("accepted A-card native highlights changed")
    if source_face["shapeValueFace"] != verified_face["shapeValueFace"]:
        raise RuntimeError("face sliders changed during Afu Pupil/EyeOver transformation")

    source_other_plugins = copy.deepcopy(source_blocks["KKEx"])
    source_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    verified_other_plugins = copy.deepcopy(verified_blocks["KKEx"])
    verified_other_plugins.pop(KSOX_PLUGIN_GUID, None)
    if source_other_plugins != verified_other_plugins:
        raise RuntimeError("an unrelated KKEx plugin payload changed during Afu Pupil/EyeOver transformation")

    inspection = inspect_card(output)
    ksox = inspection["face_plugin_summary"].get("ksox")
    ksox_types = sorted(use["type"] for use in ksox["uses"]) if isinstance(ksox, dict) else []
    if KSOX_FACE_OVER in ksox_types:
        raise RuntimeError("Afu Pupil/EyeOver output still contains a FaceOver layer")
    return {
        "schema": "kkchara.afu-pupil-eyeover-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "preset": str(preset_file),
        "preset_sha256": _sha256(preset_file),
        "left_eye_overlay": str(left_path),
        "right_eye_overlay": str(right_path),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "head_id": int(verified_face["headId"]),
        "pupil_ids": [int(pupil["id"]) for pupil in verified_face["pupil"]],
        "face_sliders_preserved": True,
        "maker_eye_layout_preserved": all(
            source_face[name] == verified_face[name] for name in ("pupilWidth", "pupilHeight", "pupilX", "pupilY")
        ),
        "native_highlights_preserved": True,
        "native_highlights": native_highlight_after,
        "body_configuration_preserved": (source_blocks["Custom"]["body"] == verified_blocks["Custom"]["body"]),
        "coordinates_preserved": source_blocks["Coordinate"] == verified_blocks["Coordinate"],
        "preview_images_preserved": True,
        "unrelated_kkex_plugins_preserved": True,
        "ksox_texture_types": ksox_types,
        "ksox_face_over_absent": True,
        "changes": changes,
        "overlay": overlay,
        "face_plugin_summary": inspection["face_plugin_summary"],
    }


def apply_face_material_preset_to_card(
    template_path: str | Path,
    preset_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Derive a supported Head Type card with restricted face material properties and textures."""
    template = Path(template_path).resolve()
    preset_file = Path(preset_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    preset = load_face_material_preset(preset_file)
    unknown = sorted(
        set(preset) - {"schema", "metadata", "required_head_id", "textures", "floats", "colors", "shaders"}
    )
    if unknown:
        raise ValueError(f"unsupported face material preset fields: {', '.join(unknown)}")
    required_head_id = int(preset.get("required_head_id", HOHETO_NATIVE_HEAD_ID))
    if required_head_id not in FACE_MATERIAL_PRESET_HEAD_IDS:
        raise ValueError("face material preset required_head_id must be 0 or 931000")
    raw_textures = preset.get("textures", [])
    raw_floats = preset.get("floats", [])
    raw_colors = preset.get("colors", [])
    raw_shaders = preset.get("shaders", [])
    if (
        not isinstance(raw_textures, list)
        or not isinstance(raw_floats, list)
        or not isinstance(raw_colors, list)
        or not isinstance(raw_shaders, list)
    ):
        raise ValueError("face material preset textures, floats, colors, and shaders must be arrays")
    if not (raw_textures or raw_floats or raw_colors or raw_shaders):
        raise ValueError("face material preset contains no changes")
    textures = []
    for item in raw_textures:
        if not isinstance(item, dict):
            raise ValueError("each face material preset texture must be an object")
        unknown_item = sorted(set(item) - {"material", "property", "path"})
        if unknown_item:
            raise ValueError(f"unsupported face material preset texture fields: {', '.join(unknown_item)}")
        raw_path = item.get("path")
        if not isinstance(raw_path, str) or not raw_path:
            raise ValueError("face material preset texture path must be a non-empty string")
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = preset_file.parent / path
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        png_data = path.read_bytes()
        if not png_data.startswith(PNG_SIGNATURE):
            raise ValueError(f"face material texture is not a PNG file: {path}")
        textures.append({**item, "path": str(path), "png_data": png_data})

    card = load_card(template)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    if int(card["Custom"].data["face"]["headId"]) != required_head_id:
        raise ValueError(f"face material preset requires Head ID {required_head_id}")
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    changes = []
    if raw_shaders:
        changes.extend(apply_face_material_shaders(card["KKEx"].data, raw_shaders))
    if raw_floats or raw_colors:
        changes.extend(apply_face_material_properties(card["KKEx"].data, floats=raw_floats, colors=raw_colors))
    if textures:
        changes.extend(apply_face_material_textures(card["KKEx"].data, textures))
    expected_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_blocks = {name: verified[name].data for name in verified.blockdata}
    if verified_blocks != expected_blocks:
        raise RuntimeError("reloaded card data differs from the intended face material transformation")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during face material transformation")
    for name, source_data in source_blocks.items():
        if name == "KKEx":
            continue
        if verified_blocks[name] != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during face material transformation")
    source_other_plugins = copy.deepcopy(source_blocks["KKEx"])
    source_other_plugins.pop(MATERIAL_EDITOR_PLUGIN_GUID, None)
    verified_other_plugins = copy.deepcopy(verified_blocks["KKEx"])
    verified_other_plugins.pop(MATERIAL_EDITOR_PLUGIN_GUID, None)
    if verified_other_plugins != source_other_plugins:
        raise RuntimeError("an unrelated KKEx plugin payload changed during face material transformation")

    inspection = inspect_card(output)
    ksox = inspection["face_plugin_summary"].get("ksox")
    ksox_types = sorted(use["type"] for use in ksox["uses"]) if isinstance(ksox, dict) else []
    return {
        "schema": "kkchara.face-material-preset-card.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "preset": str(preset_file),
        "preset_sha256": _sha256(preset_file),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "blocks_preserved": inspection["blocks"],
        "preview_images_preserved": True,
        "head_id_preserved": int(verified_blocks["Custom"]["face"]["headId"]) == required_head_id,
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified_blocks["Custom"]["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified_blocks["Custom"]["body"]["shapeValueBody"]
        ),
        "maker_face_configuration_preserved": source_blocks["Custom"]["face"] == verified_blocks["Custom"]["face"],
        "unrelated_kkex_plugins_preserved": True,
        "ksox_texture_types": ksox_types,
        "ksox_face_over_absent": KSOX_FACE_OVER not in ksox_types,
        "changes": changes,
        "face_plugin_summary": inspection["face_plugin_summary"],
    }


def inspect_card(path: str | Path) -> dict[str, Any]:
    source = Path(path).resolve()
    card = load_card(source)
    custom = card["Custom"].data
    face = list(custom["face"]["shapeValueFace"])
    body = list(custom["body"]["shapeValueBody"])

    if len(face) != len(FACE_SLIDERS) or len(body) != len(BODY_SLIDERS):
        raise ValueError(
            f"unexpected slider counts: face={len(face)}, body={len(body)}; "
            f"expected {len(FACE_SLIDERS)} and {len(BODY_SLIDERS)}"
        )

    parameter = card["Parameter"].data
    face_configuration = copy.deepcopy(custom["face"])
    face_configuration.pop("shapeValueFace", None)
    face_configuration.pop("ExtendedSaveData", None)
    kkex_plugins: list[str] = []
    if "KKEx" in card.blockdata and isinstance(card["KKEx"].data, dict):
        kkex_plugins = sorted(str(key) for key in card["KKEx"].data)
    pushup_body_data = _pushup_body_data(card)
    abmx_modifiers = (
        get_abmx_modifiers(card["KKEx"].data)
        if "KKEx" in card.blockdata and isinstance(card["KKEx"].data, dict)
        else None
    )

    violations = []
    for domain, values in (("face", face), ("body", body)):
        for index, value in enumerate(values):
            if value < 0.0 or value > 1.0:
                violations.append({"domain": domain, "index": index, "value": float(value)})

    return {
        "schema": "kkchara.card-inspection.v1",
        "path": str(source),
        "size_bytes": source.stat().st_size,
        "product_no": card.product_no,
        "header": card.header.decode("utf-8", errors="replace"),
        "version": card.version.decode("utf-8", errors="replace"),
        "blocks": list(card.blockdata),
        "image_bytes": len(card.image or b""),
        "face_image_bytes": len(card.face_image),
        "character": {
            "lastname": parameter.get("lastname", ""),
            "firstname": parameter.get("firstname", ""),
            "nickname": parameter.get("nickname", ""),
            "sex": parameter.get("sex"),
        },
        "face_sliders": _named_values(FACE_SLIDERS, face),
        "face_configuration": face_configuration,
        "face_plugin_summary": _inspect_face_plugins(card),
        "body_sliders": _named_values(BODY_SLIDERS, body),
        "kkex_plugin_count": len(kkex_plugins),
        "kkex_plugins": kkex_plugins,
        "pushup_body_data": (
            {name: float(pushup_body_data[name]) for name, _index in PUSHUP_BODY_FIELDS}
            if pushup_body_data is not None
            else None
        ),
        "abmx_modifiers": abmx_modifiers,
        "range_violations": violations,
    }


def apply_abmx_to_card(
    template_path: str | Path,
    preset_path: str | Path,
    output_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    preset, modifiers = load_abmx_preset(preset_path)
    card = load_card(template)
    if "KKEx" not in card.blockdata or not isinstance(card["KKEx"].data, dict):
        raise ValueError("template card does not contain a writable KKEx block")
    source_blocks = {name: copy.deepcopy(card[name].data) for name in card.blockdata}
    source_image = card.image
    source_face_image = card.face_image
    expected_kkex = copy.deepcopy(card["KKEx"].data)
    set_abmx_modifiers(expected_kkex, modifiers)
    set_abmx_modifiers(card["KKEx"].data, modifiers)

    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))
    verified = load_card(output)
    verified_modifiers = get_abmx_modifiers(verified["KKEx"].data)
    expected_modifiers = get_abmx_modifiers(expected_kkex)
    if verified_modifiers != expected_modifiers:
        raise RuntimeError("reloaded ABMX modifiers differ from the intended preset")
    if verified.image != source_image or verified.face_image != source_face_image:
        raise RuntimeError("card preview images changed during ABMX injection")
    for name, source_data in source_blocks.items():
        if name == "KKEx":
            preserved = copy.deepcopy(verified[name].data)
            preserved.pop("KKABMPlugin.ABMData", None)
            expected_preserved = copy.deepcopy(source_data)
            expected_preserved.pop("KKABMPlugin.ABMData", None)
            if preserved != expected_preserved:
                raise RuntimeError("an unrelated KKEx payload changed during ABMX injection")
        elif verified[name].data != source_data:
            raise RuntimeError(f"unrelated card block {name} changed during ABMX injection")

    inspection = inspect_card(output)
    return {
        "schema": "kkchara.abmx-card-deployment.v1",
        "template": str(template),
        "template_sha256": _sha256(template),
        "preset": str(Path(preset_path).resolve()),
        "preset_metadata": preset.get("metadata", {}),
        "output": str(output),
        "output_sha256": _sha256(output),
        "output_size_bytes": output.stat().st_size,
        "preview_images_preserved": True,
        "blocks_preserved": inspection["blocks"],
        "kkex_plugin_count": inspection["kkex_plugin_count"],
        "abmx_modifier_count": len(verified_modifiers or []),
        "abmx_modifiers": verified_modifiers,
        "face_sliders_preserved": (
            source_blocks["Custom"]["face"]["shapeValueFace"] == verified["Custom"].data["face"]["shapeValueFace"]
        ),
        "body_sliders_preserved": (
            source_blocks["Custom"]["body"]["shapeValueBody"] == verified["Custom"].data["body"]["shapeValueBody"]
        ),
    }


def apply_fit_to_card(
    template_path: str | Path,
    fit: FitResult,
    output_path: str | Path,
    *,
    allow_out_of_range: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    template = Path(template_path).resolve()
    output = Path(output_path).resolve()
    if template == output:
        raise ValueError("output must differ from the template card")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")

    violations = fit.range_violations()
    if violations and not allow_out_of_range:
        raise ValueError(
            f"fit contains {len(violations)} values outside 0..1; "
            "pass allow_out_of_range=True only when SliderUnlocker compatibility is intentional"
        )

    card = load_card(template)
    custom = card["Custom"].data
    custom["face"]["shapeValueFace"] = list(fit.face)
    custom["body"]["shapeValueBody"] = list(fit.body)
    pushup_body_data_synced = sync_pushup_body_data(card, fit.body)
    output.parent.mkdir(parents=True, exist_ok=True)
    card.save(str(output))

    # Reloading catches malformed MessagePack/block offsets before the file reaches the game.
    verified = inspect_card(output)
    return {
        "template": str(template),
        "output": str(output),
        "output_size_bytes": os.path.getsize(output),
        "blocks_preserved": verified["blocks"],
        "kkex_plugin_count": verified["kkex_plugin_count"],
        "pushup_body_data_synced": pushup_body_data_synced,
        "range_violations": violations,
    }


def write_json(data: dict[str, Any], output: str | Path | None) -> None:
    serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if output is None:
        print(serialized, end="")
        return
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialized, encoding="utf-8")
