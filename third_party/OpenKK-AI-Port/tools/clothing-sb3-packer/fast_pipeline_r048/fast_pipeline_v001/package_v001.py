from __future__ import annotations

import csv
import io
import os
import zipfile
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from xml.sax.saxutils import escape

from .util import normalized_zip_path, sha256_bytes, sha256_file
from .maker_asset_reference_v001 import validate_maker_prefab_reference


DEFAULT_CLOTHING_COLUMNS = [
    "ID", "Kind", "Possess", "Name", "MainManifest", "MainAB", "MainData", "NormalData",
    "StateType", "Coordinate", "Sex", "OverBodyMaskAB", "OverBodyMask", "OverBraMaskAB",
    "OverBraMask", "MainTexAB", "MainTex", "ColorMaskAB", "ColorMaskTex", "MainTex02AB",
    "MainTex02", "ColorMask02AB", "ColorMask02Tex", "KokanHide", "ThumbAB", "ThumbTex",
]
DEFAULT_ACCESSORY_COLUMNS = [
    "ID", "Kind", "Possess", "Name", "MainManifest", "MainAB", "MainData", "Parent",
    "HideHair", "Sex", "ThumbAB", "ThumbTex",
]


def discover_bundle_sidecars(bundle: Path) -> dict[str, Path]:
    """Return only the two canonical streamed-resource siblings SB3 can emit."""
    bundle = bundle.resolve()
    canonical = {
        "resS": Path(str(bundle) + ".resS"),
        "resource": bundle.with_suffix(".resource"),
    }
    forbidden = {
        Path(str(bundle) + ".resource"),
        bundle.with_suffix(".resS"),
        Path(str(bundle) + ".resS.$$$"),
        bundle.with_suffix(".resource.$$$"),
    } - set(canonical.values())
    unexpected = sorted(str(path) for path in forbidden if path.exists())
    if unexpected:
        raise RuntimeError(f"Unexpected or ambiguous AssetBundle resource sidecar: {unexpected[0]}")
    return {kind: path for kind, path in canonical.items() if path.is_file()}


def _sidecar_zip_path(bundle_zip_path: str, kind: str) -> str:
    if kind == "resS":
        return normalized_zip_path(bundle_zip_path + ".resS")
    if kind == "resource":
        return normalized_zip_path(str(PurePosixPath(bundle_zip_path).with_suffix(".resource")))
    raise ValueError(f"Unknown AssetBundle sidecar kind: {kind}")


def manifest_payload(identity: dict[str, Any]) -> bytes:
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<manifest schema-ver="1">',
        f"  <guid>{escape(str(identity['guid']))}</guid>",
        f"  <name>{escape(str(identity['modName']))}</name>",
        f"  <version>{escape(str(identity['version']))}</version>",
        f"  <author>{escape(str(identity['author']))}</author>",
        f"  <description>{escape(str(identity.get('description', '')))}</description>",
    ]
    if identity.get("website") is not None:
        lines.append(f"  <website>{escape(str(identity.get('website', '')))}</website>")
    lines.append("  <game>Koikatsu</game>")
    lines.append("</manifest>")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _maker_columns(slot: dict[str, Any]) -> list[str]:
    explicit = slot["maker"].get("columns")
    if explicit is not None:
        columns = [str(value) for value in explicit]
    elif slot["route"] in {"LOCAL_ROOT_ACCESSORY", "ACCESSORY_CLOTHES"}:
        columns = list(DEFAULT_ACCESSORY_COLUMNS)
    else:
        columns = list(DEFAULT_CLOTHING_COLUMNS)
    if not columns or columns[0] != "ID" or len(columns) != len(set(columns)):
        raise ValueError(f"Invalid Maker columns for slot {slot['id']}")
    return columns


