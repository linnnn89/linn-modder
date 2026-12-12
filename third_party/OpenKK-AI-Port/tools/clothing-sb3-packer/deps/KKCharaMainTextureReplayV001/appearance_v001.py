"""Accepted, scoped ME appearance profiles and durable non-texture restoration.

Shader selection is a separate phase before MainTex replay. This module never
sets a texture, saves a card, changes a renderer, or uses the controller undo
stack. Shader changes cannot be completely reversed using inventory alone:
their receipts explicitly reject full restoration. Property receipts preserve
their own before values and override states, including partially applied runs.
"""
from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import math
import time
from pathlib import Path

_spec = importlib.util.spec_from_file_location("appearance_maintex_replay", Path(__file__).with_name("replay_v001.py"))
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)
core = replay.core
Session = replay.Session
SCHEMA = "kkchara.me-appearance-profile.v1"
RECEIPT_SCHEMA = "kkchara.me-appearance-receipt.v1"
SUCCESS = "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW"
TYPES = {"Float", "Color", "Keyword"}
SIGNATURE_FIELDS = {"characterName", "coordinateIndex", "objectType", "slot", "slotLabel",
                    "objectRootName", "objectRootPathSuffix", "materialName", "materialRole",
                    "primaryRendererPathSuffix", "regions"}
TEXTURE_KEYS = ("current", "textureName", "textureWidth", "textureHeight", "textureType",
                "textureOverridePresent", "textureOverrideSha256", "scale", "offset",
                "scaleMeOverride", "offsetMeOverride")
RENDERER_KEYS = ("name", "path", "rendererType", "meshVertices", "meshSubmeshes",
                 "enabled", "shadowCastingMode", "receiveShadows", "updateWhenOffscreen")


def _excluded(name):
    name = name.lower()
    return name.startswith("liquid") or "nail" in name


def _value(kind, value):
    if kind == "Keyword":
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false", "0", "1"):
            return value.lower() in ("true", "1")
        raise ValueError("Keyword value must be boolean")
    if kind not in TYPES or isinstance(value, bool):
        raise ValueError("Unsupported property type or value")
    values = value.split(",") if isinstance(value, str) else value if isinstance(value, (list, tuple)) else [value]
    if any(isinstance(v, bool) for v in values):
        raise ValueError("Numeric property cannot contain boolean")
    try:
        values = [float(v) for v in values]
    except (ValueError, TypeError) as exc:
        raise ValueError("Property value must contain finite numbers") from exc
    if len(values) != (4 if kind == "Color" else 1) or not all(math.isfinite(v) for v in values):
        raise ValueError("Property value must be finite Float or Color RGBA")
    return values if kind == "Color" else values[0]


def _same(kind, a, b):
    a, b = _value(kind, a), _value(kind, b)
    if kind == "Keyword":
        return a == b
    if kind == "Float":
        a, b = [a], [b]
    return all(abs(x - y) <= 1e-6 for x, y in zip(a, b))


def _prop(target, name):
    matches = [p for p in target.get("properties", []) if p.get("name") == name]
    if len(matches) != 1:
        raise ValueError("Missing/ambiguous property: " + name)
    return matches[0]


def _supported(target, desired):
    prop = _prop(target, desired["name"])
    count = len(target["bindings"])
    if (prop.get("type") != desired["type"] or prop.get("manifestVisible") is False
            or not prop.get("uniformAcrossBindings")
            or prop.get("supportedBindings") != count or prop.get("totalBindings") != count):
        raise ValueError("Property is unsupported/non-uniform across bindings: " + desired["name"])
    value = _value(desired["type"], desired["value"])
    if desired["type"] == "Float":
        if ((prop.get("hasMin") and value < float(prop["min"]) - 1e-6)
                or (prop.get("hasMax") and value > float(prop["max"]) + 1e-6)):
            raise ValueError("Property value outside ME range: " + desired["name"])
    return prop


