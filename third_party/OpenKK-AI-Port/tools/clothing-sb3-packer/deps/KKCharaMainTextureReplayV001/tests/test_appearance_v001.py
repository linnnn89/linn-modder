"""No live controller calls: static accepted snapshot and pure Fake session."""
import copy
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("appearance_tests_module", ROOT / "appearance_v001.py")
appearance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(appearance)


@pytest.fixture(autouse=True)
def forbid_live_controller(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Offline test attempted to construct real game transport")
    monkeypatch.setattr(appearance.core, "FileControllerTransport", forbidden)


def fixture(count=2):
    props = [{"name": "Light" + str(i), "type": "Float", "current": "0.25", "meOverride": None,
              "original": None, "overridePresent": False, "manifestVisible": True, "hasMin": True,
              "min": 0, "hasMax": True, "max": 1, "uniformAcrossBindings": True,
              "supportedBindings": 1, "totalBindings": 1} for i in range(count)]
    props.extend([{"name": "MainTex", "type": "Texture", "current": "image", "textureName": "image",
                   "textureWidth": 4, "textureHeight": 4, "textureType": "Texture2D", "textureOverridePresent": True,
                   "textureOverrideSha256": "ABCD", "scale": "1,1", "offset": "0,0"},
                  {**props[0], "name": "LiquidPower"}, {**props[0], "name": "SpecularPowerNail"}])
    binding = {"rendererId": "r1", "rendererPath": "actor/cloth/model_normal", "materialSlot": 0, "shader": "Native/A"}
    mat = {"materialId": "m1", "name": "ClothMaterial", "role": "", "regions": [],
           "shader": "Native/A", "shaderOverridePresent": False, "shaderMeOverride": "", "shaderOriginal": "",
           "renderQueue": 2450, "renderQueueOverridePresent": False, "renderQueueMeOverride": "", "renderQueueOriginal": "",
           "primaryRendererPath": binding["rendererPath"], "bindings": [binding], "properties": props}
    obj = {"objectId": "o1", "objectType": "Clothing", "slot": 2, "slotLabel": "Bra", "rootName": "cloth",
           "rootPath": "actor/cloth", "materials": [mat], "renderers": [{"rendererId": "r1", "path": binding["rendererPath"], "enabled": True}]}
    inv = {"schema": appearance.core.RESPONSE_SCHEMA, "action": "inventory", "success": True, "inventoryId": "inv-1",
           "characters": [{"name": "actor", "characterId": "c1", "coordinateIndex": 0, "objects": [obj]}]}
    record = appearance.core._inventory_index(inv)[0]["m1"]
    scope = {"character": "actor", "rendererPrefix": "model_", "steps": [{"signature": appearance.core._signature(record, "material"), "bindings": 1}]}
    return inv, scope


def test_same_name_bundle_shader_requires_native_registry_then_becomes_noop(tmp_path):
    inv, scope = fixture()
    profile = appearance.capture_profile(inv, scope, "Test fixture acceptance")
    profile['targets'][0]['resolveShaderFromME'] = True
    with pytest.raises(ValueError, match='ME registry Shader phase'):
        appearance.plan_operations(profile, inv, phase='properties')
    session = Fake(inv, tmp_path)
    result = appearance.apply_profile(profile, session, phase='shader')
    assert result['status'] == appearance.SUCCESS
    assert [a for a, _ in session.writes] == ['set-shader']
    assert appearance._prop(session.inventory['characters'][0]['objects'][0]['materials'][0], 'MainTex')['textureOverrideSha256'] == 'ABCD'
    pending, skipped = appearance.plan_operations(profile, session.inventory, phase='shader')
    assert pending == [] and skipped == 1
    captured = appearance.capture_profile(session.inventory, scope, "Test fixture acceptance")
    assert captured['targets'][0]['resolveShaderFromME'] is True


def test_same_name_known_native_profile_without_registry_requirement_stays_noop():
    inv, scope = fixture()
    profile = appearance.capture_profile(inv, scope, "Test fixture acceptance")
    assert 'resolveShaderFromME' not in profile['targets'][0]
    pending, skipped = appearance.plan_operations(profile, inv, phase='shader')
    assert pending == [] and skipped == 1


@pytest.mark.parametrize('value', ['false', 1, None])
def test_registry_requirement_rejects_non_boolean_input(value):
    inv, scope = fixture()
    profile = appearance.capture_profile(inv, scope, "Test fixture acceptance")
    profile['targets'][0]['resolveShaderFromME'] = value
    with pytest.raises(ValueError, match='must be boolean'):
        appearance.validate_profile(profile)


class Fake:
    def __init__(self, inventory, output, fail_at=None, eye_animation=False, wrong_resolve=False, fail_unknown=False):
        self.inventory, self.output = copy.deepcopy(inventory), output
        self.calls, self.writes = [], []
        self.fail_at, self.eye_animation, self.wrong_resolve, self.fail_unknown = fail_at, eye_animation, wrong_resolve, fail_unknown
        self.new_shader_properties = None
        self.change_texture_on_shader = False
        self.native_default_removal = True

    def call(self, action, fields=None):
        self.calls.append((action, copy.deepcopy(fields)))
        if action == "inventory":
            if self.eye_animation:
                self.inventory["eyeOffset"] = len(self.calls)
                self.inventory["inventoryId"] = "volatile-" + str(len(self.calls))
                for obj in self.inventory["characters"][0]["objects"]:
                    if obj["objectType"] == "Face":
                        obj["materials"][0]["properties"][0]["offset"] = str(len(self.calls)) + ",0"
            return copy.deepcopy(self.inventory)
        if action == "resolve":
            return {"success": True, "selection": {"targetCount": 1, "selectionDigest": "digest",
                                                     "targetIds": ["wrong" if self.wrong_resolve else fields["materialId"]]}}
        assert action in ("set-float", "set-color", "set-keyword", "set-shader", "set-render-queue", "reset-property")
        assert fields["expectedInventoryId"] == self.inventory["inventoryId"]
        assert fields["expectedSelectionDigest"] == "digest" and fields["expectedTargetCount"] == 1
        if self.fail_at == len(self.writes):
            if self.fail_unknown:
                raise TimeoutError("Transport uncertain")
            return {"success": False, "error": "Test refusal"}
        mat = appearance.core._inventory_index(self.inventory)[0][fields["materialId"]]["target"]
        self.writes.append((action, copy.deepcopy(fields)))
        if action in ("set-shader", "set-render-queue"):
            key = "shader" if action == "set-shader" else "renderQueue"
            wanted = fields["stringValue" if key == "shader" else "intValue"]
            remove = self.native_default_removal and (
                (mat[key + "OverridePresent"] and str(wanted) == str(mat[key + "Original"]))
                or (key == "renderQueue" and not mat[key + "OverridePresent"] and mat.get("shaderOverridePresent") and wanted == mat[key]))
            if not mat[key + "OverridePresent"]:
                mat[key + "Original"] = mat[key]
            mat[key] = wanted
            mat[key + "MeOverride"] = "" if remove else str(mat[key])
            mat[key + "OverridePresent"] = not remove
            if remove:
                mat[key + "Original"] = ""
            if action == "set-shader":
                for binding in mat["bindings"]:
                    binding["shader"] = mat[key]
                if self.new_shader_properties:
                    mat["properties"].extend(copy.deepcopy(self.new_shader_properties))
                if self.change_texture_on_shader:
                    appearance._prop(mat, "MainTex")["textureName"] = "lost"
        elif action == "reset-property":
            if fields["propertyType"] == "RenderQueue":
                mat.update(renderQueueOverridePresent=False, renderQueueMeOverride="", renderQueueOriginal="")
            else:
                # Real controller removes override but preserves reset's current
                # value. A plain reset alone is insufficient to restore old value.
                prop = appearance._prop(mat, fields["propertyName"])
                prop.update(overridePresent=False, meOverride=None, original=None)
        else:
            prop = appearance._prop(mat, fields["propertyName"])
            had_override = prop["overridePresent"]
            if action == "set-float":
                val = fields["floatValue"]
            elif action == "set-keyword":
                val = fields["boolValue"]
            else:
                val = [fields[k] for k in ("colorR", "colorG", "colorB", "colorA")]
            remove = self.native_default_removal and had_override and appearance._same(prop["type"], val, prop["original"])
            if not had_override:
                prop["original"] = prop["current"]
            if remove:
                prop.update(current=val, meOverride=None, original=None, overridePresent=False)
            else:
                # Also emulate ME 3.5.0.2's existing keyword update Value=true.
                stored = True if action == "set-keyword" and had_override and self.native_default_removal else copy.deepcopy(val)
                prop.update(current=val, meOverride=stored, overridePresent=True)
        return {"success": True, "mutation": {"transactionId": "tx-" + str(len(self.writes))}}


def profile_pair(count=2):
    inventory, scope = fixture(count)
    return inventory, appearance.capture_profile(inventory, scope, "User accepted current appearance")


def test_capture_excludes_texture_uv_and_runtime_properties():
    inventory, profile = profile_pair()
    assert profile["userAccepted"] is True and profile["source"]["inventoryId"] == "inv-1"
    assert [p["name"] for p in profile["targets"][0]["properties"]] == ["Light0", "Light1"]
    assert len(profile["excludedProperties"]) == 2
    assert profile["targets"][0]["signature"]["slot"] == 2  # No socks assumptions.
    assert appearance.validate_profile(profile) is profile


def test_accepted_ema_125_properties_second_apply_is_noop(tmp_path):
    base = ROOT.parents[1] / "artifacts/sakuraba-ema-koikatu-port/32-me-nontexture-restore-20260905-v001"
    if not (base / "apply-after-inventory.json").is_file():
        pytest.skip("Optional accepted local case fixture absent")
    inv = appearance.replay.read(base / "apply-after-inventory.json")
    old = appearance.replay.read(base / "recipe.json")
    signatures = []
    for step in old["steps"]:
        if step["signature"] not in signatures:
            signatures.append(step["signature"])
    profile = appearance.capture_profile(inv, {"character": "chaF_001", "rendererPrefix": "ema_", "signatures": signatures}, "Accepted case")
    assert len(profile["targets"]) == 11
    assert sum(len(t["properties"]) for t in profile["targets"]) == 125
    first = Fake(inv, tmp_path / "one")
    receipt = appearance.apply_profile(profile, first)
    second = Fake(first.inventory, tmp_path / "two")
    again = appearance.apply_profile(profile, second)
    assert receipt["status"] == again["status"] == appearance.SUCCESS
    assert not first.writes and not second.writes
    assert len(again["verifiedTargets"]) == 11


@pytest.mark.parametrize("mutation", ["unknown", "duplicate", "notaccepted", "nan", "wrongtype", "runtime", "range", "partial"])
def test_invalid_inputs_never_write(tmp_path, mutation):
    inv, profile = profile_pair()
    prop = profile["targets"][0]["properties"][0]
    if mutation == "unknown":
        profile["targets"][0]["signature"]["materialName"] = "Missing"
    elif mutation == "duplicate":
        profile["targets"].append(copy.deepcopy(profile["targets"][0]))
    elif mutation == "notaccepted":
        profile["userAccepted"] = False
    elif mutation == "nan":
        prop["value"] = float("nan")
    elif mutation == "wrongtype":
        prop["type"] = "Texture"
    elif mutation == "runtime":
        prop["name"] = "LiquidPower"
    elif mutation == "range":
        prop["value"] = 7
    else:
        appearance._prop(inv["characters"][0]["objects"][0]["materials"][0], prop["name"])["supportedBindings"] = 0
    session = Fake(inv, tmp_path)
    with pytest.raises((ValueError, RuntimeError)):
        appearance.apply_profile(profile, session)
    assert not session.writes


def test_color_and_keyword_and_ensure_overrides(tmp_path):
    inv, scope = fixture()
    props = inv["characters"][0]["objects"][0]["materials"][0]["properties"]
    props.extend([{**props[0], "name": "Tint", "type": "Color", "current": "1,0.5,0.2,1"},
                  {**props[0], "name": "TOON", "type": "Keyword", "current": "False"}])
    profile = appearance.capture_profile(inv, scope, "Accepted")
    profile["targets"][0]["properties"][-1]["value"] = True
    session = Fake(inv, tmp_path)
    receipt = appearance.apply_profile(profile, session, ensure_overrides=True)
    assert {a for a, _ in session.writes} == {"set-float", "set-color", "set-keyword", "set-render-queue"}
    assert len(receipt["operations"]) == 5
    restored = Fake(session.inventory, tmp_path / "restore")
    assert appearance.restore_receipt(receipt, restored)["status"] == "RESTORED"
    assert not appearance._prop(restored.inventory["characters"][0]["objects"][0]["materials"][0], "TOON")["overridePresent"]


def test_shader_is_separate_phase_and_full_rollback_refused(tmp_path):
    inv, profile = profile_pair()
    profile["targets"][0]["shader"] = "Alternate/Accepted"
    session = Fake(inv, tmp_path / "shader")
    with pytest.raises(ValueError, match="Shader phase"):
        appearance.apply_profile(profile, Fake(inv, tmp_path / "wrong-order"))
    receipt = appearance.apply_profile(profile, session, phase="shader")
    assert [a for a, _ in session.writes] == ["set-shader"]
    assert receipt["rollbackSupported"] is False
    with pytest.raises(ValueError, match="Shader rollback"):
        appearance.restore_receipt(receipt, Fake(session.inventory, tmp_path / "rollback"))
    properties = Fake(session.inventory, tmp_path / "properties")
    prop_receipt = appearance.apply_profile(profile, properties)
    assert not properties.writes and prop_receipt["rollbackSupported"]


def test_shader_texture_loss_records_partial_without_automatic_retry(tmp_path):
    inv, profile = profile_pair()
    profile["targets"][0]["shader"] = "Alternate/Accepted"
    session = Fake(inv, tmp_path)
    session.change_texture_on_shader = True
    with pytest.raises(ValueError, match="textures"):
        appearance.apply_profile(profile, session, phase="shader")
    receipt = appearance.replay.read(tmp_path / "shader-receipt.json")
    assert receipt["operations"][0]["status"] == "COMMITTED"
    assert receipt["status"] == "PARTIAL_FAILED_NO_AUTOMATIC_RETRY"
    assert len(session.writes) == 1


def test_more_than_twenty_can_restore_old_values_and_absent_overrides(tmp_path):
    inv, profile = profile_pair(26)
    for prop in profile["targets"][0]["properties"]:
        prop["value"] = .75
    session = Fake(inv, tmp_path / "apply")
    receipt = appearance.apply_profile(profile, session)
    assert len(receipt["operations"]) == 26
    restore = Fake(session.inventory, tmp_path / "restore")
    result = appearance.restore_receipt(receipt, restore)
    assert result["restoredOperations"] == 26
    assert len(restore.writes) == 26  # Native return-to-original also removes override.
    assert appearance._protected(inv, profile) == appearance._protected(restore.inventory, profile)
    for prop in restore.inventory["characters"][0]["objects"][0]["materials"][0]["properties"][:26]:
        assert prop["current"] == .25 and not prop["overridePresent"]


def test_partial_apply_can_restore_only_committed_properties(tmp_path):
    inv, profile = profile_pair(4)
    for prop in profile["targets"][0]["properties"]:
        prop["value"] = .5
    session = Fake(inv, tmp_path / "apply", fail_at=2)
    with pytest.raises(RuntimeError, match="rejected"):
        appearance.apply_profile(profile, session)
    receipt = appearance.replay.read(tmp_path / "apply/properties-receipt.json")
    assert [r["status"] for r in receipt["operations"]] == ["COMMITTED", "COMMITTED", "REJECTED"]
    with pytest.raises(FileExistsError):
        appearance.apply_profile(profile, session)
    restore = Fake(session.inventory, tmp_path / "restore")
    assert appearance.restore_receipt(receipt, restore)["restoredOperations"] == 2
    assert len(restore.writes) == 2


def test_uncertain_timeout_never_retries_or_claims_reversible(tmp_path):
    inv, profile = profile_pair()
    profile["targets"][0]["properties"][0]["value"] = .6
    session = Fake(inv, tmp_path, fail_at=0, fail_unknown=True)
    with pytest.raises(TimeoutError):
        appearance.apply_profile(profile, session)
    receipt = appearance.replay.read(tmp_path / "properties-receipt.json")
    assert receipt["operations"][0]["status"] == "OUTCOME_UNKNOWN_DO_NOT_RETRY"
    with pytest.raises(ValueError, match="Uncertain"):
        appearance.restore_receipt(receipt, Fake(session.inventory, tmp_path / "restore"))


def test_non_target_eye_uv_animation_and_inventory_id_do_not_fail(tmp_path):
    inv, profile = profile_pair()
    inv["characters"][0]["objects"].append({"objectType": "Face", "slot": 0, "materials": [{
        "materialId": "eye", "name": "Iris", "properties": [{"name": "MainTex", "type": "Texture", "offset": "0,0"}]}]})
    profile["targets"][0]["properties"][0]["value"] = .6
    session = Fake(inv, tmp_path, eye_animation=True)
    receipt = appearance.apply_profile(profile, session)
    assert receipt["status"] == appearance.SUCCESS and len(session.writes) == 1


def test_wrong_resolve_and_concurrent_restore_refused(tmp_path):
    inv, profile = profile_pair()
    profile["targets"][0]["properties"][0]["value"] = .6
    wrong = Fake(inv, tmp_path / "wrong", wrong_resolve=True)
    with pytest.raises(ValueError, match="another material"):
        appearance.apply_profile(profile, wrong)
    assert not wrong.writes
    session = Fake(inv, tmp_path / "apply")
    receipt = appearance.apply_profile(profile, session)
    session.inventory["characters"][0]["objects"][0]["materials"][0]["properties"][0]["current"] = .9
    restored = Fake(session.inventory, tmp_path / "restore")
    with pytest.raises(ValueError, match="Current value changed"):
        appearance.restore_receipt(receipt, restored)
    assert not restored.writes


def test_existing_override_value_and_original_are_restored(tmp_path):
    inv, profile = profile_pair()
    prop = inv["characters"][0]["objects"][0]["materials"][0]["properties"][0]
    prop.update(overridePresent=True, meOverride="0.25", original="0.1")
    profile["targets"][0]["properties"][0]["value"] = .7
    session = Fake(inv, tmp_path / "apply")
    receipt = appearance.apply_profile(profile, session)
    # Persist/reload to exercise durable JSON restoration, not only in-memory data.
    receipt = appearance.replay.read(receipt["receiptPath"])
    restore = Fake(session.inventory, tmp_path / "restore")
    assert appearance.restore_receipt(receipt, restore)["status"] == "RESTORED"
    prop = restore.inventory["characters"][0]["objects"][0]["materials"][0]["properties"][0]
    assert prop["overridePresent"] and float(prop["current"]) == .25 and prop["original"] == "0.1"
    assert [a for a, _ in restore.writes] == ["set-float"]


def test_nonuniform_duplicate_and_prefix_fail_before_any_write(tmp_path):
    inv, profile = profile_pair()
    profile["targets"][0]["properties"][0]["value"] = .7
    mat = inv["characters"][0]["objects"][0]["materials"][0]
    mat["properties"][0]["uniformAcrossBindings"] = False
    with pytest.raises(ValueError, match="non-uniform"):
        appearance.apply_profile(profile, Fake(inv, tmp_path / "uniform"))
    mat["properties"][0]["uniformAcrossBindings"] = True
    extra = copy.deepcopy(mat)
    extra["materialId"] = "m-duplicate-signature"
    inv["characters"][0]["objects"][0]["materials"].append(extra)
    with pytest.raises(RuntimeError, match="matched 2"):
        appearance.apply_profile(profile, Fake(inv, tmp_path / "duplicate"))
    inv["characters"][0]["objects"][0]["materials"].pop()
    profile["rendererPrefix"] = "other_model_"
    with pytest.raises(ValueError, match="prefix"):
        appearance.apply_profile(profile, Fake(inv, tmp_path / "prefix"))


@pytest.mark.parametrize("kind", ["Float", "Color", "Keyword", "RenderQueue"])
def test_native_return_to_original_removes_override_and_restores_baseline(tmp_path, kind):
    inv, profile = profile_pair()
    mat = inv["characters"][0]["objects"][0]["materials"][0]
    if kind == "RenderQueue":
        mat.update(renderQueue=2600, renderQueueOverridePresent=True, renderQueueMeOverride="2600", renderQueueOriginal="2450")
        profile["targets"][0]["renderQueue"] = 2450
    else:
        current, original = {"Float": (.25, .1), "Color": ([.2, .3, .4, 1], [1, 1, 1, 1]), "Keyword": (True, False)}[kind]
        mat["properties"][0].update(type=kind, current=current, meOverride=current, original=original, overridePresent=True)
        profile["targets"][0]["properties"][0].update(type=kind, value=original)
    session = Fake(inv, tmp_path / "apply")
    receipt = appearance.apply_profile(profile, session)
    assert receipt["status"] == appearance.SUCCESS
    assert len(receipt["operations"]) == 1
    assert not receipt["operations"][0]["after"]["overridePresent"]
    # Default restoration is stable: do not recreate an unnecessary override.
    repeat = Fake(session.inventory, tmp_path / "noop")
    assert not appearance.apply_profile(profile, repeat)["operations"]
    restored = Fake(session.inventory, tmp_path / "restore")
    assert appearance.restore_receipt(appearance.replay.read(receipt["receiptPath"]), restored)["status"] == "RESTORED"
    assert len(restored.writes) == 1


def test_shader_return_to_original_is_valid_without_override(tmp_path):
    inv, profile = profile_pair()
    mat = inv["characters"][0]["objects"][0]["materials"][0]
    mat.update(shader="Native/B", shaderOverridePresent=True, shaderMeOverride="Native/B", shaderOriginal="Native/A")
    mat["bindings"][0]["shader"] = "Native/B"
    session = Fake(inv, tmp_path)
    receipt = appearance.apply_profile(profile, session, phase="shader")
    assert receipt["status"] == appearance.SUCCESS
    assert not receipt["operations"][0]["after"]["overridePresent"]


def test_ensure_overrides_same_value_creates_once_then_noop(tmp_path):
    inv, profile = profile_pair()
    session = Fake(inv, tmp_path / "first")
    first = appearance.apply_profile(profile, session, ensure_overrides=True)
    assert len(first["operations"]) == 3
    again = Fake(session.inventory, tmp_path / "again")
    second = appearance.apply_profile(profile, again, ensure_overrides=True)
    assert not second["operations"] and not again.writes


@pytest.mark.parametrize("case", ["return-original", "same-queue-with-shader", "false-keyword", "unrestorable-queue"])
def test_unreliable_override_requests_refused_before_any_write(tmp_path, case):
    inv, profile = profile_pair()
    mat = inv["characters"][0]["objects"][0]["materials"][0]
    if case == "return-original":
        mat["properties"][1].update(overridePresent=True, current=.5, meOverride=.5, original=.25)
    elif case == "false-keyword":
        mat["properties"][1].update(type="Keyword", overridePresent=True, current=True, meOverride=True, original=True)
        profile["targets"][0]["properties"][1].update(type="Keyword", value=False)
    else:
        mat.update(shaderOverridePresent=True, shaderMeOverride="Native/A", shaderOriginal="Native/Other")
        if case == "unrestorable-queue":
            mat.update(renderQueueOverridePresent=True, renderQueueMeOverride="2450", renderQueueOriginal="2450")
            profile["targets"][0]["renderQueue"] = 2600
    session = Fake(inv, tmp_path)
    with pytest.raises(ValueError):
        appearance.apply_profile(profile, session, ensure_overrides=True)
    assert not session.writes


def test_restore_preexisting_same_value_override_uses_one_bounded_recreation(tmp_path):
    inv, profile = profile_pair()
    mat = inv["characters"][0]["objects"][0]["materials"][0]
    mat["properties"][0].update(overridePresent=True, current=.25, meOverride=.25, original=.25)
    profile["targets"][0]["properties"][0]["value"] = .8
    session = Fake(inv, tmp_path / "apply")
    receipt = appearance.apply_profile(profile, session)
    restore = Fake(session.inventory, tmp_path / "restore")
    assert appearance.restore_receipt(receipt, restore)["status"] == "RESTORED"
    assert [a for a, _ in restore.writes] == ["set-float", "set-float"]
    prop = restore.inventory["characters"][0]["objects"][0]["materials"][0]["properties"][0]
    assert prop["overridePresent"] and prop["current"] == prop["meOverride"] == prop["original"] == .25
