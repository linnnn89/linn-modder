"""Consume the explicit technical-candidate ABI without promoting it to V004 READY."""
from pathlib import Path

from .util import read_json, require_file, sha256_file

P35_ROOT = Path(r"tools/clothing-sb3-packer/deps/KKCharaP35RuntimeCandidateV001")
TERMINAL = "PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V001"
TERMINAL_V2 = "PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V002"
REUSE_NORMAL = "REUSE_NORMAL_VERTEX_MAP"


def pin(row):
    return require_file(Path(row["path"]), sha256=row["sha256"], label="P3.5 candidate closure")


def require(value, message):
    if not value:
        raise ValueError(message)


def load_candidate(descriptor):
    receipt = read_json(pin(descriptor))
    require((receipt.get("schema"), receipt.get("status")) in {
                ("kkchara.p35-runtime-candidate-receipt.v1", TERMINAL),
                ("kkchara.p35-runtime-candidate-receipt.v2", TERMINAL_V2)},
            "not a successful P3.5 candidate receipt")
    for field, expected in (("productionAuthority", False), ("p3FinalVisualAccepted", False),
                            ("p4RuntimeTestAllowed", True), ("deployed", False), ("sourceFilesMutated", False),
                            ("scaleBoundaryCount", 1), ("postFbxScaleCompensation", False)):
        require(type(receipt.get(field)) is type(expected) and receipt[field] == expected, f"candidate boundary changed: {field}")
    intake = read_json(pin(receipt["intake"]))
    for source in intake["sources"].values():
        for field in ("blend", "inventory", "evidence"):
            pin(source[field])
    for descriptor in receipt["tool"].values():
        pin(descriptor)
    pin(receipt["sourceInventory"])
    return receipt


def candidate_row(receipt, slot_id):
    matches = [row for row in receipt["slots"] if row["id"] == slot_id]
    require(len(matches) == 1, "candidate slot is missing or duplicated")
    row = matches[0]
    for state in ("normal", "half"):
        exported = row[state]
        fbx = pin(exported["fbx"])
        evidence = read_json(pin(exported["technicalEvidence"]))
        require(evidence.get("status") == "PASS_TECHNICAL_CANDIDATE" and evidence.get("p3FinalVisualAccepted") is False,
                "candidate technical evidence failed/promoted")
        require(evidence["slot"] == slot_id and evidence["state"] == ("normal" if exported["reusedNormal"] else state),
                "candidate state ownership differs")
        require(evidence["fbx"] == exported["fbx"] and evidence["preparedSkin"] == exported["preparedSkin"], "candidate evidence/FBX mismatch")
        imports = evidence["freshImports"]
        require(len(imports) == 2 and [r["ordinal"] for r in imports] == [1, 2], "two fresh imports required")
        require(all(all(r["checks"].values()) for r in imports) and imports[0]["observedFingerprint"] == imports[1]["observedFingerprint"],
                "candidate fresh imports disagree")
        pin(exported["preparedSkin"])
    mapping = read_json(pin(row["stateMap"]))
    a = read_json(Path(row["normal"]["preparedSkin"]["path"]))["renderers"][0]
    b = read_json(Path(row["half"]["preparedSkin"]["path"]))["renderers"][0]
    require(mapping["p3FinalVisualAccepted"] is False and mapping["runtimeRig"] == "normal", "invalid candidate runtime rig")
    validate_state_mapping(row, mapping, a, b)
    require(mapping["normalWeightsFingerprint"] == a["positiveWeightFingerprint"] and mapping["halfWeightsFingerprint"] == b["positiveWeightFingerprint"],
            "state-map weights mismatch")
    return row


