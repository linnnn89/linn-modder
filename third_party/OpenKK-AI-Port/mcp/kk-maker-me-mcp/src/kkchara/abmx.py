from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import lz4.block
import msgpack

ABMX_PLUGIN_GUID = "KKABMPlugin.ABMData"
ABMX_PLUGIN_VERSION = 2
ABMX_BONE_DATA_KEY = "boneData"
ABMX_PRESET_SCHEMA = "kkchara.abmx-preset.v1"
ABMX_LZ4_EXTENSION_CODE = 99


def _vector3(value: Any, name: str) -> list[float]:
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{name} must contain exactly three values")
    result = [float(component) for component in value]
    if not all(math.isfinite(component) for component in result):
        raise ValueError(f"{name} must contain only finite values")
    return result


def validate_abmx_preset(data: dict[str, Any]) -> list[dict[str, Any]]:
    if data.get("schema") != ABMX_PRESET_SCHEMA:
        raise ValueError(f"unsupported ABMX preset schema: {data.get('schema')!r}")
    source = data.get("modifiers")
    if not isinstance(source, list) or not source:
        raise ValueError("ABMX preset modifiers must be a non-empty list")

    modifiers: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(source):
        if not isinstance(item, dict):
            raise ValueError(f"ABMX modifier {index} must be an object")
        bone = str(item.get("bone", "")).strip()
        if not bone or bone in seen:
            raise ValueError(f"ABMX modifier {index} has an empty or duplicate bone name")
        seen.add(bone)
        scale = _vector3(item.get("scale", [1.0, 1.0, 1.0]), f"{bone}.scale")
        if any(component <= 0.0 for component in scale):
            raise ValueError(f"{bone}.scale must be positive")
        length = float(item.get("length", 1.0))
        if not math.isfinite(length) or length <= 0.0:
            raise ValueError(f"{bone}.length must be finite and positive")
        position = _vector3(item.get("position", [0.0, 0.0, 0.0]), f"{bone}.position")
        rotation = _vector3(item.get("rotation", [0.0, 0.0, 0.0]), f"{bone}.rotation")
        bone_location = int(item.get("bone_location", 0))
        if bone_location < 0:
            raise ValueError(f"{bone}.bone_location must be non-negative")
        modifiers.append(
            {
                "bone": bone,
                "scale": scale,
                "length": length,
                "position": position,
                "rotation": rotation,
                "bone_location": bone_location,
            }
        )
    return modifiers


def load_abmx_preset(path: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    source = Path(path).resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ABMX preset root must be an object")
    return data, validate_abmx_preset(data)


def _serialize_modifiers(modifiers: list[dict[str, Any]]) -> list[Any]:
    return [
        [
            modifier["bone"],
            [
                [
                    modifier["scale"],
                    modifier["length"],
                    modifier["position"],
                    modifier["rotation"],
                ]
            ],
            modifier["bone_location"],
        ]
        for modifier in modifiers
    ]


def encode_abmx_bone_data(modifiers: list[dict[str, Any]]) -> msgpack.ExtType:
    raw = msgpack.packb(_serialize_modifiers(modifiers), use_bin_type=True, use_single_float=True)
    compressed = lz4.block.compress(raw, store_size=False)
    extension_data = b"\xd2" + struct.pack(">I", len(raw)) + compressed
    return msgpack.ExtType(ABMX_LZ4_EXTENSION_CODE, extension_data)


def decode_abmx_bone_data(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, msgpack.ExtType) or value.code != ABMX_LZ4_EXTENSION_CODE:
        raise ValueError("ABMX boneData is not the expected MessagePack LZ4 extension")
    if len(value.data) < 6 or value.data[0] != 0xD2:
        raise ValueError("ABMX boneData does not contain an int32 decompressed-size prefix")
    uncompressed_size = struct.unpack(">I", value.data[1:5])[0]
    raw = lz4.block.decompress(value.data[5:], uncompressed_size=uncompressed_size)
    if len(raw) != uncompressed_size:
        raise ValueError("ABMX decompressed size does not match its prefix")
    unpacked = msgpack.unpackb(raw, raw=False, strict_map_key=False)
    if not isinstance(unpacked, list):
        raise ValueError("ABMX boneData root must be a list")

    preset = {"schema": ABMX_PRESET_SCHEMA, "modifiers": []}
    for index, item in enumerate(unpacked):
        if not isinstance(item, list) or len(item) != 3:
            raise ValueError(f"ABMX bone modifier {index} has an unsupported structure")
        bone, coordinates, bone_location = item
        if not isinstance(coordinates, list) or len(coordinates) != 1:
            raise ValueError(f"ABMX bone modifier {index} must be non-coordinate-specific")
        coordinate = coordinates[0]
        if not isinstance(coordinate, list) or len(coordinate) != 4:
            raise ValueError(f"ABMX bone modifier {index} data has an unsupported structure")
        preset["modifiers"].append(
            {
                "bone": bone,
                "scale": coordinate[0],
                "length": coordinate[1],
                "position": coordinate[2],
                "rotation": coordinate[3],
                "bone_location": bone_location,
            }
        )
    return validate_abmx_preset(preset)


def set_abmx_modifiers(kkex_data: dict[str, Any], modifiers: list[dict[str, Any]]) -> None:
    kkex_data[ABMX_PLUGIN_GUID] = [
        ABMX_PLUGIN_VERSION,
        {ABMX_BONE_DATA_KEY: encode_abmx_bone_data(modifiers)},
    ]


def get_abmx_modifiers(kkex_data: dict[str, Any]) -> list[dict[str, Any]] | None:
    payload = kkex_data.get(ABMX_PLUGIN_GUID)
    if payload is None:
        return None
    if not isinstance(payload, list) or len(payload) != 2 or payload[0] != ABMX_PLUGIN_VERSION:
        raise ValueError("ABMX KKEx payload has an unsupported version or structure")
    data = payload[1]
    if not isinstance(data, dict) or ABMX_BONE_DATA_KEY not in data:
        raise ValueError("ABMX KKEx payload does not contain boneData")
    return decode_abmx_bone_data(data[ABMX_BONE_DATA_KEY])
