from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import escape


SCHEMA = "kkchara.zipmod-build-config.v1"
DEFAULT_BLOCKED_TOKENS = ("afu", "阿芙", "sakuraba", "earring", "イヤリング", "耳环", "耳環")


def require(value: bool, message: str) -> None:
    if not value:
        raise RuntimeError(message)


def load_json(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"Missing JSON file: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def bytes_sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest().upper()


def pin(path: Path) -> dict[str, Any]:
    require(path.is_file(), f"Missing file: {path}")
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def normalized_zip_path(value: str) -> str:
    require(bool(value), "Archive path is empty")
    require("\\" not in value, f"Archive path must use forward slashes: {value}")
    path = PurePosixPath(value)
    require(not path.is_absolute(), f"Archive path must be relative: {value}")
    require(".." not in path.parts and "." not in path.parts, f"Unsafe archive path: {value}")
    normalized = str(path)
    require(normalized == value.strip("/"), f"Archive path is not canonical: {value}")
    return normalized


def virtual_asset_to_zip_path(value: str) -> str:
    normalized = normalized_zip_path(value)
    return normalized if normalized.casefold().startswith("abdata/") else "abdata/" + normalized


def validate_pin(spec: dict[str, Any]) -> dict[str, Any]:
    path = Path(spec["path"])
    actual = pin(path)
    expected = spec.get("sha256")
    if expected:
        require(actual["sha256"] == str(expected).upper(), f"Frozen input changed: {path}")
    expected_bytes = spec.get("bytes")
    if expected_bytes is not None:
        require(actual["bytes"] == int(expected_bytes), f"Frozen input size changed: {path}")
    actual["role"] = spec.get("role", "input")
    return actual


def manifest_payload(spec: dict[str, Any]) -> bytes:
    required = ("guid", "name", "version", "author")
    for key in required:
        require(bool(str(spec.get(key, "")).strip()), f"Manifest field is missing: {key}")
    guid = str(spec["guid"]).strip()
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]+", guid) is not None, "Manifest GUID is not reverse-domain safe")
    games = spec.get("games", ["Koikatsu"])
    if isinstance(games, str):
        games = [games]
    require(bool(games), "Manifest requires at least one game")
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<manifest schema-ver="1">',
        f"  <guid>{escape(guid)}</guid>",
        f"  <name>{escape(str(spec['name']))}</name>",
        f"  <version>{escape(str(spec['version']))}</version>",
        f"  <author>{escape(str(spec['author']))}</author>",
        f"  <description>{escape(str(spec.get('description', '')))}</description>",
    ]
    if "website" in spec:
        lines.append(f"  <website>{escape(str(spec.get('website', '')))}</website>")
    for game in games:
        lines.append(f"  <game>{escape(str(game))}</game>")
    lines.append("</manifest>")
    return ("\n".join(lines) + "\n").encode("utf-8")


def maker_csv_payload(spec: dict[str, Any]) -> tuple[bytes, list[dict[str, Any]]]:
    category = int(spec["category"])
    columns = [str(value) for value in spec["columns"]]
    require(columns and columns[0] == "ID", "Maker list first column must be ID")
    require(len(set(columns)) == len(columns), "Maker list has duplicate columns")
    rows = spec.get("rows", [])
    require(bool(rows), "Maker list has no rows")
    normalized_rows: list[dict[str, Any]] = []
    output = io.StringIO(newline="")
    output.write(str(category) + "\n")
    output.write(str(int(spec.get("distributionNo", 0))) + "\n")
    output.write(str(spec.get("baseListPath", 0)) + "\n")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        require(isinstance(row, dict), "Maker list rows must be objects keyed by column name")
        unknown = sorted(set(row) - set(columns))
        require(not unknown, f"Maker row has unknown columns: {unknown}")
        values = [row.get(column, 0) for column in columns]
        list_id = int(row["ID"])
        writer.writerow(values)
        normalized_rows.append({"category": category, "id": list_id, "values": dict(zip(columns, values))})
    return output.getvalue().encode("utf-8-sig"), normalized_rows


