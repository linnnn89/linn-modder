"""Apply converted MainTex images through the existing, guarded ME controller.

Recipes are candidates for visual review, never automatic acceptance/card saves.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import time

ROOT = Path(__file__).resolve().parents[4]
CORE_PATH = ROOT / "tools/p0-kklive-blender-addon/accepted_me_restore.py"
if not CORE_PATH.is_file():
    # Current installations retain this controller core with the KKLive add-on.
    CORE_PATH = Path(os.environ.get("KKCHARA_ME_CORE_PATH", str(Path(os.environ["APPDATA"]) / "Blender Foundation/Blender/5.2/scripts/addons/kkchara_live/accepted_me_restore.py")))
spec = importlib.util.spec_from_file_location("me_replay_core", CORE_PATH)
core = importlib.util.module_from_spec(spec)
spec.loader.exec_module(core)
transport_spec = importlib.util.spec_from_file_location("me_complete_response_transport", Path(__file__).with_name("transport_v002.py"))
transport_module = importlib.util.module_from_spec(transport_spec)
transport_spec.loader.exec_module(transport_module)
SCHEMA = "kkchara.main-texture-me-replay.v1"
SLOTS = {"co_top": 0, "co_bot": 1, "co_bra": 2, "co_shorts": 3,
         "co_gloves": 4, "co_panst": 5, "co_socks": 6, "co_shoes": 7}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def texture_property(target):
    found = [p for p in target.get("properties", []) if p.get("name") == "MainTex"]
    if len(found) != 1 or found[0].get("type") != "Texture":
        raise ValueError("Missing/ambiguous MainTex property: " + target["name"])
    prop = found[0]
    if not prop.get("uniformAcrossBindings") or prop.get("supportedBindings") != prop.get("totalBindings"):
        raise ValueError("MainTex bindings differ; refusing grouped edit: " + target["name"])
    return prop


def vector(value):
    result = [float(n) for n in value.split(",")] if isinstance(value, str) else list(map(float, value))
    if len(result) != 2 or not all(math.isfinite(n) for n in result):
        raise ValueError("UV scale/offset must be a finite vector2")
    return result


def same_vector(actual, expected):
    return all(abs(a - b) < 0.000001 for a, b in zip(vector(actual), vector(expected)))


def make_recipe(parameters, conversion, inventory, character_name, renderer_prefix):
    if conversion.get("schema") != "kkchara.main-texture-lut-conversion.v1":
        raise ValueError("Expected converted main-texture manifest")
    characters = [c for c in inventory["characters"] if c["name"] == character_name]
    if len(characters) != 1:
        raise ValueError("Character name must match exactly one loaded character")
    mapping = {m["sourceMaterialName"]: m["textureId"] for m in parameters["materials"]}
    if len(mapping) != len(parameters["materials"]):
        raise ValueError("Duplicate source material names")
    expected = {}
    for state in parameters["states"].values():
        for part in state.values():
            slot = SLOTS[part["makerSlot"]]
            expected.setdefault(slot, set()).update(m["sourceMaterialName"] for m in part["usedMaterialOrder"])
    index, _ = core._inventory_index(inventory)
    steps = []
    for slot, names in sorted(expected.items()):
        records = [r for r in index.values() if r["character"]["characterId"] == characters[0]["characterId"]
                   and r["object"]["objectType"] == "Clothing" and r["object"]["slot"] == slot]
        actual = {r["target"]["name"] for r in records}
        if actual != names or len(actual) != len(records):
            raise ValueError(f"Slot {slot} material layout differs; update input mapping, missing={names-actual}, extra={actual-names}")
        for record in records:
            target = record["target"]
            prop = texture_property(target)
            if not target.get("bindings"):
                raise ValueError("Target has no renderer bindings")
            if renderer_prefix and any(not b["rendererPath"].split("/")[-1].startswith(renderer_prefix) for b in target["bindings"]):
                raise ValueError("Renderer outside requested model prefix: " + target["name"])
            texture_id = mapping[target["name"]]
            image = conversion["textures"][texture_id]
            authority = parameters["textures"][texture_id]
            if image["sourceSha256"].upper() != authority["sha256"].upper():
                raise ValueError("Conversion does not match material source: " + texture_id)
            if not image["alphaExactlyPreserved"]:
                raise ValueError("Conversion alpha validation failed")
            steps.append({"signature": core._signature(record, "material"), "textureId": texture_id,
                          "bindings": len(target["bindings"]), "baseline": copy.deepcopy(prop),
                          "scale": vector(authority["uvScale"]), "offset": vector(authority["uvOffset"])})
    if not steps:
        raise ValueError("No material targets")
    return {"schema": SCHEMA, "status": "CANDIDATE_PENDING_VISUAL_REVIEW", "character": character_name,
            "rendererPrefix": renderer_prefix, "textures": conversion["textures"], "steps": steps,
            "cardSaved": False, "zipmodChanged": False}


def stage_textures(recipe, controller_root):
    staged = {}
    directory = controller_root / "texture_staging" / "maintex-pskk-v001"
    directory.mkdir(parents=True, exist_ok=True)
    for texture_id in {s["textureId"] for s in recipe["steps"]}:
        image = recipe["textures"][texture_id]
        source = Path(image["convertedPath"])
        digest = image["sha256"].upper()
        if sha(source) != digest:
            raise ValueError("Converted file hash changed: " + str(source))
        destination = directory / (digest + ".png")
        if not destination.exists():
            with source.open("rb") as src, destination.open("xb") as dst:
                shutil.copyfileobj(src, dst)
        if sha(destination) != digest:
            raise ValueError("Staged texture hash mismatch: " + str(destination))
        staged[texture_id] = str(destination.resolve())
    return staged


class Session:
    def __init__(self, controller_root, output):
        self.transport = transport_module.CompleteResponseTransport(controller_root, core, timeout=20)
        self.output = Path(output)
        self.calls = []

    def call(self, action, fields=None):
        command, response, path = self.transport.call(action, fields)
        self.calls.append({"command": command, "responsePath": str(path), "mutation": response.get("mutation")})
        write(self.output / "commands.json", self.calls)
        return response

    def mutate(self, inventory, step, action, payload):
        record = core._find_target(inventory, step["signature"], "material")
        fields = core._resolve_fields({"action": action, "targets": [{"kind": "material"}],
                                       "payload": {"propertyName": "MainTex"}}, record)
        selection = self.call("resolve", fields)["selection"]
        if selection["targetCount"] != 1:
            raise ValueError("Selection must match exactly one ME material target")
        fields.update(payload)
        fields.update(expectedInventoryId=inventory["inventoryId"], expectedSelectionDigest=selection["selectionDigest"], expectedTargetCount=1)
        return self.call(action, fields)


def operations(recipe, inventory):
    pending = []
    for step in recipe["steps"]:
        record = core._find_target(inventory, step["signature"], "material")
        if len(record["target"].get("bindings", [])) != step["bindings"]:
            raise ValueError("Renderer binding count changed; regenerate the material recipe")
        prefix = recipe.get("rendererPrefix", "")
        if prefix and any(not b["rendererPath"].split("/")[-1].startswith(prefix) for b in record["target"]["bindings"]):
            raise ValueError("A renderer binding is outside the requested model prefix")
        prop = texture_property(record["target"])
        texture = recipe["textures"][step["textureId"]]
        if not prop.get("textureOverridePresent") or prop.get("textureOverrideSha256", "").upper() != texture["sha256"].upper():
            pending.append((step, "set-texture", {}))
        for key in ("scale", "offset"):
            if not same_vector(prop[key], step[key]):
                pending.append((step, "set-texture-" + key, {"vectorX": step[key][0], "vectorY": step[key][1]}))
    # Existing ME controller retains 20 undo transactions; never promise partial undo.
    if len(pending) > 20:
        raise ValueError("More than 20 mutations exceed the controller's reversible batch; split the configuration")
    return pending


def verify(recipe, inventory):
    rows = []
    for step in recipe["steps"]:
        record = core._find_target(inventory, step["signature"], "material")
        prop = texture_property(record["target"])
        image = recipe["textures"][step["textureId"]]
        if not prop.get("textureOverridePresent") or prop.get("textureOverrideSha256", "").upper() != image["sha256"].upper():
            raise ValueError("Texture override readback mismatch: " + record["target"]["name"])
        if (prop["textureWidth"], prop["textureHeight"]) != (image["width"], image["height"]):
            raise ValueError("Texture dimensions changed: " + record["target"]["name"])
        for key in ("scale", "offset"):
            if not same_vector(prop[key], step[key]):
                raise ValueError("UV " + key + " mismatch: " + record["target"]["name"])
        rows.append({"slot": step["signature"]["slot"], "material": record["target"]["name"],
                     "textureId": step["textureId"], "bindings": prop["totalBindings"],
                     "sha256": prop["textureOverrideSha256"], "scale": prop["scale"], "offset": prop["offset"]})
    return rows


def undo_transactions(session, transactions):
    for transaction_id in reversed(transactions):
        inventory = session.call("inventory")
        session.call("revert-last", {"transactionId": transaction_id, "expectedInventoryId": inventory["inventoryId"]})


def apply_recipe(recipe, session, before):
    start = time.perf_counter()
    pending = operations(recipe, before)  # Resolve every stable signature BEFORE any mutation.
    staged = stage_textures(recipe, session.transport.root)
    receipt = {"schema": SCHEMA + ".receipt", "status": "APPLYING", "recipe": str(session.output / "recipe.json"),
               "controllerRoot": str(session.transport.root), "transactions": [], "cardSaved": False}
    write(session.output / "receipt.json", receipt)
    write(session.output / "before-inventory.json", before)
    try:
        for step, action, payload in pending:
            current = session.call("inventory")
            if current["inventoryId"] != before["inventoryId"]:
                raise ValueError("Worn-item structure changed during apply; stop")
            if action == "set-texture":
                payload = {"texturePath": staged[step["textureId"]], "textureSha256": recipe["textures"][step["textureId"]]["sha256"]}
            result = session.mutate(current, step, action, payload)
            receipt["transactions"].append(result["mutation"]["transactionId"])
            write(session.output / "receipt.json", receipt)
        after = session.call("inventory")
        write(session.output / "after-inventory.json", after)
        receipt["verifiedTargets"] = verify(recipe, after)
        receipt["status"] = "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW"
    except Exception as error:
        receipt.update(status="FAILED", error=str(error))
        try:
            undo_transactions(session, receipt["transactions"])
            receipt["rollback"] = "OWN_TRANSACTIONS_REVERTED"
        except Exception as rollback_error:
            receipt["rollback"] = "STOPPED: " + str(rollback_error)
        raise
    finally:
        receipt["elapsedSeconds"] = round(time.perf_counter() - start, 3)
        write(session.output / "receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["apply", "replay", "undo"])
    parser.add_argument("--material-parameters", type=Path)
    parser.add_argument("--conversion-manifest", type=Path)
    parser.add_argument("--character")
    parser.add_argument("--renderer-prefix", default="")
    parser.add_argument("--game-root", type=Path)
    parser.add_argument("--recipe", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    if args.action == "undo":
        receipt = read(args.receipt)
        if receipt["status"] != "APPLIED_READBACK_PASS_PENDING_USER_VISUAL_REVIEW":
            raise ValueError("Undo requires a successfully applied receipt")
        session = Session(receipt["controllerRoot"], args.output_dir)
        recipe = read(receipt["recipe"])
        verify(recipe, session.call("inventory"))
        undo_transactions(session, receipt["transactions"])
        write(args.output_dir / "undo.json", {"status": "OWN_TRANSACTIONS_REVERTED", "sourceReceipt": str(args.receipt)})
        print("OWN_TRANSACTIONS_REVERTED")
        return
    if args.action == "replay":
        recipe = read(args.recipe)
        if recipe.get("schema") != SCHEMA:
            raise ValueError("Invalid replay recipe")
        game_root = Path(recipe["gameRoot"])
    else:
        if not all([args.game_root, args.material_parameters, args.conversion_manifest, args.character]):
            raise ValueError("apply needs game-root, material-parameters, conversion-manifest and character")
        game_root = args.game_root
    session = Session(game_root / "UserData/KKChara/me-wearable-controller-v001", args.output_dir)
    inventory = session.call("inventory")
    if args.action == "apply":
        recipe = make_recipe(read(args.material_parameters), read(args.conversion_manifest), inventory, args.character, args.renderer_prefix)
        recipe.update(gameRoot=str(game_root.resolve()), materialParameters=str(args.material_parameters.resolve()),
                      conversionManifest=str(args.conversion_manifest.resolve()))
    write(args.output_dir / "recipe.json", recipe)
    receipt = apply_recipe(recipe, session, inventory)
    print(json.dumps({"status": receipt["status"], "targets": len(receipt["verifiedTargets"]),
                      "bindings": sum(r["bindings"] for r in receipt["verifiedTargets"]),
                      "mutations": len(receipt["transactions"]), "elapsedSeconds": receipt["elapsedSeconds"],
                      "receipt": str(args.output_dir.resolve() / "receipt.json")}))


if __name__ == "__main__":
    main()
