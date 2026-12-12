from __future__ import annotations

import csv
import re
from pathlib import Path
from xml.etree import ElementTree as ET

EXPECTED_MANIFEST = {
    "guid": "com.local.kkchara.hoheto.v1",
    "name": "Hoheto Character Reconstruction",
    "version": "0.2.2",
    "game": "Koikatsu",
}

EXPECTED_LISTS = {
    "hoheto_head.csv": ("100", "930000", "p_cf_head_00"),
    "hoheto_hair.csv": ("123", "930100", "hoheto_hair"),
    "hoheto_bag.csv": ("125", "930101", "hoheto_bag"),
    "hoheto_ring.csv": ("129", "930102", "hoheto_ring"),
    "hoheto_outfit.csv": ("105", "930200", "hoheto_outfit"),
    "hoheto_stockings.csv": ("110", "930201", "hoheto_stockings"),
    "hoheto_shoes.csv": ("112", "930202", "hoheto_shoes"),
}

EXPECTED_FACE_LISTS = {
    "hoheto_eyebrow.csv": ("406", "930300", "EyebrowTex", "hoheto_eyebrow"),
    "hoheto_eye_white.csv": ("407", "930301", "EyeWhiteTex", "hoheto_eye_white"),
    "hoheto_iris_left.csv": ("408", "930302", "EyeTex", "hoheto_iris_left"),
    "hoheto_iris_right.csv": ("408", "930303", "EyeTex", "hoheto_iris_right"),
    "hoheto_eyeline_up.csv": ("412", "930304", "EyelineUpTex", "hoheto_eyeline_up"),
    "hoheto_eyeline_down.csv": ("413", "930305", "EyelineDownTex", "hoheto_eyeline_down"),
    "hoheto_nose.csv": ("414", "930306", "NoseTex", "hoheto_nose"),
}

HEAD_BUNDLE = "chara/kkchara/hoheto_head.unity3d"
ITEM_BUNDLE = "chara/kkchara/hoheto_items.unity3d"
FACE_BUNDLE = "chara/kkchara/hoheto_face_assets.unity3d"
THUMB_BUNDLE = "chara/kkchara/hoheto_thumb.unity3d"
HAIR_COMPONENT_GUID = "39205b8bef03dac47beaaa689abed9a3"
ACCESSORY_COMPONENT_GUID = "31f44d44d0d9ea540bc5c8079230ddef"
DYNAMIC_BONE_GUID = "ab191d3e4e2f8d54fa6b12fb13f5a6d1"
HOHETO_HAIR_PARENT = "cf_j_head"


def _renderer_reference_count(component: str, field: str) -> int:
    match = re.search(rf"(?m)^  {re.escape(field)}:(?:\s*\[\])?\s*$", component)
    if match is None:
        return -1
    remainder = component[match.end() :]
    count = 0
    for line in remainder.splitlines():
        if line.startswith("  - "):
            count += 1
            continue
        if line.startswith("  ") and line.strip():
            break
    return count