def read_zip_manifest_guid(archive: zipfile.ZipFile, normalized: dict[str, str]) -> str | None:
    manifest_name = normalized.get("manifest.xml")
    if not manifest_name:
        return None
    text = archive.read(manifest_name).decode("utf-8-sig", "replace")
    match = re.search(r"<guid>(.*?)</guid>", text, re.I | re.S)
    return match.group(1).strip() if match else None


def parse_installed_maker_csv(payload: bytes) -> tuple[int, list[dict[str, str]]] | None:
    lines = payload.decode("utf-8-sig", "replace").splitlines()
    if len(lines) < 5:
        return None
    try:
        category = int(lines[0].strip())
    except ValueError:
        return None
    try:
        rows = list(csv.DictReader(lines[3:]))
    except csv.Error:
        return None
    return category, rows


def scan_installed(
    mods_root: Path,
    guid: str,
    list_pairs: set[tuple[int, int]],
    expected_entries: set[str],
    sample_category: int,
    sample_count: int,
    sample_seed: int,
    sample_exclusions: tuple[str, ...],
) -> dict[str, Any]:
    require(mods_root.is_dir(), f"Mods root is missing: {mods_root}")
    guid_hits: list[str] = []
    list_hits: list[dict[str, Any]] = []
    entry_hits: list[dict[str, Any]] = []
    unreadable: list[dict[str, str]] = []
    sample_candidates: list[dict[str, Any]] = []
    zip_count = 0
    expected_folded = {value.casefold(): value for value in expected_entries}
    for package in mods_root.rglob("*.zipmod"):
        zip_count += 1
        try:
            with zipfile.ZipFile(package) as archive:
                names = archive.namelist()
                normalized = {str(PurePosixPath(name)).casefold(): name for name in names}
                for folded, expected in expected_folded.items():
                    if folded in normalized:
                        entry_hits.append({"package": str(package), "expected": expected, "entry": normalized[folded]})
                package_guid = read_zip_manifest_guid(archive, normalized)
                if package_guid and package_guid.casefold() == guid.casefold():
                    guid_hits.append(str(package))
                package_folded = str(package).casefold()
                sample_allowed = not any(token.casefold() in package_folded for token in sample_exclusions)
                for name in names:
                    if not name.casefold().startswith("abdata/list/characustom/") or not name.casefold().endswith(".csv"):
                        continue
                    parsed = parse_installed_maker_csv(archive.read(name))
                    if parsed is None:
                        continue
                    category, rows = parsed
                    for row in rows:
                        try:
                            list_id = int(row.get("ID", ""))
                        except ValueError:
                            continue
                        if (category, list_id) in list_pairs:
                            list_hits.append({"package": str(package), "entry": name, "category": category, "id": list_id})
                        if sample_allowed and category == sample_category:
                            main_ab = row.get("MainAB", "")
                            main_entry = virtual_asset_to_zip_path(main_ab) if main_ab and main_ab != "0" else ""
                            if main_entry and main_entry.casefold() in normalized:
                                sample_candidates.append({
                                    "package": str(package),
                                    "guid": package_guid,
                                    "listEntry": name,
                                    "category": category,
                                    "id": list_id,
                                    "name": row.get("Name", ""),
                                    "mainAB": main_ab,
                                    "mainData": row.get("MainData", ""),
                                    "thumbAB": row.get("ThumbAB", ""),
                                    "thumbTex": row.get("ThumbTex", ""),
                                })
                                sample_allowed = False
                                break
        except Exception as exc:
            unreadable.append({"package": str(package), "error": str(exc)})
    for expected in expected_entries:
        loose = mods_root / Path(*PurePosixPath(expected).parts)
        if loose.exists():
            entry_hits.append({"package": "<loose mods tree>", "expected": expected, "entry": str(loose)})
    rng = random.Random(sample_seed)
    samples = rng.sample(sample_candidates, min(sample_count, len(sample_candidates))) if sample_candidates else []
    return {
        "scannedZipmodCount": zip_count,
        "guidHits": guid_hits,
        "listIdHits": list_hits,
        "entryHits": entry_hits,
        "unreadableZipmods": unreadable,
        "normalStructureSampleCategory": sample_category,
        "normalStructureSampleSeed": sample_seed,
        "normalStructureEligibleCount": len(sample_candidates),
        "normalStructureSamples": samples,
    }


