"""A technical, non-visual-accepted ABI for immutable dual-source clothing."""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

SCHEMA = "kkchara.p35-runtime-candidate-intake.v1"
RECEIPT_SCHEMA = "kkchara.p35-runtime-candidate-receipt.v1"
PASS = "PASS_P35_RUNTIME_CANDIDATE_TECHNICAL_NOT_VISUALLY_ACCEPTED_V001"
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
    require(document.get("schema") == SCHEMA, "unsupported candidate intake")
    require(document.get("mode") == "RUNTIME_TEST_CANDIDATE_ONLY", "candidate mode required")
    require(document.get("p3FinalVisualAccepted") is False, "candidate cannot assert visual acceptance")
    require(bool(document.get("sourceThreadId")), "source task is required")
    require(set(document["sources"]) == {"normal", "half"}, "explicit normal and half sources required")
    for state, source in document["sources"].items():
        require(bool(source["rigObject"]) and bool(source["referenceCollection"]), f"missing rig/reference: {state}")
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
        for state in ("normal", "half"):
            objects = slot[state + "Objects"]
            require(bool(objects) and len(set(objects)) == len(objects), "empty/duplicate object selection")
    for state in ("normal", "half"):
        objects = [name for slot in slots for name in slot[state + "Objects"]]
        require(len(set(objects)) == len(objects), f"repeated source object ownership: {state}")
    return document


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


def compare_renderers(normal, half, identical):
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
    return receipt
