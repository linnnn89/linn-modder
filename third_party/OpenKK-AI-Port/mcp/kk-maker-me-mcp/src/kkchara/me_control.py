"""Client for the Koikatsu (KK) MaterialEditor wearable controller file queue."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

from .queue_io import publish_json, sha256, wait_json

COMMAND_SCHEMA = "kkme.wearable-controller.command.v1"
RESPONSE_SCHEMA = "kkme.wearable-controller.response.v1"
SELECTORS = (
    "characterId", "objectType", "slot", "objectId", "materialId", "rendererId",
    "materialNamePattern", "materialRolePattern", "shaderNamePattern", "rendererNamePattern", "regionPattern",
    "propertyName", "propertyType",
)
GUARDS = ("expectedInventoryId", "expectedSelectionDigest", "expectedTargetCount")
PLANNED_ACTIONS = (
    "set-color", "set-float", "set-keyword", "set-render-queue", "set-renderer", "set-shader",
    "set-texture", "set-texture-offset", "set-texture-scale", "export-texture", "reset-property", "reset-renderer",
)
ACTIONS = (
    "inventory", "resolve", "capture", "history", "revert-last", *PLANNED_ACTIONS,
    "maker-anatomy-get", "maker-anatomy-set", "maker-anatomy-save-preset", "maker-anatomy-load-preset",
    "maker-anatomy-load-legacy-body-preset", "maker-body-render-get", "maker-body-render-set",
    "maker-body-render-save-preset", "maker-body-render-load-preset",
)


class ControllerError(RuntimeError):
    def __init__(self, response, path):
        self.response = dict(response, receiptPath=str(path))
        super().__init__(response.get("error") or f"ME controller command failed: {path}")


def control_root(game_root):
    return Path(game_root).resolve() / "UserData/KKChara/me-wearable-controller-v001"


def selection_fields(fields):
    return {key: fields[key] for key in SELECTORS if key in fields}


def validate_selection(response, action, fields):
    """Check the exact SHA-256 input used by RuntimeModel.ResolveSelection."""
    inventory_id = response.get("inventoryId")
    selection = response.get("selection")
    if not isinstance(inventory_id, str) or not inventory_id or not isinstance(selection, dict):
        raise ValueError("ME receipt is missing its selection")
    ids = selection.get("targetIds")
    renderer_domain = action in {"set-renderer", "reset-renderer"}
    if (
        not isinstance(ids, list)
        or any(not isinstance(item, str) or not item for item in ids)
        or ids != sorted(set(ids))
        or len(ids) > 256
        or selection.get("targetCount") != len(ids)
        or selection.get("targetDomain") != ("renderer" if renderer_domain else "material")
        or selection.get("plannedAction") != action
    ):
        raise ValueError("ME receipt selection identity differs")
    text = "|".join((
        inventory_id, action, fields.get("propertyType") or "",
        fields.get("propertyName") or "", "|".join(ids),
    ))
    if selection.get("selectionDigest") != "sel-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]:
        raise ValueError("ME receipt selection SHA-256 differs")
    return dict(
        expectedInventoryId=inventory_id,
        expectedSelectionDigest=selection["selectionDigest"],
        expectedTargetCount=len(ids),
    )


def verify_texture_export(response):
    report = response.get("textureExport")
    if not isinstance(report, dict) or report.get("schema") != "kkme.texture-export.v1" or not report.get("bindings"):
        raise ValueError("ME texture export receipt has no bindings")
    manifest = Path(report["manifestPath"])
    if manifest != Path(report["directory"]) / "manifest.json":
        raise ValueError("ME texture manifest path differs")
    if json.loads(manifest.read_text(encoding="utf-8-sig")) != report:
        raise ValueError("ME texture manifest differs from the receipt")
    for binding in report["bindings"]:
        path = Path(binding["path"])
        if path.parent != manifest.parent or sha256(path) != binding["sha256"].lower():
            raise ValueError("Exported ME texture checksum/path differs: " + str(path))
    return report


def stage_texture(root, texture_path, expected_hash=None):
    source = Path(texture_path).expanduser().resolve(strict=True)
    suffix = source.suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg"} or not source.is_file():
        raise ValueError("A PNG or JPEG texture file is required")
    limit = 64 * 1024 * 1024
    if not 0 < source.stat().st_size <= limit:
        raise ValueError("Texture size must be within 1 byte to 64 MiB")
    directory = root / "texture_staging" / "texture-transfer-v0083"
    directory.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=directory, suffix=".tmp")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as target, source.open("rb") as stream:
            shutil.copyfileobj(stream, target, 1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        if not 0 < temporary.stat().st_size <= limit:
            raise ValueError("Staged texture size must be within 1 byte to 64 MiB")
        digest = sha256(temporary)
        if expected_hash and digest != expected_hash.lower():
            raise ValueError("Input texture SHA-256 differs")
        destination = directory / (digest.upper() + suffix)
        try:
            os.link(temporary, destination)
        except FileExistsError:
            if sha256(destination) != digest:
                raise ValueError("Existing staged texture SHA-256 differs") from None
        return str(destination), digest.upper()
    finally:
        temporary.unlink()


class Session:
    def __init__(self, root, *, timeout=30):
        self.root = Path(root).resolve()
        self.timeout = timeout

    def call(self, action, fields=None):
        if action not in ACTIONS:
            raise ValueError("Unsupported ME controller action: " + action)
        data = dict(fields or {})
        if {"schema", "commandId", "action"} & data.keys():
            raise ValueError("Payload cannot replace protocol identity")
        if not (self.root / "responses").is_dir():
            raise RuntimeError("ME controller queue is unavailable at " + str(self.root))
        command_id = str(uuid.uuid4())
        command = dict(data, schema=COMMAND_SCHEMA, commandId=command_id, action=action)
        mailbox = self.root / "command.json"
        try:
            publish_json(mailbox, command)
        except FileExistsError:
            raise RuntimeError("Another ME command is pending at " + str(mailbox)) from None
        path = self.root / "responses" / (command_id + ".json")
        response = wait_json(path, time.monotonic() + self.timeout)
        if (
            not isinstance(response, dict)
            or response.get("schema") != RESPONSE_SCHEMA
            or response.get("commandId") != command_id
            or response.get("action") != action
        ):
            raise ValueError("ME response identity differs: " + str(path))
        if response.get("success") is not True:
            raise ControllerError(response, path)
        if action == "resolve":
            validate_selection(response, data["plannedAction"], data)
        if action in PLANNED_ACTIONS:
            actual = validate_selection(response, action, data)
            if any(actual[key] != data.get(key) for key in GUARDS):
                raise ValueError("ME receipt selection differs from the submitted guard")
        if action == "export-texture":
            verify_texture_export(response)
        if response.get("screenshotPath") and response.get("screenshotSha256"):
            if sha256(response["screenshotPath"]) != response["screenshotSha256"].lower():
                raise ValueError("ME screenshot checksum differs")
        response["receiptPath"] = str(path)
        return response

    def resolve(self, action, fields):
        query = dict(selection_fields(fields), plannedAction=action)
        response = self.call("resolve", query)
        selection = response["selection"]
        return response, dict(
            expectedInventoryId=response["inventoryId"],
            expectedSelectionDigest=selection["selectionDigest"],
            expectedTargetCount=selection["targetCount"],
        )

    def guarded_call(self, action, fields):
        """Confirm the caller's selection immediately before queuing a commit."""
        data = dict(fields)
        if any(key not in data for key in GUARDS):
            raise ValueError("ME commit requires the inventory ID, selection digest and target count")
        _, actual = self.resolve(action, data)
        for key in GUARDS:
            if actual[key] != data[key]:
                raise ValueError(f"{key} differs from the current ME selection; run inventory and resolve again")
        if not actual["expectedTargetCount"]:
            raise ValueError("ME selection is empty")
        if action == "set-texture":
            data["texturePath"], data["textureSha256"] = stage_texture(
                self.root, data["texturePath"], data.get("textureSha256")
            )
        return self.call(action, data)