def validate_profile(profile):
    if profile.get("schema") != SCHEMA or profile.get("userAccepted") is not True:
        raise ValueError("An explicitly userAccepted appearance profile is required")
    source = profile.get("source")
    if not isinstance(source, dict) or not str(source.get("acceptanceNote", "")).strip():
        raise ValueError("Profile source and acceptanceNote are required")
    if not source.get("inventoryId") and not source.get("inventoryPath"):
        raise ValueError("Profile source must identify its accepted inventory")
    if not isinstance(profile.get("character"), str) or not profile["character"]:
        raise ValueError("Profile character is required")
    if not isinstance(profile.get("rendererPrefix", ""), str):
        raise ValueError("rendererPrefix must be a string")
    targets, seen = profile.get("targets"), set()
    if not isinstance(targets, list) or not targets:
        raise ValueError("Profile requires explicit targets")
    for target in targets:
        sig = target.get("signature")
        if not isinstance(sig, dict) or set(sig) != SIGNATURE_FIELDS:
            raise ValueError("Invalid stable material signature")
        if sig["characterName"] != profile["character"] or sig["objectType"] != "Clothing":
            raise ValueError("Appearance profile targets must be scoped character Clothing")
        key = core._signature_key(sig)
        if key in seen:
            raise ValueError("Duplicate appearance target")
        seen.add(key)
        if not isinstance(target.get("shader"), str) or not target["shader"].strip():
            raise ValueError("Each target requires its accepted Shader")
        if "resolveShaderFromME" in target and type(target["resolveShaderFromME"]) is not bool:
            raise ValueError("resolveShaderFromME must be boolean")
        if type(target.get("bindings")) is not int or target["bindings"] < 1:
            raise ValueError("Each target requires a positive binding count")
        if "renderQueue" in target and (type(target["renderQueue"]) is not int or not -1 <= target["renderQueue"] <= 5000):
            raise ValueError("Render queue must be an integer inside -1..5000")
        if not isinstance(target.get("properties"), list):
            raise ValueError("Each target requires explicit properties")
        names = set()
        for prop in target["properties"]:
            if (not isinstance(prop.get("name"), str) or not prop["name"]
                    or prop["name"] in names or _excluded(prop["name"])):
                raise ValueError("Duplicate, empty, or excluded runtime property")
            names.add(prop["name"])
            _value(prop.get("type"), prop.get("value"))
    return profile


def _record(inventory, profile, target, *, shader=False):
    chars = [c for c in inventory.get("characters", []) if c.get("name") == profile["character"]]
    if len(chars) != 1:
        raise ValueError("Character name must match exactly one loaded character")
    record = core._find_target(inventory, target["signature"], "material")
    bindings = record["target"].get("bindings", [])
    if len(bindings) != target["bindings"]:
        raise ValueError("Renderer binding count changed")
    prefix = profile.get("rendererPrefix", "")
    if prefix and any(not b["rendererPath"].replace("\\", "/").split("/")[-1].startswith(prefix) for b in bindings):
        raise ValueError("Renderer outside requested prefix")
    if shader and record["target"].get("shader") != target["shader"]:
        raise ValueError("Shader phase must complete before property replay")
    if (shader and target.get("resolveShaderFromME")
            and (not record["target"].get("shaderOverridePresent")
                 or record["target"].get("shaderMeOverride") != target["shader"])):
        raise ValueError("ME registry Shader phase must complete; a same-name bundle Shader is insufficient")
    if len({(b.get("rendererPath"), b.get("materialSlot")) for b in bindings}) != len(bindings):
        raise ValueError("Duplicate renderer binding")
    if any(b.get("shader", record["target"]["shader"]) != record["target"]["shader"] for b in bindings):
        raise ValueError("Mixed Shader bindings cannot be grouped")
    return record