def validate_hoheto_hair_prefab(prefab_path: str | Path) -> dict[str, object]:
    """Validate the generated Accessory Hair contract before bundling it."""
    path = Path(prefab_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []

    game_object_count = len(re.findall(r"(?m)^--- !u!1 &", text))
    transform_count = len(re.findall(r"(?m)^--- !u!4 &", text))
    skinned_renderer_count = len(re.findall(r"(?m)^--- !u!137 &", text))
    mesh_renderer_count = len(re.findall(r"(?m)^--- !u!23 &", text))
    layers = [int(value) for value in re.findall(r"(?m)^  m_Layer: (\d+)\s*$", text)]
    names = re.findall(r"(?m)^  m_Name: (.+)\s*$", text)
    hair_bones = [name for name in names if name.startswith("hoheto_hair_")]
    dynamic_bone_count = text.count(f"guid: {DYNAMIC_BONE_GUID}")
    accessory_component_count = text.count(f"guid: {ACCESSORY_COMPONENT_GUID}")

    documents = re.split(r"(?m)(?=^--- !u!)", text)
    hair_component = next(
        (document for document in documents if f"guid: {HAIR_COMPONENT_GUID}" in document),
        None,
    )
    if hair_component is None:
        hair_renderer_count = -1
        accessory_renderer_count = -1
        errors.append("missing ChaCustomHairComponent")
    else:
        hair_renderer_count = _renderer_reference_count(hair_component, "rendHair")
        accessory_renderer_count = _renderer_reference_count(hair_component, "rendAccessory")

    expected = {
        "game_object_count": 47,
        "transform_count": 47,
        "skinned_renderer_count": 7,
        "mesh_renderer_count": 0,
        "hair_bone_count": 38,
        "dynamic_bone_count": 13,
        "accessory_component_count": 1,
        "hair_renderer_count": 6,
        "accessory_renderer_count": 1,
    }
    actual = {
        "game_object_count": game_object_count,
        "transform_count": transform_count,
        "skinned_renderer_count": skinned_renderer_count,
        "mesh_renderer_count": mesh_renderer_count,
        "hair_bone_count": len(hair_bones),
        "dynamic_bone_count": dynamic_bone_count,
        "accessory_component_count": accessory_component_count,
        "hair_renderer_count": hair_renderer_count,
        "accessory_renderer_count": accessory_renderer_count,
    }
    for field, value in expected.items():
        if actual[field] != value:
            errors.append(f"{field} is {actual[field]}, expected {value}")
    if len(set(hair_bones)) != len(hair_bones):
        errors.append("hair bone names are not unique")
    if len(layers) != game_object_count:
        errors.append(f"layer count is {len(layers)}, expected one for each of {game_object_count} GameObjects")
    if any(layer != 10 for layer in layers):
        errors.append("all generated hair GameObjects must use Chara layer 10")
    if "  m_Name: N_move" not in text:
        errors.append("missing N_move")

    return {
        "schema": "kkchara.hoheto-hair-prefab-validation.v1",
        "valid": not errors,
        "prefab": str(path),
        **actual,
        "layers": sorted(set(layers)),
        "hair_bones_unique": len(set(hair_bones)) == len(hair_bones),
        "errors": errors,
    }


def _read_list(path: Path) -> tuple[list[str], dict[str, str]]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) != 5:
        raise ValueError(f"{path.name} must contain three list headers, one CSV header, and one row")
    rows = list(csv.DictReader(lines[3:]))
    if len(rows) != 1 or None in rows[0]:
        raise ValueError(f"{path.name} must contain exactly one structurally valid CSV row")
    return lines[:3], rows[0]


def _read_list_rows(path: Path) -> list[dict[str, str]]:
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    if len(lines) < 5:
        raise ValueError(f"{path.name} is not a complete list CSV")
    rows = list(csv.DictReader(lines[3:]))
    if any(None in row for row in rows):
        raise ValueError(f"{path.name} contains a structurally invalid CSV row")
    return rows


def _manifest_values(path: Path) -> dict[str, str]:
    root = ET.parse(path).getroot()
    return {child.tag: (child.text or "").strip() for child in root}


def _meta_guids(root: Path) -> dict[str, list[Path]]:
    result: dict[str, list[Path]] = {}
    pattern = re.compile(r"(?m)^guid:\s*([0-9a-fA-F]{32})\s*$")
    for path in root.rglob("*.meta"):
        match = pattern.search(path.read_text(encoding="utf-8", errors="replace"))
        if match:
            result.setdefault(match.group(1).lower(), []).append(path)
    return result