def validate_state_mapping(row, mapping, normal, half):
    """Half source skin is not runtime authority under explicit normal reuse."""
    # An on/off slot has no runtime half: V2 deliberately emits an identity
    # palette map and ON_OFF_ONLY, even when its unused half policy is reuse.
    if row.get("statePolicy") == "ON_OFF_ONLY" and mapping.get("schema") == "kkchara.p35-candidate-state-map.v2":
        require(mapping.get("statePolicy") == "ON_OFF_ONLY"
                and mapping.get("requiredP4Policy") == "ON_OFF_ONLY"
                and mapping.get("onOffOnly") is True
                and mapping.get("normalAliasIdentityVerified") is True
                and mapping.get("halfSourceRead") is False
                and mapping.get("halfSourceExported") is False,
                "on/off-only requires explicit V2 normal-alias proof")
        require(mapping.get("halfWeightPolicy") == row.get("halfWeightPolicy")
                and row.get("halfWeightPolicy") in (REUSE_NORMAL, "EXPLICIT_INDEPENDENT_HALF"),
                "on/off-only producer policy differs")
        require(row["half"].get("reusedNormal") is True
                and all(row["half"][key] == row["normal"][key]
                        for key in ("fbx", "preparedSkin", "technicalEvidence", "source"))
                and normal == half,
                "on/off-only half compatibility alias must be the exact normal export")
        require(mapping.get("halfToNormalPaletteIndices") == list(range(len(normal["orderedPaletteFullPaths"])))
                and mapping.get("halfBoneFullPaths") == normal["orderedPaletteFullPaths"],
                "on/off-only palette map must be identity")
        for state, skin in (("normal", normal), ("half", half)):
            require(mapping.get(state + "TopologyFingerprint") == skin["topologyFingerprint"],
                    "state-map topology mismatch")
        return
    require(mapping.get("statePolicy") != "ON_OFF_ONLY",
            "on/off-only state map requires matching slot policy and V2 schema")
    if mapping.get('schema') == 'kkchara.p35-candidate-state-map.v3':
        require(mapping.get('sharedRigIndependentPalettes') is True and row.get('halfWeightPolicy') == 'EXPLICIT_INDEPENDENT_HALF', 'Shared independent rig policy missing')
        nr={r['path']:r for r in normal['rigRestRows']}; hr={r['path']:r for r in half['rigRestRows']}
        require(set(hr)<=set(nr) and set(half['orderedPaletteFullPaths'])<=set(nr), 'Half rig/palette absent from normal shared rig')
        require(mapping['normalSharedRigPaths']==sorted(nr) and mapping['halfBoneFullPaths']==half['orderedPaletteFullPaths'], 'Shared rig mapping changed')
        for path in hr:
            require(nr[path]['parentPath']==hr[path]['parentPath'] and max(abs(nr[path]['matrix'][i][j]-hr[path]['matrix'][i][j]) for i in range(4) for j in range(4))<=0.001, 'Shared rig rest differs')
        return
    if mapping.get("halfWeightPolicy") == REUSE_NORMAL:
        require(mapping.get("schema") == "kkchara.p35-candidate-state-map.v2"
                and row.get("halfWeightPolicy") == REUSE_NORMAL
                and mapping.get("requiredP4Policy") == REUSE_NORMAL,
                "normal-weight reuse requires explicit V2 producer/P4 policy")
        require("halfToNormalPaletteIndices" not in mapping,
                "normal-weight reuse must not invent a source-half palette map")
        for state, skin in (("normal", normal), ("half", half)):
            require(mapping.get(state + "TopologyFingerprint") == skin["topologyFingerprint"],
                    "state-map topology mismatch")
    else:
        require(mapping["halfToNormalPaletteIndices"] ==
                [normal["orderedPaletteFullPaths"].index(p) for p in half["orderedPaletteFullPaths"]],
                "candidate palette mapping mismatch")
    if row.get("statePolicy") == "ON_OFF_ONLY":
        require(row["half"].get("reusedNormal") is True
                and row["half"]["fbx"] == row["normal"]["fbx"]
                and row["half"]["preparedSkin"] == row["normal"]["preparedSkin"],
                "on/off-only half compatibility alias must be the exact normal export")


def require_p4_policy(row, *, half_weight_policy, supported_states, legacy=False):
    if row.get("halfWeightPolicy") == REUSE_NORMAL:
        require(not legacy and half_weight_policy == REUSE_NORMAL,
                "P3.5 normal-weight reuse requires P4 proved vertex mapping; independent/legacy half is forbidden")
    if row.get("statePolicy") == "ON_OFF_ONLY":
        require(supported_states == ["normal"], "on/off-only input cannot create a runtime half renderer")


def validate_slot_candidate(slot):
    if slot['route'] == 'LOCAL_ROOT_ACCESSORY':
        from .local_accessory_candidate_v001 import validate_slot
        return validate_slot(slot)
    receipt = load_candidate(slot["p3Authority"]["receipt"])
    row = candidate_row(receipt, slot["id"])
    require(slot["route"] == "CLOTHING" and row["makerCategory"] == slot["maker"]["category"], "candidate Maker assignment changed")
    for state in ("normal", "half"):
        path = Path(slot["states"][state]["fbx"]).resolve()
        require(path == Path(row[state]["fbx"]["path"]).resolve() and sha256_file(path) == row[state]["fbx"]["sha256"],
                "pipeline state differs from candidate receipt")
    return {"status": "PASS_RUNTIME_CANDIDATE_P35_INPUT_V002", "receipt": slot["p3Authority"]["receipt"],
            "states": {state: row[state]["fbx"] for state in ("normal", "half")}, "p3FinalVisualAccepted": False}