def capture_profile(inventory, scope, acceptanceNote):
    """Freeze explicit scope from a USER-ACCEPTED local inventory, without I/O."""
    if not isinstance(acceptanceNote, str) or not acceptanceNote.strip():
        raise ValueError("An explicit user acceptance note is required")
    if isinstance(scope, dict):
        entries = scope.get("steps", scope.get("targets", scope.get("signatures", [])))
        character, prefix = scope.get("character"), scope.get("rendererPrefix", "")
    else:
        entries, character, prefix = scope, None, ""
    if not isinstance(entries, list) or not entries:
        raise ValueError("Capture requires an explicit recipe or stable signatures")
    signatures = [entry.get("signature", entry) for entry in entries]
    if character is None:
        characters = {s.get("characterName") for s in signatures}
        if len(characters) != 1:
            raise ValueError("Capture must select one character")
        character = characters.pop()
    profile = {"schema": SCHEMA, "userAccepted": True, "character": character,
               "rendererPrefix": prefix, "source": {"inventoryId": inventory.get("inventoryId"),
               "acceptanceNote": acceptanceNote}, "targets": [], "excludedProperties": [],
               "texturesIncluded": False, "cardSaved": False}
    for signature in signatures:
        mat = core._find_target(inventory, signature, "material")["target"]
        target = {"signature": copy.deepcopy(signature), "shader": mat["shader"],
                  "bindings": len(mat.get("bindings", [])), "properties": []}
        if mat.get("shaderOverridePresent") and mat.get("shaderMeOverride") == mat["shader"]:
            target["resolveShaderFromME"] = True
        for prop in mat.get("properties", []):
            if prop.get("type") not in TYPES:
                continue
            if _excluded(prop["name"]):
                profile["excludedProperties"].append({"signature": signature, "name": prop["name"]})
                continue
            desired = {"name": prop["name"], "type": prop["type"], "value": _value(prop["type"], prop["current"])}
            _supported(mat, desired)
            target["properties"].append(desired)
        if mat.get("renderQueue") is not None:
            target["renderQueue"] = mat["renderQueue"]
        profile["targets"].append(target)
    validate_profile(profile)
    for target in profile["targets"]:
        _record(inventory, profile, target, shader=True)
    return profile


def _protected(inventory, profile, *, shader_phase=False):
    """Only chosen material/binding renderers; animated eyes are out of scope."""
    result = {}
    for target in profile["targets"]:
        record = _record(inventory, profile, target)
        mat = record["target"]
        binding_ids = {b["rendererId"] for b in mat["bindings"]}
        textures = {}
        for p in mat.get("properties", []):
            if p.get("type") != "Texture":
                continue
            if shader_phase and not (p.get("textureWidth") or p.get("textureOverridePresent")):
                continue
            textures[p["name"]] = {k: p.get(k) for k in TEXTURE_KEYS}
        item = {"textures": textures,
                "bindings": sorted([core._path_suffix(b["rendererPath"]), b.get("materialSlot")] for b in mat["bindings"]),
                "renderers": [{k: r.get(k) for k in RENDERER_KEYS} for r in record["object"].get("renderers", [])
                              if r.get("rendererId") in binding_ids]}
        if not shader_phase:
            item["shader"] = mat["shader"]
        result[core._signature_key(target["signature"])] = item
    return result


def _assert_protected(before, after, *, shader_phase=False):
    if shader_phase:
        # New Shader properties may appear; all previously occupied texture slots
        # must still be exposed with the same image/UV/override metadata.
        after = copy.deepcopy(after)
        for key, item in before.items():
            after[key]["textures"] = {name: after[key]["textures"].get(name) for name in item["textures"]}
    if before != after:
        raise ValueError("Target textures or renderer structure changed unexpectedly")


def _payload(kind, name, value):
    value = _value(kind, value)
    if kind == "Float":
        return "set-float", {"propertyName": name, "floatValue": value}
    if kind == "Color":
        return "set-color", {"propertyName": name, **dict(zip(("colorR", "colorG", "colorB", "colorA"), value))}
    return "set-keyword", {"propertyName": name, "boolValue": value}


def _state(mat, operation):
    kind, name = operation["kind"], operation.get("name", "")
    if kind in TYPES:
        prop = _prop(mat, name)
        return {"value": _value(kind, prop["current"]), "overridePresent": bool(prop.get("overridePresent")),
                "meOverride": copy.deepcopy(prop.get("meOverride")), "original": copy.deepcopy(prop.get("original"))}
    prefix = "shader" if kind == "Shader" else "renderQueue"
    return {"value": mat[prefix], "overridePresent": bool(mat.get(prefix + "OverridePresent")),
            "meOverride": copy.deepcopy(mat.get(prefix + "MeOverride")), "original": copy.deepcopy(mat.get(prefix + "Original"))}


