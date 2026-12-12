"""V002 technical candidate ABI: explicit normal-weight mapping and on/off slots."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

SCHEMA = "kkchara.p35-runtime-candidate-intake.v2"
RECEIPT_SCHEMA = "kkchara.p35-runtime-candidate-receipt.v2"
PASS = "PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V002"
NORMAL_WEIGHT_MAP = "REUSE_NORMAL_VERTEX_MAP"
STRICT_HALF = "EXPLICIT_INDEPENDENT_HALF"
CATEGORIES = {105: "co_top", 106: "co_bot", 107: "co_bra", 108: "co_shorts",
              109: "co_gloves", 110: "co_panst", 111: "co_socks", 112: "co_shoes"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def pinned(row):
    path = Path(row["path"])
    require(path.is_absolute() and path.is_file(), f"missing absolute input: {path}")
    require(sha256(path) == str(row["sha256"]).upper(), f"input changed: {path}")
    return path


def validate_intake(document, verify_files=True):
    require(document.get("schema") in (SCHEMA, "kkchara.p35-runtime-candidate-intake.v1"), "unsupported candidate intake")
    require(document.get("mode") == "RUNTIME_TEST_CANDIDATE_ONLY", "candidate mode required")
    require(document.get("p3FinalVisualAccepted") is False, "candidate cannot assert visual acceptance")
    require(bool(document.get("sourceThreadId")), "source task is required")
    require(set(document["sources"]) == {"normal", "half"}, "explicit normal and half sources required")
    for state, source in document["sources"].items():
        require(bool(source["rigObject"]) and bool(source["referenceCollection"]), f"missing rig/reference: {state}")
        require(source.get("shapeKeyExportPolicy", "PRESERVE") in ("PRESERVE", "STATIC_BASIS_ONLY"),
                "unsupported clothing shape-key export policy")
        reference = source.get("externalReference")
        if reference is not None:
            require(reference.get("policy") == "READONLY_REFERENCE_ONLY_NEVER_EXPORT", "unsupported external reference policy")
            require(isinstance(reference.get("objects"), list) and reference["objects"]
                    and len(reference["objects"]) == len(set(reference["objects"])), "explicit distinct reference objects required")
            if verify_files:
                pinned(reference["blend"])
        if verify_files:
            for key in ("blend", "evidence", "inventory"):
                pinned(source[key])
            inventory = read(source["inventory"]["path"])
            require(inventory["sourceSha256"].upper() == source["blend"]["sha256"].upper(), "inventory belongs to another source")
            require(inventory["rigObject"] == source["rigObject"], "inventory rig mismatch")
    slots = document["slots"]
    require(bool(slots), "empty slot selection")
    require(len({s["id"] for s in slots}) == len(slots), "duplicate slot IDs")
    for slot in slots:
        require(bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}", slot["id"])), "unsafe slot ID")
        require(CATEGORIES.get(slot["makerCategory"]) == slot["makerSlot"], "Maker category/name mismatch")
        require(slot.get("slotAssignmentPreservesSourceGarmentIdentity") is True, "source garment identity must be preserved")
        require(slot["relation"] in ("TOPOLOGY_CHANGED", "IDENTICAL_GEOMETRY_WEIGHTS_TRANSFORMS"), "unsupported state relation")
        require(slot.get("statePolicy", "NORMAL_AND_HALF") in ("NORMAL_AND_HALF", "ON_OFF_ONLY"), "unsupported statePolicy")
        require(half_weight_policy(slot) in (STRICT_HALF, NORMAL_WEIGHT_MAP), "unsupported halfWeightPolicy")
        for state in slot_source_states(slot):
            objects = slot[state + "Objects"]
            require(bool(objects) and len(set(objects)) == len(objects), "empty/duplicate object selection")
        if slot.get("normalOnlyObjects") is not None:
            _normal_only_objects(slot)
    for state in ("normal", "half"):
        objects = [name for slot in slots if state in slot_source_states(slot) for name in slot[state + "Objects"]]
        require(len(set(objects)) == len(objects), f"repeated source object ownership: {state}")
        reference = document['sources'][state].get('externalReference')
        if reference:
            require(not set(objects) & set(reference['objects']), "reference object cannot be a clothing output")
    return document


def half_weight_policy(slot):
    return slot.get("halfWeightPolicy", STRICT_HALF)


def on_off_only(slot):
    return slot.get("statePolicy") == "ON_OFF_ONLY"


def slot_source_states(slot):
    return ("normal",) if on_off_only(slot) else ("normal", "half")


def required_source_states(slots):
    return ("normal", "half") if any(not on_off_only(slot) for slot in slots) else ("normal",)


def compare_rigs(normal, half, tolerance=0.001):
    """Compare actual full paths, parents and rest matrices, not .blend hashes."""
    a = {row["path"]: row for row in normal}
    b = {row["path"]: row for row in half}
    require(len(a) == len(normal) and len(b) == len(half), "duplicate bone paths")
    require(set(a) == set(b), "normal/half source rig bone paths differ")
    maximum = 0.0
    for path, left in a.items():
        right = b[path]
        require(left["parentPath"] == right["parentPath"], f"bone parent differs: {path}")
        values = [abs(float(left["matrix"][r][c]) - float(right["matrix"][r][c]))
                  for r in range(4) for c in range(4)]
        require(all(math.isfinite(v) for v in values), f"nonfinite bone rest: {path}")
        maximum = max(maximum, *values)
    require(maximum <= tolerance, f"normal/half rig rest differs: {maximum}")
    return {"boneCount": len(a), "sameFullPathsAndParents": True,
            "restMatrixMaxDelta": maximum, "tolerance": tolerance,
            "sourceFileEqualityRequired": False}


def compare_renderers(normal, half, identical, weight_policy=STRICT_HALF):
    require(weight_policy in (STRICT_HALF, NORMAL_WEIGHT_MAP), "unsupported halfWeightPolicy")
    require(bool(normal) and bool(half), "empty source renderer set")
    if weight_policy == NORMAL_WEIGHT_MAP and not identical:
        # Each state is separately audited/exported. Final half runtime skin is
        # owned by P4 normal-vertex mapping, NOT this source skin palette.
        return {"declaredIdenticalVerified": False, "halfPaletteContainedInNormal": None,
                "normalRendererCount": len(normal), "halfRendererCount": len(half),
                "requiredP4Policy": NORMAL_WEIGHT_MAP, "runtimeBindposeValidated": False}
    require(len(normal) == len(half), "normal/half renderer ownership differs")
    for left, right in zip(normal, half):
        if identical:
            for key in ("geometryFingerprint", "worldMatrix", "topologyFingerprint",
                        "positiveWeightFingerprint", "bonePaletteFingerprint", "bindposeFingerprint",
                        "materialSlots", "materialSourceFingerprint"):
                require(left[key] == right[key], f"declared identical state differs: {key}")
        require(set(right["orderedPaletteFullPaths"]) <= set(left["orderedPaletteFullPaths"]),
                "half uses bones absent from normal renderer palette")
    return {"declaredIdenticalVerified": identical, "halfPaletteContainedInNormal": True}


def compare_slot_sources(slot, normal, half=None):
    if slot.get('sharedRigIndependentPalettes') and not on_off_only(slot):
        require(half_weight_policy(slot)==STRICT_HALF and slot.get('requiredRigBoneNames'), 'Shared independent palettes need explicit rig closure')
        require(bool(normal) and bool(half), 'Both source states required')
        return {'sharedRigIndependentPalettes':True,'declaredIdenticalVerified':False,'normalRendererCount':len(normal),'halfRendererCount':len(half)}
    if on_off_only(slot):
        require(bool(normal), "empty normal renderer set")
        return {"declaredIdenticalVerified": False, "onOffOnly": True,
                "normalAliasIdentityVerified": True, "halfSourceRead": False,
                "normalRendererCount": len(normal)}
    require(half is not None, "dual-state slot requires its real half source")
    if slot.get("normalOnlyObjects") is not None:
        omitted = _normal_only_objects(slot)
        require(len(normal) == len(slot['normalObjects']) and len(half) == len(slot['halfObjects']),
                "declared source object inventory count differs")
        retained = [row for name, row in zip(slot['normalObjects'], normal) if name not in omitted]
        result = compare_renderers(retained, half, False, half_weight_policy(slot))
        result.update(normalOnlyObjects=sorted(omitted), normalRendererCount=len(normal), halfRendererCount=len(half),
                      omittedObjectsNotExportedInHalf=True)
        return result
    return compare_renderers(normal, half,
                             slot["relation"] == "IDENTICAL_GEOMETRY_WEIGHTS_TRANSFORMS",
                             half_weight_policy(slot))


def _normal_only_objects(slot):
    omitted = slot['normalOnlyObjects']
    require(not on_off_only(slot) and slot['relation'] == 'TOPOLOGY_CHANGED'
            and half_weight_policy(slot) == STRICT_HALF, "normal-only objects require independent dual-state topology")
    require(isinstance(omitted, list) and omitted and len(omitted) == len(set(omitted)),
            "normal-only object names must be explicit and distinct")
    require(set(omitted) <= set(slot['normalObjects']) and not set(omitted) & set(slot['halfObjects']),
            "normal-only objects must exist in normal and be absent in half")
    require([name for name in slot['normalObjects'] if name not in omitted] == slot['halfObjects'],
            "retained normal/half object ownership and order must match")
    return set(omitted)


def normal_alias(normal, *, on_off=False, half_source=None):
    alias = {**normal, "reusedNormal": True}
    if on_off:
        alias.update(onOffOnly=True, sourceState="normal", aliasReason="ON_OFF_ONLY_NO_HALF_RUNTIME_STATE",
                     timings={"onOffOnlyReuseSeconds": 0.0})
    else:
        require(half_source is not None, "identical-source alias needs the checked half source")
        alias.update(source=half_source, timings={"identicalReuseSeconds": 0.0})
    return alias


def _source_rig_proven(check):
    require(isinstance(check, dict) and check.get("sameFullPathsAndParents") is True,
            "normal-weight mapping requires actual common full-source rig/rest proof")
    delta, tolerance = check.get("restMatrixMaxDelta"), check.get("tolerance")
    require(type(delta) in (int, float) and type(tolerance) in (int, float)
            and math.isfinite(delta) and math.isfinite(tolerance) and 0 <= delta <= tolerance <= 0.001,
            "source rig/rest proof does not meet the 0.001 tolerance")
    require(type(check.get("boneCount")) is int and check["boneCount"] > 0, "source rig proof has no bones")


def state_map(normal, half, slot=None, source_rig_check=None):
    slot = slot or {}
    require(half_weight_policy(slot) in (STRICT_HALF, NORMAL_WEIGHT_MAP), "unsupported halfWeightPolicy")
    common = {"runtimeRig": "normal", "normalTopologyFingerprint": normal["topologyFingerprint"],
              "halfTopologyFingerprint": half["topologyFingerprint"],
              "normalWeightsFingerprint": normal["positiveWeightFingerprint"],
              "halfWeightsFingerprint": half["positiveWeightFingerprint"], "p3FinalVisualAccepted": False}
    if on_off_only(slot):
        require(normal == half, "ON_OFF_ONLY requires an actual normal-to-normal skin alias")
        palette = normal["orderedPaletteFullPaths"]
        return {**common, "schema": "kkchara.p35-candidate-state-map.v2", "statePolicy": "ON_OFF_ONLY",
                "halfWeightPolicy": half_weight_policy(slot), "requiredP4Policy": "ON_OFF_ONLY",
                "onOffOnly": True, "halfSourceRead": False, "halfSourceExported": False,
                "normalAliasIdentityVerified": True, "halfToNormalPaletteIndices": list(range(len(palette))),
                "halfBoneFullPaths": palette, "bindposeMaxDelta": 0.0, "runtimeBindposeValidated": False}
    if half_weight_policy(slot) == NORMAL_WEIGHT_MAP:
        _source_rig_proven(source_rig_check)
        return {**common, "schema": "kkchara.p35-candidate-state-map.v2", "statePolicy": "NORMAL_AND_HALF",
                "halfWeightPolicy": NORMAL_WEIGHT_MAP, "requiredP4Policy": NORMAL_WEIGHT_MAP,
                "sourceRigCheck": source_rig_check, "sourceWeightsPreserved": True,
                "halfSourceSkinRole": "GEOMETRY_FRESH_IMPORT_VALIDATION_ONLY_NOT_FINAL_RUNTIME_BINDING",
                "p4NormalWeightMappingRequired": True, "runtimeBindposeValidated": False,
                "paletteIndexMapNotProducedReason": "P4 must map normal weights using UV/control-point evidence"}
    if slot.get('sharedRigIndependentPalettes'):
        nr={r['path']:r for r in normal['rigRestRows']}; hr={r['path']:r for r in half['rigRestRows']}
        require(set(hr)<=set(nr), 'Half bones absent from normal shared rig')
        compare_rigs([nr[k] for k in hr],list(hr.values()))
        require(set(half['orderedPaletteFullPaths'])<=set(nr), 'Half palette outside shared rig')
        return {**common,'schema':'kkchara.p35-candidate-state-map.v3','sharedRigIndependentPalettes':True,'halfBoneFullPaths':half['orderedPaletteFullPaths'],'normalSharedRigPaths':sorted(nr),'runtimeBindposeValidated':False}
    # Keep the complete V001 strict subset/bindpose behavior for independent half.
    normal_rest = {r["path"]: r for r in normal["rigRestRows"]}
    half_rest = {r["path"]: r for r in half["rigRestRows"]}
    require(set(half_rest) <= set(normal_rest), "half export hierarchy not contained in normal rig")
    compare_rigs([normal_rest[k] for k in half_rest], list(half_rest.values()))
    a = {r["bonePath"]: r["matrix"] for r in normal["bindposes"]}
    b = {r["bonePath"]: r["matrix"] for r in half["bindposes"]}
    require(set(b) <= set(a), "half exported palette is not a subset of normal")
    differences = [abs(a[k][r][c] - b[k][r][c]) for k in b for r in range(4) for c in range(4)]
    require(all(math.isfinite(v) for v in differences), "nonfinite half/normal bindpose delta")
    delta = max(differences, default=0)
    require(math.isfinite(delta) and delta <= 0.001, f"half/normal bindposes differ: {delta}")
    palette = normal["orderedPaletteFullPaths"]
    return {**common, "schema": "kkchara.p35-candidate-state-map.v1",
            "halfToNormalPaletteIndices": [palette.index(k) for k in half["orderedPaletteFullPaths"]],
            "halfBoneFullPaths": half["orderedPaletteFullPaths"], "bindposeMaxDelta": delta}


def validate_receipt(path):
    receipt = read(path)
    require(receipt.get("schema") == RECEIPT_SCHEMA and receipt.get("status") == PASS, "not a successful candidate receipt")
    require(receipt.get("p3FinalVisualAccepted") is False and receipt.get("productionAuthority") is False,
            "candidate authority was promoted")
    require(receipt.get("p4RuntimeTestAllowed") is True and receipt.get("deployed") is False, "candidate stage boundary changed")
    pinned(receipt["intake"])
    for row in receipt["slots"]:
        for state in ("normal", "half"):
            pinned(row[state]["fbx"])
            pinned(row[state]["technicalEvidence"])
        mapping = read(pinned(row["stateMap"]))
        require(mapping.get("schema") in ("kkchara.p35-candidate-state-map.v1", "kkchara.p35-candidate-state-map.v2", "kkchara.p35-candidate-state-map.v3"),
                "unsupported state-map ABI")
        if row.get("onOffOnly"):
            require(mapping.get("onOffOnly") is True and row["half"].get("onOffOnly") is True
                    and row["half"].get("reusedNormal") is True, "ON_OFF_ONLY alias markers missing")
            for key in ("fbx", "technicalEvidence", "preparedSkin", "source"):
                require(row["normal"][key] == row["half"][key], f"ON_OFF_ONLY has independent half {key}")
        elif row.get("halfWeightPolicy") == NORMAL_WEIGHT_MAP:
            require(mapping.get("schema") == "kkchara.p35-candidate-state-map.v2"
                    and mapping.get("requiredP4Policy") == NORMAL_WEIGHT_MAP
                    and mapping.get("runtimeBindposeValidated") is False
                    and "halfToNormalPaletteIndices" not in mapping,
                    "normal-weight mapping cannot assert a source-palette runtime binding")
            _source_rig_proven(mapping.get("sourceRigCheck"))
    return receipt
