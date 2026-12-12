from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SCHEMA = "kkchara.head-hair-release.v1"
MATERIAL_HANDOFF_SCHEMA = "kkchara.material-handoff.v1"
MATERIAL_HANDOFF_STATES = {
    "bound-source",
    "flat-color-source",
    "intentional-empty-source",
}
DEFAULT_BLOCKED_PROCESSES = (
    "Koikatu",
    "KoikatuVR",
    "CharaStudio",
    "StudioNEOV2",
    "blender",
    "Unity",
    "UnityHub",
    "SB3Utility",
    "SB3UtilityGUI",
)
UNITY_FAILURE_PATTERNS = (
    r"\bScripts have compiler errors\b",
    r"\bexecuteMethod class .* could not be found\b",
    r"\bAborting batchmode due to failure\b",
    r"\bBuildPipeline\.BuildAssetBundles failed\b",
    r"\bUnhandled Exception\b",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _resolve(base: Path, value: str | os.PathLike[str]) -> Path:
    path = Path(value)
    return path if path.is_absolute() else (base / path).resolve()


def load_release_config(config_path: str | os.PathLike[str]) -> tuple[dict[str, Any], Path]:
    path = Path(config_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    config = json.loads(path.read_text(encoding="utf-8"))
    if config.get("schema") != SCHEMA:
        raise ValueError(f"unsupported release schema: {config.get('schema')!r}")
    if config.get("assetKind") not in {"head", "hair"}:
        raise ValueError("assetKind must be 'head' or 'hair'")
    identity = config.get("identity") or {}
    for field in ("guid", "version"):
        if not str(identity.get(field, "")).strip():
            raise ValueError(f"identity.{field} is required")
    return config, path


def _running_process_names() -> set[str]:
    if os.name != "nt":
        return set()
    result = subprocess.run(
        ["tasklist", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"cannot enumerate processes: {result.stderr.strip()}")
    names: set[str] = set()
    for row in csv.reader(result.stdout.splitlines()):
        if row:
            names.add(Path(row[0]).stem.casefold())
    return names


def assert_process_gate(blocked: list[str] | tuple[str, ...]) -> dict[str, Any]:
    running = _running_process_names()
    hits = sorted(name for name in blocked if name.casefold() in running)
    result = {"blockedProcesses": list(blocked), "runningBlockedProcesses": hits, "passed": not hits}
    if hits:
        raise RuntimeError(f"process gate closed: {', '.join(hits)}")
    return result


def _get_json_path(document: Any, expression: str) -> Any:
    current = document
    for part in expression.split("."):
        match = re.fullmatch(r"([^\[]+)(?:\[(\d+)\])?", part)
        if not match:
            raise ValueError(f"invalid JSON assertion path: {expression}")
        key, index = match.groups()
        if not isinstance(current, dict) or key not in current:
            raise KeyError(f"JSON assertion path not found: {expression}")
        current = current[key]
        if index is not None:
            if not isinstance(current, list):
                raise ValueError(f"JSON assertion path is not a list: {part}")
            current = current[int(index)]
    return current


def _assert_value(actual: Any, assertion: dict[str, Any], label: str) -> None:
    operators = [key for key in ("equals", "lt", "lte", "gt", "gte", "contains", "length") if key in assertion]
    if len(operators) != 1:
        raise ValueError(f"{label} must contain exactly one assertion operator")
    operator = operators[0]
    expected = assertion[operator]
    passed = {
        "equals": lambda: actual == expected,
        "lt": lambda: actual < expected,
        "lte": lambda: actual <= expected,
        "gt": lambda: actual > expected,
        "gte": lambda: actual >= expected,
        "contains": lambda: expected in actual,
        "length": lambda: len(actual) == expected,
    }[operator]()
    if not passed:
        raise ValueError(f"assertion failed for {label}: actual={actual!r}, {operator}={expected!r}")


def _audit_inputs(config: dict[str, Any], base: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for item in config.get("inputs", []):
        path = _resolve(base, item["path"])
        if not path.is_file():
            raise FileNotFoundError(path)
        actual = sha256_file(path)
        expected = str(item["sha256"]).upper()
        if actual != expected:
            raise ValueError(f"input hash mismatch: {path}; expected {expected}, got {actual}")
        results.append({"path": str(path), "bytes": path.stat().st_size, "sha256": actual})
    return results


def _audit_reports(config: dict[str, Any], base: Path) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for gate in config.get("reportGates", []):
        path = _resolve(base, gate["path"])
        if not path.is_file():
            raise FileNotFoundError(path)
        document = json.loads(path.read_text(encoding="utf-8"))
        checks: list[dict[str, Any]] = []
        for assertion in gate.get("assertions", []):
            expression = assertion["path"]
            actual = _get_json_path(document, expression)
            _assert_value(actual, assertion, f"{path}:{expression}")
            checks.append({"path": expression, "actual": actual, "passed": True})
        results.append(
            {
                "path": str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "checks": checks,
            }
        )
    return results


def _audit_material_handoff(config: dict[str, Any], base: Path) -> dict[str, Any] | None:
    gate = config.get("materialHandoff")
    if gate is None:
        return None
    if not isinstance(gate, dict) or not gate.get("path"):
        raise ValueError("materialHandoff.path is required")
    path = _resolve(base, gate["path"])
    if not path.is_file():
        raise FileNotFoundError(path)
    actual_hash = sha256_file(path)
    expected_hash = str(gate.get("sha256", "")).strip().upper()
    if expected_hash and actual_hash != expected_hash:
        raise ValueError(f"material handoff hash mismatch: {path}; expected {expected_hash}, got {actual_hash}")

    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") != MATERIAL_HANDOFF_SCHEMA:
        raise ValueError(f"unsupported material handoff schema: {document.get('schema')!r}")
    if document.get("passed") is not True:
        raise ValueError("material handoff did not pass its Blender source gate")
    if document.get("explicitTexturePolicy") is not True:
        raise ValueError("material handoff must declare explicitTexturePolicy=true")
    if document.get("issues"):
        raise ValueError(f"material handoff contains issues: {document['issues']}")

    texture_properties = document.get("textureProperties")
    if not isinstance(texture_properties, list) or not texture_properties:
        raise ValueError("material handoff textureProperties must be a non-empty list")
    if any(not isinstance(value, str) or not value for value in texture_properties):
        raise ValueError("material handoff textureProperties contains an invalid property name")
    if len(set(texture_properties)) != len(texture_properties):
        raise ValueError("material handoff textureProperties contains duplicates")

    bindings = document.get("materialBindings")
    if not isinstance(bindings, list) or not bindings:
        raise ValueError("material handoff must contain at least one material binding")
    if document.get("materialBindingCount") != len(bindings):
        raise ValueError("material handoff materialBindingCount does not match materialBindings")

    required_properties = gate.get("requiredTextureProperties", ["_MainTex"])
    if not isinstance(required_properties, list) or any(value not in texture_properties for value in required_properties):
        raise ValueError("materialHandoff.requiredTextureProperties must be a subset of textureProperties")
    require_resolved = gate.get("requireResolvedTextures", True) is not False
    seen_bindings: set[tuple[str, int]] = set()
    bound_source_count = 0
    flat_color_count = 0
    intentional_empty_count = 0

    for index, binding in enumerate(bindings):
        label = f"materialBindings[{index}]"
        if not isinstance(binding, dict):
            raise ValueError(f"{label} must be an object")
        if binding.get("explicitTexturePolicy") is not True:
            raise ValueError(f"{label} must declare explicitTexturePolicy=true")
        if binding.get("issues"):
            raise ValueError(f"{label} contains issues: {binding['issues']}")
        object_name = str(binding.get("object", "")).strip()
        material_name = str(binding.get("material", "")).strip()
        slot = binding.get("materialSlot")
        if not object_name or not material_name or not isinstance(slot, int) or slot < 0:
            raise ValueError(f"{label} has an invalid object, material, or materialSlot")
        identity = (object_name, slot)
        if identity in seen_bindings:
            raise ValueError(f"duplicate material binding: {object_name}[{slot}]")
        seen_bindings.add(identity)

        roles = binding.get("textureRoles")
        if not isinstance(roles, dict) or set(roles) != set(texture_properties):
            raise ValueError(f"{label}.textureRoles must explicitly classify every texture property")
        for property_name in texture_properties:
            role = roles[property_name]
            if not isinstance(role, dict) or role.get("state") not in MATERIAL_HANDOFF_STATES:
                raise ValueError(f"{label}.{property_name} has an invalid source state")
            state = role["state"]
            if state == "bound-source":
                sources = role.get("sources")
                if not isinstance(sources, list) or not sources:
                    raise ValueError(f"{label}.{property_name} has no bound source records")
                for source_index, source in enumerate(sources):
                    source_label = f"{label}.{property_name}.sources[{source_index}]"
                    if not isinstance(source, dict):
                        raise ValueError(f"{source_label} must be an object")
                    if require_resolved and source.get("resolved") is not True:
                        raise ValueError(f"{source_label} texture bytes are unresolved")
                    digest = str(source.get("sha256", ""))
                    if source.get("resolved") is True and not re.fullmatch(r"[0-9A-Fa-f]{64}", digest):
                        raise ValueError(f"{source_label} has an invalid SHA-256")
                    size = source.get("size")
                    if not isinstance(size, list) or len(size) != 2 or any(not isinstance(v, int) or v <= 0 for v in size):
                        raise ValueError(f"{source_label} has invalid texture dimensions")
                bound_source_count += 1
            elif state == "flat-color-source":
                rgba = role.get("rgba")
                if property_name != "_MainTex" or not isinstance(rgba, list) or len(rgba) != 4:
                    raise ValueError(f"{label}.{property_name} has an invalid flat-color source")
                if any(not isinstance(value, (int, float)) for value in rgba):
                    raise ValueError(f"{label}.{property_name} flat color must contain four numeric channels")
                flat_color_count += 1
            else:
                if not str(role.get("reason", "")).strip():
                    raise ValueError(f"{label}.{property_name} intentional empty state requires a reason")
                intentional_empty_count += 1

        missing_required = [
            property_name
            for property_name in required_properties
            if roles[property_name]["state"] not in {"bound-source", "flat-color-source"}
        ]
        if missing_required:
            raise ValueError(f"{label} is missing required source texture roles: {missing_required}")

    recorded_contract_hash = str(document.get("contractSha256", "")).upper()
    if not re.fullmatch(r"[0-9A-F]{64}", recorded_contract_hash):
        raise ValueError("material handoff contractSha256 is missing or invalid")
    canonical_document = dict(document)
    canonical_document.pop("contractSha256", None)
    canonical = json.dumps(
        canonical_document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    actual_contract_hash = hashlib.sha256(canonical).hexdigest().upper()
    if actual_contract_hash != recorded_contract_hash:
        raise ValueError(
            "material handoff contractSha256 mismatch; source-material policy changed after Blender export"
        )
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": actual_hash,
        "schema": MATERIAL_HANDOFF_SCHEMA,
        "contractSha256": actual_contract_hash,
        "materialBindingCount": len(bindings),
        "textureProperties": texture_properties,
        "requiredTextureProperties": required_properties,
        "boundSourceRoleCount": bound_source_count,
        "flatColorRoleCount": flat_color_count,
        "intentionalEmptyRoleCount": intentional_empty_count,
        "passed": True,
    }


def _manifest_from_zip(archive: zipfile.ZipFile) -> dict[str, str]:
    try:
        root = ET.fromstring(archive.read("manifest.xml"))
    except KeyError as exc:
        raise ValueError("zipmod has no manifest.xml") from exc
    return {child.tag: (child.text or "") for child in root}


def _list_rows_from_zip(archive: zipfile.ZipFile) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for name in archive.namelist():
        normalized = name.replace("\\", "/")
        if not normalized.casefold().startswith("abdata/list/") or not normalized.casefold().endswith(".csv"):
            continue
        raw_text = archive.read(name)
        text = ""
        for encoding in ("utf-8-sig", "utf-16", "cp932", "gb18030", "latin-1"):
            try:
                text = raw_text.decode(encoding)
                break
            except UnicodeError:
                continue
        parsed = list(csv.reader(text.splitlines()))
        header_index = next((i for i, row in enumerate(parsed) if row and row[0].strip() == "ID"), None)
        if header_index is None:
            continue
        header = parsed[header_index]
        for raw in parsed[header_index + 1 :]:
            if not raw or not raw[0].strip():
                continue
            values = raw + [""] * max(0, len(header) - len(raw))
            row = dict(zip(header, values, strict=False))
            row["__entry__"] = normalized
            rows.append(row)
    return rows


def _audit_package(config: dict[str, Any], base: Path) -> dict[str, Any]:
    package = config.get("package") or {}
    output_value = package.get("outputZipmod") or (config.get("unity") or {}).get("outputZipmod")
    if not output_value:
        raise ValueError("package.outputZipmod or unity.outputZipmod is required")
    path = _resolve(base, output_value)
    if not path.is_file():
        raise FileNotFoundError(path)
    expected_hash = package.get("sha256")
    actual_hash = sha256_file(path)
    if expected_hash and actual_hash != str(expected_hash).upper():
        raise ValueError(f"zipmod hash mismatch: {path}")
    with zipfile.ZipFile(path, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"zipmod CRC failed at {bad}: {path}")
        names = {name.replace("\\", "/") for name in archive.namelist()}
        required = {str(name).replace("\\", "/") for name in package.get("requiredEntries", [])}
        missing = sorted(required - names)
        if missing:
            raise ValueError(f"zipmod missing required entries: {missing}")
        manifest = _manifest_from_zip(archive)
        for key, expected in package.get("manifest", {}).items():
            if manifest.get(key) != str(expected):
                raise ValueError(f"manifest {key} mismatch: expected {expected!r}, got {manifest.get(key)!r}")
        list_rows = _list_rows_from_zip(archive)
        for expected_row in package.get("listRows", []):
            if not any(all(row.get(key) == str(value) for key, value in expected_row.items()) for row in list_rows):
                raise ValueError(f"expected list row not found: {expected_row}")
    identity = config["identity"]
    if manifest.get("guid") != identity["guid"] or manifest.get("version") != str(identity["version"]):
        raise ValueError("package manifest does not match release identity")
    list_ids = {row.get("ID", "") for row in list_rows}
    expected_ids = {str(value) for value in identity.get("listIds", [])}
    if expected_ids and not expected_ids.issubset(list_ids):
        raise ValueError(f"package list IDs mismatch: missing {sorted(expected_ids - list_ids)}")
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": actual_hash,
        "entryCount": len(names),
        "manifest": manifest,
        "listIds": sorted(list_ids),
        "listRows": list_rows,
    }


def _collision_scan(config: dict[str, Any], base: Path, package: dict[str, Any]) -> dict[str, Any]:
    output = Path(package["path"]).resolve()
    deployment = config.get("deployment") or {}
    target = _resolve(base, deployment["targetPath"]).resolve() if deployment.get("targetPath") else None
    ignored = {_resolve(base, value).resolve() for value in config.get("collisionIgnorePaths", [])}
    if target:
        ignored.add(target)
    identity = config["identity"]
    expected_ids = {str(value) for value in identity.get("listIds", [])}
    with zipfile.ZipFile(output, "r") as archive:
        output_entries = {
            name.replace("\\", "/").casefold()
            for name in archive.namelist()
            if name.replace("\\", "/").casefold().startswith("abdata/")
            and not name.replace("\\", "/").casefold().startswith("abdata/list/")
        }
    collisions: list[dict[str, Any]] = []
    unreadable: list[dict[str, str]] = []
    metadata_warnings: list[dict[str, str]] = []
    scanned = 0
    for root_value in config.get("installedZipmodDirs", []):
        root = _resolve(base, root_value)
        if not root.is_dir():
            continue
        for candidate in root.rglob("*.zipmod"):
            resolved = candidate.resolve()
            if resolved == output or resolved in ignored:
                continue
            scanned += 1
            try:
                with zipfile.ZipFile(candidate, "r") as archive:
                    try:
                        manifest = _manifest_from_zip(archive)
                    except (ValueError, ET.ParseError) as exc:
                        manifest = {}
                        metadata_warnings.append({"path": str(candidate), "warning": str(exc)})
                    rows = _list_rows_from_zip(archive)
                    entries = {
                        name.replace("\\", "/").casefold()
                        for name in archive.namelist()
                        if name.replace("\\", "/").casefold().startswith("abdata/")
                        and not name.replace("\\", "/").casefold().startswith("abdata/list/")
                    }
            except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                unreadable.append({"path": str(candidate), "error": str(exc)})
                continue
            reasons: list[str] = []
            if manifest.get("guid") == identity["guid"]:
                reasons.append("guid")
            candidate_ids = {row.get("ID", "") for row in rows}
            if expected_ids & candidate_ids:
                reasons.append("listId")
            if output_entries & entries:
                reasons.append("archivePath")
            if reasons:
                collisions.append({"path": str(candidate), "reasons": reasons})
    if unreadable:
        sample = "; ".join(f"{item['path']} ({item['error']})" for item in unreadable[:3])
        raise ValueError(f"unreadable installed zipmods: {len(unreadable)}; first: {sample}")
    if collisions:
        sample = "; ".join(f"{item['path']} ({','.join(item['reasons'])})" for item in collisions[:3])
        raise ValueError(f"installed zipmod collisions: {len(collisions)}; first: {sample}")
    return {
        "scannedZipmods": scanned,
        "collisions": collisions,
        "unreadable": unreadable,
        "metadataWarnings": metadata_warnings,
        "passed": True,
    }


def _audit_log(config: dict[str, Any], base: Path) -> dict[str, Any] | None:
    unity = config.get("unity") or {}
    if not unity.get("logPath"):
        return None
    path = _resolve(base, unity["logPath"])
    if not path.is_file():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    missing = [marker for marker in unity.get("successMarkers", []) if marker not in text]
    if missing:
        raise ValueError(f"Unity log missing success markers: {missing}")
    patterns = unity.get("failurePatterns", UNITY_FAILURE_PATTERNS)
    hits = [pattern for pattern in patterns if re.search(pattern, text, flags=re.IGNORECASE)]
    if hits:
        raise ValueError(f"Unity log contains failure patterns: {hits}")
    return {
        "path": str(path),
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "successMarkers": list(unity.get("successMarkers", [])),
    }


def _audit_installed_target(config: dict[str, Any], base: Path, package: dict[str, Any]) -> dict[str, Any] | None:
    target_value = (config.get("deployment") or {}).get("targetPath")
    if not target_value:
        return None
    target = _resolve(base, target_value)
    if not target.exists():
        return {"path": str(target), "exists": False, "matchesPackage": False}
    if not target.is_file():
        raise ValueError(f"deployment target exists but is not a file: {target}")
    actual_hash = sha256_file(target)
    if actual_hash != package["sha256"]:
        raise ValueError(f"installed deployment target differs from audited package: {target}")
    with zipfile.ZipFile(target, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"installed zipmod CRC failed at {bad}: {target}")
        manifest = _manifest_from_zip(archive)
    if manifest.get("guid") != config["identity"]["guid"]:
        raise ValueError(f"installed zipmod GUID mismatch: {target}")
    return {
        "path": str(target),
        "exists": True,
        "bytes": target.stat().st_size,
        "sha256": actual_hash,
        "matchesPackage": True,
    }


def audit_release(config: dict[str, Any], config_path: Path) -> dict[str, Any]:
    base = config_path.parent
    package = _audit_package(config, base)
    return {
        "inputs": _audit_inputs(config, base),
        "materialHandoff": _audit_material_handoff(config, base),
        "reports": _audit_reports(config, base),
        "unityLog": _audit_log(config, base),
        "package": package,
        "installedTarget": _audit_installed_target(config, base, package),
        "collisionScan": _collision_scan(config, base, package),
    }


def build_release(config: dict[str, Any], config_path: Path, *, dry_run: bool = False) -> dict[str, Any]:
    unity = config.get("unity") or {}
    required = ("executable", "projectPath", "executeMethod", "logPath")
    missing = [field for field in required if not unity.get(field)]
    if missing:
        raise ValueError(f"unity config missing fields: {missing}")
    base = config_path.parent
    executable = _resolve(base, unity["executable"])
    project = _resolve(base, unity["projectPath"])
    log_path = _resolve(base, unity["logPath"])
    if not executable.is_file():
        raise FileNotFoundError(executable)
    if not project.is_dir():
        raise FileNotFoundError(project)
    _audit_inputs(config, base)
    material_handoff = _audit_material_handoff(config, base)
    process_gate = assert_process_gate(config.get("blockedProcesses", DEFAULT_BLOCKED_PROCESSES))
    command = [
        str(executable),
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        str(project),
        "-executeMethod",
        str(unity["executeMethod"]),
        "-logFile",
        str(log_path),
    ]
    if dry_run:
        return {
            "command": command,
            "materialHandoff": material_handoff,
            "processGate": process_gate,
            "dryRun": True,
        }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(command, timeout=int(unity.get("timeoutSeconds", 1800)), check=False)
    if result.returncode != 0:
        raise RuntimeError(f"Unity batch build failed with exit code {result.returncode}; log: {log_path}")
    log = _audit_log(config, base)
    return {
        "command": command,
        "materialHandoff": material_handoff,
        "processGate": process_gate,
        "dryRun": False,
        "exitCode": result.returncode,
        "log": log,
    }


def deploy_release(
    config: dict[str, Any],
    config_path: Path,
    package: dict[str, Any],
    *,
    confirm_deploy: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not confirm_deploy:
        raise ValueError("deployment requires --confirm-deploy")
    deployment = config.get("deployment") or {}
    if not deployment.get("targetPath"):
        raise ValueError("deployment.targetPath is required")
    base = config_path.parent
    source = Path(package["path"])
    target = _resolve(base, deployment["targetPath"])
    process_gate = assert_process_gate(config.get("blockedProcesses", DEFAULT_BLOCKED_PROCESSES))
    if target.exists():
        if not target.is_file() or sha256_file(target) != package["sha256"]:
            raise FileExistsError(f"refusing to overwrite different deployment target: {target}")
        return {
            "source": str(source),
            "target": str(target),
            "sha256": package["sha256"],
            "processGate": process_gate,
            "result": "already-installed-identical",
            "rollback": f"with all blocked applications closed, remove only: {target}",
        }
    if dry_run:
        return {
            "source": str(source),
            "target": str(target),
            "sha256": package["sha256"],
            "processGate": process_gate,
            "result": "dry-run-not-copied",
            "rollback": f"with all blocked applications closed, remove only: {target}",
        }
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    installed_hash = sha256_file(target)
    if installed_hash != package["sha256"]:
        raise RuntimeError(f"post-deployment hash mismatch: {target}")
    return {
        "source": str(source),
        "target": str(target),
        "bytes": target.stat().st_size,
        "sha256": installed_hash,
        "processGate": process_gate,
        "result": "installed-new-file",
        "rollback": f"with all blocked applications closed, remove only: {target}",
    }


def run_release_pipeline(
    config_path: str | os.PathLike[str],
    *,
    stage: str,
    confirm_deploy: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    if stage not in {"audit", "build", "deploy", "all"}:
        raise ValueError(f"unsupported stage: {stage}")
    config, resolved_config = load_release_config(config_path)
    result: dict[str, Any] = {
        "schema": "kkchara.head-hair-release-result.v1",
        "status": "PASS",
        "assetKind": config["assetKind"],
        "identity": config["identity"],
        "requestedStage": stage,
        "dryRun": dry_run,
        "runtimeProven": False,
        "visualAccepted": False,
        "evidenceState": "OFFLINE_RELEASE_AUDITED_NOT_RUNTIME_PROVEN",
        "config": str(resolved_config),
        "configSha256": sha256_file(resolved_config),
    }
    try:
        if stage in {"build", "all"}:
            result["build"] = build_release(config, resolved_config, dry_run=dry_run)
            if dry_run:
                result["evidenceState"] = "DRY_RUN_ONLY"
                return _write_result(config, resolved_config, result)
        audit = audit_release(config, resolved_config)
        result["audit"] = audit
        if stage in {"deploy", "all"}:
            result["deployment"] = deploy_release(
                config,
                resolved_config,
                audit["package"],
                confirm_deploy=confirm_deploy,
                dry_run=dry_run,
            )
            result["evidenceState"] = "DEPLOYED_NOT_RUNTIME_PROVEN" if not dry_run else "DRY_RUN_ONLY"
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError, KeyError) as exc:
        result["status"] = "FAIL"
        result["evidenceState"] = "RELEASE_GATE_FAILED"
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
        _write_result(config, resolved_config, result)
        raise
    return _write_result(config, resolved_config, result)


def _write_result(config: dict[str, Any], config_path: Path, result: dict[str, Any]) -> dict[str, Any]:
    report_value = (config.get("deployment") or {}).get("reportPath") or config.get("reportPath")
    if report_value:
        report_path = _resolve(config_path.parent, report_value)
        result["reportPath"] = str(report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result