def _state_matches(kind, actual, wanted):
    equal = _same(kind, actual["value"], wanted["value"]) if kind in TYPES else actual["value"] == wanted["value"]
    if not equal or actual["overridePresent"] != wanted["overridePresent"]:
        return False
    if wanted["overridePresent"]:
        for key in ("meOverride", "original"):
            if key not in wanted:
                continue
            a, b = actual.get(key), wanted[key]
            if a in (None, "") or b in (None, ""):
                if a not in (None, "") or b not in (None, ""):
                    return False
            elif kind in TYPES:
                if not _same(kind, a, b):
                    return False
            elif ((kind == "RenderQueue" and int(a) != int(b))
                  or (kind != "RenderQueue" and a != b)):
                return False
    return True


def _same_value(kind, actual, wanted):
    return _same(kind, actual, wanted) if kind in TYPES else actual == wanted


def _returns_to_original(operation, before):
    original = before.get("original")
    if not before["overridePresent"] or original in (None, ""):
        return False
    if operation["kind"] == "RenderQueue":
        original = int(original)
    return _same_value(operation["kind"], operation["value"], original)


def _applied_state(row):
    if "after" not in row:
        raise ValueError("Committed mutation lacks readback; explicit reconciliation is required")
    return row["after"]


def _baseline_restore_value(row):
    """Validate every baseline before any restore command is submitted."""
    before, kind = row["before"], row["kind"]
    value = before["value"]
    if before["overridePresent"] and before.get("meOverride") not in (None, ""):
        raw = before["meOverride"]
        value = _value(kind, raw) if kind in TYPES else int(raw)
        same = _same(kind, value, before["value"]) if kind in TYPES else value == before["value"]
        if not same:
            raise ValueError("Baseline override and actual value diverged; exact restoration unsupported")
    return value


def _assert_baseline_restored(actual, row):
    before, kind = row["before"], row["kind"]
    if not _state_matches(kind, actual, before):
        raise ValueError("Baseline value/override restoration failed")
    if before["overridePresent"]:
        for key in ("meOverride", "original"):
            expected, got = before.get(key), actual.get(key)
            if expected in (None, "") and got in (None, ""):
                continue
            if expected in (None, "") or got in (None, ""):
                raise ValueError("Baseline override metadata changed: " + key)
            equal = _same(kind, got, expected) if kind in TYPES else int(got) == int(expected)
            if not equal:
                raise ValueError("Baseline override metadata changed: " + key)


def _operation(target, kind, name, value):
    if kind in TYPES:
        action, payload = _payload(kind, name, value)
    else:
        action = "set-shader" if kind == "Shader" else "set-render-queue"
        payload = {"stringValue" if kind == "Shader" else "intValue": value}
    return {"target": target, "kind": kind, "name": name, "value": value,
            "action": action, "payload": payload}