def validate_hoheto_kmt(mod_root: str | Path, kmt_root: str | Path | None = None) -> dict[str, object]:
    root = Path(mod_root).resolve()
    kmt = Path(kmt_root).resolve() if kmt_root is not None else root.parents[2]
    errors: list[str] = []

    manifest_path = root / "manifest.xml"
    if not manifest_path.is_file():
        errors.append(f"missing manifest: {manifest_path}")
        manifest: dict[str, str] = {}
    else:
        manifest = _manifest_values(manifest_path)
        for key, expected in EXPECTED_MANIFEST.items():
            if manifest.get(key) != expected:
                errors.append(f"manifest {key} is {manifest.get(key)!r}, expected {expected!r}")

    list_root = root / "List" / "Maker"
    found_lists = {path.name for path in list_root.glob("*.csv")}
    expected_list_names = set(EXPECTED_LISTS) | set(EXPECTED_FACE_LISTS)
    if found_lists != expected_list_names:
        errors.append(f"list files differ: found {sorted(found_lists)!r}")

    rows: dict[str, dict[str, str]] = {}
    ids: list[str] = []
    for name, (category, expected_id, main_data) in EXPECTED_LISTS.items():
        path = list_root / name
        if not path.is_file():
            continue
        try:
            headers, row = _read_list(path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        rows[name] = row
        if headers != [category, "0", "0"]:
            errors.append(f"{name} list headers are {headers!r}, expected {[category, '0', '0']!r}")
        if row.get("ID") != expected_id:
            errors.append(f"{name} ID is {row.get('ID')!r}, expected {expected_id!r}")
        if row.get("MainData") != main_data:
            errors.append(f"{name} MainData is {row.get('MainData')!r}, expected {main_data!r}")
        ids.append(row.get("ID", ""))
        expected_bundle = HEAD_BUNDLE if name == "hoheto_head.csv" else ITEM_BUNDLE
        if row.get("MainAB") != expected_bundle:
            errors.append(f"{name} MainAB is {row.get('MainAB')!r}, expected {expected_bundle!r}")
        if row.get("ThumbAB") != THUMB_BUNDLE:
            errors.append(f"{name} ThumbAB is {row.get('ThumbAB')!r}, expected {THUMB_BUNDLE!r}")
        if row.get("ThumbTex") != name.removesuffix(".csv") + "_thumb":
            errors.append(f"{name} has an unexpected ThumbTex: {row.get('ThumbTex')!r}")

    hair_row = rows.get("hoheto_hair.csv")
    if hair_row is not None and hair_row.get("Parent") != HOHETO_HAIR_PARENT:
        errors.append(
            "hoheto_hair.csv Parent is "
            f"{hair_row.get('Parent')!r}, expected {HOHETO_HAIR_PARENT!r}"
        )

    for name, (category, expected_id, texture_field, texture_name) in EXPECTED_FACE_LISTS.items():
        path = list_root / name
        if not path.is_file():
            continue
        try:
            headers, row = _read_list(path)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        rows[name] = row
        if headers != [category, "0", "0"]:
            errors.append(f"{name} list headers are {headers!r}, expected {[category, '0', '0']!r}")
        if row.get("ID") != expected_id:
            errors.append(f"{name} ID is {row.get('ID')!r}, expected {expected_id!r}")
        if row.get(texture_field) != texture_name:
            errors.append(f"{name} {texture_field} is {row.get(texture_field)!r}, expected {texture_name!r}")
        if row.get("MainAB") != FACE_BUNDLE:
            errors.append(f"{name} MainAB is {row.get('MainAB')!r}, expected {FACE_BUNDLE!r}")
        if row.get("ThumbAB") != THUMB_BUNDLE:
            errors.append(f"{name} ThumbAB is {row.get('ThumbAB')!r}, expected {THUMB_BUNDLE!r}")
        if row.get("ThumbTex") != "hoheto_face_thumb":
            errors.append(f"{name} has an unexpected ThumbTex: {row.get('ThumbTex')!r}")
        ids.append(row.get("ID", ""))

    eyeline_up = rows.get("hoheto_eyeline_up.csv", {})
    if eyeline_up.get("EyelineShadowTex") != "hoheto_transparent":
        errors.append("hoheto_eyeline_up.csv must use the generated transparent shadow texture")

    if len(ids) != len(set(ids)):
        errors.append("Hoheto list IDs are not unique")

    head_row = rows.get("hoheto_head.csv", {})
    for field in ("MatAB", "MainTexAB", "ColorMaskAB"):
        if head_row.get(field) != HEAD_BUNDLE:
            errors.append(f"hoheto_head.csv {field} is not the head bundle")

    required = [
        *(root / "Source" / f"hoheto_{name}.fbx" for name in ("hair", "outfit", "stockings", "shoes", "bag", "ring")),
        *(root / "Textures" / f"{name}.png" for name in ("前发", "后发", "辫子", "服", "外套")),
        *(
            root / "FaceTextures" / f"{name}.png"
            for name in (
                "hoheto_eyebrow",
                "hoheto_eye_white",
                "hoheto_iris_left",
                "hoheto_iris_right",
                "hoheto_eyeline_up",
                "hoheto_eyeline_down",
                "hoheto_nose",
            )
        ),
        *(
            root / "Thumbnails" / f"hoheto_{name}_thumb.png"
            for name in ("head", "hair", "outfit", "stockings", "shoes", "bag", "ring")
        ),
        root / "Thumbnails" / "hoheto_face_thumb.png",
        root / "HeadType" / "Prefab" / "p_cf_head_00.prefab",
        root / "HeadType" / "Mesh" / "cf_O_face.asset",
        root / "Editor" / "HohetoBuilder.cs",
    ]
    for path in required:
        if not path.is_file():
            errors.append(f"missing required prepared asset: {path}")

    builder_path = root / "Editor" / "HohetoBuilder.cs"
    if builder_path.is_file():
        builder = builder_path.read_text(encoding="utf-8-sig")
        snippets = [
            HEAD_BUNDLE,
            ITEM_BUNDLE,
            FACE_BUNDLE,
            THUMB_BUNDLE,
            "hoheto_transparent",
            "KKCHARA_HOHETO_PACKAGED",
        ]
        snippets.extend(f'"hoheto_{name}"' for name in ("hair", "outfit", "stockings", "shoes", "bag", "ring"))
        for snippet in snippets:
            if snippet not in builder:
                errors.append(f"builder is missing required reference {snippet!r}")

    target_guids = _meta_guids(root)
    for guid, paths in target_guids.items():
        if len(paths) > 1:
            errors.append(f"duplicate target meta GUID {guid}: {', '.join(str(path) for path in paths)}")

    mods_root = kmt / "Assets" / "Mods"
    other_id_conflicts: dict[str, list[str]] = {}
    other_guid_conflicts: dict[str, list[str]] = {}
    if mods_root.is_dir():
        target_ids = set(ids)
        for path in mods_root.rglob("*.csv"):
            if root == path or root in path.parents:
                continue
            try:
                other_rows = _read_list_rows(path)
            except (OSError, UnicodeError, ValueError):
                continue
            for row in other_rows:
                value = row.get("ID", "")
                if value in target_ids:
                    other_id_conflicts.setdefault(value, []).append(str(path))
        for path in mods_root.rglob("manifest.xml"):
            if root == path or root in path.parents:
                continue
            try:
                other_manifest = _manifest_values(path)
            except (OSError, ET.ParseError):
                continue
            if other_manifest.get("guid") == EXPECTED_MANIFEST["guid"]:
                other_guid_conflicts.setdefault(EXPECTED_MANIFEST["guid"], []).append(str(path))

    assets_root = kmt / "Assets"
    if assets_root.is_dir() and target_guids:
        target_guid_set = set(target_guids)
        for guid, paths in _meta_guids(assets_root).items():
            outside = [path for path in paths if root not in path.parents]
            if guid in target_guid_set and outside:
                other_guid_conflicts.setdefault(guid, []).extend(str(path) for path in outside)

    for value, paths in sorted(other_id_conflicts.items()):
        errors.append(f"list ID {value} collides with: {', '.join(paths)}")
    for value, paths in sorted(other_guid_conflicts.items()):
        errors.append(f"GUID {value} collides with: {', '.join(sorted(set(paths)))}")

    return {
        "schema": "kkchara.hoheto-kmt-validation.v1",
        "valid": not errors,
        "mod_root": str(root),
        "kmt_root": str(kmt),
        "manifest": manifest,
        "list_ids": sorted(ids),
        "list_count": len(rows),
        "required_asset_count": len(required),
        "target_meta_guid_count": len(target_guids),
        "errors": errors,
    }