def _maker_row(slot: dict[str, Any], list_id: int, *, thumbnail: dict[str, str] | None) -> dict[str, Any]:
    maker = slot["maker"]
    generated: dict[str, Any] = {
        "ID": list_id,
        "Kind": maker["kind"],
        "Possess": maker.get("possess", 1),
        "Name": maker["name"],
        "MainManifest": "abdata",
        "MainAB": maker["mainAB"],
        "MainData": maker["mainData"],
        "Parent": slot["runtime"]["parent"],
        "Sex": maker.get("sex", 3),
    }
    declared = set(_maker_columns(slot))
    row = {key: value for key, value in generated.items() if key in declared}
    extra = maker.get("extra", {})
    if not isinstance(extra, dict):
        raise ValueError(f"Maker extra must be an object for slot {slot['id']}")
    # Extension columns may add route-specific Maker fields, but must never
    # override values owned by package identity, runtime, or thumbnail authority.
    reserved = set(generated) | {"ThumbAB", "ThumbTex"}
    collisions = sorted(set(extra) & reserved)
    if collisions:
        raise ValueError(
            f"Maker extra collides with generated authority fields for slot {slot['id']}: {collisions}"
        )
    row.update(extra)
    if thumbnail is not None and {"ThumbAB", "ThumbTex"} <= declared:
        row["ThumbAB"] = thumbnail["mainAB"]
        row["ThumbTex"] = thumbnail["mainData"]
    return row


def maker_csv_group_payload(
    rows: list[tuple[dict[str, Any], int]], *, thumbnail: dict[str, str] | None,
) -> bytes:
    if not rows:
        raise ValueError("Maker CSV group cannot be empty")
    first_slot = rows[0][0]
    first_maker = first_slot["maker"]
    columns = _maker_columns(first_slot)
    authority = (
        int(first_maker["category"]),
        int(first_maker.get("distributionNo", 0)),
        str(first_maker.get("baseListPath", 0)),
        columns,
    )
    materialized: list[dict[str, Any]] = []
    ids: set[int] = set()
    for slot, list_id in rows:
        maker = slot["maker"]
        candidate = (
            int(maker["category"]),
            int(maker.get("distributionNo", 0)),
            str(maker.get("baseListPath", 0)),
            _maker_columns(slot),
        )
        if candidate != authority:
            raise ValueError(f"Shared Maker list path has incompatible authority: {slot['id']}")
        if int(list_id) in ids:
            raise ValueError(f"Duplicate Maker category/list ID inside package: {authority[0]}/{list_id}")
        ids.add(int(list_id))
        row = _maker_row(slot, int(list_id), thumbnail=thumbnail)
        unknown = sorted(set(row) - set(columns))
        if unknown:
            raise ValueError(f"Maker row contains columns not declared by slot {slot['id']}: {unknown}")
        materialized.append(row)
    output = io.StringIO(newline="")
    output.write(str(authority[0]) + "\n")
    output.write(str(authority[1]) + "\n")
    output.write(authority[2] + "\n")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(columns)
    for row in materialized:
        writer.writerow([row.get(column, 0) for column in columns])
    return output.getvalue().encode("utf-8-sig")


def maker_csv_payload(slot: dict[str, Any], list_id: int, *, thumbnail: dict[str, str] | None) -> bytes:
    return maker_csv_group_payload([(slot, list_id)], thumbnail=thumbnail)


