"""Encode fitted P3 geometry in its own P0 body's original skin bind space.

This is a storage-space conversion, not a weight transfer. P0 currentRootMatrix
is the reference pose; bindPose is the original body skinning basis. Keep the
existing bind for bones which are not members of the body skin palette.
"""
from __future__ import annotations

from pathlib import Path
from .native_rig_authority_v001 import _matrix, _inverse, _rooted
from .runtime_candidate_p35_v002 import pin, require
from .util import atomic_json_new, read_json, sha256_file

POLICY = "P0_NATIVE_BIND_REFERENCE_PRESERVING_V001"


def authority_text(capture: dict) -> str:
    require(capture.get("schema") == "kkchara.native-body-snapshot.v1", "Native bind requires the same P0 body snapshot")
    require(capture.get("coordinateSpace") == "Unity/ChaControl-root-local; o_body_a raw bind vertices are already in body bind/root space",
            "Unknown P0 bind-space convention; do not infer it from renderer transforms")
    rows = ["path\tbindPoseUnityColumnVector\treferenceWorldUnityColumnVector"]
    seen = set()
    count = 0
    for bone in capture["bones"]:
        path = _rooted(bone["path"])
        require(path not in seen, "Duplicate native full path: " + path)
        seen.add(path)
        reference = _matrix(bone["currentRootMatrix"])
        _inverse(reference)
        bind_text = ""
        if bone.get("skinIndex", -1) >= 0:
            bind = _matrix(bone["bindPose"])
            _inverse(bind)
            bind_text = ",".join(format(x, ".17g") for row in bind for x in row)
            count += 1
        rows.append(path + "\t" + bind_text + "\t" + ",".join(format(x, ".17g") for row in reference for x in row))
    require(count > 0, "P0 snapshot has no original body bind poses")
    return "\n".join(rows) + "\n"


def prepare(authority: dict, contract: dict, output: Path) -> None:
    policy = authority.get("bindSpacePolicy")
    if policy is None:
        return
    require(policy == POLICY, "Unsupported bindSpacePolicy")
    require(authority.get("nativeRigSources") is not None, "Native bind encoding requires explicit same-P0 nativeRigSources")
    capture_pin = authority["nativeRigSources"]["nativeCapture"]
    capture = read_json(pin(capture_pin))
    text = authority_text(capture)
    path = output / "p0-native-bind-space.tsv"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
    contract["nativeBindSpace"] = {
        "policy": POLICY, "capture": capture_pin,
        "tsv": {"path": str(path.resolve()), "sha256": sha256_file(path)},
        "unmappedBonePolicy": "PRESERVE_ORIGINAL_BIND_AND_REFERENCE",
        "preserved": ["bonePalette", "boneIndices", "weights", "allUV", "triangles", "materials", "referencePoseWorldShape"],
        "changed": ["storedVertices", "bindPoses", "normals", "tangents", "bounds"],
    }


def validate(authority: dict, contract: dict) -> Path | None:
    data = contract.get("nativeBindSpace")
    if data is None:
        require(authority.get("bindSpacePolicy") is None, "Bind encoding was not prepared")
        return None
    require(authority.get("bindSpacePolicy") == data["policy"] == POLICY, "Prepared bind encoding policy changed")
    require(data["capture"] == authority["nativeRigSources"]["nativeCapture"], "Native bind encoding must use the rig's same P0 capture")
    expected = authority_text(read_json(pin(data["capture"])))
    path = pin(data["tsv"])
    require(path.read_text(encoding="utf-8") == expected, "Native bind TSV does not derive from its pinned P0 capture")
    return path