def process_rows_for_reference_closure(
    maker_rows: list[dict[str, Any]], archive_paths: set[str], allowed_external: set[str]
) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []
    folded = {value.casefold() for value in archive_paths}
    allowed = {value.casefold() for value in allowed_external}
    for row in maker_rows:
        values = row["values"]
        for ab_key, asset_key in (("MainAB", "MainData"), ("ThumbAB", "ThumbTex")):
            ab_value = str(values.get(ab_key, "0"))
            asset_value = str(values.get(asset_key, "0"))
            if ab_value in ("", "0"):
                require(asset_value in ("", "0"), f"{asset_key} is set without {ab_key}")
                continue
            archive_path = virtual_asset_to_zip_path(ab_value)
            require(
                archive_path.casefold() in folded or archive_path.casefold() in allowed,
                f"Maker list {ab_key} has no archive/external payload: {archive_path}",
            )
            require(asset_value not in ("", "0"), f"{asset_key} is empty for {ab_key}={ab_value}")
            checks.append({"abKey": ab_key, "assetKey": asset_key, "archivePath": archive_path, "assetName": asset_value})
    return checks


def run_unity_thumbnail(config: dict[str, Any], work_directory: Path) -> tuple[Path, dict[str, Any]]:
    source = Path(config["sourceImage"])
    unity = Path(config["unityExecutable"])
    project = Path(config["unityProject"])
    require(source.is_file(), f"Thumbnail source is missing: {source}")
    require(unity.is_file(), f"Unity executable is missing: {unity}")
    require((project / "ProjectSettings" / "ProjectVersion.txt").is_file(), f"Unity thumbnail project is incomplete: {project}")
    output_directory = work_directory / "thumbnail-unity-output"
    output_directory.mkdir(parents=True, exist_ok=False)
    report = work_directory / "thumbnail-unity-build.json"
    log = work_directory / "thumbnail-unity.log"
    bundle_name = Path(normalized_zip_path(config["zipPath"])).name
    command = [
        str(unity), "-batchmode", "-nographics", "-quit", "-projectPath", str(project),
        "-executeMethod", str(config.get("builderMethod", "KKCharaZipmodThumbnailBuilderV001.Build")),
        "-logFile", str(log),
        "-kkThumbnailSource", str(source),
        "-kkThumbnailAssetName", str(config["assetName"]),
        "-kkThumbnailBundleName", bundle_name,
        "-kkThumbnailOutputDirectory", str(output_directory),
        "-kkThumbnailReport", str(report),
        "-kkThumbnailRunId", str(config["runId"]),
        "-kkThumbnailMaxSize", str(int(config.get("maxTextureSize", 512))),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    require(completed.returncode == 0, f"Unity thumbnail build failed; see {log}\n{completed.stdout}\n{completed.stderr}")
    require(report.is_file(), f"Unity thumbnail report is missing: {report}")
    report_data = load_json(report)
    require(report_data.get("status") == "PASS", "Unity thumbnail report did not pass")
    require(report_data.get("unityVersion") == "5.6.2f1", f"Wrong Unity version: {report_data.get('unityVersion')}")
    bundle = output_directory / bundle_name
    require(bundle.is_file(), f"Unity thumbnail bundle is missing: {bundle}")
    require(report_data.get("bundleSha256") == sha256(bundle), "Unity thumbnail bundle/report hash mismatch")
    return bundle, {"command": command, "report": pin(report), "log": pin(log), "bundle": pin(bundle), "details": report_data}


def sb3_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def run_sb3_probes(
    specs: list[dict[str, Any]], thumbnail_bundle: Path | None, work_directory: Path
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for index, spec in enumerate(specs):
        executable = Path(spec["executable"])
        require(executable.is_file(), f"SB3UtilityScript executable is missing: {executable}")
        source_value = str(spec["source"])
        source = thumbnail_bundle if source_value == "$thumbnailBundle" else Path(source_value)
        require(source is not None and source.is_file(), f"SB3 probe source is missing: {source}")
        label = re.sub(r"[^A-Za-z0-9_-]", "_", str(spec.get("label", f"probe-{index}")))
        script = work_directory / f"sb3-probe-{index:02d}-{label}.sb3.txt"
        log = work_directory / f"sb3-probe-{index:02d}-{label}.log"
        expected_name = str(spec["expectedName"])
        class_name = str(spec["className"])
        marker = f"KKCHARA_ZIPMOD_SB3_PROBE_PASS::{label}::{class_name}::{expected_name}"
        lines = [
            'LoadPlugin(PluginDirectory+"UnityPlugin.dll")',
            f'parser = OpenUnity3d(path="{sb3_escape(str(source))}")',
            'editor = Unity3dEditor(parser=parser)',
        ]
        if "componentIndex" in spec:
            component_index = int(spec["componentIndex"])
            require(component_index >= 0, f"SB3 probe componentIndex must be nonnegative: {label}")
            if class_name == "Animator":
                lines.extend([
                    f'virtualAnimator = editor.OpenVirtualAnimator(componentIndex={component_index})',
                    'animatorEditor = AnimatorEditor(parser=virtualAnimator)',
                ])
            else:
                lines.append(f'asset = editor.LoadWhenNeeded(componentIndex={component_index})')
        else:
            lines.extend([
                'editor.GetAssetNames(filter=True)',
                f'idx = editor.ComponentIndex(name="{sb3_escape(expected_name)}", clsIDname="{sb3_escape(class_name)}")',
                'asset = editor.LoadWhenNeeded(componentIndex=idx)',
            ])
        lines.extend([f'Log("{sb3_escape(marker)}")', ""])
        payload = "\n".join(lines).encode("utf-8")
        script.write_bytes(payload)
        completed = subprocess.run(
            [str(executable), str(script)], cwd=str(executable.parent), capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        combined = completed.stdout + ("\n" + completed.stderr if completed.stderr else "")
        log.write_text(combined, encoding="utf-8")
        required_log_token = str(spec.get("requiredLogToken", ""))
        require(completed.returncode == 0 and marker in combined, f"SB3 fresh-open probe failed: {label}; see {log}")
        require(not required_log_token or required_log_token in combined, f"SB3 probe log token missing for {label}: {required_log_token}")
        results.append({
            "label": label,
            "source": pin(source),
            "expectedName": expected_name,
            "className": class_name,
            "componentIndex": spec.get("componentIndex"),
            "requiredLogToken": required_log_token,
            "script": pin(script),
            "log": pin(log),
            "status": "PASS_FRESH_OPEN_ASSET_NAME_RESOLVED",
        })
    return results


def build(config_path: Path) -> dict[str, Any]:
    config = load_json(config_path)
    require(config.get("schema") == SCHEMA, f"Unsupported config schema: {config.get('schema')}")
    package_spec = config["package"]
    manifest_spec = config["manifest"]
    mods_root = Path(package_spec["modsRoot"])
    work_directory = Path(package_spec["workDirectory"])
    zipmod = Path(package_spec["output"])
    evidence_path = Path(package_spec["evidence"])
    require(not work_directory.exists(), f"Refusing to reuse package work directory: {work_directory}")
    require(not zipmod.exists(), f"Refusing to overwrite zipmod: {zipmod}")
    require(not evidence_path.exists(), f"Refusing to overwrite package evidence: {evidence_path}")
    require(work_directory.resolve() in zipmod.resolve().parents, "Zipmod output must be inside the exclusive work directory")

    validated_inputs = [validate_pin(spec) for spec in config.get("inputPins", [])]
    archive_paths: set[str] = {"manifest.xml"}
    payload_specs = config.get("payloads", [])
    require(bool(payload_specs), "At least one payload is required")
    for spec in payload_specs:
        archive_paths.add(normalized_zip_path(spec["zipPath"]))
    list_pairs: set[tuple[int, int]] = set()
    maker_list_payloads: dict[str, bytes] = {}
    maker_rows: list[dict[str, Any]] = []
    for spec in config.get("makerLists", []):
        list_path = normalized_zip_path(spec["zipPath"])
        require(list_path not in archive_paths, f"Duplicate archive path: {list_path}")
        archive_paths.add(list_path)
        payload, rows = maker_csv_payload(spec)
        maker_list_payloads[list_path] = payload
        for row in rows:
            pair = (row["category"], row["id"])
            require(pair not in list_pairs, f"Duplicate category/list ID in config: {pair}")
            list_pairs.add(pair)
            maker_rows.append(row)
    thumbnail_spec = config.get("thumbnail")
    if thumbnail_spec:
        thumbnail_zip_path = normalized_zip_path(thumbnail_spec["zipPath"])
        require(thumbnail_zip_path not in archive_paths, f"Duplicate thumbnail archive path: {thumbnail_zip_path}")
        archive_paths.add(thumbnail_zip_path)
    else:
        thumbnail_zip_path = ""

    allowed_external = {virtual_asset_to_zip_path(value) for value in config.get("allowedExternalAssetBundles", [])}
    reference_checks = process_rows_for_reference_closure(maker_rows, archive_paths, allowed_external)
    sample_spec = config.get("normalStructureSample", {})
    collision = scan_installed(
        mods_root=mods_root,
        guid=str(manifest_spec["guid"]),
        list_pairs=list_pairs,
        expected_entries=archive_paths - {"manifest.xml"},
        sample_category=int(sample_spec.get("category", 105)),
        sample_count=int(sample_spec.get("count", 3)),
        sample_seed=int(sample_spec.get("seed", 5010)),
        sample_exclusions=tuple(sample_spec.get("excludeTokens", DEFAULT_BLOCKED_TOKENS)),
    )
    require(not collision["guidHits"], f"GUID collision: {collision['guidHits']}")
    require(not collision["listIdHits"], f"Category/list ID collision: {collision['listIdHits']}")
    require(not collision["entryHits"], f"Archive path collision: {collision['entryHits']}")
    if not bool(package_spec.get("allowUnreadableInstalledZipmods", False)):
        require(not collision["unreadableZipmods"], f"Unreadable installed zipmods make scan incomplete: {collision['unreadableZipmods'][:5]}")
    if bool(sample_spec.get("required", True)):
        require(bool(collision["normalStructureSamples"]), "No normal installed zipmod structure sample was found")

    work_directory.mkdir(parents=True, exist_ok=False)
    thumbnail_bundle: Path | None = None
    thumbnail_build: dict[str, Any] | None = None
    if thumbnail_spec:
        thumbnail_bundle, thumbnail_build = run_unity_thumbnail(thumbnail_spec, work_directory)

    sb3_probes = run_sb3_probes(config.get("sb3Probes", []), thumbnail_bundle, work_directory)
    manifest = manifest_payload(manifest_spec)
    archive_payloads: dict[str, bytes | Path] = {"manifest.xml": manifest}
    for spec in payload_specs:
        source = Path(spec["source"])
        require(source.is_file(), f"Payload source is missing: {source}")
        if spec.get("sha256"):
            require(sha256(source) == str(spec["sha256"]).upper(), f"Payload source changed: {source}")
        archive_payloads[normalized_zip_path(spec["zipPath"])] = source
    archive_payloads.update(maker_list_payloads)
    if thumbnail_bundle is not None:
        archive_payloads[thumbnail_zip_path] = thumbnail_bundle
    require(set(archive_payloads) == archive_paths, "Archive payload path set changed after preparation")

    timestamp = tuple(int(value) for value in package_spec.get("zipTimestamp", [2026, 1, 1, 0, 0, 0]))
    require(len(timestamp) == 6, "zipTimestamp must contain six integers")
    temporary = zipmod.with_suffix(zipmod.suffix + ".tmp")
    require(not temporary.exists(), f"Stale package temporary exists: {temporary}")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(archive_payloads):
            source = archive_payloads[name]
            payload = source.read_bytes() if isinstance(source, Path) else source
            info = zipfile.ZipInfo(name, date_time=timestamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, payload)
    os.replace(temporary, zipmod)

    entries: list[dict[str, Any]] = []
    with zipfile.ZipFile(zipmod) as archive:
        require(archive.testzip() is None, "Fresh-reopen zip CRC test failed")
        require(set(archive.namelist()) == archive_paths, "Fresh-reopen zip entry set mismatch")
        for name in sorted(archive_payloads):
            source = archive_payloads[name]
            expected = source.read_bytes() if isinstance(source, Path) else source
            actual = archive.read(name)
            require(actual == expected, f"Fresh-reopen archive payload mismatch: {name}")
            entries.append({"entry": name, "bytes": len(actual), "sha256": bytes_sha256(actual)})
        parsed_manifest = ElementTree.fromstring(archive.read("manifest.xml"))
        require(parsed_manifest.findtext("guid") == manifest_spec["guid"], "Fresh-reopen manifest GUID mismatch")
        for list_path, expected in maker_list_payloads.items():
            parsed = parse_installed_maker_csv(archive.read(list_path))
            require(parsed is not None, f"Fresh-reopen Maker CSV parse failed: {list_path}")
            require(archive.read(list_path) == expected, f"Fresh-reopen Maker CSV changed: {list_path}")
        text_surface = "\n".join(archive.namelist()) + "\n" + archive.read("manifest.xml").decode("utf-8")
        for payload in maker_list_payloads.values():
            text_surface += "\n" + payload.decode("utf-8-sig")
        forbidden = tuple(config.get("forbiddenTextTokens", DEFAULT_BLOCKED_TOKENS))
        require(not any(token.casefold() in text_surface.casefold() for token in forbidden), "Forbidden donor/removed-scope token entered text payload")
        require(not any(name.casefold().endswith((".card", ".cha")) for name in archive.namelist()), "Character card entered zipmod")

    maker_summary = [{
        "category": row["category"], "id": row["id"], "name": str(row["values"].get("Name", "")),
        "mainAB": str(row["values"].get("MainAB", "")), "mainData": str(row["values"].get("MainData", "")),
        "thumbAB": str(row["values"].get("ThumbAB", "")), "thumbTex": str(row["values"].get("ThumbTex", "")),
    } for row in maker_rows]
    evidence = {
        "schema": "kkchara.zipmod-build-and-collision-audit.v1",
        "generatedUtc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS_READY_FOR_PROCESS_GATED_DEPLOYMENT",
        "config": pin(config_path),
        "manifest": manifest_spec,
        "inputPins": validated_inputs,
        "zipmod": pin(zipmod),
        "entries": entries,
        "entryCount": len(entries),
        "makerRows": maker_summary,
        "makerReferenceClosure": reference_checks,
        "thumbnailBuild": thumbnail_build,
        "sb3FreshOpenProbes": sb3_probes,
        "collisionScan": collision,
        "cardFiles": 0,
        "headmodFiles": 0,
        "deployed": False,
        "runtimeProven": False,
        "visualAccepted": False,
    }
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"status": evidence["status"], "zipmod": pin(zipmod), "evidence": pin(evidence_path), "makerRows": maker_summary, "collisionScan": collision}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a deterministic, collision-audited Koikatsu Sideloader zipmod from JSON.")
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        result = build(args.config.resolve())
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