def plan_operations(profile, inventory, *, phase="properties", ensure_overrides=False):
    validate_profile(profile)
    if phase not in ("shader", "properties") or type(ensure_overrides) is not bool:
        raise ValueError("Invalid appearance phase or ensureOverrides flag")
    pending, skipped = [], 0
    for target in profile["targets"]:
        mat = _record(inventory, profile, target, shader=phase == "properties")["target"]
        choices = [_operation(target, "Shader", "", target["shader"])] if phase == "shader" else [
            _operation(target, p["type"], p["name"], p["value"]) for p in target["properties"]]
        if phase == "properties" and "renderQueue" in target:
            choices.append(_operation(target, "RenderQueue", "", target["renderQueue"]))
        for operation in choices:
            if operation["kind"] in TYPES:
                _supported(mat, {"name": operation["name"], "type": operation["kind"], "value": operation["value"]})
            before = _state(mat, operation)
            same = _same(operation["kind"], before["value"], operation["value"]) if operation["kind"] in TYPES else before["value"] == operation["value"]
            require_override = ensure_overrides or (operation["kind"] == "Shader" and target.get("resolveShaderFromME", False))
            if operation["kind"] == "Shader" and target.get("resolveShaderFromME"):
                same = same and before.get("meOverride") == target["shader"]
            if same and (not require_override or before["overridePresent"]):
                skipped += 1
            else:
                # ME 3.5.0.2 removes an existing override when assigned its
                # original value. Do not promise an override will remain or
                # alternate add/remove setters on subsequent runs.
                if ensure_overrides and _returns_to_original(operation, before):
                    raise ValueError("ensureOverrides cannot retain a setter returning to original; use value-only replay")
                if (ensure_overrides and operation["kind"] == "RenderQueue"
                        and not before["overridePresent"] and mat.get("shaderOverridePresent")
                        and operation["value"] == before["value"]):
                    raise ValueError("ensureOverrides cannot create same-value queue override in an existing Shader record")
                if (operation["kind"] == "RenderQueue" and before["overridePresent"]
                        and before.get("original") not in (None, "")
                        and before["value"] == int(before["original"]) and mat.get("shaderOverridePresent")):
                    raise ValueError("Cannot exactly restore this same-original queue override while a Shader record exists")
                # Installed ME's existing-keyword update branch writes Value=true
                # unconditionally. Refuse the one affected false update rather
                # than claiming a durable false override from runtime readback.
                if (operation["kind"] == "Keyword" and operation["value"] is False
                        and before["overridePresent"] and not _returns_to_original(operation, before)):
                    raise ValueError("Installed ME cannot reliably persist this existing false Keyword update")
                operation["before"] = before
                operation["requireOverride"] = require_override
                pending.append(operation)
    return pending, skipped


def _persist(path, receipt):
    core._atomic_json(Path(path), receipt)


def _commit(session, inventory, profile, operation, receipt, receipt_path, *, restore_of=None):
    record = _record(inventory, profile, operation["target"])
    fields = core._resolve_fields({"action": operation["action"], "targets": [{"kind": "material"}],
                                   "payload": operation["payload"]}, record)
    resolved = session.call("resolve", fields)
    selection = resolved.get("selection", {})
    if resolved.get("success") is False or selection.get("targetCount") != 1:
        raise ValueError("Fresh resolve must select exactly one target")
    ids = selection.get("targetIds")
    if ids is not None and ids != [record["target"]["materialId"]]:
        raise ValueError("Fresh resolve selected another material")
    fields.update(operation["payload"])
    fields.update(expectedInventoryId=inventory["inventoryId"], expectedSelectionDigest=selection["selectionDigest"], expectedTargetCount=1)
    row = copy.deepcopy(operation)
    row.update(sequence=len(receipt["operations"]), status="INTENT_DURABLY_RECORDED", before=_state(record["target"], operation))
    if restore_of is not None:
        row["restoreOf"] = restore_of
    receipt["operations"].append(row)
    _persist(receipt_path, receipt)  # A timeout must not erase knowledge of a possible write.
    try:
        response = session.call(operation["action"], fields)
        if response.get("success") is False:
            row["status"] = "REJECTED"
            raise RuntimeError("Controller rejected mutation: " + str(response.get("error", response)))
        row["status"] = "COMMITTED"
        row["transactionId"] = (response.get("mutation") or {}).get("transactionId")
    except Exception:
        if row["status"] == "INTENT_DURABLY_RECORDED":
            row["status"] = "OUTCOME_UNKNOWN_DO_NOT_RETRY"
        _persist(receipt_path, receipt)
        raise
    _persist(receipt_path, receipt)
    after = session.call("inventory")
    mat = _record(after, profile, operation["target"])["target"]
    actual = _state(mat, operation)
    row["after"] = actual
    valid = _same_value(operation["kind"], actual["value"], operation["value"])
    if operation["action"] == "reset-property":
        valid = valid and not actual["overridePresent"]
    elif operation.get("requireOverride"):
        valid = valid and actual["overridePresent"]
    if actual["overridePresent"] and actual.get("meOverride") not in (None, ""):
        stored = actual["meOverride"]
        if operation["kind"] == "RenderQueue":
            stored = int(stored)
        valid = valid and _same_value(operation["kind"], stored, actual["value"])
    if not valid:
        row["after"] = actual
        _persist(receipt_path, receipt)
        raise ValueError("Mutation readback mismatch: " + operation.get("name", operation["kind"]))
    row["after"] = actual
    _persist(receipt_path, receipt)
    return after


