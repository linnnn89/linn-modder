from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


MANIFEST_SCHEMA = "kkchara.me-accepted-restore.v1"
RECORDING_SCHEMA = "kkchara.me-acceptance-recording.v1"
COMMAND_SCHEMA = "kkme.wearable-controller.command.v1"
RESPONSE_SCHEMA = "kkme.wearable-controller.response.v1"
CONTROLLER_DIRECTORY = "me-wearable-controller-v001"
JOURNAL_DIRECTORY = "accepted-me-recordings"

MATERIAL_ACTIONS = frozenset(
    {
        "set-float",
        "set-color",
        "set-keyword",
        "set-texture",
        "set-texture-offset",
        "set-texture-scale",
        "set-shader",
        "set-render-queue",
        "reset-property",
    }
)
RENDERER_ACTIONS = frozenset({"set-renderer", "reset-renderer"})
RECORDED_ACTIONS = MATERIAL_ACTIONS | RENDERER_ACTIONS

_VOLATILE_FIELDS = frozenset(
    {
        "schema",
        "commandId",
        "action",
        "plannedAction",
        "expectedInventoryId",
        "expectedSelectionDigest",
        "expectedTargetCount",
        "transactionId",
        "characterId",
        "objectType",
        "slot",
        "objectId",
        "materialId",
        "rendererId",
        "materialNamePattern",
        "materialRolePattern",
        "shaderNamePattern",
        "rendererNamePattern",
        "regionPattern",
        "allowPartialBindings",
        "allowCrossRegionBindings",
        "includeInventory",
        "screenshotName",
        "screenshotWidth",
        "screenshotHeight",
        "screenshotSuperSize",
        "screenshotDelayFrames",
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_name(value: str, fallback: str = "accepted-me") -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", str(value or "").strip()).strip(".-")
    return value[:80] or fallback


def _new_versioned_directory(root: Path, name: str) -> Path:
    base = root / _safe_name(name)
    if not base.exists():
        return base
    for version in range(2, 10000):
        candidate = root / f"{base.name}-v{version:03d}"
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"Could not allocate a new versioned acceptance directory below {root}")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().upper()


def _canonical_bytes(document) -> bytes:
    return json.dumps(
        document,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _atomic_json(path: Path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _controller_root(game_root: str | Path) -> Path:
    return Path(game_root).expanduser().resolve() / "UserData" / "KKChara" / CONTROLLER_DIRECTORY


def _journal_root(controller_root: str | Path) -> Path:
    return Path(controller_root).expanduser().resolve() / JOURNAL_DIRECTORY


def _active_path(controller_root: str | Path) -> Path:
    return _journal_root(controller_root) / "active.json"


def active_recording(controller_root: str | Path):
    active_path = _active_path(controller_root)
    if not active_path.is_file():
        return None
    active = _load_json(active_path)
    if active.get("schema") != RECORDING_SCHEMA or active.get("status") != "recording":
        raise ValueError(f"Invalid active ME acceptance recording: {active_path}")
    session = (_journal_root(controller_root) / str(active.get("session", ""))).resolve()
    session.relative_to(_journal_root(controller_root))
    if not session.is_dir():
        raise FileNotFoundError(f"ME acceptance session is missing: {session}")
    return active, session


def start_recording(
    controller_root: str | Path,
    name: str,
    *,
    base_manifest: str | Path | None = None,
):
    root = _journal_root(controller_root)
    root.mkdir(parents=True, exist_ok=True)
    if _active_path(controller_root).exists():
        raise FileExistsError("An ME acceptance recording is already active")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    session_name = f"{stamp}-{_safe_name(name)}"
    session = root / "sessions" / session_name
    session.mkdir(parents=True, exist_ok=False)
    base_record = None
    if base_manifest:
        base = Path(base_manifest).expanduser().resolve()
        if not base.is_file():
            raise FileNotFoundError(f"Base accepted manifest not found: {base}")
        validate_manifest(base)
        base_record = {"path": str(base), "sha256": _sha256_file(base)}
    active = {
        "schema": RECORDING_SCHEMA,
        "status": "recording",
        "name": str(name or "Accepted ME stage"),
        "session": str(Path("sessions") / session_name).replace("\\", "/"),
        "startedAtUtc": _utc_now(),
        "nextSequence": 1,
        "baseManifest": base_record,
    }
    _atomic_json(session / "session.json", active)
    _atomic_json(_active_path(controller_root), active)
    return {"session": str(session), "active": str(_active_path(controller_root)), **active}


def _pending_command_path(session: Path, sequence: int, command_id: str) -> Path:
    return session / "pending" / f"{sequence:04d}-{_safe_name(command_id, 'command')}.json"


def journal_submitted(controller_root: str | Path, command_document) -> dict | None:
    if str(command_document.get("action", "")) not in RECORDED_ACTIONS:
        return None
    active_item = active_recording(controller_root)
    if active_item is None:
        return None
    active, session = active_item
    command_id = str(command_document.get("commandId", "")).strip()
    if not command_id or Path(command_id).name != command_id:
        raise ValueError("Recorded controller command has an unsafe commandId")
    sequence = int(active.get("nextSequence", 1))
    record = {
        "schema": RECORDING_SCHEMA,
        "kind": "submitted-command",
        "sequence": sequence,
        "submittedAtUtc": _utc_now(),
        "command": copy.deepcopy(command_document),
        "commandSha256": _sha256_bytes(_canonical_bytes(command_document)),
    }
    destination = _pending_command_path(session, sequence, command_id)
    _atomic_json(destination, record)
    active["nextSequence"] = sequence + 1
    _atomic_json(session / "session.json", active)
    _atomic_json(_active_path(controller_root), active)
    return {"sequence": sequence, "path": str(destination)}


def journal_response(controller_root: str | Path, command_id: str, response_document) -> dict | None:
    active_item = active_recording(controller_root)
    if active_item is None:
        return None
    _active, session = active_item
    matches = list((session / "pending").glob(f"*-{_safe_name(command_id, 'command')}.json"))
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError(f"Ambiguous pending ME acceptance command: {command_id}")
    pending_path = matches[0]
    submitted = _load_json(pending_path)
    if response_document.get("commandId") != command_id:
        raise ValueError("ME acceptance response commandId mismatch")
    successful = bool(response_document.get("success")) and response_document.get("mutation") is not None
    completed = {
        "schema": RECORDING_SCHEMA,
        "kind": "completed-command",
        "sequence": int(submitted["sequence"]),
        "completedAtUtc": _utc_now(),
        "acceptedForFreeze": successful,
        "command": submitted["command"],
        "commandSha256": submitted["commandSha256"],
        "response": copy.deepcopy(response_document),
        "responseSha256": _sha256_bytes(_canonical_bytes(response_document)),
    }
    bucket = "applied" if successful else "failed"
    destination = session / bucket / pending_path.name
    _atomic_json(destination, completed)
    pending_path.unlink()
    return {"successful": successful, "path": str(destination)}


def discard_recording(controller_root: str | Path, reason: str = "rejected") -> dict:
    active_item = active_recording(controller_root)
    if active_item is None:
        raise FileNotFoundError("No ME acceptance recording is active")
    active, session = active_item
    active["status"] = "discarded"
    active["discardedAtUtc"] = _utc_now()
    active["discardReason"] = str(reason or "rejected")
    _atomic_json(session / "session.json", active)
    _active_path(controller_root).unlink()
    return {"session": str(session), "status": "discarded"}


def _path_suffix(value: str) -> str:
    parts = str(value or "").replace("\\", "/").split("/")
    return "/".join(parts[1:]) if len(parts) > 1 else "/".join(parts)


def _inventory_index(inventory_document):
    if inventory_document.get("schema") != RESPONSE_SCHEMA:
        raise ValueError("Inventory response schema is not supported")
    if inventory_document.get("action") != "inventory" or not inventory_document.get("success"):
        raise ValueError("A successful inventory response is required")
    materials = {}
    renderers = {}
    for character in inventory_document.get("characters") or ():
        for obj in character.get("objects") or ():
            owner = {"character": character, "object": obj}
            for material in obj.get("materials") or ():
                materials[str(material.get("materialId", ""))] = {**owner, "target": material}
            for renderer in obj.get("renderers") or ():
                renderers[str(renderer.get("rendererId", ""))] = {**owner, "target": renderer}
    return materials, renderers


def _signature(record, target_kind: str):
    character = record["character"]
    obj = record["object"]
    target = record["target"]
    base = {
        "characterName": str(character.get("name", "")),
        "coordinateIndex": int(character.get("coordinateIndex", -1)),
        "objectType": str(obj.get("objectType", "")),
        "slot": int(obj.get("slot", -1)),
        "slotLabel": str(obj.get("slotLabel", "")),
        "objectRootName": str(obj.get("rootName", "")),
        "objectRootPathSuffix": _path_suffix(obj.get("rootPath", "")),
    }
    if target_kind == "material":
        base.update(
            {
                "materialName": str(target.get("name", "")),
                "materialRole": str(target.get("role", "")),
                "primaryRendererPathSuffix": _path_suffix(target.get("primaryRendererPath", "")),
                "regions": sorted(str(item) for item in (target.get("regions") or ())),
            }
        )
    else:
        base.update(
            {
                "rendererName": str(target.get("name", "")),
                "rendererPathSuffix": _path_suffix(target.get("path", "")),
                "rendererRegion": str(target.get("region", "")),
                "rendererType": str(target.get("rendererType", "")),
                "meshVertices": int(target.get("meshVertices", -1)),
                "meshSubmeshes": int(target.get("meshSubmeshes", -1)),
            }
        )
    return base


def _signature_key(signature) -> str:
    return _sha256_bytes(_canonical_bytes(signature))


def _expected_state(action: str, target, command):
    if action == "set-shader":
        return {key: target.get(key) for key in ("shader", "shaderMeOverride", "shaderOriginal", "shaderOverridePresent")}
    if action == "set-render-queue":
        return {key: target.get(key) for key in ("renderQueue", "renderQueueMeOverride", "renderQueueOriginal", "renderQueueOverridePresent")}
    if action in RENDERER_ACTIONS:
        return {
            key: target.get(key)
            for key in (
                "enabled",
                "shadowCastingMode",
                "receiveShadows",
                "updateWhenOffscreen",
            )
        }
    property_name = str(command.get("propertyName", ""))
    properties = [item for item in (target.get("properties") or ()) if item.get("name") == property_name]
    if len(properties) != 1:
        raise ValueError(f"Accepted inventory does not contain exactly one property {property_name!r}")
    prop = properties[0]
    return {
        "propertyName": property_name,
        "property": {
            key: prop.get(key)
            for key in (
                "type",
                "current",
                "meOverride",
                "original",
                "overridePresent",
                "textureName",
                "textureWidth",
                "textureHeight",
                "textureType",
                "textureOverridePresent",
                "textureOverrideSha256",
                "offset",
                "offsetMeOverride",
                "scale",
                "scaleMeOverride",
            )
        },
    }


def _command_payload(command):
    return {key: copy.deepcopy(value) for key, value in command.items() if key not in _VOLATILE_FIELDS}


def _copy_texture(command, output_directory: Path):
    source_value = str(command.get("texturePath", "")).strip()
    if not source_value:
        raise ValueError("A recorded set-texture command has no texturePath")
    source = Path(source_value).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Recorded texture source is missing: {source}")
    actual = _sha256_file(source)
    declared = str(command.get("textureSha256", "")).upper().strip()
    if declared and actual != declared:
        raise ValueError(f"Recorded texture SHA-256 mismatch: {source}")
    suffix = source.suffix.lower() if source.suffix else ".bin"
    relative = Path("textures") / f"{actual}{suffix}"
    destination = output_directory / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and _sha256_file(destination) != actual:
        raise ValueError(f"Frozen texture collision: {destination}")
    if not destination.exists():
        shutil.copy2(source, destination)
    return str(relative).replace("\\", "/"), actual


def freeze_recording(
    controller_root: str | Path,
    inventory_document,
    output_root: str | Path,
    name: str | None = None,
    *,
    python_executable: str | Path | None = None,
):
    active_item = active_recording(controller_root)
    if active_item is None:
        raise FileNotFoundError("No ME acceptance recording is active")
    active, session = active_item
    pending = sorted((session / "pending").glob("*.json"))
    failed = sorted((session / "failed").glob("*.json"))
    applied = sorted((session / "applied").glob("*.json"))
    if pending:
        raise RuntimeError(f"Cannot freeze with {len(pending)} controller responses still pending")
    if failed:
        raise RuntimeError(f"Cannot freeze a session containing {len(failed)} failed writes")
    if not applied:
        raise RuntimeError("Cannot freeze an empty ME acceptance recording")

    materials, renderers = _inventory_index(inventory_document)
    stage_name = str(name or active.get("name") or "Accepted ME stage")
    output_directory = _new_versioned_directory(Path(output_root).expanduser().resolve(), stage_name)
    output_directory.mkdir(parents=True, exist_ok=False)
    steps = []
    expected_by_key = {}
    source_records = []
    try:
        for record_path in applied:
            record = _load_json(record_path)
            command = record["command"]
            response = record["response"]
            action = str(command.get("action", ""))
            target_kind = "renderer" if action in RENDERER_ACTIONS else "material"
            index = renderers if target_kind == "renderer" else materials
            target_ids = list((response.get("selection") or {}).get("targetIds") or ())
            if not target_ids:
                raise ValueError(f"Accepted response has no selected target IDs: {record_path.name}")
            payload = _command_payload(command)
            if action == "set-texture":
                relative, digest = _copy_texture(command, output_directory)
                payload["texturePath"] = relative
                payload["textureSha256"] = digest
            targets = []
            for target_id in target_ids:
                if target_id not in index:
                    raise ValueError(f"Accepted target is absent from final inventory: {target_id}")
                indexed = index[target_id]
                signature = _signature(indexed, target_kind)
                targets.append({"kind": target_kind, "signature": signature})
                key = f"{target_kind}:{_signature_key(signature)}:{action}:{command.get('propertyName', '')}"
                expected_by_key[key] = {
                    "kind": target_kind,
                    "signature": signature,
                    "action": action,
                    "expected": _expected_state(action, indexed["target"], command),
                }
            steps.append(
                {
                    "sequence": int(record["sequence"]),
                    "action": action,
                    "payload": payload,
                    "targets": targets,
                    "sourceCommandId": str(command.get("commandId", "")),
                    "sourceCommandSha256": record["commandSha256"],
                    "sourceResponseSha256": record["responseSha256"],
                }
            )
            source_records.append(
                {
                    "sequence": int(record["sequence"]),
                    "record": str(record_path),
                    "recordSha256": _sha256_file(record_path),
                }
            )

        base = active.get("baseManifest")
        if base:
            base_path = Path(str(base.get("path", ""))).expanduser().resolve()
            if not base_path.is_file() or _sha256_file(base_path) != str(base.get("sha256", "")).upper():
                raise ValueError("Base accepted manifest moved or changed after recording began")
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "name": stage_name,
            "status": "accepted",
            "createdAtUtc": _utc_now(),
            "controller": {
                "directory": CONTROLLER_DIRECTORY,
                "commandSchema": COMMAND_SCHEMA,
                "responseSchema": RESPONSE_SCHEMA,
                "minimumBridgeVersion": str(inventory_document.get("bridgeVersion", "")),
            },
            "persistenceBoundary": (
                "Replays in-memory MaterialEditor overrides only. It does not save a character card or "
                "coordinate and does not prove MaterialEditor UI/card persistence."
            ),
            "baseManifest": base,
            "acceptedInventory": {
                "capturedAtUtc": inventory_document.get("capturedAtUtc"),
                "inventoryId": inventory_document.get("inventoryId"),
                "responseSha256": _sha256_bytes(_canonical_bytes(inventory_document)),
            },
            "steps": sorted(steps, key=lambda item: item["sequence"]),
            "finalAssertions": list(expected_by_key.values()),
            "sourceRecords": source_records,
        }
        manifest["contractSha256"] = _sha256_bytes(_canonical_bytes(manifest))
        manifest_path = output_directory / "manifest.json"
        _atomic_json(manifest_path, manifest)
        source_module = Path(__file__).resolve()
        shutil.copy2(source_module, output_directory / "restore.py")
        python_path = str(Path(python_executable).expanduser().resolve()) if python_executable else sys.executable
        _write_launchers(output_directory, python_path)
        files = []
        for path in sorted(item for item in output_directory.rglob("*") if item.is_file()):
            files.append(
                {
                    "path": str(path.relative_to(output_directory)).replace("\\", "/"),
                    "bytes": path.stat().st_size,
                    "sha256": _sha256_file(path),
                }
            )
        _atomic_json(
            output_directory / "files.sha256.json",
            {"schema": "kkchara.file-hashes.v1", "createdAtUtc": _utc_now(), "files": files},
        )
        active["status"] = "frozen"
        active["frozenAtUtc"] = _utc_now()
        active["manifestPath"] = str(manifest_path)
        active["manifestSha256"] = _sha256_file(manifest_path)
        _atomic_json(session / "session.json", active)
        _active_path(controller_root).unlink()
        return {
            "outputDirectory": str(output_directory),
            "manifestPath": str(manifest_path),
            "manifestSha256": _sha256_file(manifest_path),
            "stepCount": len(steps),
            "targetAssertionCount": len(expected_by_key),
        }
    except Exception:
        if output_directory.is_dir():
            shutil.rmtree(output_directory)
        raise


def _write_launchers(output_directory: Path, python_executable: str):
    ps1 = output_directory / "restore.ps1"
    cmd = output_directory / "restore.cmd"
    escaped_python = python_executable.replace("'", "''")
    ps1.write_text(
        "param([string]$GameRoot = $env:KK_GAME_ROOT, [double]$TimeoutSeconds = 60)\n"
        "$ErrorActionPreference = 'Stop'\n"
        f"& '{escaped_python}' (Join-Path $PSScriptRoot 'restore.py') "
        "--manifest (Join-Path $PSScriptRoot 'manifest.json') --game-root $GameRoot --timeout $TimeoutSeconds\n"
        "exit $LASTEXITCODE\n",
        encoding="utf-8-sig",
    )
    cmd.write_text(
        "@echo off\r\n"
        "setlocal\r\n"
        "set \"GAME_ROOT=%KK_GAME_ROOT%\"\r\n"
        "if not \"%~1\"==\"\" set \"GAME_ROOT=%~1\"\r\n"
        f'"{python_executable}" "%~dp0restore.py" --manifest "%~dp0manifest.json" --game-root "%GAME_ROOT%" --timeout 60\r\n'
        "exit /b %ERRORLEVEL%\r\n",
        encoding="utf-8",
    )


def validate_manifest(path: str | Path):
    manifest_path = Path(path).expanduser().resolve()
    document = _load_json(manifest_path)
    if document.get("schema") != MANIFEST_SCHEMA:
        raise ValueError(f"Unsupported accepted ME manifest schema: {document.get('schema')!r}")
    expected = str(document.get("contractSha256", "")).upper()
    unsigned = copy.deepcopy(document)
    unsigned.pop("contractSha256", None)
    actual = _sha256_bytes(_canonical_bytes(unsigned))
    if actual != expected:
        raise ValueError(f"Accepted ME manifest contract hash mismatch: {manifest_path}")
    if document.get("status") != "accepted" or not document.get("steps"):
        raise ValueError("Accepted ME manifest must contain at least one accepted step")
    for step in document["steps"]:
        if step.get("action") not in RECORDED_ACTIONS or not step.get("targets"):
            raise ValueError("Accepted ME manifest contains an invalid step")
        if step.get("action") == "set-texture":
            relative = Path(str((step.get("payload") or {}).get("texturePath", "")))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Frozen texture path must be relative and stay inside the bundle")
            texture = (manifest_path.parent / relative).resolve()
            texture.relative_to(manifest_path.parent)
            if not texture.is_file():
                raise FileNotFoundError(f"Frozen texture is missing: {texture}")
            if _sha256_file(texture) != str(step["payload"].get("textureSha256", "")).upper():
                raise ValueError(f"Frozen texture hash mismatch: {texture}")
    return document


class FileControllerTransport:
    def __init__(self, controller_root: str | Path, timeout: float = 60.0):
        self.root = Path(controller_root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.timeout = float(timeout)

    def call(self, action: str, fields=None):
        command_path = self.root / "command.json"
        if command_path.exists():
            raise FileExistsError(f"A controller command is already pending: {command_path}")
        command_id = f"accepted-restore-{_safe_name(action)}-{time.time_ns()}"
        command = {"schema": COMMAND_SCHEMA, "commandId": command_id, "action": action}
        command.update(copy.deepcopy(fields or {}))
        response_path = self.root / "responses" / f"{command_id}.json"
        _atomic_json(command_path, command)
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if response_path.is_file():
                response = _load_json(response_path)
                if response.get("schema") != RESPONSE_SCHEMA or response.get("commandId") != command_id:
                    raise ValueError(f"Invalid controller response: {response_path}")
                if not response.get("success"):
                    raise RuntimeError(str(response.get("error") or f"Controller action failed: {action}"))
                return command, response, response_path
            time.sleep(0.1)
        raise TimeoutError(f"Controller response timed out: {response_path}")


def _matches_signature(record, signature, target_kind: str) -> bool:
    return _signature(record, target_kind) == signature


def _find_target(inventory, signature, target_kind: str):
    materials, renderers = _inventory_index(inventory)
    index = materials if target_kind == "material" else renderers
    matches = [record for record in index.values() if _matches_signature(record, signature, target_kind)]
    if len(matches) != 1:
        raise RuntimeError(
            f"Stable {target_kind} signature matched {len(matches)} current targets; expected exactly one: {signature}"
        )
    return matches[0]


def _resolve_fields(step, indexed):
    target_kind = step["targets"][0]["kind"]
    target = indexed["target"]
    fields = {
        "plannedAction": step["action"],
        "characterId": indexed["character"]["characterId"],
        "objectType": indexed["object"]["objectType"],
        "slot": int(indexed["object"]["slot"]),
    }
    fields["rendererId" if target_kind == "renderer" else "materialId"] = target[
        "rendererId" if target_kind == "renderer" else "materialId"
    ]
    payload = step.get("payload") or {}
    for key in ("propertyName", "propertyType"):
        if key in payload:
            fields[key] = payload[key]
    return fields


def _assert_expected(target, action: str, expected):
    if action in {"set-shader", "set-render-queue"}:
        actual = {key: target.get(key) for key in expected}
    elif action in RENDERER_ACTIONS:
        actual = {key: target.get(key) for key in expected}
    else:
        name = expected["propertyName"]
        matches = [item for item in (target.get("properties") or ()) if item.get("name") == name]
        if len(matches) != 1:
            raise RuntimeError(f"Readback property {name!r} is missing or ambiguous")
        actual = {key: matches[0].get(key) for key in expected["property"]}
        expected = expected["property"]
    if actual != expected:
        raise RuntimeError(f"Accepted ME readback mismatch for {action}: expected {expected!r}, got {actual!r}")


def _load_manifest_chain(manifest_path: Path, seen=None):
    seen = set() if seen is None else seen
    manifest_path = manifest_path.resolve()
    if manifest_path in seen:
        raise ValueError(f"Accepted ME base-manifest cycle: {manifest_path}")
    seen.add(manifest_path)
    document = validate_manifest(manifest_path)
    chain = []
    base = document.get("baseManifest")
    if base:
        base_path = Path(str(base.get("path", ""))).expanduser().resolve()
        if not base_path.is_file() or _sha256_file(base_path) != str(base.get("sha256", "")).upper():
            raise ValueError(f"Accepted ME base manifest moved or changed: {base_path}")
        chain.extend(_load_manifest_chain(base_path, seen))
    chain.append((manifest_path, document))
    return chain


def restore_manifest(
    manifest_path: str | Path,
    game_root: str | Path,
    *,
    timeout: float = 60.0,
    transport=None,
    report_path: str | Path | None = None,
):
    manifest_path = Path(manifest_path).expanduser().resolve()
    chain = _load_manifest_chain(manifest_path)
    transport = transport or FileControllerTransport(_controller_root(game_root), timeout)
    log = []
    for current_manifest_path, manifest in chain:
        for step in manifest["steps"]:
            for ordinal, target_record in enumerate(step["targets"], start=1):
                _inventory_command, inventory, inventory_path = transport.call("inventory")
                indexed = _find_target(inventory, target_record["signature"], target_record["kind"])
                resolve_fields = _resolve_fields({**step, "targets": [target_record]}, indexed)
                _resolve_command, resolved, resolve_path = transport.call("resolve", resolve_fields)
                selection = resolved.get("selection") or {}
                if int(selection.get("targetCount", 0)) != 1:
                    raise RuntimeError("Fresh resolve did not select exactly one accepted target")
                commit_fields = copy.deepcopy(step.get("payload") or {})
                if step["action"] == "set-texture":
                    texture = (current_manifest_path.parent / commit_fields["texturePath"]).resolve()
                    texture.relative_to(current_manifest_path.parent)
                    if _sha256_file(texture) != str(commit_fields["textureSha256"]).upper():
                        raise ValueError(f"Frozen texture hash mismatch during restore: {texture}")
                    commit_fields["texturePath"] = str(texture)
                commit_fields.update(resolve_fields)
                commit_fields.update(
                    {
                        "expectedInventoryId": inventory["inventoryId"],
                        "expectedSelectionDigest": selection["selectionDigest"],
                        "expectedTargetCount": 1,
                    }
                )
                _commit_command, committed, commit_path = transport.call(step["action"], commit_fields)
                log.append(
                    {
                        "manifest": str(current_manifest_path),
                        "sequence": step["sequence"],
                        "targetOrdinal": ordinal,
                        "action": step["action"],
                        "currentTargetId": selection["targetIds"][0],
                        "inventoryResponse": str(inventory_path),
                        "inventoryResponseSha256": _sha256_file(inventory_path) if Path(inventory_path).is_file() else "",
                        "resolveResponse": str(resolve_path),
                        "resolveResponseSha256": _sha256_file(resolve_path) if Path(resolve_path).is_file() else "",
                        "commitResponse": str(commit_path),
                        "commitResponseSha256": _sha256_file(commit_path) if Path(commit_path).is_file() else "",
                        "transactionId": (committed.get("mutation") or {}).get("transactionId"),
                    }
                )

        _final_command, final_inventory, final_path = transport.call("inventory")
        for assertion in manifest["finalAssertions"]:
            indexed = _find_target(final_inventory, assertion["signature"], assertion["kind"])
            _assert_expected(indexed["target"], assertion["action"], assertion["expected"])
        log.append(
            {
                "manifest": str(current_manifest_path),
                "finalInventoryResponse": str(final_path),
                "finalInventoryResponseSha256": _sha256_file(final_path) if Path(final_path).is_file() else "",
                "assertionsPassed": len(manifest["finalAssertions"]),
            }
        )
    report = {
        "schema": "kkchara.me-accepted-restore-report.v1",
        "status": "PASS",
        "createdAtUtc": _utc_now(),
        "manifest": str(manifest_path),
        "manifestSha256": _sha256_file(manifest_path),
        "chainLength": len(chain),
        "operations": log,
        "cardSavedAutomatically": False,
    }
    destination = (
        Path(report_path).expanduser().resolve()
        if report_path
        else manifest_path.parent / f"restore-report-{datetime.now().strftime('%Y%m%dT%H%M%S')}.json"
    )
    if destination.exists():
        raise FileExistsError(f"Restore report already exists: {destination}")
    _atomic_json(destination, report)
    return {**report, "reportPath": str(destination)}


def _main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Replay and verify an accepted KK MaterialEditor restore manifest")
    parser.add_argument("--manifest", default=str(Path(__file__).resolve().with_name("manifest.json")))
    parser.add_argument("--game-root", default=os.environ.get("KK_GAME_ROOT", ""))
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.validate_only:
            document = validate_manifest(args.manifest)
            result = {"status": "PASS", "manifest": str(Path(args.manifest).resolve()), "steps": len(document["steps"])}
        else:
            result = restore_manifest(args.manifest, args.game_root, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exception:
        print(json.dumps({"status": "FAIL", "error": str(exception)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())