def build_zipmod(
    *,
    output: Path,
    identity: dict[str, Any],
    slots: list[dict[str, Any]],
    bundles: dict[str, Path],
    list_ids: dict[str, int],
    bundle_sidecars: dict[str, dict[str, Path]] | None = None,
    thumbnail_bundle: Path | None = None,
    timestamp: tuple[int, int, int, int, int, int] = (2026, 1, 1, 0, 0, 0),
) -> dict[str, Any]:
    """Create and freshly reopen exactly one deterministic zipmod."""
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite zipmod: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    archive_payloads: dict[str, bytes | Path] = {"manifest.xml": manifest_payload(identity)}
    maker_rows: list[dict[str, Any]] = []
    sidecar_rows: list[dict[str, Any]] = []
    maker_groups: dict[str, list[tuple[dict[str, Any], int]]] = {}
    thumbnail: dict[str, str] | None = None
    if thumbnail_bundle is not None:
        if not thumbnail_bundle.is_file():
            raise FileNotFoundError(thumbnail_bundle)
        thumb_name = f"chara/thumb/{identity['assetStem']}_thumb.unity3d"
        archive_payloads["abdata/" + thumb_name] = thumbnail_bundle
        thumbnail = {"mainAB": thumb_name, "mainData": identity["assetStem"] + "_thumb"}
    for slot in slots:
        source = bundles.get(slot["id"])
        if source is None or not source.is_file():
            raise FileNotFoundError(f"Final bundle is missing for slot {slot['id']}: {source}")
        prefab_reference = validate_maker_prefab_reference(source, slot['id'], slot['maker']['mainData'])
        bundle_zip_path = normalized_zip_path("abdata/" + slot["maker"]["mainAB"])
        if bundle_zip_path in archive_payloads:
            raise ValueError(f"Duplicate bundle zip path: {bundle_zip_path}")
        archive_payloads[bundle_zip_path] = source
        discovered = discover_bundle_sidecars(source)
        declared = discovered if bundle_sidecars is None else bundle_sidecars.get(slot["id"], {})
        declared = {str(kind): Path(path).resolve() for kind, path in declared.items()}
        if declared != discovered:
            raise RuntimeError(
                f"Final bundle sidecar set changed between SB3 validation and packaging: {slot['id']}"
            )
        for kind, sidecar in sorted(declared.items()):
            sidecar_zip_path = _sidecar_zip_path(bundle_zip_path, kind)
            if sidecar_zip_path in archive_payloads:
                raise ValueError(f"Duplicate bundle sidecar zip path: {sidecar_zip_path}")
            archive_payloads[sidecar_zip_path] = sidecar
            sidecar_rows.append(
                {"slot": slot["id"], "kind": kind, "entry": sidecar_zip_path}
            )
        list_id = int(list_ids[slot["id"]])
        list_zip_path = normalized_zip_path(slot["maker"]["listZipPath"])
        maker_groups.setdefault(list_zip_path, []).append((slot, list_id))
        maker_rows.append(
            {
                "slot": slot["id"],
                "category": int(slot["maker"]["category"]),
                "listId": list_id,
                "name": slot["maker"]["name"],
                "mainAB": slot["maker"]["mainAB"],
                "mainData": slot["maker"]["mainData"],
                "parent": slot["runtime"]["parent"],
                "prefabReference": prefab_reference,
            }
        )
    for list_zip_path, rows in maker_groups.items():
        if list_zip_path in archive_payloads:
            raise ValueError(f"Maker list path collides with another archive entry: {list_zip_path}")
        archive_payloads[list_zip_path] = maker_csv_group_payload(rows, thumbnail=thumbnail)
    if identity.get("preview"):
        preview = Path(identity["preview"]["path"])
        archive_payloads["preview" + preview.suffix.casefold()] = preview
    cv = identity.get("cv")
    if cv:
        archive_payloads["abdata/kkchara/metadata/cv.txt"] = (str(cv) + "\n").encode("utf-8")
    if any(name.casefold().endswith((".card", ".cha")) for name in archive_payloads):
        raise ValueError("Character cards are outside this product scope")
    temp = output.with_name(output.name + ".building-" + os.urandom(6).hex())
    try:
        with zipfile.ZipFile(temp, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name in sorted(archive_payloads):
                source = archive_payloads[name]
                payload = source.read_bytes() if isinstance(source, Path) else source
                info = zipfile.ZipInfo(name, date_time=timestamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, payload)
        if output.exists():
            raise FileExistsError(f"Refusing to overwrite zipmod: {output}")
        os.rename(temp, output)
    finally:
        if temp.exists():
            temp.unlink()
    entries: list[dict[str, Any]] = []
    # The release gate intentionally performs one and only one fresh reopen.
    with zipfile.ZipFile(output, "r") as archive:
        failed = archive.testzip()
        if failed is not None:
            raise RuntimeError(f"Fresh-reopen CRC failed: {failed}")
        if set(archive.namelist()) != set(archive_payloads):
            raise RuntimeError("Fresh-reopen zip entry set changed")
        for name in sorted(archive_payloads):
            expected_source = archive_payloads[name]
            expected = expected_source.read_bytes() if isinstance(expected_source, Path) else expected_source
            actual = archive.read(name)
            if actual != expected:
                raise RuntimeError(f"Fresh-reopen payload differs: {name}")
            entries.append({"entry": name, "bytes": len(actual), "sha256": sha256_bytes(actual)})
    return {
        "status": "PASS_FAST_PIPELINE_ZIPMOD_FRESH_REOPEN_V001",
        "path": str(output),
        "bytes": output.stat().st_size,
        "sha256": sha256_file(output),
        "entries": entries,
        "makerRows": maker_rows,
        "bundleSidecars": [
            {
                **row,
                "bytes": next(item["bytes"] for item in entries if item["entry"] == row["entry"]),
                "sha256": next(item["sha256"] for item in entries if item["entry"] == row["entry"]),
            }
            for row in sidecar_rows
        ],
        "freshReopenCount": 1,
    }