def apply_profile(profile, session, before=None, *, phase="properties", ensure_overrides=False):
    """Write differences only. A fresh output directory is required per phase."""
    validate_profile(profile)
    output = Path(session.output)
    output.mkdir(parents=True, exist_ok=True)
    receipt_path = output / (phase + "-receipt.json")
    if receipt_path.exists():
        raise FileExistsError("Receipt exists; inspect/restore it, never blindly replay a partial batch")
    current = session.call("inventory")
    if before is not None:
        _assert_protected(_protected(before, profile, shader_phase=phase == "shader"),
                          _protected(current, profile, shader_phase=phase == "shader"), shader_phase=phase == "shader")
    pending, skipped = plan_operations(profile, current, phase=phase, ensure_overrides=ensure_overrides)
    protected = _protected(current, profile, shader_phase=phase == "shader")
    receipt = {"schema": RECEIPT_SCHEMA, "status": "APPLYING", "phase": phase,
               "profile": copy.deepcopy(profile), "operations": [], "skippedCount": skipped,
               "verifiedTargets": [], "receiptPath": str(receipt_path.resolve()), "cardSaved": False,
               "ensureOverrides": ensure_overrides, "protectedBefore": protected,
               "textureCheck": "occupied exposed texture slots and UV metadata" if phase == "shader" else "all exposed target texture slots and UV metadata",
               "rollbackSupported": not (phase == "shader" and pending),
               "rollbackLimitation": "Shader switching may reset hidden/default properties; inventory cannot snapshot all native texture objects. Full Shader rollback is refused." if phase == "shader" and pending else None}
    _persist(receipt_path, receipt)
    replay.write(output / (phase + "-before-inventory.json"), current)
    start = time.perf_counter()
    try:
        for operation in pending:
            current = session.call("inventory")
            _assert_protected(protected, _protected(current, profile, shader_phase=phase == "shader"), shader_phase=phase == "shader")
            mat = _record(current, profile, operation["target"], shader=phase == "properties")["target"]
            if not _state_matches(operation["kind"], _state(mat, operation), operation["before"]):
                raise ValueError("Concurrent target property edit detected")
            current = _commit(session, current, profile, operation, receipt, receipt_path)
            _assert_protected(protected, _protected(current, profile, shader_phase=phase == "shader"), shader_phase=phase == "shader")
        current = session.call("inventory")
        _assert_protected(protected, _protected(current, profile, shader_phase=phase == "shader"), shader_phase=phase == "shader")
        remaining, _ = plan_operations(profile, current, phase=phase, ensure_overrides=ensure_overrides)
        if remaining:
            raise ValueError("Appearance final readback differs from profile")
        receipt["verifiedTargets"] = [{"signature": t["signature"], "bindings": t["bindings"], "shader": t["shader"],
                                       "properties": len(t["properties"]) if phase == "properties" else 0} for t in profile["targets"]]
        receipt["status"] = SUCCESS
        replay.write(output / (phase + "-after-inventory.json"), current)
    except Exception as exc:
        receipt.update(status="PARTIAL_FAILED_NO_AUTOMATIC_RETRY", error=str(exc))
        raise
    finally:
        receipt["elapsedSeconds"] = round(time.perf_counter() - start, 3)
        _persist(receipt_path, receipt)
    return receipt


def restore_receipt(receipt, session):
    """Restore committed property writes using durable before values, not undo."""
    if receipt.get("schema") != RECEIPT_SCHEMA or receipt.get("phase") != "properties" or not receipt.get("rollbackSupported"):
        raise ValueError("Full Shader rollback is unsupported; only property receipts can be restored")
    if any(r["status"] not in ("COMMITTED", "REJECTED") for r in receipt["operations"]):
        raise ValueError("Uncertain mutation outcome requires explicit reconciliation, not replay/restore")
    profile = validate_profile(receipt["profile"])
    output = Path(session.output)
    output.mkdir(parents=True, exist_ok=True)
    path = output / "restore-receipt.json"
    if path.exists():
        raise FileExistsError("Restore receipt already exists; do not repeat a partial restore")
    current = session.call("inventory")
    protected = _protected(current, profile)
    _assert_protected(receipt["protectedBefore"], protected)
    committed = [r for r in receipt["operations"] if r["status"] == "COMMITTED"]
    # Reject concurrent edits for the WHOLE restore before making the first write.
    for row in committed:
        mat = _record(current, profile, row["target"], shader=True)["target"]
        expected = _applied_state(row)
        if not _state_matches(row["kind"], _state(mat, row), expected):
            raise ValueError("Current value changed after apply; refuse destructive restoration")
        value = _baseline_restore_value(row)
        if row["kind"] in TYPES:
            _supported(mat, {"name": row["name"], "type": row["kind"], "value": value})
    result = {"schema": RECEIPT_SCHEMA, "status": "RESTORING", "phase": "restore", "operations": [],
              "sourceReceipt": receipt.get("receiptPath"), "receiptPath": str(path.resolve()),
              "skippedCount": 0, "verifiedTargets": [], "cardSaved": False, "rollbackSupported": False}
    _persist(path, result)
    try:
        for row in reversed(committed):
            current = session.call("inventory")
            _assert_protected(protected, _protected(current, profile))
            mat = _record(current, profile, row["target"], shader=True)["target"]
            if not _state_matches(row["kind"], _state(mat, row), _applied_state(row)):
                raise ValueError("Concurrent edit during restoration")
            before = row["before"]
            value = _baseline_restore_value(row)
            op = _operation(row["target"], row["kind"], row["name"], value)
            state = _state(mat, row)
            if not _same_value(row["kind"], state["value"], value):
                current = _commit(session, current, profile, op, result, path, restore_of=row["sequence"])
            mat = _record(current, profile, row["target"], shader=True)["target"]
            state = _state(mat, row)
            if before["overridePresent"] and not state["overridePresent"]:
                # A successful return-to-original setter removed the record.
                # Exactly one extra setter on the now-absent record recreates
                # a baseline same-value override; this is not a retry loop.
                op["requireOverride"] = True
                current = _commit(session, current, profile, op, result, path, restore_of=row["sequence"])
            elif not before["overridePresent"] and state["overridePresent"]:
                # The current bridge reapplies reset's previous *current* value;
                # restore old numeric value BEFORE removing its ME override.
                op.update(action="reset-property", payload={"propertyType": row["kind"], "propertyName": row["name"]})
                current = _commit(session, current, profile, op, result, path, restore_of=row["sequence"])
            mat = _record(current, profile, row["target"], shader=True)["target"]
            _assert_baseline_restored(_state(mat, row), row)
        current = session.call("inventory")
        _assert_protected(protected, _protected(current, profile))
        result["status"] = "RESTORED"
        result["restoredOperations"] = len(committed)
        result["verifiedTargets"] = [{"signature": t["signature"]} for t in profile["targets"]]
        replay.write(output / "restore-after-inventory.json", current)
    except Exception as exc:
        result.update(status="PARTIAL_RESTORE_FAILED_NO_AUTOMATIC_RETRY", error=str(exc))
        raise
    finally:
        _persist(path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["capture", "validate", "apply", "restore"])
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--scope", type=Path)
    parser.add_argument("--acceptance-note")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--game-root", type=Path)
    parser.add_argument("--phase", choices=["shader", "properties"], default="properties")
    parser.add_argument("--ensure-overrides", action="store_true")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    if args.action == "capture":
        result = capture_profile(replay.read(args.inventory), replay.read(args.scope), args.acceptance_note)
        result["source"]["inventoryPath"] = str(args.inventory.resolve())
        replay.write(args.output_dir / "profile.json", result)
    elif args.action == "validate":
        result = validate_profile(replay.read(args.profile))
    else:
        session = Session(core._controller_root(args.game_root), args.output_dir)
        result = restore_receipt(replay.read(args.receipt), session) if args.action == "restore" else apply_profile(
            replay.read(args.profile), session, phase=args.phase, ensure_overrides=args.ensure_overrides)
    print(json.dumps({"status": result.get("status", "VALID"), "targets": len(result.get("targets", result.get("verifiedTargets", []))),
                      "operations": len(result.get("operations", [])), "receiptPath": result.get("receiptPath")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
